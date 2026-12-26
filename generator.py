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

import resume_links

SKILL = Path(__file__).parent / ".agents/skills/resume-tailor/SKILL.md"
POLICY = json.loads(SKILL.read_text(encoding="utf-8-sig").split('## Runtime formatting')[-1].split('```json')[1].split('```')[0])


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
    return dict(track=track,work=work,projects=projects,focus=focus,skills=skill_lines,title=title)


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
    return text


def generate(job, profile, contact):
    plan = select(job, profile)
    d = Document()
    d.core_properties.title = f"{profile['name']} | {job['company']} | {plan['title']}"
    d.core_properties.author = profile['name']
    section = d.sections[0]
    section.page_width,section.page_height = Inches(8.5), Inches(11)
    section.left_margin = section.right_margin = Inches(POLICY["margin"])
    section.top_margin = section.bottom_margin = Inches(.48)
    width = section.page_width - section.left_margin - section.right_margin
    normal = d.styles["Normal"]
    normal.font.name = POLICY["font"]
    normal.font.size = Pt(POLICY["body"])
    normal.paragraph_format.line_spacing = 1.06
    normal.paragraph_format.space_after = Pt(2)
    normal.paragraph_format.space_before = Pt(0)

    def heading(label):
        p=d.add_paragraph()
        fmt=p.paragraph_format
        fmt.space_before,fmt.space_after=Pt(7),Pt(4)
        fmt.keep_with_next=True
        r=p.add_run(label)
        r.font.small_caps=True
        r.font.size=Pt(POLICY["heading"])
        borders=OxmlElement("w:pBdr")
        bottom=OxmlElement("w:bottom")
        for k,v in dict(val="single",sz="5",space="1",color="222222").items():
            bottom.set(qn("w:"+k),v)
        borders.append(bottom)
        p._p.get_or_add_pPr().append(borders)

    def pair(left,right,italic=False):
        p=d.add_paragraph()
        p.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
        r=p.add_run(left)
        r.bold=not italic
        r.italic=italic
        if right: p.add_run("\t"+right).italic=italic
        return p

    def bullet(line):
        p=d.add_paragraph(line,style="List Bullet")
        p.paragraph_format.left_indent=Inches(.25)
        p.paragraph_format.first_line_indent=Inches(-.17)
        p.paragraph_format.space_after=Pt(3.5)

    name=d.add_paragraph()
    name.alignment=WD_ALIGN_PARAGRAPH.CENTER
    r=name.add_run(profile["name"])
    r.bold=True
    r.font.small_caps=True
    r.font.size=Pt(POLICY["name"])
    resume_links.add_contact(d,contact)
    for line in d.paragraphs[1:]:
        line.alignment=WD_ALIGN_PARAGRAPH.CENTER
        line.paragraph_format.space_after=Pt(1)
    for link in d.paragraphs[-1].hyperlinks:
        for run in link.runs: run.font.color.rgb=RGBColor.from_string("111111")

    if plan["focus"]:
        heading("Profile")
        d.add_paragraph(plan["focus"])
    heading("Education")
    if profile.get("institution"): pair(profile["institution"],"")
    for degree in profile["education"]:
        name,sep,dates=degree.rpartition(" | ")
        pair(name if sep else degree,dates if sep else "",True)

    heading("Experience")
    fields=profile.get("role_line","").split(" | ")
    if len(fields)==3:
        pair(fields[1],fields[2])
        pair(fields[0],"",True)
    elif fields[0]: pair(fields[0],"")
    for _,line in plan["work"]: bullet(line)
    heading("Projects")
    for name,stack,*lines in plan["projects"]:
        pair(name,stack)
        for line in lines: bullet(line)
    if plan["skills"]:
        heading("Technical Skills")
        for group,items in plan["skills"]:
            line=d.add_paragraph()
            line.add_run(group+": ").bold=True
            line.add_run(items)
    heading("Leadership and Training")
    award=clean(profile["resume_evidence"]["E4"])
    d.add_paragraph(award)
    if profile.get("resume_bank") and plan["track"]=="genai":
        d.add_paragraph(profile["resume_bank"]["internship"])
    d.add_paragraph("Languages: "+", ".join(profile["presentation_languages"]))
    buf=io.BytesIO()
    d.save(buf)
    content=buf.getvalue()
    text=audit(content,plan,contact)
    return content,text,plan

