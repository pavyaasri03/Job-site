import io
import json
import os
import unittest
from unittest.mock import patch, MagicMock
import pipeline as p

JOB = dict(title="Python trainer", jd="Required Python. Contact SECRET@example.org",
           company="Private company", reason="sample")
PROFILE = dict(contact="example@example.org | https://portfolio.example.org | https://github.com/example | https://www.linkedin.com/in/example",name="PrivateCandidate", resume_evidence={f"E{i}": f"Python illustration {i}" for i in range(1,7)},
               education=["Degree"], presentation_languages=["English"])


@patch.dict(os.environ, {"GEMINI_API_KEY":"test", "GEMINI_MODEL":"gemini-test"})
@patch.object(p.engine, "PROFILE", PROFILE)
@patch.object(p.engine, "PRIVATE", new_callable=MagicMock)
@patch.object(p.urllib.request, "urlopen")
class PipelineTest(unittest.TestCase):
    def reply(self, http, order):
        plan = dict.fromkeys(p.FIELDS, "suggestion")
        plan["order"] = order
        data = {"candidates":[{"content":{"parts":[{"text":json.dumps(plan)}]}}]}
        http.return_value.__enter__.return_value = io.StringIO(json.dumps(data))

    def test_order_and_privacy(self, http, private):
        private.__truediv__.return_value.exists.return_value = False
        self.reply(http, ["E3","E2","E1"])
        _, packet = p.run(JOB)
        self.assertIn("E3, E2, E1", packet)
        self.assertEqual(http.call_count, 1)
        for excluded in ("PrivateCandidate","Private company","illustration 1","SECRET@example.org"):
            self.assertNotIn(excluded, http.call_args.args[0].data.decode())

    def test_quota_and_invalid_order(self, http, private):
        private.__truediv__.return_value.exists.return_value = False
        self.reply(http, ["E3","E3","E3"])
        self.assertIn("Local ranking", p.run(JOB)[1])
        http.side_effect = OSError("quota")
        self.assertIn("Local ranking", p.run(JOB)[1])

    def test_corrupt_bullet(self, http, private):
        private.__truediv__.return_value.exists.return_value = False
        self.reply(http, ["E1","E2","E3"])
        d = p.Document(io.BytesIO(p.engine.render(JOB)[0]))
        next(x for x in d.paragraphs if x.style.name == "List Bullet").text = "alien"
        out = io.BytesIO()
        d.save(out)
        with patch.object(p.engine, "render", return_value=(out.getvalue(),"")), self.assertRaises(ValueError):
            p.run(JOB)
