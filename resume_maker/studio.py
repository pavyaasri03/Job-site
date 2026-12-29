"""One isolated request per candidate. No global mutable profile or draft store."""
import base64
import os
from html import escape
from pathlib import Path
from threading import BoundedSemaphore
from . import profiles, reviews, writer
from .export import export

CAPACITY=BoundedSemaphore(3)
PAGE=Path(__file__).with_name("studio.html")


def page(standalone=False):
    brand=escape(os.getenv("STUDIO_BRAND","CareerOS")[:40] or "CareerOS")
    html=PAGE.read_text(encoding="utf-8-sig").replace("CareerOS",brand)
    if standalone:
        html=html.replace('<a class="back" href="/">← Dashboard</a>',"")
        html=html.replace("Reload workspace profile","Clear profile")
        html=html.replace("Private workspace","Local workspace")
    return html.encode()


def manual(raw,profile):
    draft=dict(summary=profiles.clean(raw["summary"],900),
               skills=profiles.items(raw["skills"],100,150))
    for group in ("experience","projects"):
        draft[group]=profiles.records(raw[group],group)
        for row in draft[group]:
            if not any(all(r[k]==v for k,v in row.items() if k!="bullets") for r in profile[group]):
                raise ValueError("Change employer, dates or project ownership in the profile before revising.")
    if not draft["experience"] and not draft["projects"]:
        raise ValueError("Keep at least one experience or project.")
    return draft


def evaluate(p,j,draft,analysis):
    word,pdf,checks=export(p,j,draft)
    review=reviews.review(p,j,draft,analysis,checks)
    result=dict(draft=draft,review=review,checks=checks)
    if checks["links"] and checks["text"] and checks["layout"]:
        result.update(docx=base64.b64encode(word).decode(),pdf=base64.b64encode(pdf).decode())
    return result


def value(run):
    report=run["review"]
    return (all(run["checks"][k] for k in ("text","layout","links")),
            -len(report["blockers"]),report["score"],-run["checks"]["pages"])


def changes(old,new):
    if not old:return ["Selected evidence and wrote a first draft."]
    names={"summary":"Rewrote the summary","skills":"Reordered skills",
           "experience":"Revised work evidence","projects":"Revised project selection or wording"}
    return [name for key,name in names.items() if old[key]!=new[key]] or ["No further supported edits found."]


def run(payload):
    p,j=profiles.validate(payload)
    a=reviews.analyze(p,j)
    manual_edit=payload.get("draft") is not None
    use_ai=payload.get("ai") is True and not manual_edit
    mode="Manual review" if manual_edit else "Local evidence writer"
    best=None
    passes=[]
    notes=[]
    model_feedback=[]
    used_model=False
    for index in range(1 if manual_edit else 3):
        feedback=best["review"] if best else None
        previous=best["draft"] if best else None
        source_mode=mode if manual_edit else "Local evidence writer"
        draft=manual(payload["draft"],p) if manual_edit else writer.compose(p,j,a,index,feedback)
        if use_ai:
            try:
                source=previous or draft
                edits=writer.rewrite(p,j,source,model_feedback)
                if edits!=source:
                    draft=edits
                    used_model=True
                    source_mode="Gemini-assisted draft"
                elif not best:
                    mode="Local writer · Gemini returned no usable edits"
            except (ValueError,TypeError,KeyError,IndexError,OSError,AttributeError):
                use_ai=False
                if not best:mode="Local writer · Gemini unavailable"
        if draft==previous:continue
        candidate=evaluate(p,j,draft,a)
        report=candidate["review"]
        if use_ai and not notes:
            try:
                notes=writer.critique(p,j,draft)
                model_feedback=notes+[{"name":"Local audit","findings":[row["label"] for row in report["breakdown"] if row["score"]<row["max"]]}]
            except (ValueError,TypeError,KeyError,IndexError,OSError,AttributeError):
                use_ai=False
                mode+=" · local reviewers only"
        better=not best or value(candidate)>value(best)
        passes.append(dict(score=report["score"],changes=changes(previous,draft),selected=False))
        if better:
            best=candidate
            mode=source_mode if source_mode.startswith("Gemini") or not mode.startswith("Local writer") else mode
            selected=len(passes)-1
        if report["score"]>=90 and not report["blockers"] and not report.get("omitted") and not (use_ai and notes and index==0):break
    passes[selected]["selected"]=True
    if notes:
        for note in notes:
            note["name"]+=" (initial draft)"
        best["review"]["reviewers"].extend(notes)
    if used_model:
        if not mode.startswith("Gemini"):mode="Gemini reviewed, local wording selected"
        best["review"]["blockers"].append("Check the AI wording against your evidence and run manual review.")
        best["review"]["decision"]="Hold"
        best.pop("docx",None)
        best.pop("pdf",None)
    best.update(analysis=a,passes=passes,mode=mode)
    return best


def serve(handler):
    import json
    if not CAPACITY.acquire(blocking=False):
        return handler.reply({"error":"The studio is busy. Retry shortly."},code=429)
    try:
        try:
            size=int(handler.headers.get("Content-Length","0"))
            if not 0<size<=250000:raise ValueError("Request too large or empty.")
            result=run(json.loads(handler.rfile.read(size)))
        except (TypeError,KeyError,AttributeError,ValueError,OverflowError,RecursionError) as e:
            msg=str(e) if type(e)==ValueError and len(str(e))<140 else "Check your profile and job fields."
            return handler.reply({"error":msg},code=400)
        except Exception:
            return handler.reply({"error":"Could not render the draft. Check for oversized or unsupported text."},code=422)
        return handler.reply(result)
    finally:
        CAPACITY.release()


def workspace(profile,contact,job):
    """Apply the same review to queued jobs without sending candidate data to AI."""
    from io import BytesIO
    from docx import Document
    result=run(dict(profile=profiles.owner(profile,contact), job=job))
    review=result["review"]
    if "docx" not in result or result["checks"]["issues"]:
        raise ValueError("Document verification failed. Open Studio to inspect the draft.")
    doc=base64.b64decode(result["docx"])
    lines=["STUDIO REVIEW · UNSENT",f"{job['title']} at {job['company']}",
           f"{review['decision']} · Internal quality {review['score']}/100 · target 90",
           "This score does not predict employer screening.",
           *review["blockers"],*review["fixes"],"", "REVIEW BREAKDOWN"]
    lines.extend(f"{row['label']} {row['score']}/{row['max']} · {row['feedback']}" for row in review["breakdown"])
    lines.extend(["","QUESTIONS",*review["questions"],"","RESUME TEXT"])
    lines.extend(p.text for p in Document(BytesIO(doc)).paragraphs)
    return doc,"\n".join(lines)
