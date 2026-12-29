"""Local evidence-based screening. Diagnostics only, never a hiring probability.

The writer cannot grant itself points. Reviewers read the posting, the approved
profile and the proposed document, with separate file checks from the exporter.
"""
from collections import Counter
import re

from .editorial import ALIASES, OTHER

VOCAB = tuple(dict.fromkeys([*ALIASES, *OTHER, *(
    "Python|SQL|JavaScript|TypeScript|Django|FastAPI|PostgreSQL|Docker|CI/CD|Git|"
    "HTML|CSS|LLM|API testing|documentation|debugging|monitoring|observability|"
    "AI evaluation|prompt engineering|responsible AI|Gemini|AI guardrails|"
    "Cypress|Playwright|web scraping|speech synthesis|FFmpeg|automation|"
    "Moodle|training delivery|lesson planning|curriculum design|mentoring|"
    "product strategy|market research|stakeholder management|product management|"
    "competitive analysis|business analysis|copywriting|email marketing|Google Analytics|"
    "content strategy|social media|Figma|user research|budgeting|forecasting|"
    "bookkeeping|financial modeling|financial reporting|accounting|auditing|"
    "inventory management|patient care|quality assurance|project coordination"
).split("|")]))
SOFT = re.compile(r"\b(preferred|nice to have|desirable|bonus|a plus|optional|advantage)\b", re.I)
HARD = re.compile(r"\b(must|required|requires?|mandatory|essential|minimum|proficiency|qualifications?)\b", re.I)
TASK = re.compile(r"\b(build|design|develop|deliver|implement|test|integrate|write|teach|support|"
                  r"coordinate|collaborate|evaluate|maintain|own|manage|lead|mentor|prepare|"
                  r"analy[sz]e|audit|present|review|improve|run|drive|assist|create|assess|"
                  r"participate|execute|conduct|identify|plan|validate|handle|provide)\b", re.I)
METRIC = re.compile(r"(?<![\w.])(?:[\u20b9$\u20ac\u00a3])?\d+(?:[,.]\d+)*(?:\s*(?:-|[\u2013\u2014])\s*\d+)?(?:[%+\u00d7]|x\b)?(?!\w|\.\d)", re.I)
DEGREES = {
    "BTech":r"\bb\.?\s*tech\b|\bbachelor(?:'s)? of technology\b",
    "MTech":r"\bm\.?\s*tech\b|\bmaster(?:'s)? of technology\b",
    "BCA":r"\bbca\b|\bbachelor(?:'s)? of computer applications\b",
    "MCA":r"\bmca\b|\bmaster(?:'s)? of computer applications\b",
    "MBA":r"\bmba\b|\bmaster(?:'s)? of business administration\b",
    "PhD":r"\bph\.?d\b|\bdoctorate\b",
    "BSc":r"\bb\.?\s*sc\b|\bbachelor(?:'s)? of science\b",
    "MSc":r"\bm\.?\s*sc\b|\bmaster(?:'s)? of science\b",
}
STOP = set(("from into with this that your their our work team ability experience using working "
            "knowledge strong skills well role required must responsibilities candidate candidates "
            "should good needs what have projects including years months development through about "
            "application applications product products position looking based company tools highly "
            "business basic solutions technical engineer developer professional preferred systems "
            "design software successful able industry requirements learning related under people "
            "built skilled understanding familiar different specific such full time need deliver "
            "ensure supporting support across other hands").split())


def norm(text):
    return re.sub(r"[\s–—-]+", " ", str(text).casefold()).strip()


def words(text):
    return {w for w in re.findall(r"[^\W\d_]{4,}", norm(text)) if w not in STOP}


def pattern(term):
    alternatives = [norm(term), *(norm(k) for k in ALIASES.get(term, []))]
    return re.compile(r"(?<![\w+#])(?:" + "|".join(map(re.escape, alternatives)) + r")(?![\w+#])")


def contains(text, term):
    return bool(pattern(term).search(text))


def entries(draft):
    """Keep project ownership and claim locations intact."""
    for group in ("experience", "projects"):
        for index, item in enumerate(draft.get(group, []), 1):
            yield group, index, item


def proof_lines(draft):
    lines = {}
    for group, index, item in entries(draft):
        for n, text in enumerate(item["bullets"], 1):
            lines[f"{group}.{index}.{n}"] = text
        if group == "projects" and item.get("stack"):
            lines[f"projects.{index}.stack"] = item["stack"]
    return lines


def description_segments(jd):
    headings = (r"(?:preferred qualifications|nice to have|requirements|qualifications|"
                r"what we are looking for|what are we looking for|must have|what would you do|"
                r"key responsibilities|roles and responsibilities|responsibilities|duties)")
    jd = re.sub(r"\b(" + headings + r")\s*[:?]\s*", r"\n\1:\n", jd, flags=re.I)
    jd = re.sub(r"\bAbout (?:Us|the company|our company)\b", "\nAbout us:\n", jd, flags=re.I)
    mode = "core"
    for chunk in re.split(r"[\n•●;]+|(?<=[.!?])\s+", jd):
        chunk = chunk.strip(" \t*-–")
        if chunk=="About us:":
            mode = "core"
        elif re.fullmatch(headings + ":?", chunk, re.I):
            mode = "preferred" if SOFT.search(chunk) else "required" if HARD.search(chunk) or re.match("must|requirements",chunk,re.I) else "core"
        elif re.match(r"^(?:our \S+ people|we embrace|our mission|visit (?:us|our)|about us|"
                      r"equal (?:opportunity|employment)|we offer|we believe|we are a |"
                      r"we celebrate|benefits|our values|we welcome|company overview)\b",chunk,re.I):
            continue
        elif len(chunk) >= 2 and not re.search(r"\b(ignore previous|system prompt|equal opportunity|apply now)\b",chunk,re.I):
            priority = "preferred" if SOFT.search(chunk) else "required" if HARD.search(chunk) else mode
            yield chunk[:650], priority


def eligibility(profile, jd):
    reasons, criteria = [], []
    months = profile.get("months")
    education = " ".join(profile.get("education", []))
    for sentence, priority in description_segments(jd):
        if priority == "preferred":
            continue
        for m in re.finditer(r"\b(\d{1,2})(?:\s*(?:to|[-–])\s*\d+)?\+?\s*(years?|yrs?|months?)\b",sentence,re.I):
            context = sentence[max(0,m.start()-40):m.end()+45]
            if not re.search(r"\b(experience|minimum|at least|must have|working|hands.on|years? of|years? in)\b", context,re.I):
                continue
            minimum = int(m[1]) * (1 if m[2].lower().startswith("month") else 12)
            if re.search(r"\b(up to|maximum|less than)\s*$",sentence[:m.start()],re.I):
                continue
            criteria.append(f"{minimum} months of experience")
            if months is None or months < minimum:
                stated = f"{months} months recorded" if months is not None else "no duration recorded"
                reasons.append(f"Experience threshold is {minimum} months, {stated}. Verify flexibility.")
        degrees = [label for label, rx in DEGREES.items() if re.search(rx, sentence,re.I)]
        if degrees:
            criteria.append("Degree options include " + ", ".join(degrees))
            if not any(re.search(DEGREES[k], education,re.I) for k in degrees):
                reasons.append("Check degree equivalence for " + ", ".join(degrees) + ". No exact title found.")
        if HARD.search(sentence) and re.search(r"\b(licen[cs]e|clearance|visa|work authorization|certification)\b",sentence,re.I):
            reasons.append("Verify this credential or authorization before applying — " + sentence[:150])
    return {"status":"review" if reasons else "no_explicit_gap", "reasons":list(dict.fromkeys(reasons)),
            "criteria":list(dict.fromkeys(criteria))}


def _labels(profile):
    labels = list(VOCAB)
    known = {norm(label) for label in labels}
    for skill in profile["skills"]:
        label = skill.strip()
        if label and norm(label) not in known and not any(norm(label) in map(norm, vals) for vals in ALIASES.values()):
            labels.append(label)
            known.add(norm(label))
    return labels


def term_groups(text, terms):
    """Keep 'Python or Java' as a single opportunity to demonstrate the skill."""
    spans = [(m.start(), m.end(), k) for k in terms for m in [pattern(k).search(text)] if m]
    spans.sort(key=lambda x: (x[0], -x[1]))
    result, last = [], -1
    for start, end, label in spans:
        if start < last:
            continue
        if result and re.fullmatch(r"\s*(?:or|and/or|/)\s*", text[last:start]):
            result[-1].append(label)
        else:
            result.append([label])
        last = end
    return result


def analyze(profile, job):
    """Identify employer priorities first, then attach evidence without creating skills."""
    jd = job["jd"]
    source = norm(" | ".join([*profile["skills"],*profile.get("highlights",[]),*proof_lines(profile).values()]))
    body = norm(jd)
    labels = [label for label in _labels(profile) if contains(body,label)]
    title_words = words(job["title"])
    requirements, seen = [], set()
    for text, priority in description_segments(jd):
        normalized = norm(text)
        if normalized in seen:
            continue
        seen.add(normalized)
        groups = term_groups(normalized,labels)
        terms = [label for group in groups for label in group]
        duty = bool(TASK.search(text))
        if not terms and not duty and priority=="core" and not title_words.intersection(words(text)):
            continue
        rank = (4 if duty else 0) + {"core":1,"required":3,"preferred":-2}[priority]
        rank += min(len(terms),3) + min(2,len(title_words.intersection(words(text))))
        matches = [t for t in terms if contains(source,t)]
        missing = [" or ".join(g) for g in groups if not set(g).intersection(matches)]
        requirements.append(dict(text=text, priority=priority, terms=terms, groups=groups,
                                 matched=matches, missing=missing, rank=rank, duty=duty))
    requirements.sort(key=lambda row:-row["rank"])
    # Avoid pricing in the same term twice for a long or repetitive listing.
    unique = {}
    for row in sorted(requirements,key=lambda row:row["priority"]=="preferred"):
        for group in row["groups"]:
            key = tuple(sorted(group))
            if key in unique:
                continue
            unique[key]=row["priority"]
    matched = list(dict.fromkeys(t for row in requirements for t in row["matched"]))
    missing = list(dict.fromkeys(t for row in requirements for t in row["missing"] if t not in matched))
    priorities = [row["text"][:220] for row in requirements[:5]]
    eligibility_result = eligibility(profile,jd)
    if len(jd.strip()) < 100 or not requirements:
        eligibility_result["reasons"].append("The posting may be incomplete. Verify the full role requirements.")
        eligibility_result["status"]="review"
    return dict(priorities=priorities, eligibility=eligibility_result, matched=matched,
                missing=missing, requirements=requirements,
                groups=[{"terms":list(group),"priority":priority} for group,priority in unique.items()])


def _amounts(text):
    return {norm(m) for m in METRIC.findall(text)}


def _identity(group, item):
    keys = ("title","company","dates") if group=="experience" else ("name","personal")
    return tuple(item.get(k, False) for k in keys)


def _validate(profile, draft):
    """Catch reassigned achievements and invented numbers, even in fluent prose.

    This is a conservative lexical check. Novel wording stays visible for review,
    and no attribution is inferred solely from matching a job description.
    """
    blockers, trace, supported = [], {}, {}
    approved = proof_lines(profile)
    pool = norm(" | ".join([*approved.values(),*profile["skills"],*profile.get("highlights",[]),profile.get("headline","")]))
    unknown = [s for s in draft["skills"] if not contains(pool,s)]
    if unknown:
        blockers.append("Unverified skills — " + ", ".join(unknown))
    summary = draft["summary"]
    allowed = _amounts(" | ".join([*approved.values(),*profile.get("highlights",[])]))
    if isinstance(profile.get("months"), (float,int)):
        allowed.add(str(profile["months"]))
    extra = _amounts(summary) - allowed
    if extra:
        blockers.append("Check new figures in the summary — " + ", ".join(sorted(extra)))
    novel_claim=words(summary)-words(pool)-{"created","developed","implemented","experienced","proficient","specializing","delivered","verified","engineer","developer","candidate","background","hands","focused","alongside","prior","expertise","proven","practical","expert","skilled","skilling","seasoned"}
    if novel_claim:
        blockers.append("Review summary wording outside the evidence record ? "+_brief(sorted(novel_claim))+".")
    novel = [t for t in VOCAB if contains(norm(summary), t) and not contains(pool,t)]
    if novel:
        blockers.append("Confirm summary claims — " + ", ".join(novel))
    for group, i, item in entries(draft):
        sources = [(index, entry) for index,entry in enumerate(profile[group],1)
                   if _identity(group,entry)==_identity(group,item)]
        if not sources:
            for n,_ in enumerate(item["bullets"],1):
                trace[f"{group}.{i}.{n}"]=[]
            blockers.append(f"Restore verified identity, dates or ownership for {group} entry {i}.")
            continue
        if group=="projects" and not any(item.get("stack")==src.get("stack") for _,src in sources):
            blockers.append(f"Confirm tools in project {i} against its own source.")
        for n, line in enumerate(item["bullets"],1):
            location=f"{group}.{i}.{n}"
            line_terms=words(line)
            matches=[]
            for index, src in sources:
                for j, evidence in enumerate(src["bullets"],1):
                    if not _amounts(line).issubset(_amounts(evidence)):
                        continue
                    if norm(line) in norm(evidence) or (
                        len(line_terms)>=3 and line_terms.issubset(words(evidence)) and
                        not any(contains(norm(line),t) and not contains(norm(evidence),t) for t in VOCAB)
                    ):
                        matches.append(f"{group}.{index}.{j}")
            trace[location]=matches
            if matches:
                supported[location]=line
            else:
                blockers.append(f"Verify {location} against the original entry or restore its wording.")
    # A summary can contain actual work quoted from the profile. The
    # candidate headline and isolated skill lists are never treated as proof.
    for location,line in approved.items():
        if location.endswith(".stack"):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+",line):
            if len(sentence.split())>=6 and norm(sentence) in norm(summary):
                supported["summary."+location]=sentence
                trace["summary."+location]=[location]
    for i,highlight in enumerate(profile.get("highlights",[]),1):
        if len(highlight.split())>=5 and norm(highlight) in norm(summary):
            supported[f"summary.highlights.{i}"]=highlight
            trace[f"summary.highlights.{i}"]=[f"highlights.{i}"]
    return blockers, trace, supported


def _matrix(groups, draft, verified, supported):
    matrix=[]
    for group in groups:
        label=" or ".join(group["terms"])
        locations=[key for key,value in supported.items()
                   if any(contains(norm(value),t) for t in group["terms"])]
        listed = any(t in verified and contains(norm(" | ".join(draft["skills"])),t) for t in group["terms"])
        credit = 1 if locations else 0.5 if listed else 0
        matrix.append(dict(requirement=label,priority=group["priority"],locations=locations,credit=credit))
    return matrix


def _coverage(rows):
    return sum(r["credit"] for r in rows)/len(rows) if rows else 0


def _readable(text):
    return 5<=len(text.split())<=35 and not re.match(
        r"^(?:responsible for|tasked with|worked on|helped with)\b",text,re.I)


def concepts(line):
    # Common equivalents help compare duty statements to past-tense evidence.
    tokens=words(line)
    for key,rx in {
        "verification":r"\b(?:validat\w+|test\w*|checks?|verif\w+)\b",
        "integration":r"\bintegrat\w+\b",
        "structured":r"\b(?:schema|structured outputs?)\b",
        "responses":r"\b(?:answers?|responses?|outputs?)\b",
        "models":r"\b(?:llms?|language models?)\b",
        "reliability":r"\b(?:defects?|errors?|debugging|retries|faults?)\b",
        "reporting":r"\b(?:dashboards?|reports?|reporting)\b",
        "assessment":r"\b(?:assessment\w*|quizzes|quiz|grading|evaluat\w+)\b",
        "students":r"\b(?:learners?|students?)\b",
        "instruction":r"\b(?:teach\w*|taught|instruct\w*|trained|training|workshops?)\b",
    }.items():
        if re.search(rx,norm(line)):tokens.add(key)
    return tokens


def _task_results(requirements,supported):
    tasks = [r for r in requirements if r["duty"] and r["priority"]!="preferred"][:6]
    results=[]
    for task in tasks:
        target=concepts(task["text"])
        if not target and not task["terms"]:
            continue
        credit=0
        locations=[]
        for loc,claim in supported.items():
            hits=concepts(claim).intersection(target)
            terms=[t for t in task["terms"] if contains(norm(claim),t)]
            # Shared vocabulary can indicate transferable experience but is
            # insufficient for a complete match to a compound responsibility.
            strength=1 if len(hits)>=3 or (len(terms)>=2 and hits) else .5 if terms or len(hits)>=2 or "verification" in hits else 0
            if strength:
                locations.append(loc)
                credit=max(credit,strength)
        results.append(dict(requirement=task["text"][:160],locations=locations,credit=credit))
    return results


def _brief(items,limit=4):
    return ", ".join(items[:limit]) + (f" and {len(items)-limit} more" if len(items)>limit else "")


def _critical_questions(profile, draft, missing, unproven):
    questions=[]
    if missing:
        questions.append(f"Which real example, if any, demonstrates {missing[0]}? Leave it out until confirmed.")
    if unproven:
        questions.append(f"Where did you use {unproven[0]}, and what output did you verify?")
    if draft.get("experience"):
        questions.append("For your lead role, what changed for users and how did you measure it?")
    return questions



def review(profile, job, draft, analysis, checks):
    """Score the draft against evidence and file checks, then apply independent gates.

    'score' measures this rubric only. Display it alongside eligibility and blockers,
    even if a streamlined example passes the 90-point internal target.
    """
    # Rebuild requirements independently of writer-provided claims or scores.
    a=analyze(profile,job)
    blockers,trace,supported=_validate(profile,draft)
    matrix=_matrix(a["groups"],draft,a["matched"],supported)
    duties=_task_results(a["requirements"],supported)
    main=[r for r in matrix if r["priority"]!="preferred"]
    preferred=[r for r in matrix if r["priority"]=="preferred"]
    unproven=[r["requirement"] for r in matrix if r["credit"]==.5]
    omitted=[r["requirement"] for r in matrix if not r["credit"] and
             set(r["requirement"].split(" or ")).intersection(a["matched"])]
    mandatory=[r["requirement"] for r in main if r["priority"]=="required" and not r["credit"]]
    visible=list(dict.fromkeys(supported.values()))
    skill_terms=norm(" | ".join(draft["skills"]))
    failures=list(checks.get("issues",[]))
    for key, message in [("text","Recheck extracted text against the submitted files."),
                         ("links","Recheck all exported links against the profile."),
                         ("layout","Review the rendered layout and reading order.")]:
        if not checks.get(key):
            failures.append(message)
    blockers.extend(failures)
    if mandatory:
        blockers.append("Check explicit requirements without supporting evidence — "+_brief(mandatory))
    blockers+=a["eligibility"]["reasons"]
    if profile.get("experience") and not draft["experience"]:
        blockers.append("Review the omitted employment history before export.")
    if not visible:
        blockers.append("Restore at least one verified accomplishment before export.")
    summary=draft["summary"].strip()
    if not draft["skills"]:
        blockers.append("Add at least one verified skill before export.")
    if not summary:
        blockers.append("Add a professional summary based on verified evidence.")
    if not profile.get("email"):
        blockers.append("Confirm the candidate's contact email.")
    content=" ".join(visible)
    line_count=len(visible)
    clean_count=sum(_readable(line) for line in visible)
    direct=sum(r["credit"]==1 for r in matrix)
    metrics=[loc for loc,line in supported.items() if _amounts(line)]
    outcomes=[loc for loc,line in supported.items() if re.search(
        r"\b(reduced|cut|saved|grew|increased|decreased|improved|faster|prevented|eliminated|"
        r"enabled|shortened|detected|identified|corrected|resolved|recovered|restored|replaced|prevent|resume|preventing|correct)\b",line,re.I)]
    summary_terms=[t for t in a["matched"] if contains(norm(summary),t)]
    verified_summary_words=words(content).intersection(words(summary))
    first=next((line for k,line in supported.items() if not k.startswith("summary.")), "")
    role_match=bool(words(profile.get("headline","")).intersection(words(summary)) or
                    words(job["title"]).intersection(words(summary)) or summary_terms)
    skill_hits=[term for term in a["matched"] if contains(skill_terms,term)]
    staged=[r for r in matrix if r["credit"]]
    jobs=draft["experience"]
    projects=draft["projects"]
    project_claims=[text for k,text in supported.items() if k.startswith("projects.")]
    work_claims=[text for k,text in supported.items() if k.startswith("experience.")]
    def aligned(text):
        return bool(any(contains(norm(text),t) for t in a["matched"]) or
                    any(len(concepts(text)&concepts(s))>=2 for s in a["priorities"]))
    def evidence_quality(lines):
        if not lines:
            return 0
        return (sum(_readable(line) for line in lines)/len(lines)*.4+
                sum(aligned(line) for line in lines)/len(lines)*.4+
                .2*bool(aligned(lines[0])))
    evidence_ratio=len(supported)/max(len(trace),1)
    breakdown=[]
    def dimension(label,maximum,score,feedback):
        breakdown.append(dict(label=label,max=maximum,score=max(0,min(maximum,round(score))),feedback=feedback))

    coverage=[]
    if main:
        coverage.append(_coverage(main))
    if duties:
        coverage.append(_coverage(duties))
    duty_hits=sum(bool(d["credit"]) for d in duties)
    dimension("JD and responsibility alignment",20,20*sum(coverage)/max(1,len(coverage)),
              f"{duty_hits}/{len(duties)} detected duties have related evidence. "
              f"{sum(bool(r['credit']) for r in main)}/{len(main)} core skill groups appear.")
    dimension("Professional summary",10,
              2*role_match+2*(20<=len(summary.split())<=65)+2*bool(summary_terms)
              +2*(len(verified_summary_words)>=2)+2*bool(_amounts(summary) & _amounts(content)),
              f"{len(summary.split())} words. "+("Role terms include "+_brief(summary_terms)+"."
              if summary_terms else "Name the most relevant verified capability in the opening."))
    # Skills alone receive partial credit. Distinct alternative groups count once.
    dimension("Technical relevance",15,10*_coverage(main or preferred)
              +5*len(skill_hits)/max(1,len(a["matched"])),
              f"{direct}/{len(matrix)} groups demonstrated in bullets. "
              +("Listed only — "+_brief(unproven)+"." if unproven else "Check examples against the original work."))
    employment_lines=work_claims if profile.get("experience") else project_claims
    dates=bool(jobs and all(row.get("dates") for row in jobs))
    dimension("Work experience and ownership",20,16*evidence_quality(employment_lines)*evidence_ratio
              +4*(dates or (not profile.get("experience") and bool(project_claims))),
              f"{len(work_claims)} employment bullets traced to their original role."
              if profile.get("experience") else "Assessed ownership through completed projects for this profile.")
    dimension("Business impact",10,4*min(1,len(metrics)/2)+4*min(1,len(outcomes)/2)
              +2*bool(set(metrics)&set(outcomes)),
              f"{len(metrics)} bullets quantify scope. {len(outcomes)} describe a change or result. Check causality manually.")
    if profile.get("projects"):
        project_score=10*evidence_quality(project_claims)
        project_note=f"{sum(aligned(x) for x in project_claims)}/{len(project_claims)} project bullets reflect detected priorities."
    else:
        project_score=10*evidence_quality(work_claims)
        project_note="No separate projects supplied. Assessed relevant deliverables in employment."
    dimension("Project relevance",10,project_score,project_note)
    dimension("ATS readability",10,5*bool(checks.get("text"))+3*bool(checks.get("layout"))+2*bool(checks.get("links")),
              " ".join(failures) or "Extracted text, link targets and basic layout passed the export checks.")
    duplicate=any(n>1 for n in Counter(norm(x) for x in visible).values())
    punctuation=bool(re.search(r"\s+[,.!?]|[!?]{2,}|\b(\w+)\s+\1\b",summary+" "+content,re.I))
    dimension("Grammar and presentation",5,
              2*clean_count/max(1,line_count)+int(not duplicate)+int(not punctuation)+int(0<checks.get("pages",0)<=2),
              f"{clean_count}/{line_count} concise evidence bullets. {checks.get('pages',0)} PDF pages. "
              "Basic language checks only. Proofread final wording.")
    fixes=[]
    if omitted:
        fixes.append("Recover supported terms that are absent — "+_brief(omitted)+".")
    if unproven:
        fixes.append("Demonstrate "+_brief(unproven,2)+" in a verified work or project example, or narrow the skills list.")
    if not role_match or not summary_terms or len(summary.split())>65:
        fixes.append("Lead the summary with the candidate's actual role and the strongest relevant achievement.")
    if not aligned(first):
        fixes.append("Move the most relevant verified accomplishment to the top of the first role.")
    if not outcomes or not metrics:
        fixes.append("Confirm an outcome, baseline or user count for the first achievement. Never estimate one.")
    if duplicate or punctuation or clean_count<line_count:
        fixes.append("Remove repeated phrases and split long or passive bullets into clear actions.")
    if jobs and not dates:
        blockers.append("Confirm missing employment dates before sending.")
    if checks.get("pages",0)>2:
        fixes.append("Condense less relevant examples and preview the page breaks.")
    if not coverage:
        blockers.append("Unable to establish reliable job criteria. Review the posting manually.")
    questions=_critical_questions(profile,draft,a["missing"],unproven)
    score=sum(row["score"] for row in breakdown)
    if score<90 and not fixes:
        fixes.append("Review the lowest scoring dimension against the employer's posting before adding any evidence.")
    blockers=list(dict.fromkeys(blockers))
    decision="Hold" if blockers else "Revise" if score<90 or omitted else "Ready for review"
    reviewers=[]
    def reviewer(name,*findings):
        reviewers.append({"name":name,"findings":[f for f in findings if f]})
    reviewer("JD intelligence",f"{len(main)} core and {len(preferred)} preferred skill groups detected.",
             *a["eligibility"]["reasons"])
    reviewer("Hiring manager",*(a["priorities"][:2] or ["Read the full job posting before ranking priorities."]))
    reviewer("Evidence analyst",f"{line_count}/{len(trace)} claims traced to their source entry.",
             "Missing or unconfirmed — "+_brief(a["missing"])+"." if a["missing"] else "Review requirement alternatives manually.")
    reviewer("Technical reviewer",breakdown[2]["feedback"],breakdown[5]["feedback"])
    reviewer("Senior HR reviewer",breakdown[1]["feedback"],breakdown[3]["feedback"],breakdown[4]["feedback"])
    reviewer("ATS auditor",breakdown[6]["feedback"],breakdown[7]["feedback"])
    reviewer("Critical reviewer",decision+". Internal diagnostic only. No employer score or hiring prediction.",
             *(blockers or fixes or questions)[:3])
    return dict(score=score,decision=decision,breakdown=breakdown,reviewers=reviewers,
                blockers=blockers,fixes=fixes,questions=questions,eligibility=a["eligibility"],
                requirements=matrix,duties=duties,trace=trace,omitted=omitted,unproven=unproven,
                preferred={"total":len(preferred),"covered":sum(bool(r["credit"]) for r in preferred)})
