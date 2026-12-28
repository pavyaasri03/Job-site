"""Actor tests never use credentials, external services, or the production DB."""
import os
import sqlite3
import unittest
from urllib.parse import parse_qs,urlsplit
from unittest.mock import patch

import actors

NOW = 1_800_000_000
CYCLE = (NOW,NOW+31*86400,0,actors.CEILING)


def sample(**changes):
    row=dict(title="AI Engineer",url="https://in.linkedin.com/jobs/view/123",location="Chennai",
             companyName="Example",description="A detailed role description. "*20,postedTimeAgo="2 hours ago")
    row.update(changes)
    return row


class ActorTests(unittest.TestCase):
    def setUp(self):
        self.conn=sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        actors.init(self.conn)
        for p in (patch.dict(os.environ,dict(APIFY_API_TOKEN="mock",APIFY_UPWORK_ALLOWED="")),
                  patch("actors.time.time",return_value=NOW)):
            p.start()
            self.addCleanup(p.stop)

    def db(self):
        return self.conn

    @patch("actors._account",return_value=CYCLE)
    @patch("actors._pricing")
    @patch("actors._execute",return_value=([sample()],700))
    def test_pilot(self,execute,pricing,account):
        jobs,_=actors.collect(self.db,pilot=True)
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]["posted"],NOW-3*3600)
        self.assertEqual(execute.call_count,5)
        actors.collect(self.db,pilot=True)
        actors.collect(self.db)
        self.assertEqual(execute.call_count,5)
        stats=actors.stats(self.conn)
        self.assertAlmostEqual(stats["pilotUsd"],.049)
        self.assertLess(stats["pilotUsd"],.25)
        self.assertEqual(stats["sources"][-1]["status"],"Permission required")
        for call in execute.call_args_list:
            self.assertNotIn("mock",str(call.args))
            self.assertNotIn("cookies",call.args[1])

    def test_full_cycle(self):
        for h in range(0,31*24,5):
            with patch("actors.time.time",return_value=NOW+h*3600):
                for name in actors.SOURCES:
                    actors._reserve(self.db,name,h==0,CYCLE)
        report=actors.stats(self.conn)
        self.assertLessEqual(report["reservedUsd"],4.12)
        self.assertGreater(report["reservedUsd"],4)
        for source in report["sources"]:
            self.assertLessEqual(source["runs"],actors.SOURCES[source["source"]].runs)
        self.assertLess(report["pilotUsd"],.25)
        self.assertEqual(actors._reserve(self.db,"LinkedIn",False,(*CYCLE[:2],4_499_000,actors.CEILING)),None)

    @patch("actors._pricing")
    @patch("actors._account",return_value=CYCLE)
    @patch("actors._execute")
    def test_checkpoint_holds_first_charge(self,execute,*_):
        def checkpoint():
            self.assertGreater(actors.stats(self.conn)["reservedUsd"],0)
            return False
        jobs,errors=actors.collect(self.db,pilot=True,checkpoint=checkpoint)
        self.assertTrue(errors)
        self.assertFalse(jobs)
        execute.assert_not_called()

    @patch("actors._pricing")
    @patch("actors._account",return_value=(*CYCLE[:2],4_499_999,actors.CEILING))
    @patch("actors._execute")
    def test_low_balance(self,execute,*_):
        _,errors=actors.collect(self.db)
        execute.assert_not_called()
        self.assertIn("budget exhausted",errors[0])

    @patch("actors._pricing")
    @patch("actors._account",return_value=CYCLE)
    @patch("actors._execute",side_effect=TimeoutError("sensitive"))
    def test_failure_cannot_retry_or_leak(self,execute,*_):
        _,errors=actors.collect(self.db)
        self.assertNotIn("sensitive",str(errors))
        actors.collect(self.db)
        self.assertEqual(execute.call_count,5)
        self.assertAlmostEqual(actors.stats(self.conn)["reservedUsd"],.049)

    def test_timestamp_domain_and_formats(self):
        for value in ["yesterday","1 day ago",None,"2026-01-01",NOW-86400,NOW+10]:
            self.assertIsNone(actors._parse("LinkedIn",sample(postedTimeAgo=value),NOW))
        for url in ["https://linkedin.com.example.org/jobs","https://x@linkedin.com/jobs"]:
            self.assertIsNone(actors._parse("LinkedIn",sample(url=url),NOW))
        naukri=sample(companyName=None,company={"name":"Example"},location=None,locations=[dict(label="Bangalore")],
                      url="https://naukri.com/job-listings-job",createdDate=(NOW-50)*1000,
                      description={"full":"<p>Python</p>"*50})
        job=actors._parse("Naukri",naukri,NOW)
        self.assertEqual(job["location"],"Bangalore")
        self.assertEqual(job["posted"],NOW-50)
        self.assertEqual(job["company"],"Example")

    @patch("actors._api")
    def test_charge_ceiling_and_timeouts(self,api):
        api.side_effect=[dict(status="RUNNING",id="abc"),
                         dict(status="SUCCEEDED",usageTotalUsd=.001,defaultDatasetId="dataset"),[]]
        self.assertEqual(actors._execute(actors.SOURCES["Indeed"],{}),([],1000))
        first=api.call_args_list[0].args[0]
        self.assertEqual(parse_qs(urlsplit(first).query)["maxTotalChargeUsd"],["0.004000"])
        self.assertNotIn("token",first)

    @patch("actors._api")
    def test_price_change_fails_closed(self,api):
        event={"apify-default-dataset-item":{"eventPriceUsd":.0005}}
        api.return_value={"pricingInfos":[dict(pricingModel="PAY_PER_EVENT",startedAt="2025-01-01T00:00:00Z",
            pricingPerEvent=dict(actorChargeEvents=event))]}
        with self.assertRaises(ValueError):
            actors._pricing(actors.SOURCES["Indeed"])

if __name__=="__main__":
    unittest.main()
