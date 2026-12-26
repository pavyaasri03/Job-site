import unittest
import generator

class EditorialChecks(unittest.TestCase):
    def test_no_internal_notes(self):
        self.assertEqual(generator.clean("Delivered a dashboard. No revenue claim."),"Delivered a dashboard.")

    def test_distinct_employers(self):
        bank=dict(focus={"database":"SQL focus","genai":"Model focus"},
            work={k:{"database":"Designed tables.","genai":"Evaluated models."} for k in ("E1","E2","E3")},
            extra={"database":"Tested access.","genai":"Checked results."},
            projects={k:[k,"","Project."] for k in ("vote","rag")},skills={"Tools":"SQL, Python"})
        p=dict(resume_bank=bank,resume_evidence={})
        a,b=[generator.select(dict(title="Engineer",company=company,jd=jd),p)
             for company,jd in [("A","Relational database, SQL migration"),("B","Generative AI RAG Python")]]
        for key in ("focus","work","projects","skills"):
            self.assertNotEqual(a[key],b[key])

    def test_safe_fallback(self):
        self.assertEqual(generator.score_job(dict(title="AI Trainer",jd="Python")),"teaching")
        self.assertEqual(generator.score_job(dict(title="Growth strategy",jd="SEO")),"strategy")
        self.assertEqual(generator.score_job(dict(title="React frontend",jd="Next.js")),"web")
