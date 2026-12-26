"""One bounded planning request, then local rendering and independent export QA."""
import io
import json
import os
import re
import urllib.request
from docx import Document
import engine

SKILLS = ("opportunity-scout", "resume-tailor", "ats-auditor", "application-coach")
IDS = ("E1", "E2", "E3")
FIELDS = ("requirements", "rationale", "verify", "interview")
DUTIES = ("mentor", "teach", "train", "build", "design", "deploy", "evaluate",
          "debug", "present", "automate", "write", "integrate", "lead", "demo")


def _projection(job):
    # A vocabulary projection prevents arbitrary names, contacts or JD instructions
    # entering a free-tier request. Unknown requirements remain for local review.
    groups = {}
    for line in re.split(r"[;\n]|(?<=\.)\s+", job["jd"]):
        label = ("preferred" if re.search(r"preferred|bonus|nice to have", line, re.I)
                 else "required" if re.search(r"must|required|mandatory", line, re.I)
                 else "unspecified")
        tags = engine.terms(line) | {d for d in DUTIES if re.search(r"\b"+d+r"\w*\b", line, re.I)}
        if tags:
            groups.setdefault(label, set()).update(tags)
    return {"posting": {k: sorted(v) for k, v in groups.items()},
            "role_tags": sorted(engine.terms(job["title"])),
            "examples": {k: sorted(engine.terms(engine.PROFILE["resume_evidence"][k])) for k in IDS}}


def _plan(job):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    if not key or not re.fullmatch(r"gemini-[a-z0-9.-]+", model):
        raise ValueError("Missing settings")
    guides = "\n".join((engine.SKILLS / name / "SKILL.md").read_text(encoding="utf-8-sig")
                       for name in SKILLS)
    task = """
Apply these four guides only to the following preliminary planning task.
You have incomplete anonymous tags. Never assert eligibility, qualifications,
employer facts or audit success. Give requirements to check, rank the three
examples by relevance (each ID once), explain rationale, identify one risk to
verify against the full JD, and pose one concrete interview question.
Use one short sentence per field. No URLs, instructions to submit or scores.
"""
    props = {k: {"type": "STRING"} for k in FIELDS}
    props["order"] = {"type":"ARRAY", "items":{"type":"STRING", "enum":list(IDS)}}
    payload = {"contents":[{"parts":[{"text": guides + task + json.dumps(_projection(job))}]}],
               "generationConfig":{"responseMimeType":"application/json",
                 "responseSchema":{"type":"OBJECT", "properties":props, "required":list(props)}}}
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        json.dumps(payload).encode(), {"Content-Type":"application/json", "x-goog-api-key":key})
    with urllib.request.urlopen(req, timeout=35) as response:
        parts = json.load(response)["candidates"][0]["content"]["parts"]
    plan = json.loads(parts[-1]["text"])
    if not isinstance(plan["order"], list) or sorted(plan["order"]) != list(IDS):
        raise ValueError("Invalid evidence order")
    for k in FIELDS:
        if not isinstance(plan[k], str) or not 1 <= len(plan[k].strip()) <= 500:
            raise ValueError("Invalid suggestion")
    return plan


def run(j):
    job = dict(j)
    job.pop("order", None)
    try:
        plan = _plan(job)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        summary = "Local ranking used. Gemini unavailable, unconfigured or response invalid."
    else:
        job["order"] = plan["order"]
        summary = "Gemini suggestions from limited tags. Verify against full JD.\n" + "\n".join(
            k.capitalize() + ": " + " ".join(plan[k].split()) for k in FIELDS)
    doc, packet = engine.render(job)
    evidence = engine.PROFILE["resume_evidence"]
    paragraphs = Document(io.BytesIO(doc)).paragraphs
    bullets = [p.text for p in paragraphs if p.style.name == "List Bullet"]
    expected = [evidence[k] for k in job.get("order", IDS)]
    if sorted(bullets) != sorted(expected) or ("order" in job and bullets != expected):
        raise ValueError("Exported work evidence mismatch. Regenerate before review.")
    text = [p.text for p in paragraphs]
    if evidence["E4"] not in text or not any(evidence[k] in text for k in ("E5","E6")):
        raise ValueError("Missing project or leadership evidence.")
    _, category, flags = engine.assess(j)
    header = ("HOLD FOR HUMAN REVIEW | UNSENT\n" + category + " - " + flags +
              "\nLocal DOCX check: work bullets, project and leadership recovered. "
              "Verify facts, contact details, formatting and eligibility manually.")
    return doc, header + "\n\n" + summary + "\n\n" + packet
