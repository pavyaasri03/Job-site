import base64,hashlib,hmac,json,os,sqlite3,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import InvalidToken
import app,intake,projects,recent,recovery,delivery

class IntakeTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        db=patch.object(app,"DB",self.root/"source.sqlite")
        db.start()
        self.addCleanup(db.stop)
        app.init()
        self.now=int(time.time())
        self.job=dict(title="AI Engineer",company="Test Labs",location="Bangalore, India",jd="Python FastAPI AI models and teaching. "*15,source="LinkedIn",url="https://linkedin.com/jobs/view/11111111",posted=self.now-600)

    def test_duplicates_and_distinct_requisitions(self):
        j=self.job
        first=dict(j,location="Bengaluru",source="Greenhouse",url="https://boards.greenhouse.io/test/jobs/1")
        _,stats=intake.ingest([j,first,dict(j,source="Indeed",url="https://in.indeed.com/viewjob?jk=123")],app.db,app.insert,self.now)
        self.assertEqual(stats["added"],1)
        self.assertEqual(app.jobs()[0]["url"],first["url"])
        app.action(dict(action="status",id=1,status="Archived"))
        intake.ingest([j,dict(first,url=first["url"]+"2")],app.db,app.insert,self.now)
        self.assertEqual(len(app.jobs()),2)
        self.assertEqual(len([j for j in app.jobs() if j["status"]=="Archived"]),1)

    def test_project(self):
        p=dict(title="Python automation",description="Automation Python API. "*16,seo_url="python/automation",
            time_submitted=self.now-40,frontend_project_status="open",status="active",local=False,
            currency=dict(code="USD"),budget=dict(minimum=20,maximum=100))
        self.assertTrue(recent.eligible(projects.normalize(p,self.now)))
        for bad in [dict(local=True),dict(deleted=True),dict(time_submitted=self.now-86400),dict(budget={})]:
            self.assertIsNone(projects.normalize(dict(p,**bad),self.now))

    def test_recovery(self):
        app.insert(self.job)
        secret=os.urandom(32)
        key=recovery.cipher(secret)
        profile=dict(name="Example",contact="private@example.org",resume_bank={"validated":True})
        blob=recovery.pack(app.db,profile,key)
        self.assertNotIn(b"private@example.org",blob)
        with self.assertRaises(InvalidToken):recovery.unpack(blob,recovery.cipher(os.urandom(32)),self.root)
        self.assertEqual(recovery.unpack(blob,key,self.root),profile)
        c=sqlite3.connect(self.root/"jobs.sqlite")
        self.assertEqual(c.execute("select count(*) from jobs").fetchone()[0],1)
        c.close()

    def test_webhook(self):
        key=os.urandom(32)
        with app.db() as c:c.execute("insert into alert_receipts values('receipt','t',0,1,'accepted',0)")
        body=json.dumps(dict(type="email.delivered",data=dict(email_id="receipt"))).encode()
        prefix=f"event.{self.now}.".encode()
        sig=base64.b64encode(hmac.digest(key,prefix+body,"sha256")).decode()
        headers={"svix-timestamp":str(self.now),"svix-id":"event","svix-signature":"v1,"+sig}
        with patch.dict(os.environ,RESEND_WEBHOOK_SECRET="whsec_"+base64.b64encode(key).decode()):
            self.assertEqual(delivery.record(app.db,headers,body+b" "),401)
            self.assertEqual(delivery.record(app.db,headers,body),200)
            self.assertEqual(delivery.record(app.db,headers,body),200)
            with app.db() as c:self.assertEqual(c.execute("select status from alert_receipts").fetchone()[0],"delivered")
            headers["svix-timestamp"]="1000"
            self.assertEqual(delivery.record(app.db,headers,body),401)

    def test_combined_heading(self):
        self.assertEqual(app.assess(dict(self.job,jd="Experience : 5+ to 8 yearsLocation Options: Pune"))[1],"Excluded")
