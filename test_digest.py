from datetime import datetime,timedelta
import tempfile,os,json,unittest
from pathlib import Path
from unittest.mock import patch
import app,digest

class Report(unittest.TestCase):
    @patch.dict(os.environ,dict(RESEND_API_KEY="test",RESEND_FROM_EMAIL="test",ALERT_EMAIL_TO="test"))
    @patch("digest.send")
    def test_one_per_day(self,send):
        with tempfile.TemporaryDirectory() as folder,patch.object(app,"DB",Path(folder)/"test"):
            app.init()
            at=datetime(2026,12,26,21,tzinfo=digest.IST)
            digest.tick(app.db,at-timedelta(minutes=1))
            send.assert_not_called()
            send.side_effect=[TimeoutError(), "accepted","accepted"]
            digest.tick(app.db,at)
            app.insert(dict(company="Example",title="Teacher",url="https://example.org",jd="Test"))
            app.action(dict(action="status",id=1,status="Applied"))
            digest.tick(app.db,at+timedelta(minutes=16))
            app.init()
            digest.tick(app.db,at+timedelta(hours=1))
            self.assertEqual(send.call_count,2)
            self.assertEqual(*send.call_args_list)
            digest.tick(app.db,at+timedelta(days=1))
            body=json.loads(send.call_args.args[0])["text"]
            self.assertIn("Marked Applied manually: 1",body)
            self.assertIn("automatic submissions: 0",body)

