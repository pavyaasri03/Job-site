"""Translate an existing workspace into a portable, editable candidate record."""
import re
from urllib.parse import urlsplit
from .resume_links import destinations


def blank():
    return dict(name="", headline="", email="", phone="", location="", months=0,
                links={}, highlights=[], skills=[], experience=[], projects=[], education=[],
                awards=[], languages=[], accent="#11675F")


def example():
    return dict(blank(), name="Morgan Reed", email="morgan@example.org", location="Pune, India",
                headline="Product Analyst", months=23, links={"Portfolio":"https://example.org"},
                skills=["SQL","Python","Excel","Tableau","A/B testing","Data visualization","User research"],
                experience=[dict(title="Product Analyst",company="Lighthouse Example",dates="2023 – 2025",
                                 bullets=["Built a SQL dashboard for 12 product managers to monitor activation and churn.",
                                          "Analyzed onboarding experiments in Python and identified a checkout issue affecting 6% of visitors.",
                                          "Automated weekly Excel reporting and reduced preparation time from 4 hours to 45 minutes.",
                                          "Interviewed 24 customers and presented recommendations to the product team."])],
                projects=[dict(name="Transit Trends",stack="Python, Tableau",personal=True,
                               bullets=["Mapped bus delays using 18,000 public records and published a Tableau dashboard."])],
                education=["B.Sc. Statistics, Example University, 2023"],languages=["English","Hindi"])


def owner(p, contact):
    b=p.get("resume_bank",{})
    if not b.get("editorial") or p["name"].startswith("DEMO"):
        return blank()
    fields=[x.strip() for x in contact.splitlines()[0].split("|") if "https://" not in x]
    title,company,dates=p["role_line"].split(" | ")
    work=b["work"]
    lines=[work["E1"]["genai"],b["extra"]["genai"],work["E2"]["genai"],
           work["E3"]["web"],work["E1"]["database"],b["extra"]["web"],work["E2"]["database"]]
    lines.extend(x["bullet"] for x in b.get("achievements",{}).values()
                 if x["scope"]=="employment" and x["status"]=="verified")
    # Additional source variants are editable for this candidate, never global.
    lines.extend(b["extra"][k] for k in ("teaching","strategy") if k in b["extra"])
    lines=b.get("studio_bullets") or lines
    projects=[dict(name=n,stack=s,bullets=bullets,personal=False) for n,s,*bullets in b["projects"].values()]
    projects.extend({k:x[k] for k in ("name","stack","bullets")}|{"personal":True}
                    for x in b.get("independent",{}).values() if x["scope"]=="personal" and x["status"]=="built")
    return dict(blank(),name=p["name"],headline=title,months=p["experience_months"],
                location=fields[0],email=next((v for v in fields if "@" in v),""),
                phone=next((v for v in fields if re.search(r"\d{5}",v) and "@" not in v),""),
                links=destinations(contact),highlights=b.get("highlights",[]),skills=[x for g in b["skills"].values() for x in g.split(", ")],
                experience=[dict(title=title,company=company,dates=dates,bullets=lines)],projects=projects,
                education=[p["institution"],*p["education"]],languages=p["presentation_languages"],
                awards=[p["resume_evidence"]["E4"],b["training"]["ml"],b["training"]["web"]])


def clean(value, limit=180, required=True):
    if not isinstance(value,str) or len(value)>limit or re.search(r"[\x00-\x08\x0b-\x1f]",value):
        raise ValueError("Check field length or unsupported characters.")
    value=" ".join(value.split())
    if required and not value:
        raise ValueError("Fill in all required fields or remove empty rows.")
    return value


def items(values,limit,count):
    if not isinstance(values,list) or len(values)>count:
        raise ValueError("Check list length.")
    return list(dict.fromkeys(clean(v,limit) for v in values if v!=""))


def records(values,kind):
    if not isinstance(values,list) or len(values)>15:
        raise ValueError("Use up to 15 entries per section.")
    rows=[]
    for v in values:
        if kind=="experience":
            entry=dict(title=clean(v["title"]),company=clean(v["company"]),dates=clean(v["dates"],100,False))
        else:
            entry=dict(name=clean(v["name"]),stack=clean(v.get("stack",""),200,False),personal=v.get("personal") is True)
        entry["bullets"]=items(v["bullets"],650,40)
        if not entry["bullets"]:raise ValueError("Each entry needs at least one achievement.")
        rows.append(entry)
    return rows


def validate(data):
    raw=data["profile"]
    p=blank()
    for field in ("name","headline","email","phone","location"):
        p[field]=clean(raw.get(field,""),150,field in ("name","headline","email"))
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",p["email"]):raise ValueError("Check the email address.")
    p["months"]=int(raw.get("months",0))
    if not 0<=p["months"]<=960:raise ValueError("Check experience in months.")
    if re.fullmatch(r"#[0-9a-fA-F]{6}",raw.get("accent","")):p["accent"]=raw["accent"]
    for label,url in raw.get("links",{}).items():
        if not url:continue
        parsed=urlsplit(url)
        if (parsed.scheme!="https" or not parsed.hostname or parsed.username is not None
                or re.search(r'[\s\\<>"\x00-\x1f]',url) or len(url)>512 or len(p["links"])>=6):
            raise ValueError("Use full HTTPS profile links without spaces or credentials.")
        p["links"][clean(label,40)]=url
    for k in ("experience","projects"):p[k]=records(raw.get(k,[]),k)
    for k in ("skills","education","awards","languages","highlights"):p[k]=items(raw.get(k,[]),100 if k=="skills" else 400,150 if k=="skills" else 20)
    if not (p["experience"] or p["projects"]):raise ValueError("Add experience or a completed project.")
    j=data["job"]
    job=dict(title=clean(j["title"]),company=clean(j.get("company",""),180,False),jd=clean(j["jd"].replace("\r",""),35000))
    if len(job["jd"])<100:raise ValueError("Paste the full job description (at least 100 characters).")
    job["jd"]=j["jd"].strip()
    return p,job
