"""Role-specific Word export. Only approved profile text may become experience."""
import io
import json
import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from . import resume_links, editorial

POLICY = json.loads(Path(__file__).with_name("policy.json").read_text(encoding="utf8"))
def clean(text):
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return ' '.join(s for s in sentences if not any(x.lower() in s.lower() for x in POLICY['blocked']))


def score_job(job):
    title = job["title"].casefold().replace("-", " ")
    jd = job["jd"].casefold().replace("-", " ")
    # Prevent boilerplate and repeated mentions of an employer from dominating.
    counts = {}
    for track, words in POLICY["tracks"].items():
        counts[track] = sum(6 * (word in title) + min(3, jd.count(word)) for word in words)
    if re.search(r"trainer|instructor|teacher|faculty|curriculum",title): return "teaching"
    return max(counts, key=counts.get) if any(counts.values()) else "web"


def select(job, p):
    track = score_job(job)
    bank = p.get("resume_bank")
    facts = p["resume_evidence"]
    title = " ".join(job["title"].split())[:100]
    def overlap(value):
        return len(set(re.findall(r"[\w.+#]{3,}",value.lower())) &
                   set(re.findall(r"[\w.+#]{3,}", (title+" "+job["jd"]).lower())))
    if bank:
        variants = bank["work"]
        bullets = {}
        for k, versions in variants.items():
            best = max(versions, key=lambda t: overlap(versions[t]) + 4*(track==t))
            bullets[k] = clean(versions[best])
        projects = [bank["projects"][k] for k in POLICY["projects"][track]]
        focus = bank["focus"][track]
        groups = bank["skills"]
        preferred = {"database":"Data and access","genai":"AI and evaluation","teaching":"Learning platforms",
                     "strategy":"AI and evaluation","web":"Application development"}[track]
        skills = sorted(groups, key=lambda k: (k==preferred, overlap(groups[k])), reverse=True)[:4]
        skill_lines = []
        for k in skills:
            values = groups[k].split(", ")
            values.sort(key=lambda term: (term.lower() in job["jd"].lower(),overlap(term)),reverse=True)
            skill_lines.append((k,", ".join(values)))
    else:
        bullets = {k:clean(facts[k]) for k in ("E1","E2","E3")}
        projects = [["Selected work","",clean(max((facts["E5"],facts["E6"]),key=overlap))]]
        focus = ""
        skill_lines = []
    order = job.get("order")
    if not isinstance(order,list) or sorted(order)!=["E1","E2","E3"]:
        order = sorted(bullets,key=lambda k: overlap(bullets[k])+(10 if k=={"strategy":"E3","genai":"E1","database":"E1","teaching":"E1"}.get(track) else 0),reverse=True)
    work = [(k,bullets[k]) for k in order]
    if bank:
        work.insert(1,("extra."+track,bank["extra"][track]))
    plan=dict(track=track,work=work,projects=projects,focus=focus,skills=skill_lines,title=title)
    if bank and bank.get("editorial"):return editorial.refine(job,p,plan)
    plan["headline"]=title
    return plan


def audit(content, plan, contact):
    resume_links.verify(content, contact)
    d = Document(io.BytesIO(content))
    bullets = [p.text for p in d.paragraphs if p.style.name=="List Bullet"]
    expected = [s for _,s in plan["work"]] + [s for project in plan["projects"] for s in project[2:]]
    if bullets != expected or not all(expected):
        raise ValueError("Export does not match selected evidence")
    text = "\n".join(p.text for p in d.paragraphs)
    if any(t.casefold() in text.casefold() for t in POLICY["blocked"]):
        raise ValueError("Private editorial annotation in document")
    if plan.get("lens"):
        lines=text.splitlines()
        if lines[:2]!=[plan["candidate"],plan["headline"]]:
            raise ValueError("Target role must follow the name")
        sections=["PROFESSIONAL SUMMARY","TECHNICAL SKILLS","EXPERIENCE","SELECTED PROJECTS","EDUCATION","AWARDS AND INTERNSHIPS"]
        positions=[lines.index(h) for h in sections]
        if positions!=sorted(positions) or lines[positions[-2]+1:positions[-1]]!=plan["education"]:
            raise ValueError("Section order or education changed")
        for name in plan.get("personal_names",[]):
            if not any(l.split("\t")[0]==name for l in lines[positions[3]+1:positions[4]]):
                raise ValueError("Missing personal project attribution")
            if any(name.split(" (Personal project)")[0] in l for l in lines[positions[2]:positions[3]]):
                raise ValueError("Personal project under employment")
        for term in [plan["focus"],plan["award"],*plan["internships"]]+[v for _,v in plan["skills"]]:
            if term not in text:raise ValueError("Missing selected content")
        if d.tables or d.inline_shapes or any(r.font.hidden for p in d.paragraphs for r in p.runs):
            raise ValueError("Unexpected layout in submission")
    return text


def generate(job, profile, contact):
    plan = select(job, profile)
    d = Document()
    d.core_properties.title = f"{profile['name']} | {job['company']} | {plan['title']}"
    d.core_properties.comments=""
    d.core_properties.author = profile['name']
    section = d.sections[0]
    section.page_width,section.page_height = Inches(8.27), Inches(11.69)
    section.left_margin = section.right_margin = Inches(.68)
    section.top_margin = section.bottom_margin = Inches(.56)
    width = section.page_width - section.left_margin - section.right_margin
    normal = d.styles["Normal"]
    normal.font.name="Calibri"
    normal.font.size=Pt(11)
    normal.font.color.rgb=RGBColor.from_string("203143")
    normal.paragraph_format.line_spacing = 1.02
    normal.paragraph_format.space_after = Pt(2)
    normal.paragraph_format.space_before = Pt(0)
    navy="122F46"
    accent="11675F"

    def run(p,value,size=10.8,bold=False,color=navy):
        r=p.add_run(value)
        r.bold=bold
        r.font.size=Pt(size)
        r.font.color.rgb=RGBColor.from_string(color)
        return r

    def heading(label):
        p=d.add_paragraph()
        fmt=p.paragraph_format
        fmt.space_before,fmt.space_after=Pt(6),Pt(3)
        fmt.keep_with_next=True
        run(p,label.upper(),11,True,accent)
        borders=OxmlElement("w:pBdr")
        bottom=OxmlElement("w:bottom")
        for k,v in dict(val="single",sz="6",space="2",color="B6CECC").items():
            bottom.set(qn("w:"+k),v)
        borders.append(bottom)
        p._p.get_or_add_pPr().append(borders)

    def pair(left,right):
        p=d.add_paragraph()
        p.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
        run(p,left,11,True)
        if right: run(p,"\t"+right,10,False,"395069")
        return p

    def bullet(line):
        p=d.add_paragraph(line,style="List Bullet")
        p.paragraph_format.left_indent=Inches(.21)
        p.paragraph_format.first_line_indent=Inches(-.18)
        p.paragraph_format.space_after=Pt(3)
        p.paragraph_format.keep_together=True

    name=d.add_paragraph()
    name.alignment=WD_ALIGN_PARAGRAPH.CENTER
    run(name,profile["name"],25,True)
    if plan.get("headline"):
        sub=d.add_paragraph()
        sub.alignment=WD_ALIGN_PARAGRAPH.CENTER
        run(sub,plan["headline"],12,True,accent)
    resume_links.add_contact(d,contact)
    for line in d.paragraphs[-2:]:
        line.alignment=WD_ALIGN_PARAGRAPH.CENTER
        line.paragraph_format.space_after=Pt(1)
        for r in line.runs:r.font.size=Pt(10.5)
    if plan["focus"]:
        heading("Professional Summary")
        d.add_paragraph(plan["focus"])
    if plan["skills"]:
        heading("Technical Skills")
        for group,items in plan["skills"]:
            line=d.add_paragraph()
            run(line,group+": ",10.5,True)
            run(line,items,10.5)
    heading("Experience")
    fields=profile.get("role_line","").split(" | ")
    if len(fields)==3:
        pair(fields[0],fields[2])
        run(d.add_paragraph(),fields[1],10.5,False,accent)
    elif fields[0]:pair(fields[0],"")
    for _,line in plan["work"]:bullet(line)
    heading("Selected Projects")
    for name,stack,*lines in plan["projects"]:
        pair(name,stack)
        for line in lines:bullet(line)
    heading("Education")
    if profile.get("institution"):run(d.add_paragraph(),profile["institution"],10.5)
    for degree in profile["education"]:
        name,sep,dates=degree.rpartition(" | ")
        pair(name if sep else degree,dates if sep else "")
    heading("Awards and Internships")
    d.add_paragraph(clean(profile["resume_evidence"]["E4"]))
    if plan.get("internships"):
        for value in plan["internships"]:
            label,_,detail=value.partition("  |  ")
            line=d.add_paragraph()
            run(line,label,10.5,True)
            if detail:run(line,"  |  "+detail,10.5)
    elif profile.get("resume_bank") and plan["track"]=="genai":d.add_paragraph(profile["resume_bank"]["internship"])
    line=d.add_paragraph()
    run(line,"Languages: ",10.5,True)
    run(line,", ".join(profile["presentation_languages"]),10.5)
    buf=io.BytesIO()
    d.save(buf)
    content=buf.getvalue()
    text=audit(content,plan,contact)
    return content,text,plan
