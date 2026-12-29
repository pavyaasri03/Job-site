"""Single-column Word and PDF exports with a shared reading order and artifact QA."""
from io import BytesIO
from html import escape
from urllib.parse import urlsplit
from dataclasses import dataclass
import re
import unicodedata

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Pt, RGBColor
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.platypus import SimpleDocTemplate, Paragraph, HRFlowable

INK = "162F47"
BODY = "21384A"
SIDE = 44
TOP = 34


@dataclass(frozen=True)
class Row:
    kind: str
    text: str
    keep: bool = False


def _line(text):
    return " ".join(text.split())


_CATEGORIES = (
    ("Programming", r"python|oop|sql|r|java|javascript|typescript|go|ruby|c#|c\+\+|c|php|swift|rust|scala|html|css"),
    ("AI and retrieval", r".*\b(ai|rag|mcp|llm|llms|embeddings|retrieval|chunking|ocr|gemini|claude|deepseek|langchain|langgraph|transformers|pytorch|tensorflow)\b.*|semantic search|prompt engineering|vector databases?|agentic workflows|speech.*|voice cloning|machine learning"),
    ("Development", r"fastapi|rest(?:ful)?(?: apis?)?|(?:react|node|express|next|vue)(?:\.?js)?|django|angular|postgres(?:ql)?|mysql|mongodb|sqlite|redis|supabase|flask|oop|rbac|row.level security|web scraping"),
    ("Testing and delivery", r"(?:unit |integration |software |api )?test(ing|s)?|ci/cd|docker|git|github(?: actions)?|gitlab|aws|kubernetes|railway|vercel|azure|gcp"),
    ("Education", r"moodle|technical presentations|ai instruction|quiz generation|question.level feedback|teacher review|ai grading"),
    ("Analytics", r"excel|tableau|power bi|a/b testing|data visualization|data analysis|pandas|numpy|analytics|sentiment analysis|trend analysis"),
)


def _skills(values):
    """Group long technical lists only when most terms have a clear category."""
    if len(values)<10 or any(": " in value for value in values):
        return values
    groups = {}
    for value in values:
        name = next((label for label,pattern in _CATEGORIES
                     if re.fullmatch(pattern,value,re.I)), "Additional skills")
        groups.setdefault(name,[]).append(value)
    other = groups.pop("Additional skills",[])
    if len(groups)<2 or len(other)>len(values)/3:
        return values
    if other:
        groups["Additional skills"]=other
    return [label+": "+", ".join(items) for label,items in groups.items()]


def _rows(profile, job, draft, links):
    yield Row("name", _line(profile["name"]), True)
    yield Row("role", "Target role: " + _line(job["title"]), True)
    contact = "  |  ".join(_line(profile[key]) for key in ("location","phone","email") if profile.get(key))
    if contact:
        yield Row("contact", contact, bool(links))
    if links:
        yield Row("links", "   |   ".join(links))

    def section(text):
        return Row("section", text.upper(), True)

    if draft.get("summary"):
        yield section("Professional summary")
        yield Row("body", _line(draft["summary"]))
    if draft.get("skills"):
        yield section("Skills")
        plain = []
        for skill in _skills(draft["skills"]):
            if ": " in skill:
                if plain:
                    yield Row("body", ", ".join(plain))
                    plain.clear()
                yield Row("skill", _line(skill))
            else:
                plain.append(_line(skill))
        if plain:
            yield Row("body", ", ".join(plain))
    if draft.get("experience"):
        yield section("Experience")
        for exp in draft["experience"]:
            title = "  |  ".join(_line(exp[k]) for k in ("title","company") if exp.get(k))
            yield Row("pair", (title+"\t"+_line(exp.get("dates",""))).strip(), bool(exp["bullets"]))
            for line in exp["bullets"]:
                yield Row("bullet", _line(line))
    if draft.get("projects"):
        yield section("Selected projects")
        for project in draft["projects"]:
            name = _line(project["name"])
            if project.get("personal") and "personal project" not in name.lower():
                name += " (Personal project)"
            yield Row("pair", (name+"\t"+_line(project.get("stack",""))).strip(), bool(project["bullets"]))
            for line in project["bullets"]:
                yield Row("bullet", _line(line))
    if profile.get("education"):
        yield section("Education")
        for line in profile["education"]:
            yield Row("body", _line(line))
    if profile.get("awards"):
        yield section("Awards and internships")
        for line in profile["awards"]:
            yield Row("body", _line(line))
    if profile.get("languages"):
        yield Row("skill", "Languages: " + ", ".join(profile["languages"]))


def _style(row, size, accent):
    # Font size, weight, color, alignment, space before, space after.
    return {
        "name": (23, True, INK, True, 0, 2),
        "role": (size+1, True, accent, True, 0, 2),
        "contact": (size-.4, False, BODY, True, 0, 2),
        "links": (size-.4, False, accent, True, 0, 1),
        "section": (size+.4, True, accent, False, 7, 2),
        "pair": (size, True, INK, False, 3, 2),
        "skill": (size, False, BODY, False, 0, 2),
        "bullet": (size, False, BODY, False, 0, 3),
        "body": (size, False, BODY, False, 0, 2)
    }[row.kind]


def _word(rows, links, size, accent):
    doc = Document()
    doc.core_properties.author = rows[0].text
    doc.core_properties.title = rows[0].text + " | " + rows[1].text
    doc.core_properties.comments = ""
    sec = doc.sections[0]
    sec.page_width, sec.page_height = map(Pt, A4)
    sec.left_margin = sec.right_margin = Pt(SIDE)
    sec.top_margin = sec.bottom_margin = Pt(TOP)
    for row in rows:
        font,bold,color,center,before,after = _style(row,size,accent)
        p = doc.add_paragraph(style="List Bullet" if row.kind=="bullet" else "Normal")
        fmt = p.paragraph_format
        fmt.space_before,fmt.space_after = Pt(before),Pt(after)
        fmt.line_spacing = 1.02
        fmt.keep_with_next = row.keep
        fmt.keep_together = len(row.text) < 450
        if center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if row.kind=="bullet":
            fmt.left_indent,fmt.first_line_indent = Pt(14),Pt(-13)
        if row.kind=="section":
            border = OxmlElement("w:pBdr")
            rule = OxmlElement("w:bottom")
            for key,val in {"val":"single","sz":"5","space":"1","color":"C8D7DE"}.items():
                rule.set(qn("w:"+key),val)
            border.append(rule)
            p._p.get_or_add_pPr().append(border)

        def run(text, strong=bold, pt=font):
            r = p.add_run(text)
            r.bold = strong
            r.font.name = "Calibri"
            r.font.size = Pt(pt)
            r.font.color.rgb = RGBColor.from_string(color)
            return r

        if row.kind=="links":
            for n,(label,url) in enumerate(links.items()):
                if n:
                    run("   |   ")
                node = OxmlElement("w:hyperlink")
                node.set(qn("r:id"),p.part.relate_to(url,RT.HYPERLINK,is_external=True))
                label_run = run(label)
                label_run.underline = True
                node.append(label_run._r)
                p._p.append(node)
        elif row.kind=="skill":
            label,_,value = row.text.partition(": ")
            run(label+": ",True)
            run(value)
        elif row.kind=="pair" and "\t" in row.text:
            title,value = row.text.split("\t")
            fmt.tab_stops.add_tab_stop(Pt(A4[0]-2*SIDE-1),WD_TAB_ALIGNMENT.RIGHT)
            run(title)
            run("\t"+value,False,font-.4)
        else:
            run(row.text)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pdf(rows, links, size, accent):
    stream = BytesIO()
    doc = SimpleDocTemplate(stream,pagesize=A4,topMargin=TOP-6,bottomMargin=TOP-6,
                             leftMargin=SIDE-6,rightMargin=SIDE-6,
                             author=rows[0].text,title=rows[0].text+" | "+rows[1].text)
    story = []
    for row in rows:
        font,bold,color,center,before,after = _style(row,size,accent)
        style = ParagraphStyle(row.kind,fontName="Helvetica-Bold" if bold else "Helvetica",
            fontSize=font,leading=font*1.24,textColor="#"+color,
            alignment=TA_CENTER if center else TA_LEFT,spaceBefore=before,spaceAfter=after,
            keepWithNext=row.keep,allowOrphans=0,allowWidows=0,splitLongWords=True,
            bulletFontSize=font*.84,bulletIndent=1,leftIndent=13 if row.kind=="bullet" else 0)
        text = escape(row.text)
        if row.kind=="links":
            text = " &nbsp; | &nbsp; ".join(
                f'<link href="{escape(url,quote=True)}"><u>{escape(label)}</u></link>'
                for label,url in links.items())
        elif row.kind=="skill":
            label,_,value = text.partition(": ")
            text = f"<b>{label}:</b> {value}"
        elif row.kind=="pair" and "\t" in text:
            title,value = text.split("\t")
            text = f'{title} &nbsp; <font name="Helvetica" color="#415A70" size="{font-.4}">| &nbsp; {value}</font>'
        story.append(Paragraph(text,style,bulletText="•" if row.kind=="bullet" else None))
        if row.kind=="section":
            line = HRFlowable(width="100%",thickness=.6,color="#C8D7DE",spaceBefore=0,spaceAfter=4)
            line.keepWithNext = True
            story.append(line)
    doc.build(story)
    return stream.getvalue()


def _canonical(value):
    return re.sub(r"[\s•\x7f]+","",unicodedata.normalize("NFKC",value))


def _verify(rows, links, word, pdf):
    doc = Document(BytesIO(word))
    reader = PdfReader(BytesIO(pdf))
    extracted = [page.extract_text() or "" for page in reader.pages]
    wanted = _canonical("".join(row.text for row in rows))
    word_text = "".join(doc.element.body.xpath(".//w:t/text()"))
    preserved = _canonical(word_text)==wanted and _canonical("".join(extracted))==_canonical("".join(r.text.replace("\t","|") for r in rows))
    word_links = [(node.xpath("string(.)"),doc.part.rels[node.get(qn("r:id"))].target_ref)
                  for node in doc.element.xpath("//w:hyperlink")]
    pdf_links = {a.get_object()["/A"]["/URI"] for page in reader.pages
                 for a in page.get("/Annots",[]) if "/A" in a.get_object()}
    linked = word_links==list(links.items()) and pdf_links==set(links.values())
    layout = bool(extracted) and all(page.strip() for page in extracted) and not doc.tables
    issues = []
    if not preserved:
        issues.append("Exported text or reading order differs from the draft. Check unsupported characters.")
    if not linked:
        issues.append("Profile links differ from the candidate profile.")
    if not layout:
        issues.append("Review document layout for blank pages.")
    return dict(text=preserved,links=linked,layout=layout,pages=len(extracted),issues=issues)


def export(profile,job,draft):
    """Render locally. No URLs are fetched and no profile is written to disk."""
    links = {}
    for label,url in profile.get("links",{}).items():
        if not url:
            continue
        parts = urlsplit(url)
        if (not label.strip() or parts.scheme!="https" or not parts.hostname or
                parts.username is not None or re.search(r"[\s\\\x00-\x1f]",url)):
            raise ValueError("Each profile link needs a label and a valid HTTPS address.")
        links[label] = url
    accent = profile.get("accent","#11675F").lstrip("#")
    if not re.fullmatch("[a-fA-F0-9]{6}",accent):
        accent = "11675F"
    rgb = bytes.fromhex(accent)
    while sum(w*x for w,x in zip((.21,.72,.07),rgb))>108:
        rgb = bytes(int(x*.92) for x in rgb)
    accent = rgb.hex()
    rows = list(_rows(profile,job,draft,links))
    # Keep the largest type that attains the minimum page count.
    options = []
    for size in (10.5,10,9.5):
        pdf = _pdf(rows,links,size,accent)
        pages = len(PdfReader(BytesIO(pdf)).pages)
        options.append((pages,-size,pdf))
        if pages==1:
            break
    _,negative,pdf = min(options)
    word = _word(rows,links,-negative+.5,accent)
    return word,pdf,_verify(rows,links,word,pdf)
