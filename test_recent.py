import json, os, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
import app, recent, discovery

class VacancyAlerts(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for p in [patch.object(app,"DB",Path(folder.name)/"db"),
                  patch.object(app,"CLOUD",True),
                  patch.dict(app.PROFILE,{"name":"Test","resume_bank":{"verified":True}}),
                  patch.dict(os.environ,dict(ALERT_EMAIL_TO="owner@example.org",RESEND_FROM_EMAIL="self@example.org",RESEND_API_KEY="mock")),
                  patch("recent.engine.render",return_value=(b"document","private notes"))]:
            p.start()
            self.addCleanup(p.stop)
        app.init()
        self.job=dict(title="AI Engineer <junior>",company="A & B",jd="Python engineer 0–1 years. "*20,location="India",
                      source="Greenhouse",url="https://example.org/jobs/1?gh_jid=45&utm_campaign=x",posted=int(time.time()))
    @patch("digest.send",return_value="accepted")
    @patch("app.discovery.discover_detailed")
    @patch("app.collect_actors",return_value=([],[]))
    def test_scheduled(self,actors,discover,send):
        self.assertEqual(recent.PERIOD,18000)
        discover.return_value=([dict(self.job,url="https://example.org/old",posted=1)],[],{})
        app.refresh(True)
        send.assert_not_called()
        discover.return_value=([self.job,dict(self.job,url="https://example.org/other",posted=1),
                                dict(self.job,url="https://example.org/sales",title="Sales Engineer")],[],{})
        app.refresh()
        send.assert_not_called()
        app.refresh(True)
        payload=json.loads(send.call_args.args[0])
        self.assertEqual(payload["to"],["owner@example.org"])
        self.assertIn("A &amp; B",payload["html"])
        self.assertNotIn("private notes",payload["html"])
        self.assertIn("https://example.org/jobs/1?gh_jid=45",payload["html"])
        self.assertNotIn("other",payload["html"])
        self.assertNotIn("Sales",payload["html"])
        job=next(j for j in app.jobs() if j["packet"])
        self.assertIn("/?job="+job["identity"],payload["html"])
        discover.return_value=([dict(self.job,url="https://example.org/jobs/1?gh_jid=45#apply")],[],{})
        app.init()
        app.refresh(True)
        self.assertEqual(sum(j["title"]==self.job["title"] for j in app.jobs()),1)
        send.assert_called_once()
    @patch("digest.send",side_effect=[TimeoutError(),"accepted"])
    def test_retry_and_pause(self,send):
        app.insert(self.job,1)
        active={recent.key(self.job["url"])}
        recent.deliver(app.db,active,lambda:True)
        send.assert_not_called()
        for _ in range(3): recent.deliver(app.db,active,lambda:False)
        self.assertEqual(send.call_count,2)
        self.assertEqual(*send.call_args_list)
        self.assertIn("Posted",send.call_args.args[0])
        with app.db() as c:
            stats=recent.stats(c)
            self.assertEqual(stats["sent"],1)
            self.assertEqual(stats["last"]["status"],"accepted")
            self.assertEqual(stats["last"]["count"],1)
    @patch("digest.send",side_effect=TimeoutError())
    def test_stale_retry(self,send):
        t=self.job["posted"]
        app.insert(dict(self.job,posted=t-100),1)
        active={recent.key(self.job["url"])}
        recent.deliver(app.db,active,lambda:False,t+86300-1)
        recent.deliver(app.db,active,lambda:False,t+86300)
        send.assert_called_once()
        with app.db() as c:self.assertEqual(recent.stats(c)["unconfirmed"],1)
    def test_age(self):
        t=1767225600
        for age in (0,86399):self.assertTrue(recent.fresh(t-age,t))
        for stamp in (t+1,t-86400,None,"",0):self.assertFalse(recent.fresh(stamp,t))
        for value in ("2026-01-01","2026-01-01T12:00:00","yesterday","1 day ago","now"):
            self.assertIsNone(recent.timestamp(value,t))
        self.assertEqual(recent.timestamp("3 hours ago",t),t-14400)
        self.assertFalse(recent.fresh(recent.timestamp("23 hours ago",t),t))
    def test_preferences(self):
        def role(title,desc="",location="India"):
            return dict(self.job,title=title,jd=desc+" "+self.job["jd"],location=location)
        self.assertTrue(recent.eligible(role("AI Engineer","2-4 years experience")))
        self.assertFalse(recent.eligible(role("AI Engineer","3 years experience required")))
        self.assertFalse(recent.eligible(role("AI Engineer","25 months experience required")))
        self.assertTrue(recent.eligible(role("AI Intern","Paid internship")))
        self.assertFalse(recent.eligible(role("AI Intern","Unpaid internship")))
        self.assertTrue(recent.eligible(role("Freelance Python Developer","Budget $500")))
        self.assertFalse(recent.eligible(role("Python Developer","Staffing contract")))
        self.assertFalse(recent.eligible(role("AI Engineer","","United States only")))
        self.assertTrue(recent.eligible(role("AI Engineer","","Remote, India")))
        with patch.dict(os.environ,dict(ALERT_EMAIL_TO="test",RESEND_FROM_EMAIL="test")):
            j=role("AI Engineer","1–2 years. 4.5 LPA")
            email=json.loads(recent.compose([dict(j,identity=recent.key(j["url"]))]))
            self.assertIn("Stretch role",email["text"])
            self.assertIn("below target",email["text"])
    def test_source_date(self):
        self.assertEqual(recent.published({"first_published":"2026-01-01T05:30:00+05:30","updated_at":"2026-11-01"}),1767225600)
        self.assertEqual(recent.published({"createdAt":1767225600000}),1767225600)
        self.assertIsNone(recent.published({"updated_at":"2026-11-01"}))

