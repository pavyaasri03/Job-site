"""Verified one-way metadata snapshots. Never upload resumes, notes or contact details."""
import json, re, os, secrets
from datetime import datetime,timezone
from urllib.request import build_opener,Request
from integrations import _BlockRedirect

def snapshot(jobs):
    base=os.environ["SUPABASE_URL"].rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co",base):
        raise ValueError("Invalid project URL")
    def call(path,data=None):
        headers={"apikey":os.environ["SUPABASE_SECRET_KEY"],"Content-Type":"application/json"}
        req=Request(base+"/storage/v1/"+path,json.dumps(data).encode() if data is not None else None,headers)
        with build_opener(_BlockRedirect).open(req,timeout=25) as res:
            return json.load(res)
    name="careeros-private"
    if not any(x["id"]==name for x in call("bucket")):
        call("bucket",{"id":name,"name":name,"public":False})
    if call("bucket/"+name).get("public") is not False:
        raise RuntimeError("Private bucket required")
    rows=[{k:j[k] for k in ("id","title","company","status","url")} for j in jobs]
    for row in rows:
        row["url"]=row["url"].split("?")[0].split("#")[0]
    path="object/"+name+"/"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+secrets.token_hex(4)+".json"
    call(path,rows)
    if call(path)!=rows: raise RuntimeError("Verification failed")
    return len(rows)
