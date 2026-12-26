"""New vacancy alerts to the account owner only. No application submission."""
import hashlib, json, os, re, time
from datetime import datetime, timezone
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

def published(row):
    raw=next((row.get(k) for k in ("first_published","createdAt","publishedAt","postedAt","datePosted") if row.get(k)),None)
    try:
        if isinstance(raw,(float,int)):
            return int(raw/1000 if raw>10**11 else raw)
        dt=datetime.fromisoformat(raw.replace("Z","+00:00"))
        return int((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp())
    except (AttributeError,TypeError,ValueError,OverflowError):
        return None

def init(c):
    c.execute("""create table if not exists new_alerts(
        identity text primary key, job_id integer unique, seen integer, posted integer, state text)""")
    c.execute("""create table if not exists alert_batch(
        token text primary key, payload text, created integer)""")
    for i,url in c.execute("select id,url from jobs where id not in (select job_id from new_alerts)"):
        c.execute("insert or ignore into new_alerts values(?,?,0,null,'baseline')",(key(url),i))

def eligible(j):
    url=urlsplit(j["url"])
    if url.scheme!="https" or url.username is not None or not discovery.INDIA.search(j["location"]): return False
    if re.search(r"[\s\\]",j["url"]) or len(j["jd"])<200: return False
    if re.search(r"\b(unpaid|commission.only|application fee|outbound calling|telemarketing|contractual)\b",j["jd"],re.I): return False
    score,stage,why=engine.assess(j)
    return stage=="New" or (stage=="Review" and why.startswith("Check stipend and first payment · Keyword overlap"))

def compose(rows):
    title=f"CareerOS | {len(rows)} new job"+("s" if len(rows)!=1 else "")
    html=['<main style="font:16px/1.6 Arial;color:#14343b;max-width:640px"><h2>'+title+'</h2><p>Open a title to download your résumé. You submit each application yourself.</p>']
    text=[title,"Open a title link to download your résumé. No applications were sent."]
    for j in rows:
        name=f"{j['title']} at {j['company']}"
        stamp=datetime.fromtimestamp(j["posted"] or j["seen"],digest.IST).strftime("%d %b %Y, %H:%M IST")
        meta=j["location"]+" · "+("Posted " if j["posted"] else "First seen ")+stamp
        link=SITE+"/?job="+j["identity"]
        target=j["url"]
        label="Apply on employer site" if j["source"]!="Apify" else "Open application"
        if target in EMAILS:
            address,subject=EMAILS[target]
            target="https://mail.google.com/mail/?"+urlencode(dict(view="cm",fs=1,to=address,su=subject))
            label="Compose in Gmail"
        html.append(f'<section style="border-top:1px solid #ccc;padding:16px 0"><a style="color:#006858;font-size:18px" href="{link}"><b>{escape(name)}</b></a><br>{escape(meta)}<br><a href="{link}">Review &amp; download résumé</a> · <a href="{escape(target)}">{label}</a></section>')
        text.extend(["",name,meta,link,label+": "+target])
    return json.dumps(dict(subject=title,html="".join(html)+"</main>",text="\n".join(text),
        to=[os.environ["ALERT_EMAIL_TO"]],**{"from":os.environ["RESEND_FROM_EMAIL"]}))

def deliver(db,active,paused,now=None):
    now=int(now or time.time())
    if paused(): return "Alerts paused"
    if not all(os.getenv(k) for k in ("RESEND_FROM_EMAIL","ALERT_EMAIL_TO","RESEND_API_KEY")):
        return "Resend settings missing"
    with db() as c:
        c.execute("begin immediate")
        pending=c.execute("select token,payload,created from alert_batch").fetchone()
        if pending:
            token,payload,created=pending
            if now-created>=23*3600:
                c.execute("update new_alerts set state='unconfirmed' where state=?",(token,))
                c.execute("delete from alert_batch")
                return "Previous delivery uncertain. Check email before retrying."
        else:
            rows=[]
            failed=0
            for r in c.execute("""select j.*,a.identity,a.seen,a.posted from jobs j join new_alerts a on a.job_id=j.id
                where a.state='waiting' and j.status in ('New','Review','Shortlisted')
                and not exists(select 1 from history h where h.job_id=j.id and h.status in ('Applied','Interview','Offer','Rejected'))
                order by coalesce(a.posted,a.seen) desc,j.id desc"""):
                j=dict(r)
                if j["identity"] not in active or not eligible(j): continue
                if not j["resume"] or not j["packet"]:
                    try:
                        doc,packet=engine.render(j)
                    except Exception:
                        failed+=1
                        continue
                    c.execute("update jobs set resume=?,packet=? where id=?",(doc,packet,j["id"]))
                rows.append(j)
            if not rows:
                if failed: return f"{failed} résumé checks failed · retry next scan"
                return "No new matches · skipped email"
            payload=compose(rows)
            token="jobs-"+hashlib.sha256(payload.encode()).hexdigest()
            c.execute("insert into alert_batch values(?,?,?)",(token,payload,now))
            c.executemany("update new_alerts set state=? where job_id=?",[(token,j["id"]) for j in rows])
    if paused(): return "Alerts paused"
    try:
        if not digest.send(payload,token): raise ValueError()
    except Exception: return "Resend unconfirmed · retry with same key next check"
    with db() as c:
        count=c.execute("update new_alerts set state='sent' where state=?",(token,)).rowcount
        c.execute("delete from alert_batch where token=?",(token,))
    return f"Resend accepted {count} new listings"
