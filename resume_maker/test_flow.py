import io
import unittest

from docx import Document
from .generator import generate, audit
from .editorial import report


class ExportChecks(unittest.TestCase):
    def setUp(self):
        self.contact = "https://example.org | https://github.com/example | https://linkedin.com/in/example"
        bank = dict(
            editorial={key:["Heading","Developed a tool. Integrated Python.","E1"]
                       for key in ["web","backend","data"]},
            work={f"E{i}":{"web":f"Delivered feature {i}."} for i in range(1,4)},
            extra={"web":"Built an API."}, focus={"web":"Web"},
            skills={"Development":"React, Docker","Languages":"Python, SQL"},
            projects={key:[key,"Python","Built "+key+"."] for key in ["vote","rag","lms"]},
            training={"web":"Web internship","ml":"ML internship"})
        self.profile=dict(name="Test Applicant",institution="College",education=["Degree | CGPA 8/10 | 2025"],
            presentation_languages=["English"],resume_evidence={"E4":"Award"},resume_bank=bank)
        self.blob,self.text,self.plan=generate(dict(title="React Java Developer",company="Example",jd="Python React frontend"),self.profile,self.contact)

    def test_flow(self):
        self.assertEqual(self.text.splitlines()[1],"Target role: React Java Developer")
        self.assertIn("Web internship",self.text)
        self.assertIn("ML internship",self.text)
        self.assertNotIn("Docker",self.text)
        self.assertIn("Missing evidence: Java",report(self.blob,self.plan,self.profile))

    def test_education_tamper(self):
        doc=Document(io.BytesIO(self.blob))
        next(p for p in doc.paragraphs if "CGPA" in p.text).text="Other degree"
        data=io.BytesIO()
        doc.save(data)
        with self.assertRaises(ValueError):
            audit(data.getvalue(),self.plan,self.contact)

    def test_same_title_different_duties(self):
        from .editorial import responsibility
        self.assertEqual(responsibility("Deliver comprehensive training in ReactJS"), "instruction")
        self.assertEqual(responsibility("Integrate third-party services"), "services")
        self.assertEqual(responsibility("Testing and debugging applications"), "testing")
        self.assertEqual(responsibility("Experience working with databases"), "database")
        self.assertEqual(responsibility("Build pages with Next.js"), "frontend")

    def test_ownership_and_status(self):
        bank=self.profile["resume_bank"]
        item=dict(scope="personal",status="built",signals=["scraping"],name="Independent tool",
                  stack="Python",bullets=["Implemented scraping in Python."])
        bank["independent"]={"tool":item}
        bank["achievements"]={"portal":dict(scope="employment",status="verified",roles=["web"],
                                           bullet="Created an employer portal.")}
        job=dict(title="React developer",company="Example",jd="Python scraping with LangGraph")
        blob,text,plan=generate(job,self.profile,self.contact)
        employment,projects=text.split("SELECTED PROJECTS")
        self.assertIn("Created an employer portal.",employment)
        self.assertNotIn("Independent tool",employment)
        self.assertIn("Independent tool (Personal project)",projects)
        self.assertNotIn("LangGraph",text)
        self.assertIn("Optional practice",report(blob,plan,self.profile))
        for key,value in [("status","planned"),("scope","employment")]:
            bank["independent"]["tool"]={**item,key:value}
            self.assertNotIn("Independent tool",generate(job,self.profile,self.contact)[1])
        bank["independent"]["tool"]=item
        self.assertNotIn("Independent tool",generate(dict(job,jd="React UI"),self.profile,self.contact)[1])
