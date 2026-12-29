"""Export checks use synthetic profiles only."""
from io import BytesIO
import unittest

from docx import Document
from pypdf import PdfReader

from .export import export


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.profile = dict(
            name="Ren\u00e9e Example", email="demo@example.com",
            location="London", accent="#FFFFFF", languages=["French", "English"],
            links={"Site": "https://example.com/?p=a&ref=b", "Code": "https://example.org"},
            education=["BSc | Example University | 2020\u20132023"],
            awards=["Research competition & technical internship"])
        self.job = dict(title="Engineer <R&D>",company="Hiring Co.")
        self.draft = dict(
            summary="Implemented C++ interfaces and tooling for R&D teams.",
            skills=["Tools: Git, Docker","C++","Python"],
            experience=[dict(title="Engineer",company="A & B",dates="2023\u20132025",
                             bullets=["Reduced errors to <1% in the parser."])],
            projects=[dict(name="Example",stack="C++",personal=True,
                           bullets=["Created an open-source toolkit."])])

    def test_reopens_links_and_preserves_order(self):
        word,pdf,checks=export(self.profile,self.job,self.draft)
        self.assertEqual(checks,dict(text=True,links=True,layout=True,pages=1,issues=[]))
        page=PdfReader(BytesIO(pdf)).pages[0]
        self.assertEqual(len(page["/Annots"]),2)
        self.assertIn("Example (Personal project)",page.extract_text())
        doc=Document(BytesIO(word))
        self.assertEqual(doc.paragraphs[1].text,"Target role: Engineer <R&D>")
        self.assertEqual(len(doc.element.xpath("//w:hyperlink")),2)
        self.assertFalse(doc.tables)

    def test_multipage_and_no_links(self):
        self.profile["links"]={}
        self.draft["experience"][0]["bullets"]=[
            f"Reviewed {i} technical reports on monitoring, data quality and analytics. " * 3
            for i in range(1,36)]
        word,pdf,checks=export(self.profile,self.job,self.draft)
        self.assertGreater(checks["pages"],1)
        self.assertFalse(checks["issues"])
        self.assertTrue(all(not page.get("/Annots") for page in PdfReader(BytesIO(pdf)).pages))
        self.assertFalse(Document(BytesIO(word)).element.xpath("//w:hyperlink"))

    def test_refuse_unsafe_links(self):
        for unsafe in ("file:///private","javascript:alert(1)","https://user@host/","https://bad host/"):
            with self.subTest(url=unsafe), self.assertRaises(ValueError):
                export(dict(self.profile,links={"Site":unsafe}),self.job,self.draft)

    def test_groups_skills_without_changing_evidence(self):
        skills = ["Python","C++","SQL","Embeddings","RAG","MCP","Docker","Git",
                  "FastAPI","REST APIs","Writing"]
        _,pdf,checks=export(self.profile,self.job,dict(self.draft,skills=skills))
        text=PdfReader(BytesIO(pdf)).pages[0].extract_text()
        self.assertFalse(checks["issues"])
        self.assertIn("Programming: Python, C++, SQL",text)
        self.assertIn("AI and retrieval: Embeddings, RAG, MCP",text)
        self.assertTrue(all(value in text for value in skills))
