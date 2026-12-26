import unittest,tempfile,io
from pathlib import Path
from unittest.mock import patch
import app
from docx import Document

class Workflow(unittest.TestCase):
    def test_packet(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(app,"DB",Path(temp)/"test.db"):
            app.init()
            job=dict(title="AI Trainer",company="Example",url="https://example.org/r",jd="Teach Python AI courses. "*12,location="India")
            self.assertTrue(app.insert(job))
            self.assertFalse(app.insert(job))
            app.action(dict(action="prepare",id=1))
            with app.db() as c:
                doc=Document(io.BytesIO(c.execute("select resume from jobs").fetchone()[0]))
                from engine import PROFILE
                self.assertIn(PROFILE["resume_evidence"]["E4"],str([p.text for p in doc.paragraphs]))
            app.insert(dict(job,jd="Cold calling required. "*15))
            self.assertFalse(app.jobs()[0]["packet"])
            self.assertIn("Excluded",app.action(dict(action="prepare",id=1)))
            app.action(dict(action="status",status="Applied",id=1))
            self.assertEqual(app.jobs()[0]["status"],"Applied")


    def test_disguised_support(self):
        j=dict(title="Customer Experience Engineering",jd="Own customer issues from first investigation through resolution.")
        self.assertEqual(app.assess(j)[1],"Excluded")

    def test_controls(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(app,"DB",Path(temp)/"test.db"):
            app.init()
            app.action(dict(action="pause"))
            self.assertTrue(app.paused())
            app.action(dict(action="pause"))
            self.assertFalse(app.paused())
            app.action(dict(action="watch",company="Training",slug="training",board="Lever"))
            self.assertEqual(len(list(app.feeds())),1)
            app.action(dict(action="unwatch",slug="training",board="Lever"))
            self.assertEqual(app.watches(),[])
            app.insert(dict(title="Trainer Intern",company="Example",url="https://example.org/test",jd="Role Type: Contract / Internship"))
            self.assertEqual(app.jobs()[0]["status"],"Excluded")
            app.action(dict(action="notes",id=1,notes="Verify",followup="2027-01-02"))
            self.assertEqual(app.jobs()[0]["notes"],"Verify")
