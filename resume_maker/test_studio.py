import base64
from copy import deepcopy
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from docx import Document
from . import profiles,studio,writer


class StudioFlow(unittest.TestCase):
    def setUp(self):
        self.p=profiles.example()
        self.j=dict(title="Product Analyst",company="Fictional",jd=(
            "Required: SQL and Excel. Build dashboards in Tableau. Analyze onboarding experiments "
            "in Python and present recommendations to product managers. Minimum 3 years experience."))
        self.data=dict(profile=self.p,job=self.j)

    def test_local_versions_and_checks(self):
        with patch.object(writer,"request_json",side_effect=AssertionError("network")):
            result=studio.run(self.data)
        self.assertEqual(result["review"]["decision"],"Hold")
        self.assertTrue(result["analysis"]["eligibility"]["reasons"])
        self.assertEqual(sum(p["selected"] for p in result["passes"]),1)
        self.assertLessEqual(len(result["passes"]),3)
        self.assertEqual(sum(x["max"] for x in result["review"]["breakdown"]),100)
        self.assertEqual(len(result["review"]["reviewers"]),7)
        self.assertTrue(base64.b64decode(result["pdf"]).startswith(b"%PDF"))
        self.assertTrue(result["checks"]["links"])

    def test_swap_candidates(self):
        old=deepcopy(self.data)
        studio.run(self.data)
        self.assertEqual(self.data,old)
        other=profiles.blank()
        other.update(name="Example Tutor",email="teacher@example.org",headline="Tutor",skills=["Teaching"],
           projects=[dict(name="Independent",stack="Algebra",personal=True,bullets=["Taught an algebra lesson to 9 students."])])
        res=studio.run(dict(profile=other,job=self.j))
        text=" ".join(p.text for p in Document(BytesIO(base64.b64decode(res["docx"]))).paragraphs)
        self.assertIn("Example Tutor",text)
        self.assertNotIn("Morgan",text+json.dumps(res["draft"]))
        self.assertNotIn("Lighthouse",text)

    def test_ai_manual_gate(self):
        def rewrite(p,j,d,notes):
            new=deepcopy(d)
            new["summary"]="Product Analyst with SQL and Python experience. Built a SQL dashboard for 12 product managers to monitor activation and churn."
            return new
        with patch.object(writer,"rewrite",side_effect=rewrite),patch.object(writer,"critique",return_value=[]):
            result=studio.run(dict(self.data,ai=True))
        self.assertNotIn("pdf",result)
        self.assertNotIn("docx",result)
        result=studio.run(dict(self.data,draft=result["draft"]))
        self.assertIn("pdf",result)
        result["draft"]["experience"][0]["company"]="Different organization"
        with self.assertRaises(ValueError):studio.run(dict(self.data,draft=result["draft"]))

    def test_privacy_and_fallback(self):
        self.j["jd"]+=" Test mailbox morgan@example.org."
        with patch.object(writer,"request_json",side_effect=OSError("quota")) as model:
            result=studio.run(dict(self.data,ai=True))
        self.assertIn("unavailable",result["mode"])
        request=json.dumps(model.call_args.args[1])
        for key in ["Morgan Reed","morgan@example.org","Lighthouse Example","https://example.org"]:
            self.assertNotIn(key,request)
        self.assertFalse(writer.supported("Designed 2 reports.","Designed 200 reports."))
        self.assertFalse(writer.supported("Created test reports.","Created AWS test reports."))

    def test_rejected_inputs_and_brand(self):
        self.p["links"]["Website"]="javascript:alert(1)"
        with self.assertRaises(ValueError):studio.run(self.data)
        with patch.dict("os.environ",{"STUDIO_BRAND":"<b>My studio</b>"}):
            page=studio.page(standalone=True)
            self.assertNotIn(b"<b>My studio</b>",page)
            self.assertNotIn(b'class="back"',page)

    def test_incomplete_file_does_not_leave_server(self):
        bad={"issues":["Broken link"],"text":True,"links":False,"pages":1,"layout":True}
        with patch.object(studio,"export",return_value=(b"doc",b"pdf",bad)):
            result=studio.run(self.data)
        self.assertNotIn("docx",result)
        self.assertNotIn("pdf",result)
        self.assertEqual(result["review"]["decision"],"Hold")
