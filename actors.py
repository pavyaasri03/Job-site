"""Apify pay-per-event discovery. All accounting uses integer millionths of a dollar."""
import json
import math
import os
import re
import time
from datetime import datetime
from typing import NamedTuple
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

import discovery
import recent

USD = 1_000_000
CEILING = 4_500_000
PILOT = 250_000
API = "https://api.apify.com/v2/"


class Spec(NamedTuple):
    actor: str
    domain: str
    runs: int
    limit: int
    cap: int
    memory: int = 1024


# Wellfound requires 2 GB, so reserve two startup units and reduce monthly runs.
SOURCES = {
    "LinkedIn": Spec("valig~linkedin-jobs-scraper", "linkedin.com", 149, 20, 9000),
    "Indeed": Spec("valig~indeed-jobs-scraper", "indeed.com", 149, 30, 4000),
    "Naukri": Spec("valig~naukri-jobs-scraper", "naukri.com", 75, 20, 9000),
    "Glassdoor": Spec("valig~glassdoor-jobs-scraper", "glassdoor.co.in", 45, 20, 9000),
    "Wellfound": Spec("blackfalcondata~wellfound-scraper", "wellfound.com", 22, 10, 18000, 2048),
    "Upwork": Spec("neatrat~upwork-job-scraper", "upwork.com", 10, 10, 70000, 256),
}
SEARCHES = ("AI Engineer", "Technical Trainer", "Python Developer", "Founder's Office",
            "AI Instructor", "Full Stack Developer", "Technical Content Writer", "Product Analyst",
            "Machine Learning Intern", "Coding Instructor", "Business Strategy", "Generative AI",
            "Curriculum Developer", "Developer Relations", "Growth Strategy", "Backend Developer",
            "Computer Science Faculty", "Founder's Office Intern", "AI Automation", "Python Tutor")


def init(c):
    c.execute("""create table if not exists actor_cycles(
        cycle integer primary key, opening integer, usage integer, ceiling integer)""")
    c.execute("""create table if not exists actor_runs(
        cycle integer, source text, started integer, cap integer, pilot integer,
        status text, results integer default 0, fresh integer default 0, billed integer,
        primary key(cycle,source,started))""")


def _usage(c, cycle):
    return c.execute("""select coalesce(sum(cap),0),coalesce(sum(pilot*cap),0),
        coalesce(sum(case when billed is null or started>? then cap else 0 end),0)
        from actor_runs where cycle=?""", (int(time.time())-900,cycle)).fetchone()


def stats(c):
    current = c.execute("select * from actor_cycles order by cycle desc limit 1").fetchone()
    cycle, opening, usage, limit = current or (0,0,0,CEILING)
    reserved, pilot, pending = _usage(c, cycle)
    sources = []
    for name in SOURCES:
        rows = c.execute("select status,results,fresh from actor_runs where cycle=? and source=? order by started desc",
                         (cycle,name)).fetchall()
        idle = "Awaiting pilot" if _allowed(name) else "Permission required"
        sources.append(dict(source=name, runs=len(rows), status=rows[0][0] if rows else idle,
                            results=sum(r[1] for r in rows),fresh=sum(r[2] for r in rows)))
    return dict(cycle=cycle or None, usageUsd=usage/USD if cycle else None,
                remainingUsd=max(0,limit-max(opening+reserved,usage+pending))/USD if cycle else None,
                reservedUsd=reserved/USD, pilotUsd=pilot/USD, sources=sources)


def _allowed(name):
    return name != "Upwork" or os.getenv("APIFY_UPWORK_ALLOWED") == "1"


def _api(path, body=None, public=False):
    headers = {"Accept":"application/json","Content-Type":"application/json"}
    if not public:
        headers["Authorization"] = "Bearer " + os.environ["APIFY_API_TOKEN"]
    req = Request(API+path, json.dumps(body).encode() if body is not None else None, headers)
    with build_opener(discovery.NoRedirect()).open(req,timeout=40) as response:
        doc = json.loads(response.read(12*1024*1024))
    return doc["data"] if isinstance(doc,dict) else doc


def _date(s):
    parsed = datetime.fromisoformat(s.replace("Z","+00:00"))
    if parsed.tzinfo is None:
        raise ValueError()
    return int(parsed.timestamp())


def _money(value):
    if isinstance(value,bool) or not isinstance(value,(float,int)) or not 0 <= value < 100000:
        raise ValueError()
    return math.ceil(value*USD)


def _account():
    data = _api("users/me/limits")
    dates = data["monthlyUsageCycle"]
    start,end = _date(dates["startAt"]),_date(dates["endAt"])
    if not start <= time.time() < end-180:
        raise ValueError()
    used = _money(data["current"]["monthlyUsageUsd"])
    limit = _money(data["limits"]["maxMonthlyUsageUsd"])
    if limit > 5*USD:
        raise ValueError()
    return start,end,used,min(limit,CEILING)


def _pricing(spec):
    info = _api("acts/"+spec.actor,public=True)
    prices = max((p for p in info["pricingInfos"] if _date(p["startedAt"]) <= time.time()),
                 key=lambda p:_date(p["startedAt"]))
    if prices["pricingModel"] != "PAY_PER_EVENT" or _money(prices.get("minimalMaxTotalChargeUsd") or 0)>spec.cap:
        raise ValueError()
    estimate = 0
    events = prices["pricingPerEvent"]["actorChargeEvents"]
    if "apify-default-dataset-item" not in events:
        raise ValueError()
    for key,event in events.items():
        if key not in ("apify-default-dataset-item","apify-actor-start","job"):
            raise ValueError()
        rate = event.get("eventPriceUsd")
        if rate is None:
            rate = event["eventTieredPricingUsd"]["FREE"]["tieredEventPriceUsd"]
        estimate += _money(rate)*(math.ceil(spec.memory/1024) if key=="apify-actor-start" else spec.limit)
    if not 0 < estimate <= spec.cap:
        raise ValueError()


def _inputs(name, n):
    term = SEARCHES[(n+list(SOURCES).index(name)*3)%len(SEARCHES)]
    size = SOURCES[name].limit
    if name == "Indeed":
        return dict(title=term, location="India", country="in", datePosted="1", limit=size)
    if name == "Wellfound":
        return dict(query=term,location=["india"],maxResults=size,maxAgeMinutes=1440,
                    includeRunMetadata=False,skipReposts=True)
    if name == "Upwork":
        return dict(query=("Python FastAPI","AI automation","Technical writing")[n%3],
                    paymentVerified=True,perPage=size,pagesToScrape=1,sort="newest",
                    maxJobAge={"value":24,"unit":"hours"})
    options = {"LinkedIn":dict(datePosted="r86400"),"Naukri":dict(jobAge="1",sort="f",experience=0),
               "Glassdoor":dict(daysOld=1,sortBy="date_desc")}
    return dict(keywords=term,location="India",limit=size,**options[name])


def _reserve(db, name, pilot, account):
    start,end,used,limit = account
    now = int(time.time())
    spec = SOURCES[name]
    with db() as c:
        c.execute("begin immediate")
        c.execute("insert or ignore into actor_cycles values(?,?,?,?)",(start,used,used,limit))
        c.execute("update actor_cycles set usage=max(usage,?),ceiling=min(ceiling,?) where cycle=?",(used,limit,start))
        _,opening,usage,ceiling = c.execute("select * from actor_cycles where cycle=?",(start,)).fetchone()
        rows = c.execute("select started,status from actor_runs where cycle=? and source=? order by started desc",
                         (start,name)).fetchall()
        # Slots spread less frequent sources evenly and prevent manual refreshes from spending credits.
        n = len(rows)
        if n >= spec.runs or (pilot and n):
            return None
        if n and ((now-start)*spec.runs//(end-start) <= (rows[0][0]-start)*spec.runs//(end-start)
                  or now-rows[0][0] < 17940):
            return None
        if n>=3 and all(r[1] in ("No validated dates","Failed or uncertain") for r in rows[:3]):
            return "quarantined"
        reserved,trial,pending = _usage(c,start)
        if max(opening+reserved,usage+pending)+spec.cap>ceiling or (pilot and trial+spec.cap>PILOT):
            return "budget exhausted"
        c.execute("insert into actor_runs(cycle,source,started,cap,pilot,status) values(?,?,?,?,?,?)",
                  (start,name,now,spec.cap,int(pilot),"Reserved"))
        return start,name,now,n


def _execute(spec, body):
    params = urlencode(dict(memory=spec.memory,timeout=90,waitForFinish=25,
                            maxTotalChargeUsd=f"{spec.cap/USD:.6f}"))
    run = _api("acts/"+spec.actor+"/runs?"+params,body)
    for _ in range(4):
        if run["status"] not in ("READY","RUNNING"):
            break
        if not re.fullmatch("[A-Za-z0-9_-]+",run["id"]):
            raise ValueError()
        run = _api("actor-runs/"+run["id"]+"?waitForFinish=25")
    if run["status"]!="SUCCEEDED" or not re.fullmatch("[A-Za-z0-9_-]+",run["defaultDatasetId"]):
        raise ValueError()
    billed = _money(run["usageTotalUsd"]) if run.get("usageTotalUsd") is not None else None
    data = _api("datasets/"+run["defaultDatasetId"]+"/items?clean=true&limit="+str(spec.limit))
    if not isinstance(data,list):
        raise ValueError()
    return data,billed


def _clean(value):
    if isinstance(value,dict):
        return ", ".join(discovery.clean(value[k]) for k in ("name","label","city","countryName") if value.get(k))
    if isinstance(value,list):
        return ", ".join(_clean(v) for v in value)
    return discovery.clean(value)


def _parse(name, item, started):
    raw = next((item.get(k) for k in ("createdDate","datePublished","postedAt","absoluteDate",
                                      "datePosted","postedTimeAgo") if item.get(k)),None)
    posted = recent.timestamp(raw, now=started)
    now = int(time.time())
    if not posted or not 0 <= now-posted < 86400 or item.get("isRepost") or item.get("expired"):
        return None
    if item.get("expirationDate") and _date(item["expirationDate"])<=now:
        return None
    url = item.get("url") or item.get("portalUrl") or item.get("jobUrl") or item.get("link")
    u = urlsplit(url)
    domains = [SOURCES[name].domain]
    if name=="Glassdoor":
        domains.append("glassdoor.com")
    if (u.scheme!="https" or not u.hostname or u.username is not None or u.port not in (None,443)
        or re.search(r"[\s\\]",url) or not any(u.hostname==d or u.hostname.endswith("."+d) for d in domains)):
        return None
    company = _clean(item.get("companyName") or item.get("company") or item.get("employer"))
    location = _clean(item.get("location") or item.get("locations") or item.get("locationNames"))
    title = _clean(item.get("title"))
    desc = item.get("descriptionHtml") or item.get("description")
    if isinstance(desc,dict):
        desc = desc.get("full") or desc.get("text") or desc.get("html")
    jd = discovery.clean(desc)
    if name=="Upwork":
        company = company or "Upwork client"
        location = _clean(item.get("allowedCountries") or item.get("jobLocation") or location)
        title = "Freelance "+title if title else ""
    if not company or not location or not title or len(jd)<200:
        return None
    if item.get("contractType"):
        jd+="\nEmployment type: "+discovery.clean(item["contractType"])
    pay=item.get("baseSalary")
    if not isinstance(pay,dict):
        pay=dict(min=item.get("salaryMin"),max=item.get("salaryMax"),currencyCode=item.get("salaryCurrency"))
    amounts=[str(v) for v in (pay.get("min"),pay.get("max")) if isinstance(v,(float,int)) and v>0]
    if amounts and pay.get("currencyCode"):
        jd+="\nSalary: "+discovery.clean(pay["currencyCode"])+" "+" - ".join(amounts)
        unit=discovery.clean(pay.get("unitOfWork")).lower()
        if unit:
            jd+=" per "+unit
    for key in ("salary","experience","budget","hourlyRate"):
        value=item.get(key)
        if isinstance(value,dict):
            value=value.get("text") or value.get("label")
        if isinstance(value,(str,int,float)) and value:
            jd+="\n"+key.title()+": "+discovery.clean(value)
    return dict(title=title, company=company, location=location, jd=jd,
                posted=posted, source=name, url=recent.canonical(url))


def parse_records(name, records, started):
    """Replay existing datasets using their original run start for relative ages."""
    found=[]
    for item in records:
        try:
            row = _parse(name,item,started)
            if row:
                found.append(row)
        except (ValueError,TypeError,AttributeError,KeyError,OverflowError):
            continue
    return found


def collect(db, pilot=False, *, checkpoint=None):
    jobs,errors = [],[]
    if not os.getenv("APIFY_API_TOKEN","").strip():
        return [],["Apify token unavailable"]
    for name,spec in SOURCES.items():
        if not _allowed(name):
            continue
        try:
            account = _account()
        except Exception:
            errors.append("Apify account limit unavailable or incompatible")
            break
        try:
            _pricing(spec)
        except Exception:
            errors.append(name+": pricing unverified or above allowance")
            continue
        slot = _reserve(db,name,pilot,account)
        if not slot:
            continue
        if isinstance(slot,str):
            errors.append(name+": "+slot)
            continue
        # A production worker checkpoints the full reservation before any charge.
        if checkpoint is not None and not checkpoint():
            errors.append("Apify paused or reservation backup unavailable")
            with db() as c:
                c.execute("update actor_runs set status='Held',billed=0 where cycle=? and source=? and started=?",
                          slot[:3])
            break
        found,records,billed = [],[],None
        try:
            records,billed = _execute(spec,_inputs(name,slot[3]))
            found = parse_records(name,records,slot[2])
            status = "OK" if found else ("No validated dates" if records else "No results")
            if records and not found:
                errors.append(name+": no complete listings with verified timestamps")
        except Exception:
            status = "Failed or uncertain"
            errors.append(name+": run unavailable, budget reservation retained")
        with db() as c:
            c.execute("""update actor_runs set status=?,results=?,fresh=?,billed=?
                where cycle=? and source=? and started=?""",(status,len(records),len(found),billed,*slot[:3]))
        jobs.extend(found)
        if billed is not None and billed>spec.cap:
            errors.append("Apify unexpected charge, scan stopped")
            break
    return jobs,errors
