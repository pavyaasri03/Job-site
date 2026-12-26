import json
import unittest
from pathlib import Path
from career import route, SKILLS


class Routing(unittest.TestCase):
    def test_profile(self):
        base = json.loads(Path(__file__).with_name("example.json").read_text())
        profile = dict(allowed=["regular","internship"], excluded_duties=["sales","support","calling","operations"],
                       notice_days=30, experience_months=7)
        for change in [{"employment":"contract"}, {"required_months":12}, {"latest_start_days":15},
                       *({"core_duties":[d]} for d in profile["excluded_duties"])]:
            self.assertEqual(route(base | {"job":base["job"] | change}, profile)[0], "opportunity-scout")
        base["job"]["employment"] = "internship"
        self.assertEqual(route(base, profile)[0], "application-coach")

    def test_decisions(self):
        base = json.loads(Path(__file__).with_name("example.json").read_text())
        for changes, expected in [
            ({}, "application-coach"),
            ({"eligible": "false"}, "opportunity-scout"),
            ({"open": False}, "opportunity-scout"),
            ({"resume_version": None}, "resume-tailor"),
            ({"resume_version": "v2"}, "ats-auditor"),
            ({"verdict": "Revise"}, "resume-tailor"),
            ({"verdict": "Revise", "revisions": 2}, None),
            ({"verdict": "Hold"}, None),
            ({"claims_verified": False}, None),
        ]:
            with self.subTest(changes=changes):
                skill, _ = route(base | changes)
                self.assertEqual(skill, expected)
                if skill:
                    self.assertTrue((SKILLS / skill / "SKILL.md").is_file())

    def test_uncertain_submission(self):
        for case in [{}, {"submission": "timeout"}, {"submission": "submitted"}]:
            self.assertIn("Do not resubmit", route(case)[1])
