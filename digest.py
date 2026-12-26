"""One durable daily application summary, independent of feed refreshes."""
from datetime import datetime, timedelta, timezone
import json, os, time
from urllib.request import Request, build_opener
from urllib.error import HTTPError
from integrations import _BlockRedirect

IST = timezone(timedelta(hours=5,minutes=30))

def init(c):
    c.execute("""create table if not exists daily_reports(
      day text primary key, cutoff integer, payload text, receipt text, retry integer default 0)""")
    if 'receipt' not in {r[1] for r in c.execute('pragma table_info(history)')}:
        c.execute("alter table history add column receipt text")

def send(payload,key):
    req=Request("https://api.resend.com/emails",payload.encode(),headers={
        "Authorization":"Bearer "+os.environ["RESEND_API_KEY"],
        "Content-Type":"application/json","Idempotency-Key":key,"User-Agent":"CareerOS/1.0"})
    with build_opener(_BlockRedirect).open(req,timeout=20) as r:
        return json.load(r)["id"]

def compose(c,day,start,end):
    rows=c.execute("""select j.company,j.title,j.url,max(case when trim(coalesce(h.receipt,''))<>'' then 1 else 0 end)
        from history h join jobs j on j.id=h.job_id
        where h.rowid>? and h.rowid<=? and h.status='Applied'
        group by j.id order by j.company,j.title""",(start,end)).fetchall()
    lines=["CareerOS | "+day+" IST","Applications since the previous report",""]
    for flag,label in [(1,"Confirmed automatic submissions"),(0,"Marked Applied manually")]:
        group=[r for r in rows if r[3]==flag]
        lines.append(f"{label}: {len(group)}")
        for company,title,url,_ in group:
            lines.extend([f"{company} - {title}",url.split('?')[0].split('#')[0]])
        lines.append("")
    lines.append("Automatic submission is not enabled. Drafts and discovered jobs are not applications.")
    return json.dumps({"from":os.environ["RESEND_FROM_EMAIL"],"to":[os.environ["ALERT_EMAIL_TO"]],
        "subject":f"CareerOS | {day} | {len(rows)} applications recorded","text":"\n".join(lines)})

def tick(db,now=None):
    now=(now or datetime.now(IST)).astimezone(IST)
    if not all(os.getenv(k) for k in ("RESEND_API_KEY","RESEND_FROM_EMAIL","ALERT_EMAIL_TO")):
        return "Resend settings missing"
    if now.hour<21: return "Daily report at 9 pm IST"
    day=now.date().isoformat()
    stamp=int(now.timestamp())
    with db() as c:
        c.execute("begin immediate")
        row=c.execute("select payload,receipt,retry from daily_reports where day=?",(day,)).fetchone()
        if not row:
            start=c.execute("select coalesce(max(cutoff),0) from daily_reports where receipt is not null").fetchone()[0]
            end=c.execute("select coalesce(max(rowid),0) from history").fetchone()[0]
            payload=compose(c,day,start,end)
            c.execute("insert into daily_reports(day,cutoff,payload) values(?,?,?)",(day,end,payload))
        else:
            payload,receipt,retry=row
            if receipt: return "Resend accepted today's report"
            if stamp<retry: return "Awaiting Resend retry"
        c.execute("update daily_reports set retry=? where day=?",(stamp+900,day))
    try:
        receipt=send(payload,"careeros-applications-"+day)
        if not receipt: raise ValueError()
    except HTTPError as e:
        with db() as c: c.execute("update daily_reports set retry=? where day=?",(stamp+900,day))
        return f"Resend HTTP {e.code}. Check sender and recipient."
    except Exception: return "Resend unconfirmed. Retrying with same daily key."
    with db() as c:
        c.execute("update daily_reports set receipt=?,payload=null where day=?",(receipt,day))
    return "Resend accepted today's report"

