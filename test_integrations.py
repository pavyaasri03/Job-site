import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import integrations as api


@patch.dict(os.environ, dict(GOOGLE_CLIENT_ID="client", GOOGLE_CLIENT_SECRET="secret",
                            GOOGLE_REDIRECT_URI="http://localhost:8000/auth/google/callback",
                            ALERT_EMAIL_TO="candidate@example.org", SUPABASE_SECRET_KEY="key",
                            SUPABASE_URL="https://demo.supabase.co"), clear=True)
class IntegrationTests(unittest.TestCase):
    @patch.object(api, "_post")
    def test_google(self, post):
        with tempfile.TemporaryDirectory() as tmp, patch.object(api, "TOKEN", Path(tmp)/"refresh"):
            params = parse_qs(urlparse(api.google_url()).query)
            self.assertEqual(params["scope"], [api.SCOPE])
            auth = dict(state=params["state"][0], code="code")
            post.side_effect = [{"refresh_token":"mock"}, {"access_token":"mock"}, {"id":"receipt"}]
            api.callback(auth)
            with self.assertRaises(ValueError):
                api.callback(auth)
            with self.assertRaises(ValueError):
                api.alert("test\nBcc: another@example.org", "body")
            self.assertEqual(api.alert("test", "body"), "receipt")
            self.assertEqual(post.call_count, 3)

    @patch.object(api, "_post")
    def test_minimal_sync(self, post):
        self.assertEqual(api.sync([dict(id=1, url="", company="X", title="T", status="new", resume="private")]), 1)
        self.assertNotIn("resume", json.loads(post.call_args.args[1])[0])
