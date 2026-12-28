import json
import time
import unittest
from unittest.mock import patch

import connectors
import discovery
import recent


class PublicBoards(unittest.TestCase):
    def test_registry(self):
        feeds=list(connectors.feeds())
        self.assertEqual(len(feeds),len(set(url for _,_,url in feeds)))
        self.assertGreaterEqual(len({name for _,name,_ in feeds if name}),100)
        self.assertTrue(all(url.startswith("https://") for _,_,url in feeds))
        with self.assertRaises(ValueError):
            connectors.board_url("Lever","../../not-a-slug")

    def test_remote(self):
        for label in ("Remote, India","Anywhere in the World","Global","Worldwide","Chennai"):
            self.assertTrue(discovery.location_allowed(label),label)
        for label in ("Remote","APAC","United States","Worldwide except India","Remote US only"):
            self.assertFalse(discovery.location_allowed(label),label)

    def test_ashby(self):
        item=dict(title="Developer",isListed=True,jobUrl="https://jobs.ashbyhq.com/abc/1",
                  location="London",secondaryLocations=[{"location":"Bengaluru"}],
                  descriptionPlain="Learn Python",publishedAt="2026-01-01T00:00:00Z")
        self.assertIsNone(discovery.normalize(dict(item,isListed=False),"Ashby","Test"))
        self.assertIsNone(discovery.normalize(item,"Ashby","Test")["posted"])
        job=discovery.normalize(dict(item,firstPublishedAt="2025-12-31T00:00:00Z"),"Ashby","Test")
        self.assertIn("Bengaluru",job["location"])
        self.assertEqual(job["posted"],1767139200)

    def test_workable_recruitee(self):
        item=dict(title="Educator",url="https://example.org/job",city="Chennai",country="India",
                  published_on="2026-01-01",description="Teach Python")
        self.assertIsNone(discovery.normalize(item,"Workable","Test")["posted"])
        job=discovery.normalize(dict(item,careers_url=item["url"],published_at="2026-01-01T00:00:00Z"),"Recruitee","Test")
        self.assertEqual(job["posted"],1767225600)

    def test_jobicy(self):
        item=dict(jobTitle="Trainer",companyName="Test",url="https://jobicy.com/job/1",
                  jobGeo="India",jobDescription="Teach AI",pubDate="2026-01-01T00:00:00Z")
        self.assertEqual(discovery.normalize(item,"Jobicy","")["posted"],1767225600)
        self.assertIsNone(discovery.normalize(dict(item,expiryDate="2001-01-01T00:00:00Z"),"Jobicy",""))

    def test_rss(self):
        xml=b"""<rss><channel><item><title>Test: Trainer</title><region>Anywhere in the World</region>
          <description>Train developers</description><pubDate>Thu, 01 Jan 2026 00:00:00 +0000</pubDate>
          <link>https://weworkremotely.com/listing</link></item></channel></rss>"""
        row,=connectors.rss(xml)
        job=discovery.normalize(row,"We Work Remotely","")
        self.assertEqual((job["company"],job["title"],job["posted"]),("Test","Trainer",1767225600))
        self.assertIsNone(discovery.normalize(dict(row,country="USA"),"We Work Remotely",""))
        with self.assertRaises(ValueError):
            connectors.rss(b'<!DOCTYPE x>'+xml)

    def test_structured(self):
        item={"@type":"JobPosting","url":"https://example.org/job","title":"Teacher",
              "jobLocation":{"address":{"addressCountry":"IN"}},"description":"Teach Python",
              "datePosted":"2026-01-01T00:00:00Z"}
        page='<script type="application/ld+json">'+json.dumps({"@graph":[item]})+'</script>'
        rows=connectors.jsonld(page.encode())
        self.assertEqual(discovery.normalize(rows[0],"Teamtailor","Test")["posted"],1767225600)

    @patch("discovery.fetch")
    def test_smart_details(self,fetch):
        now=int(time.time())-5
        posting=dict(id="123",name="Lecturer",ref="https://evil.invalid/",location=dict(country="in",city="Chennai"),releasedDate=now)
        fetch.side_effect=[dict(totalFound=2,content=[posting,dict(posting,id="124",releasedDate=now-90000)]),
                           dict(id="123",releasedDate=now,postingUrl="https://jobs.smartrecruiters.com/demo/123",
                                jobAd={"sections":{"jobDescription":{"text":"Teach Python"},"qualifications":{"text":"MCA"}}})]
        url=connectors.board_url("SmartRecruiters","demo")
        rows,errors=discovery.read_feed(("SmartRecruiters","Test",url,None))
        self.assertEqual(errors,[])
        self.assertEqual((len(rows),rows[0]["jd"]),(1,"Teach Python MCA"))
        fetch.assert_called_with("https://api.smartrecruiters.com/v1/companies/demo/postings/123",None)

    @patch("discovery.fetch")
    def test_greenhouse(self,fetch):
        row=dict(id=42,location={"name":"India"},first_published=int(time.time())-12,
                 title="Engineer",absolute_url="https://example.org/job")
        fetch.side_effect=[dict(jobs=[row,dict(row,first_published=None,updated_at=int(time.time()))]),
                           dict(id=42,content="Build things")]
        rows,errors=discovery.read_feed(("Greenhouse","Test",connectors.board_url("Greenhouse","demo"),None))
        self.assertEqual(errors,[])
        self.assertEqual(len(rows),1)
        fetch.assert_called_with("https://boards-api.greenhouse.io/v1/boards/demo/jobs/42",None)
