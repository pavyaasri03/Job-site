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
    @patch("app.discovery.discover")
    def test_scheduled(self,discover,send):
        self.assertEqual(recent.PERIOD,18000)
        discover.return_value=([dict(self.job,url="https://example.org/old")],[])
        app.refresh(True)
        send.assert_not_called()
        discover.return_value=([self.job,dict(self.job,url="https://example.org/other",posted=1),
                                dict(self.job,url="https://example.org/sales",title="Sales Engineer")],[])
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
        discover.return_value=([dict(self.job,url="https://example.org/jobs/1?gh_jid=45#apply")],[])
        app.init()
        app.refresh(True)
        self.assertEqual(len(app.jobs()),4)
        send.assert_called_once()
    @patch("digest.send",side_effect=[TimeoutError(),"accepted"])
    def test_retry_and_pause(self,send):
        app.insert(dict(self.job,posted=None),1)
        active={recent.key(self.job["url"])}
        recent.deliver(app.db,active,lambda:True)
        send.assert_not_called()
        for _ in range(3): recent.deliver(app.db,active,lambda:False)
        self.assertEqual(send.call_count,2)
        self.assertEqual(*send.call_args_list)
        self.assertIn("First seen",send.call_args.args[0])
    def test_source_date(self):
        self.assertEqual(recent.published({"first_published":"2026-01-01T05:30:00+05:30","updated_at":"2026-11-01"}),1767225600)
        self.assertEqual(recent.published({"createdAt":1767225600000}),1767225600)
        self.assertIsNone(recent.published({"updated_at":"2026-11-01"}))

