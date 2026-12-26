import io
import unittest
from unittest.mock import patch
from docx import Document
from docx.oxml.ns import qn
import resume_links
import engine

CONTACT = "https://github.com/dev | https://dev.github.io | https://www.linkedin.com/in/dev"
JOB = dict(title="AI trainer", company="Example", reason="Test", jd="Python")

class Links(unittest.TestCase):
    def test_rewrites(self):
        with patch.dict(engine.PROFILE,contact=CONTACT):
            for order in (["E3","E1","E2"],["E1","E2","E3"]):
                content,_=engine.render(dict(JOB,order=order))
                d=Document(io.BytesIO(content))
                actual=[(h.text,h.address) for p in d.paragraphs for h in p.hyperlinks]
                self.assertEqual(actual,[("Portfolio","https://dev.github.io"),("GitHub","https://github.com/dev"),("LinkedIn","https://www.linkedin.com/in/dev")])

    def test_missing_or_swapped(self):
        with self.assertRaises(ValueError):
            resume_links.destinations(CONTACT.split(" | https://www.")[0])
        d=Document()
        resume_links.add_contact(d,CONTACT)
        a,b,_=d.element.xpath("//w:hyperlink")
        a.set(qn("r:id"),b.get(qn("r:id")))
        out=io.BytesIO()
        d.save(out)
        with self.assertRaises(ValueError):
            resume_links.verify(out.getvalue(),CONTACT)

