"""Only reviewed HTTPS feeds belong here. Never fetch a destination from an advert."""
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree
import json
import re


REGISTRY = json.loads(Path(__file__).with_name("boards.json").read_text(encoding="utf8"))
TEMPLATES = {
    "Greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs",
    "Lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "Ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
    "SmartRecruiters": "https://api.smartrecruiters.com/v1/companies/{}/postings?country=in&limit=100",
    "Recruitee": "https://{}.recruitee.com/api/offers/",
    "Workable": "https://apply.workable.com/api/v1/widget/accounts/{}?details=true",
    "Teamtailor": "https://{}.teamtailor.com/jobs",
}
WWR = "https://weworkremotely.com/remote-jobs.rss"
JOBICY = "https://jobicy.com/api/jobs?count=100&geo=india"
ORIGINAL = {"instawork", "twilio", "groww", "hackerrank", "duolingo", "mongodb", "stripe"}


def board_url(source,slug):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",slug):
        raise ValueError("Invalid employer board")
    url=TEMPLATES[source].format(slug)
    if source=="Greenhouse" and slug in ORIGINAL:
        url+="?content=true"
    return url


def feeds():
    for source,boards in REGISTRY.items():
        for slug,company in boards.items():
            yield source,company,board_url(source,slug)
    yield "Jobicy","",JOBICY
    yield "We Work Remotely","",WWR


def rss(raw):
    # Reject all XML entities and DTDs. The feed only requires basic RSS.
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)",raw,re.I):
        raise ValueError("Unsupported XML")
    root=ElementTree.fromstring(raw)
    if root.find("channel") is None:
        raise ValueError("Expected RSS")
    rows=[]
    for el in root.findall("channel/item"):
        row={child.tag:child.text for child in el}
        company,sep,title=(row.get("title") or "").partition(":")
        if not sep:
            continue
        rows.append(dict(row,title=title,company=company))
    return rows


class StructuredPostings(HTMLParser):
    """Extract JobPosting JSON-LD without following links or executing scripts."""
    def __init__(self):
        super().__init__()
        self.capture=False
        self.rows=[]

    def handle_starttag(self,tag,attrs):
        self.capture=tag=="script" and dict(attrs).get("type")=="application/ld+json"

    def handle_endtag(self,tag):
        if tag=="script":
            self.capture=False

    def handle_data(self,data):
        if self.capture:
            try:
                self.add(json.loads(data))
            except ValueError:
                pass

    def add(self,obj):
        if isinstance(obj,list):
            for child in obj:
                self.add(child)
        elif isinstance(obj,dict):
            if obj.get("@type")=="JobPosting":
                self.rows.append(obj)
            for k in ("@graph","itemListElement","item"):
                if k in obj:
                    self.add(obj[k])


def jsonld(raw):
    document=StructuredPostings()
    document.feed(raw.decode("utf-8"))
    document.close()
    if not document.rows:
        raise ValueError("No structured public postings")
    return document.rows


def rfc_date(value):
    if value:
        dt=parsedate_to_datetime(value)
        if dt.tzinfo:
            return dt.isoformat()


def normalize_fields(row,source):
    """Map only posting times, never scraped, imported, expired or edit times."""
    if source=="Ashby":
        # Ashby publishedAt is last publication, so reject unless original time is known.
        if row.get("isListed") is not True:
            return
        locations=[row.get("location"),*(x.get("location") for x in row.get("secondaryLocations",[]))]
        return dict(row,description=row.get("descriptionPlain") or row.get("descriptionHtml"),
                    location=[x for x in locations if x],datePosted=row.get("firstPublishedAt") or row.get("datePosted"))
    if source=="Jobicy":
        return dict(row,location=row.get("jobGeo"),datePosted=row.get("pubDate"),validThrough=row.get("expiryDate"))
    if source=="We Work Remotely":
        countries=row.get("country","") or ""
        area="Remote, India" if re.search(r"\bIndia\b", countries,re.I) else countries or row.get("region")
        return dict(row,location=area,datePosted=rfc_date(row.get("pubDate")),
                    validThrough=rfc_date(row.get("expires_at")))
    if source=="Recruitee":
        return dict(row,url=row["careers_url"],location=[row.get("city",""),row.get("country","")],
                    description=(row.get("description") or "")+" "+(row.get("requirements") or ""),
                    datePosted=row.get("published_at"),validThrough=row.get("close_at"))
    if source=="Workable":
        return dict(row,location=[row.get("city",""),row.get("country","")],
                    datePosted=row.get("published_on"))
    if source in ("Teamtailor","JobPosting"):
        loc=row.get("jobLocation") or []
        countries=[]
        for place in loc if isinstance(loc,list) else [loc]:
            address=place.get("address") or {}
            code=address.get("addressCountry","")
            countries.append("India" if code=="IN" else str(code))
            countries.append(address.get("addressLocality",""))
        return dict(row,location=countries)
    return row


def smart_details(row,url,fetch):
    from recent import fresh,timestamp
    if not fresh(timestamp(row.get("releasedDate"))):
        return
    location=row["location"]
    if location.get("country","").lower()!="in":
        return
    ident=str(row["id"])
    if not re.fullmatch(r"[0-9]{1,25}",ident):
        raise ValueError("Invalid posting id")
    detail=fetch(url.partition("?")[0]+"/"+ident,None)
    if str(detail["id"])!=ident or detail.get("releasedDate")!=row["releasedDate"]:
        raise ValueError("Posting changed")
    sections=detail["jobAd"]["sections"]
    return dict(title=row["name"],url=detail["postingUrl"],datePosted=row["releasedDate"],
                location=(location.get("city") or "")+", India",
                description=" ".join(section.get("text") or "" for section in sections.values() if section))


def board_rows(source,data,url,fetch):
    """SmartRecruiters lists newest first. Bound pagination, fail closed on a broken page."""
    if source=="Recruitee":
        return data["offers"]
    if source=="SmartRecruiters":
        rows=list(data["content"])
        from recent import fresh,timestamp
        while len(rows)<int(data["totalFound"]) and rows and fresh(timestamp(rows[-1].get("releasedDate"))):
            if len(rows)>=1000:
                raise ValueError("Excessive pagination")
            page=fetch(url+"&offset="+str(len(rows)),None)["content"]
            if not page or page[-1]["id"]==rows[-1]["id"]:
                raise ValueError("No page progress")
            rows.extend(page)
        return rows
    if isinstance(data,dict):
        return data["jobs"]
    return data
