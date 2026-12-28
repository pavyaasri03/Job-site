"""New vacancy alerts to the account owner only. No application submission."""
import hashlib, json, os, re, time
from datetime import datetime
from html import escape
from urllib.parse import urlsplit, parse_qsl, urlencode
import digest, engine, discovery

PERIOD=5*3600
SITE="https://job-site-production-092ad578.up.railway.app"
EMAILS={
 "https://indishtech.in/openings/ai-engineer-trainee":("careers.in@indishtech.com","Application for AI Engineer Trainee (Fresher) - Chennai"),
 "https://www.veloastra.com/careers.html":("info@veloastra.com","Application — GenAI Engineer Fresher")
}

def canonical(url):
    u=urlsplit(url)
    keep=[(k,v) for k,v in parse_qsl(u.query,keep_blank_values=True)
          if not re.match(r"^(utm_.*|gh_src|ref|source|trackingId|trk|lever-source|lever-origin)$",k,re.I)]
    return u._replace(netloc=u.netloc.lower(),fragment="",query=urlencode(sorted(keep)),path=u.path.rstrip("/") or "/").geturl()

def key(url):
    return hashlib.sha256(canonical(url).encode()).hexdigest()

def timestamp(raw,now=None):
    """Only parse post times with an unambiguous clock or bounded relative age."""
    try:
        if isinstance(raw,bool): return None
        if isinstance(raw,str):
            raw=raw.strip()
            if re.fullmatch(r"\d{10}|\d{13}",raw):
                raw=int(raw)
            else:
                rel=re.fullmatch(r"(?:posted\s+)?(\d{1,3})\s*(h|hours?|hrs?|m|mins?|minutes?|s|secs?|seconds?)\s+ago",raw,re.I)
                if rel:
                    unit={"h":3600,"m":60,"s":1}[rel[2][0].lower()]
                    return int(time.time() if now is None else now)-(int(rel[1])+1)*unit
                dt=datetime.fromisoformat(raw.replace("Z","+00:00"))
                return int(dt.timestamp()) if dt.tzinfo else None
        if isinstance(raw,(float,int)):
            return int(raw/1000 if raw>10**11 else raw)
    except (TypeError,ValueError,OverflowError,OSError):
        return None

def published(row,now=None):
    for field in ("first_published","datePosted","publishedAt","postedAt","absoluteDate","datePublished","createdDate","postedDate","createdAt"):
        if row.get(field) is not None:
            return timestamp(row[field],now)

def fresh(posted,now=None):
    now=time.time() if now is None else now
    return type(posted) in (int,float) and 0<=now-posted<86400

def init(c):
    c.execute("""create table if not exists new_alerts(
        identity text primary key, job_id integer unique, seen integer, posted integer, state text)""")
    c.execute("""create table if not exists alert_batch(
        token text primary key, payload text, created integer)""")
    c.execute("""create table if not exists alert_receipts(
        receipt text primary key, token text unique, accepted integer, count integer, status text, updated integer)""")
    for i,url in c.execute("select id,url from jobs where id not in (select job_id from new_alerts)"):
        c.execute("insert or ignore into new_alerts values(?,?,0,null,'baseline')",(key(url),i))

def stats(c):
    result={k:0 for k in ("waiting","sent","unconfirmed","expired")}
    for state,n in c.execute("select state,count(*) from new_alerts group by state"):
        if state in result: result[state]=n
        if state.startswith("jobs-"): result["unconfirmed"]+=n
    row=c.execute("select accepted,count,status,updated from alert_receipts order by accepted desc limit 1").fetchone()
    result["last"]=dict(zip(("accepted","count","status","updated"),row)) if row else None
    return result

def eligible(j):
    try:
        url=urlsplit(j["url"])
        if url.scheme!="https" or url.username is not None or not url.hostname or url.port not in (None,443): return False
    except ValueError:
        return False
    if re.search(r"[\s\\\x00-\x1f]",j["url"]) or len(j["jd"])<200: return False
    loc=j["location"]
    if re.search(r"\b(?:excluding|except|not available in|outside(?: of)?) India\b",loc+" "+j["jd"],re.I):return False
    if not discovery.location_allowed(loc): return False
    return engine.assess(j)[1]=="New"

def pay(j):
    # An employer's funding round or client count does not describe candidate pay.
    text=j["jd"]
    match=re.search(r"\b[1-9]\d*(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*LPA\b",text,re.I)
    if not match:
        for context in re.finditer(r"\b(?:salary|stipend|budget|pay|compensation|ctc|hourlyrate|hourly rate|fixed price)\b.{0,55}",text,re.I):
            match=re.search(r"(?:₹|[$€£]|INR\b|USD\b)\s*[1-9][\d,.]*(?:\s*[-–]\s*[₹$€£]?\s*\d[\d,.]*)?(?:\s*(?:K\b|/hr|per hour|per month))?",context[0],re.I)
            if match:break
    if engine.freelance(j) and j["jd"].startswith("Paid project · Budget "):return j["jd"].split(". Check client")[0]
    if not match:return "Pay undisclosed"
    amounts=re.findall(r"\d+(?:\.\d+)?",match[0])
    below="lpa" in match[0].lower() and max(map(float,amounts))<6
    if re.search("performance.based",j["jd"],re.I):return match[0]+" (performance-based)"
    return match[0]+(" (below target)" if below else "")

def compose(rows):
    title=f"CareerOS | {len(rows)} new job"+("s" if len(rows)!=1 else "")
    intro="Posted within 24 hours. Open a title to review your résumé. No applications were sent."
    html=['<main style="font:16px/1.6 Arial;color:#14343b;max-width:640px"><h2>'+title+'</h2><p>'+intro+'</p>']
    text=[title,intro]
    section=None
    for j in rows:
        role="Paid freelance projects" if engine.freelance(j) else "Jobs and internships"
        if role!=section:
            section=role
            html.append(f"<h3>{section}</h3>")
            text.extend(["",section])
        name=f"{j['title']} at {j['company']}"
        stamp=datetime.fromtimestamp(j["posted"],digest.IST).strftime("%d %b %Y, %H:%M IST")
        match="Stretch role" if "Stretch role" in engine.assess(j)[2] else "Profile match"
        hits=sorted(engine.terms(j["title"]+" "+j["jd"]))[:5]
        meta=" · ".join([j["location"],"Posted "+stamp,pay(j),match]+([", ".join(hits)] if hits else []))
        link=SITE+"/?job="+j["identity"]
        target=j["url"]
        label="Open application"
        if target in EMAILS:
            address,subject=EMAILS[target]
            target="https://mail.google.com/mail/?"+urlencode(dict(view="cm",fs=1,to=address,su=subject))
            label="Compose in Gmail"
        html.append(f'<section style="border-top:1px solid #ccc;padding:16px 0"><a style="color:#006858;font-size:18px" href="{link}"><b>{escape(name)}</b></a><br>{escape(meta)}<br><a href="{link}">Review &amp; download résumé</a> · <a href="{escape(target)}">{label}</a></section>')
        text.extend(["",name,meta,link,label+": "+target])
    return json.dumps(dict(subject=title,html="".join(html)+"</main>",text="\n".join(text),
        to=[os.environ["ALERT_EMAIL_TO"]],**{"from":os.environ["RESEND_FROM_EMAIL"]}))

def candidates(c,state):
    return [dict(r) for r in c.execute("""select j.*,a.identity,a.seen,a.posted from jobs j join new_alerts a on a.job_id=j.id
        where a.state=? and j.status in ('New','Review','Shortlisted')
        and not exists(select 1 from history h where h.job_id=j.id and h.status in ('Applied','Interview','Offer','Rejected'))
        order by a.posted desc,j.id desc""",(state,))]

def deliver(db,active,paused,now=None,checkpoint=None):
    clock=time.time if now is None else lambda:now
    if paused(): return "Alerts paused"
    if not all(os.getenv(k) for k in ("RESEND_FROM_EMAIL","ALERT_EMAIL_TO","RESEND_API_KEY")):
        return "Resend settings missing"
    with db() as c:
        c.execute("begin immediate")
        pending=c.execute("select token,payload,created from alert_batch").fetchone()
        if pending:
            token,payload,created=pending
            rows=candidates(c,token)
            # Retire the complete uncertain batch if a member changed. A new key could duplicate delivery.
            valid=rows and all(j["identity"] in active and fresh(j["posted"],clock()) and eligible(j)
                               and j["packet"] and j["resume"] for j in rows)
            if clock()-created>=23*3600 or not valid or compose(sorted(rows,key=priority))!=payload:
                c.execute("update new_alerts set state='unconfirmed' where state=?",(token,))
                c.execute("delete from alert_batch where token=?",(token,))
                pending=None
        if not pending:
            rows=[]
            failed=0
            for j in candidates(c,"waiting"):
                if not fresh(j["posted"],clock()):
                    c.execute("update new_alerts set state='expired' where job_id=?",(j["id"],))
                    continue
                if j["identity"] not in active or not eligible(j): continue
                if not j["resume"] or not j["packet"]:
                    try:
                        doc,packet=engine.render(j)
                    except Exception:
                        failed+=1
                        continue
                    c.execute("update jobs set resume=?,packet=? where id=?",(doc,packet,j["id"]))
                rows.append(j)
            # Rendering may span an age boundary. Drop expired listings before freezing the batch.
            cutoff=clock()
            for j in rows:
                if not fresh(j["posted"],cutoff):
                    c.execute("update new_alerts set state='expired' where job_id=?",(j["id"],))
            rows=[j for j in rows if fresh(j["posted"],cutoff)]
            if not rows:
                if failed: return f"{failed} résumé checks failed · retry next scan"
                return "No new matches · skipped email"
            payload=compose(sorted(rows,key=priority))
            token="jobs-"+hashlib.sha256(payload.encode()).hexdigest()
            c.execute("insert into alert_batch values(?,?,?)",(token,payload,int(clock())))
            c.executemany("update new_alerts set state=? where job_id=?",[(token,j["id"]) for j in rows])
    if checkpoint and not checkpoint():return "Email held until backup succeeds"
    if paused(): return "Alerts paused"
    if not all(fresh(j["posted"],clock()) for j in rows):
        return "Listing expired during preparation · held email"
    try:
        receipt=digest.send(payload,token)
        if not receipt: raise ValueError()
    except Exception: return "Resend unconfirmed · retry with same key next check"
    with db() as c:
        count=c.execute("update new_alerts set state='sent' where state=?",(token,)).rowcount
        c.execute("delete from alert_batch where token=?",(token,))
        stamp=int(clock())
        c.execute("insert or ignore into alert_receipts values(?,?,?,?,?,?)",(receipt,token,stamp,count,"accepted",stamp))
    return f"Resend accepted {count} new listings"

def priority(j):
    score,_,reason=engine.assess(j)
    return engine.freelance(j),"Stretch role" in reason,-score,-j["posted"]
