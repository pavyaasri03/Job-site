"""Keep profile destinations outside the model and verify serialized Word links."""
import io
import re
from urllib.parse import urlsplit
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import RGBColor


def destinations(contact):
    result = {}
    for url in re.findall(r"https://[^\s|]+", contact):
        parts = urlsplit(url)
        host = parts.hostname or ""
        if not host or parts.username or parts.password:
            raise ValueError("Invalid profile URL")
        if host in {"github.com", "www.github.com"}:
            label, pattern = "GitHub", r"/[\w-]+/?"
        elif host in {"www.linkedin.com", "linkedin.com"}:
            label, pattern = "LinkedIn", r"/in/[^/]+/?"
        else:
            label, pattern = "Portfolio", r".*"
        if label in result or not re.fullmatch(pattern, parts.path):
            raise ValueError("Duplicate or incomplete profile link")
        result[label] = url
    if set(result) != {"Portfolio", "GitHub", "LinkedIn"}:
        raise ValueError("Missing profile links")
    return result


def add_contact(doc, contact):
    links = destinations(contact)
    line = re.sub(r"https://[^\s|]+", "", contact).strip(" |\n\r\t")
    if line:
        doc.add_paragraph(line)
    p = doc.add_paragraph()
    for i, label in enumerate(("Portfolio", "GitHub", "LinkedIn")):
        if i:
            p.add_run("   |   ")
        link = OxmlElement("w:hyperlink")
        link.set(qn("r:id"), p.part.relate_to(links[label], RT.HYPERLINK, is_external=True))
        run = p.add_run(label)
        run.underline = True
        run.font.color.rgb = RGBColor.from_string("115E59")
        link.append(run._r)
        p._p.append(link)


def verify(content, contact):
    doc = Document(io.BytesIO(content))
    found = {}
    for link in doc.element.xpath("//w:hyperlink"):
        label = "".join(link.xpath(".//w:t/text()"))
        rel = doc.part.rels.get(link.get(qn("r:id")))
        if not rel or not rel.is_external or rel.reltype != RT.HYPERLINK or label in found:
            raise ValueError("Invalid Word hyperlink")
        found[label] = rel.target_ref
    if found != destinations(contact):
        raise ValueError("Exported profile links do not match the source")

