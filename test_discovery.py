import os
import unittest
from unittest.mock import patch
import discovery


class DiscoveryTests(unittest.TestCase):
    @patch.dict(os.environ, {"APIFY_DATASET_ID": "", "APIFY_API_TOKEN": ""})
    @patch.object(discovery,"FEEDS",[f for f in discovery.FEEDS if f[0] in ("Greenhouse","Lever")])
    @patch("discovery.fetch")
    def test_boards(self, fetch):
        gh = dict(title="AI", location={"name":"India"}, absolute_url="https://test.com/a", content="&lt;p&gt;Build&lt;/p&gt;")
        lever = dict(text="Trainer", categories={"location":"Bengaluru"}, hostedUrl="https://test.com/b", descriptionPlain="Teach", lists=[dict(text="Must",content="<li>Demo</li>")])
        fetch.side_effect = lambda url, token: [lever] if "lever.co" in url else {"jobs":[gh, dict(gh,location="London",absolute_url="https://test.com/c")]}
        jobs, errors = discovery.discover()
        self.assertFalse(errors)
        self.assertEqual([j["jd"] for j in jobs], ["Build","Teach Must Demo"])

    @patch.dict(os.environ, {"APIFY_DATASET_ID":"dataset", "APIFY_API_TOKEN":"secret"})
    @patch("discovery.fetch")
    def test_partial_failure(self, fetch):
        def fake(url, token):
            if token:
                return [None, dict(companyName="Example",title="Trainer",jobUrl="https://example.org/job",description="Teach")]
            raise TimeoutError("secret")
        fetch.side_effect = fake
        jobs, errors = discovery.discover()
        self.assertEqual(jobs[0]["source"], "Apify")
        self.assertNotIn("secret", str(errors))
        self.assertEqual(len(errors), len(discovery.FEEDS)+1)
        self.assertTrue(all(("api.apify.com" in url) == bool(token) for (url,token), _ in fetch.call_args_list))

    @patch.dict(os.environ, {"APIFY_DATASET_ID": "", "APIFY_API_TOKEN":"sample"})
    @patch.object(discovery, "FEEDS", [])
    @patch("discovery.fetch")
    def test_named_dataset_only(self, fetch):
        fetch.side_effect = [
            {"data":{"total":2,"items":[{"name":"other","id":"private"}]}},
            {"data":{"total":2,"items":[{"name":"careeros-jobs","id":"jobs42"}]}},
            [{"company":"Demo","title":"Intern","description":"Teach","url":"https://example.com/j"}],
        ]
        jobs, errors = discovery.discover()
        self.assertEqual(jobs[0]["title"], "Intern")
        self.assertFalse(errors)
        self.assertIn("/datasets/jobs42/items?", fetch.call_args.args[0])
        self.assertEqual(fetch.call_count, 3)

    @patch.dict(os.environ, {"APIFY_DATASET_ID": "", "APIFY_API_TOKEN":"sample"})
    @patch.object(discovery, "FEEDS", [])
    @patch("discovery.fetch")
    def test_no_named_dataset(self, fetch):
        fetch.return_value = {"data":{"items":[{"name":"other","id":"private"}]}}
        self.assertEqual(discovery.discover(), ([], []))
        fetch.assert_called_once()
