"""Identity resolution for public vacancies across boards."""
import re
from urllib.parse import urlsplit,parse_qs
import recent

def norm(s):
    return " ".join(re.findall(r"[\w+#]+",s.casefold()))

def fields(j):
    company=re.sub(r"\b(pvt|ltd|inc|private|limited|llc|technologies limited)\b","",norm(j["company"]))
    city=norm(j["location"]).replace("bangalore","bengaluru").replace("gurgaon","gurugram")
    return (" ".join(company.split()),norm(j["title"]),city.removesuffix(" india").strip())

def reference(j):
    u=urlsplit(j["url"])
    query=parse_qs(u.query)
    if "gh_jid" in query: return ("greenhouse",query["gh_jid"][0])
    host=(u.hostname or "").lower()
    if host.endswith(".greenhouse.io"):return ("greenhouse",u.path.split("/")[-1])
    if host.endswith(".lever.co"):return ("lever",u.path.removesuffix("/apply").split("/")[-1])
    if host.endswith(".ashbyhq.com"):return ("ashby",u.path.removesuffix("/application").split("/")[-1])
    if host.endswith(".linkedin.com"):
        match=re.search(r"(\d{6,})/?$",u.path)
        if match: return ("linkedin",match[1])
    return (host,recent.key(j["url"]))

def same(a,b):
    ar,br=reference(a),reference(b)
    if ar[0]==br[0]: return ar[1]==br[1]
    if fields(a)!=fields(b): return False
    if a["source"] in DIRECT and b["source"] in DIRECT: return False
    def shingles(s):
        words=norm(s).split()
        return set(zip(words,words[1:],words[2:]))
    x,y=shingles(a["jd"]),shingles(b["jd"])
    return bool(x and y and len(x & y)>=0.86*len(x | y))

DIRECT={"Greenhouse","Lever","Ashby","Recruitee","Workable","SmartRecruiters","Teamtailor","Employer"}
def init(c):
    c.execute("create table if not exists aliases(alias text primary key, identity text not null)")

def ingest(rows,db,insert,now):
    with db() as c:
        aliases=dict(c.execute("select alias,identity from aliases"))
        existing={r["identity"]:dict(r) for r in c.execute("select j.*,a.identity from jobs j join new_alerts a on j.id=a.job_id")}
    groups={}
    for r in existing.values(): groups.setdefault(fields(r),[]).append(r)
    counts=dict(scanned=len(rows),undated=0,stale=0,filtered=0,duplicate=0,added=0,invalid=0)
    active=set()
    new_aliases=[]
    for j in sorted(rows,key=lambda j:j.get("source") not in DIRECT):
        try:
            date=j.get("posted")
            if not date:
                counts["undated"]+=1
                continue
            if not recent.fresh(date,now):
                counts["stale"]+=1
                continue
            if not recent.eligible(j):
                counts["filtered"]+=1
                continue
            k=recent.key(j["url"])
            identity=aliases.get(k,k)
            group=groups.setdefault(fields(j),[])
            old=existing.get(identity) or next((o for o in group if same(o,j)),None)
            if old:
                identity=old["identity"]
                if identity!=k:
                    aliases[k]=identity
                    new_aliases.append((k,identity))
                elif old["jd"]!=j["jd"]: insert(j,now-86400)
                counts["duplicate"]+=1
            elif insert(j,now-86400):
                counts["added"]+=1
                existing[k]=dict(j,identity=k)
                group.append(existing[k])
            else: counts["duplicate"]+=1
            active.add(identity)
        except (KeyError,ValueError,TypeError,AttributeError):
            counts["invalid"]+=1
    with db() as c:
        c.executemany("insert or ignore into aliases values(?,?)",new_aliases)
    return active,counts
