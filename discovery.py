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

FEEDS = [
    ("Greenhouse", "Instawork", "https://boards-api.greenhouse.io/v1/boards/instawork/jobs?content=true"),
    ("Greenhouse", "Twilio", "https://boards-api.greenhouse.io/v1/boards/twilio/jobs?content=true"),
    ("Greenhouse", "Groww", "https://boards-api.greenhouse.io/v1/boards/groww/jobs?content=true"),
    ("Lever", "CRED", "https://api.lever.co/v0/postings/cred?mode=json"),
    ("Greenhouse","HackerRank","https://boards-api.greenhouse.io/v1/boards/hackerrank/jobs?content=true"),
    ("Greenhouse","Duolingo","https://boards-api.greenhouse.io/v1/boards/duolingo/jobs?content=true"),
    ("Greenhouse", "MongoDB", "https://boards-api.greenhouse.io/v1/boards/mongodb/jobs?content=true"),
    ("Greenhouse", "Stripe", "https://boards-api.greenhouse.io/v1/boards/stripe/jobs?content=true"),
    ("Lever", "Meesho", "https://api.lever.co/v0/postings/meesho?mode=json"),
]
EXTRA = {"gitlab":"GitLab","coinbase":"Coinbase","databricks":"Databricks","newrelic":"New Relic",
         "okta":"Okta","zscaler":"Zscaler","rubrik":"Rubrik","elastic":"Elastic"}
FEEDS.extend(("Greenhouse",name,f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
             for slug,name in EXTRA.items())
INDIA = re.compile(r"\b(India|Bengaluru|Bangalore|Chennai|Pune|Gurgaon|Gurugram|Mumbai|Hyderabad|Delhi|Noida|Kolkata|Kochi|Ahmedabad|Jaipur|Coimbatore|Indore|Chandigarh|Mysore|Kerala|Karnataka|Maharashtra|Telangana|Tamil Nadu)\b", re.I)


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
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    with build_opener(NoRedirect()).open(Request(url, headers=headers), timeout=12) as response:
        return json.loads(response.read(32 * 1024 * 1024))


def normalize(row, source, company):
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
    if source != "Apify" and not INDIA.search(location):
        return None
    url = row.get("absolute_url") or row.get("hostedUrl") or row.get("jobUrl") or row.get("url") or row.get("link")
    title = clean(row.get("title") or row.get("text") or row.get("jobTitle"))
    company = clean(company or row.get("companyName") or row.get("company"))
    parsed = urlsplit(url)
    if not (parsed.scheme == "https" and parsed.hostname and not parsed.username and title and company and jd):
        raise ValueError()
    from recent import canonical, published
    return dict(title=title, company=company, url=canonical(url), location=location, jd=jd, source=source, posted=published(row))


def read_feed(feed):
    source, company, url, token = feed
    label = f"{source} {company}".strip()
    try:
        data = fetch(url, token)
        rows = data["jobs"] if source == "Greenhouse" else data
        if not isinstance(rows, list):
            raise ValueError()
    except HTTPError as error:
        return [], [f"{label}: HTTP {error.code}"]
    except Exception:
        return [], [f"{label}: unavailable or invalid response"]
    jobs, skipped = [], 0
    for row in rows:
        try:
            job = normalize(row, source, company)
            if job:
                jobs.append(job)
        except (ValueError, TypeError, AttributeError, KeyError):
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


def discover(extra=()) -> tuple[list[dict], list[str]]:
    """Filter public boards by India locations. Keep user-curated dataset locations."""
    feeds = [(*feed, None) for feed in [*FEEDS,*extra]]
    jobs, errors = {}, []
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
    with ThreadPoolExecutor(max_workers=4) as pool:
        for batch, issues in pool.map(read_feed, feeds):
            errors.extend(issues)
            for job in batch:
                jobs.setdefault(job["url"], job)
    return list(jobs.values()), errors
