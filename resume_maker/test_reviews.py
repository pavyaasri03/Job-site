import json
import unittest
from copy import deepcopy

from .profiles import example
from .reviews import analyze, review


class ScreeningTests(unittest.TestCase):
    def setUp(self):
        self.profile = example()
        self.job = dict(title="Product Analyst", company="Sample",
                        jd=("Requirements: Use SQL or Python. Build dashboards and analyze onboarding experiments. "
                            "Present customer recommendations to product managers. Tableau preferred."))
        self.draft = deepcopy(self.profile)
        self.draft["summary"] = "Product Analyst skilled in SQL and Python. Built a SQL dashboard for 12 product managers to monitor activation and churn."
        self.checks = dict(text=True, links=True, layout=True, pages=1, issues=[])

    def result_for(self):
        return review(self.profile,self.job,self.draft,analyze(self.profile,self.job),self.checks)

    def test_alternative_and_preferred(self):
        self.profile["skills"].remove("Python")
        self.profile["experience"][0]["bullets"].pop(1)
        self.profile["projects"]=[]
        self.draft["experience"]=self.profile["experience"]
        self.draft["projects"]=[]
        self.draft["summary"]="Product analyst with SQL expertise."
        self.draft["skills"]=self.profile["skills"]
        a=analyze(self.profile,self.job)
        self.assertIn("SQL",a["matched"])
        self.assertNotIn("Python",a["missing"])
        r=self.result_for()
        self.assertFalse(r["blockers"])
        self.assertEqual(r["preferred"],dict(total=1,covered=1))
        self.assertEqual(next(i["credit"] for i in r["requirements"] if "SQL" in i["requirement"]),1)

    def test_degree_and_experience_are_separate_from_score(self):
        self.job["jd"]+=" Qualifications: BTech/MTech/BCA. Minimum 3+ years of experience."
        a=analyze(self.profile,self.job)
        self.assertTrue(any("36 months" in s for s in a["eligibility"]["reasons"]))
        self.assertTrue(any("degree" in s for s in a["eligibility"]["reasons"]))
        self.assertEqual(self.result_for()["decision"],"Hold")
        self.profile.update(education=["B.Tech Computer Science"],months=36)
        self.assertEqual(analyze(self.profile,self.job)["eligibility"]["reasons"],[])

    def test_unsupported_work_and_new_metric(self):
        self.draft["experience"][0]["bullets"][0]=self.draft["projects"][0]["bullets"][0]
        self.draft["summary"]+=" Increased revenue by 55%."
        self.draft["skills"].append("Kubernetes")
        r=self.result_for()
        self.assertEqual(r["trace"]["experience.1.1"],[])
        self.assertIn("55%"," ".join(r["blockers"]))
        self.assertIn("Kubernetes"," ".join(r["blockers"]))
        self.assertEqual(r["decision"],"Hold")

    def test_source_identity_and_files(self):
        self.draft["projects"][0]["personal"]=False
        self.checks["links"]=False
        result=self.result_for()
        self.assertTrue(any("ownership" in x for x in result["blockers"]))
        self.assertTrue(any("link" in x for x in result["blockers"]))

    def test_independent_diagnostic(self):
        r=review(self.profile,self.job,self.draft,{"score":100,"priorities":["Injected"]},self.checks)
        self.assertEqual([i["max"] for i in r["breakdown"]],[20,10,15,20,10,10,10,5])
        self.assertEqual(sum(i["score"] for i in r["breakdown"]),r["score"])
        self.assertEqual(len(r["reviewers"]),7)
        self.assertNotIn("Injected",json.dumps(r))
        self.assertTrue(all(i["findings"] for i in r["reviewers"]))

    def test_skill_list_is_not_demonstration(self):
        self.job["jd"]+=" Must know A/B testing and AWS."
        r=self.result_for()
        self.assertIn("A/B testing",r["unproven"])
        self.assertIn("AWS"," ".join(r["blockers"]))
        self.assertEqual(r["decision"],"Hold")

    def test_non_software_role(self):
        self.profile["skills"]=["lesson planning","Moodle"]
        self.job["jd"]="Teach learners in small groups. Provide feedback and deliver lessons using Moodle. Lesson planning required. Four years preferred."
        a=analyze(self.profile,self.job)
        self.assertEqual(set(a["matched"]),{"Moodle","lesson planning"})
        self.assertTrue(any("Teach learners" in s for s in a["priorities"]))
        self.assertFalse(a["eligibility"]["reasons"])


    def test_numeric_ranges_and_units(self):
        self.profile["experience"][0]["bullets"][0]="Built a SQL dashboard for 10–12 users."
        self.draft["experience"]=self.profile["experience"]
        self.draft["summary"]="Product Analyst. Built a SQL dashboard for 10–12 users."
        self.assertFalse(self.result_for()["blockers"])
        self.draft["summary"]="Product Analyst. Built a SQL dashboard for 12% of users."
        self.assertTrue(any("12%" in message for message in self.result_for()["blockers"]))

    def test_summary_cannot_claim_new_tool(self):
        self.draft["summary"]+=" Deployed on AWS."
        r=self.result_for()
        self.assertTrue(any("AWS" in message for message in r["blockers"]))

    def test_short_jd_and_unverified_files(self):
        self.job["jd"]="SQL required."
        self.checks={}
        r=self.result_for()
        self.assertEqual(r["decision"],"Hold")
        self.assertTrue(any("incomplete" in note for note in r["blockers"]))
        self.assertEqual(r["breakdown"][6]["score"],0)
