"""Authenticated encrypted snapshots. No credentials in the archived files."""
import base64, io, json, os, re, sqlite3, threading, time, zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request,build_opener
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from integrations import _BlockRedirect

def cipher(secret):
    if len(secret)<32: raise ValueError("High entropy recovery secret required")
    k=HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=b"CareerOS encrypted recovery v2").derive(secret)
    return Fernet(base64.urlsafe_b64encode(k))

def store(path,body=None,overwrite=False):
    base=os.environ["SUPABASE_URL"].rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co",base): raise ValueError()
    headers={"apikey":os.environ["SUPABASE_SECRET_KEY"],"Cache-Control":"no-store"}
    if body is not None:
        headers.update({"Content-Type":"application/octet-stream","x-upsert":str(overwrite).lower()})
    req=Request(base+"/storage/v1/"+path,body,headers)
    with build_opener(_BlockRedirect()).open(req,timeout=25) as response:
        return response.read(52_428_801)

def check_bucket():
    if json.loads(store("bucket/careeros-private")).get("public") is not False:
        raise ValueError("Private storage required")

def pack(db,profile,key):
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/"state.db"
        dest=sqlite3.connect(path)
        try:
            with db() as c: c.backup(dest)
        finally: dest.close()
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
            z.write(path,"jobs.sqlite")
            z.writestr("profile.json",json.dumps(profile))
        return key.encrypt(buf.getvalue())

def unpack(blob,key,folder):
    with zipfile.ZipFile(io.BytesIO(key.decrypt(blob))) as z:
        data=json.loads(z.read("profile.json"))
        if not data.get("resume_bank") or not data.get("contact"): raise ValueError()
        path=folder/"jobs.sqlite"
        path.write_bytes(z.read("jobs.sqlite"))
        c=sqlite3.connect(path)
        try:
            if c.execute("pragma integrity_check").fetchone()[0]!="ok": raise ValueError()
            c.execute("select id, url from jobs").fetchall()
        finally: c.close()
        return data

OBJECT="object/careeros-private/recovery/v2.bin"
def upload(db,profile,key,object_path=OBJECT,replace=True):
    check_bucket()
    blob=pack(db,profile,key)
    if len(blob)>50_000_000: raise ValueError("Snapshot too large")
    store(object_path,blob,replace)
    if store(object_path+"?v="+str(time.time_ns()))!=blob: raise ValueError("Readback failed")

class Vault:
    def __init__(self):
        self.lock=threading.Lock()
        self.key=None
        self.state="Awaiting authenticated recovery"
        self.dirty=threading.Event()

    def unlock(self,secret,folder,profile,init):
        if self.key: return
        with self.lock:
            if self.key: return
            key=cipher(secret)
            if profile["name"].startswith("DEMO"):
                check_bucket()
                blob=store(OBJECT+"?v="+str(time.time_ns()))
                with TemporaryDirectory(dir=folder) as tmp:
                    restored=unpack(blob,key,Path(tmp))
                    os.replace(Path(tmp)/"jobs.sqlite",folder/"jobs.sqlite")
                init()
                profile.update(restored)
            self.key=key
            self.state="Recovery verified"

    def flush(self,db,profile):
        if not self.key: return False
        with self.lock:
            self.dirty.clear()
            try:
                upload(db,profile,self.key)
                self.state="Verified backup "+time.strftime("%Y-%m-%d %H:%M UTC",time.gmtime())
                return True
            except Exception as exc:
                self.state="Backup failed: "+type(exc).__name__
                self.dirty.set()
                return False

    def monitor(self,db,profile):
        while True:
            self.dirty.wait()
            time.sleep(5)
            if self.dirty.is_set() and not self.flush(db,profile): time.sleep(60)
