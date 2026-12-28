"""Read public postings and optional stored Apify results. No actor runs."""
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

import gzip
import time
import connectors

FEEDS = list(connectors.feeds())
EXTRA = {slug:name for slug,name in connectors.REGISTRY["Greenhouse"].items() if slug not in connectors.ORIGINAL}
INDIA = re.compile(r"\b(India|Bengaluru|Bangalore|Chennai|Pune|Gurgaon|Gurugram|Mumbai|Hyderabad|Delhi|Noida|Kolkata|Kochi|Ahmedabad|Jaipur|Coimbatore|Indore|Chandigarh|Mysore|Kerala|Karnataka|Maharashtra|Telangana|Tamil Nadu|Bhubaneswar|Lucknow|Nagpur|Visakhapatnam|Vijayawada|Madurai|Thiruvananthapuram|Trivandrum|Kozhikode|Vadodara|Surat|Mohali|Gujarat|Rajasthan|Uttar Pradesh|Mangaluru|Mangalore|Tirupati|Andhra Pradesh)\b", re.I)


def location_allowed(location):
    """Remote without explicit India or global scope is insufficient."""
    text = str(location or "").strip()
    if re.search(r"\b(?:except|excluding|outside|not in)\s+India\b",text,re.I):
        return False
    return bool(INDIA.search(text) or re.fullmatch(
        r"(?:remote[\s:,(\-]*)?(?:worldwide|anywhere in the world|global|anywhere)(?:[\s,)\-]*remote)?\)?",
        text, re.I))


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def clean(value):
    parser = Text()
    parser.feed(unescape(str(value or "")))
    parser.close()
    return " ".join(" ".join(parser.parts).split())


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # Never forward a dataset token.


def fetch(url, token):
    if token and (urlsplit(url).netloc!="api.apify.com" or urlsplit(url).scheme!="https"):
        raise ValueError("Invalid dataset host")
    headers = {"Accept": "application/json","Accept-Encoding":"gzip","User-Agent":"CareerOS Job Alerts"}
    if url==connectors.WWR:
        headers["Accept"]="application/rss+xml"
    if urlsplit(url).hostname.endswith(".teamtailor.com"):
        headers["Accept"]="text/html"
    if token:
        headers["Authorization"] = "Bearer " + token
    with build_opener(NoRedirect()).open(Request(url, headers=headers), timeout=12) as response:
        stream = gzip.GzipFile(fileobj=response) if response.headers.get("Content-Encoding")=="gzip" else response
        raw=stream.read(32*1024*1024+1)
        if len(raw)>32*1024*1024:
            raise ValueError("Oversize feed")
        if url==connectors.WWR:
            return connectors.rss(raw)
        if headers["Accept"]=="text/html":
            return connectors.jsonld(raw)
        return json.loads(raw)


def normalize(row, source, company):
    from recent import timestamp
    if not isinstance(row,dict):
        raise ValueError("Invalid listing")
    row=connectors.normalize_fields(row,source)
    if row is None:
        return None
    if row.get("validThrough") and (timestamp(row["validThrough"]) or 0)<=time.time():
        return None
    location = row.get("location") or row.get("jobLocation") or ""
    if source == "Lever":
        categories = row.get("categories") or {}
        location = categories.get("allLocations") or categories.get("location")
        pieces = [row.get("descriptionPlain") or row.get("description")]
        for item in row.get("lists") or []:
            pieces.extend([item.get("text"), item.get("content")])
        pieces.append(row.get("additionalPlain") or row.get("additional"))
        jd = " ".join(clean(x) for x in pieces if x)
    else:
        jd = clean(row.get("content") or row.get("description") or row.get("jobDescription") or row.get("jd"))
    if isinstance(location, dict):
        location = location.get("name")
    if isinstance(location, list):
        location = ", ".join(map(str, location))
    location = clean(location)
    if source != "Apify" and not location_allowed(location):
        return None
    url = row.get("absolute_url") or row.get("hostedUrl") or row.get("jobUrl") or row.get("url") or row.get("link")
    title = clean(row.get("title") or row.get("text") or row.get("jobTitle"))
    company = clean(company or row.get("companyName") or row.get("company"))
    parsed = urlsplit(url)
    if not (parsed.scheme == "https" and parsed.hostname and not parsed.username and title and company and jd):
        raise ValueError()
    from recent import canonical, published
    if source=="Greenhouse":
        posted=timestamp(row.get("first_published"))
    elif source=="Lever":
        posted=timestamp(row.get("createdAt"))
    elif source=="Apify":
        posted=published({k:v for k,v in row.items() if k!="createdAt"})
    else:
        posted=timestamp(row.get("datePosted"))
    return dict(title=title, company=company, url=canonical(url), location=location, jd=jd, source=source, posted=posted)


def read_feed(feed):
    source, company, url, token = feed
    label = f"{source} {company}".strip()
    try:
        data = fetch(url, token)
        rows = connectors.board_rows(source,data,url,fetch)
        if not isinstance(rows, list):
            raise ValueError()
    except HTTPError as error:
        return [], [f"{label}: HTTP {error.code}"]
    except Exception:
        return [], [f"{label}: unavailable or invalid response"]
    jobs, skipped = [], 0
    for row in rows:
        try:
            if source=="SmartRecruiters":
                row=connectors.smart_details(row,url,fetch)
                if not row:
                    continue
            if source=="Greenhouse" and not row.get("content"):
                from recent import fresh,timestamp
                if not fresh(timestamp(row.get("first_published"))) or not location_allowed(str(row.get("location"))):
                    continue
                ident=str(row["id"])
                if not re.fullmatch("[0-9]{1,25}",ident):
                    raise ValueError("Invalid posting id")
                detail=fetch(url.partition("?")[0]+"/"+ident,None)
                if str(detail["id"])!=ident:
                    raise ValueError("Posting changed")
                row=dict(row,content=detail["content"])
            job = normalize(row, source, company)
            if job:
                jobs.append(job)
        except (ValueError, TypeError, AttributeError, KeyError, OSError, IndexError, OverflowError):
            skipped += 1
    errors = [f"{label}: skipped {skipped} incomplete or malformed listings"] if skipped else []
    return jobs, errors


def named_dataset(token):
    """Read named dataset metadata only. Never create a dataset or run an actor."""
    offset = 0
    for _ in range(5):
        url = f"https://api.apify.com/v2/datasets?unnamed=false&limit=100&offset={offset}"
        page = fetch(url, token)["data"]
        for item in page["items"]:
            if item.get("name") == "careeros-jobs":
                return str(item["id"])
        offset += len(page["items"])
        if not page["items"] or offset >= page.get("total", offset):
            return ""
    raise ValueError("Set APIFY_DATASET_ID for larger accounts")


def discover_detailed(extra=()):
    """Filter public boards by India locations. Keep user-curated dataset locations."""
    feeds = [(*feed, None) for feed in [*FEEDS,*extra]]
    jobs, errors, counts = {}, [], {}
    dataset = os.getenv("APIFY_DATASET_ID", "").strip()
    token = os.getenv("APIFY_API_TOKEN", "").strip()
    if token and not dataset:
        try:
            dataset = named_dataset(token)
        except Exception:
            errors.append("Apify: cannot look up careeros-jobs. Check dataset read access or set APIFY_DATASET_ID.")
    if dataset:
        if token and re.fullmatch(r"[a-zA-Z0-9_-]+", dataset):
            feeds.append(("Apify", "", f"https://api.apify.com/v2/datasets/{dataset}/items?clean=true&desc=true&limit=100", token))
        else:
            errors.append("Apify: check dataset ID and API token")
    feeds=list({feed[2].removesuffix("?content=true"):feed for feed in feeds}.values())
    with ThreadPoolExecutor(max_workers=6) as pool:
        for feed, (batch, issues) in zip(feeds,pool.map(read_feed, feeds)):
            counts[f"{feed[0]} {feed[1]}".strip()] = len(batch)
            errors.extend(issues)
            for job in batch:
                jobs.setdefault(job["url"], job)
    return list(jobs.values()), errors, counts


def discover(extra=()) -> tuple[list[dict], list[str]]:
    return discover_detailed(extra)[:2]
