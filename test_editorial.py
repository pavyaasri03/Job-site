import io
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from docx import Document
import app, editorial


class ResumeTests(unittest.TestCase):
    def test_match_is_independent_of_requested_terms(self):
        doc=Document()
        doc.add_paragraph("React.js, Python")
        buf=io.BytesIO()
        doc.save(buf)
        bank=dict(skills={"group":"React, Python, Docker"},training={},work={},extra={},projects={})
        plan=dict(wanted=["React","Python","Docker","Java"],lens="web",project_ids=[],training="")
        result=editorial.report(buf.getvalue(),plan,{"resume_bank":bank})
        self.assertIn("Job terms demonstrated: 2/4",result)
        self.assertIn("Missing evidence: Java",result)
        self.assertIn("Verified skills omitted: Docker",result)
        self.assertNotIn("%",result)

    def test_routing(self):
        for title,lens in [("AI instructor","mltraining"),("Full-stack Developer","web"),("Technical Trainer","education")]:
            self.assertEqual(editorial.lens(dict(title=title,jd="Python")),lens)

    def test_refresh_preserves_history(self):
        profile=dict(name="Test",role_line="Role",institution="College",contact="contact",
                     education=[],presentation_languages=[],resume_evidence={f"E{i}":"x" for i in range(1,7)})
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(app,PRIVATE=Path(tmp),DB=Path(tmp)/"test.db",CLOUD=True,PROFILE={}), patch.object(app,"render",return_value=(b"new","audit")):
            app.init()
            with app.db() as c:
                for status in ("Review","Archived","Shortlisted","Applied"):
                    c.execute("insert into jobs(status,resume) values(?,?)",(status,b"old"))
                c.execute("insert into history(job_id,status) values(3,'Applied')")
            app.action(dict(action="profile",profile=profile))
            with app.db() as c:
                self.assertEqual([r[0] for r in c.execute("select resume from jobs order by id")],[b"new"]+[b"old"]*3)
