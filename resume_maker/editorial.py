"""Select approved statements. A job can influence ranking, never supply candidate copy."""
import re
import io
from docx import Document

SIGNALS={
    "voice":"speech|voice ai|audio|speech recognition|dubbing|tts|conversational ai",
    "education":"trainer|instructor|teaching|training content|curriculum|educator|faculty|teaching assistant|institute trainer",
    "communication":"soft skill|soft skills|communication trainer|personality development",
    "data":"database|data integrity|relational|schema|mongodb|migration|normalization",
    "web":"full stack|fullstack|react|frontend|front end|typescript|next.js|javascript|web development",
    "strategy":"market research|growth|marketing|seo|strategy|founder|partnerships",
    "analytics":"analyst|analytics|model evaluation|scoring|sentiment|data analysis",
    "automation":"automation|agentic|workflows|workflow|integrate|ai agents|agents|ai agent|orchestration",
    "ai":"ai|artificial intelligence|ml|generative ai|genai|machine learning|rag|retrieval|llm|nlp",
    "backend":"backend|fastapi|api|apis|python|docker|microservices|rest"
}
OTHER="CrewAI|Semantic Kernel|AutoGen|FAISS|ChromaDB|Pinecone|pgvector|Pytest|JSON|tool calling|Flask|Vue.js|object relational mapping|Zoho|.NET|C#|Robotics|Excel VBA|PowerPoint|M.Tech|Java|Go|C++|C#|AWS|Azure|Kubernetes|GCP|PyTorch|TensorFlow|LangChain|LangGraph|Pandas|NumPy|Scikit-learn|Tableau|Power BI|Excel|Spark|Kafka|Redis|Angular|Salesforce|SAP|AutoCAD|SolidWorks|CAD|PLM|Blender|Java Spring|DSA|data structures|computer vision|networking|network security|deep learning|neural networks|teaching experience|public speaking|project management|instructional design|Microsoft Certified Trainer|CRM|RPA|SIP|SIP trunking|Selenium|n8n|Make.com|Zapier|Linux|PHP|machine learning|hybrid retrieval|structured logging|data preprocessing|regression tests|GitLab|Snowflake".split("|")
ALIASES={"React":["react.js","reactjs"],"Node.js":["nodejs"],"Next.js":["nextjs"],"RAG":["retrieval augmented generation"],"REST APIs":["rest api","restful api","restful apis"],"RBAC":["role based access control"],"LLM orchestration":["llm orchestration"],"Generative AI":["genai"],"OOP":["object oriented programming"],"SEO":["search engine optimization"],"PostgreSQL":["postgres"]}

ALIASES.update({"CI/CD":["ci cd"],"MCP":["model context protocol"],"unit testing":["unit tests","unit test"],
                "vector databases":["vector database","vector db"],"agentic workflows":["agentic ai"],
                "embeddings":["embedding"],"document chunking":["chunking"],"LLM orchestration":["orchestration"]})


def relevant(item, name, text):
    return name in item.get("roles", []) or any(has(text, w) for w in item.get("signals", []))


def enrich_work(work, bank, name, text):
    """Only verified employment achievements can replace lower-priority bullets."""
    candidates=[]
    for key, item in bank.get("achievements", {}).items():
        if item.get("scope")!="employment" or item.get("status")!="verified":
            continue
        if relevant(item,name,text):
            candidates.append((key,item["bullet"]))
    return work[:1]+candidates[:2]+work[1:4-len(candidates[:2])]


def normalize(t):
    return re.sub(r"[\s–—-]+"," ",t.casefold())

def has(text,word):
    return any(re.search(r"(?<![\w+#])"+re.escape(normalize(key))+r"(?![\w+#])",text) for key in [word]+ALIASES.get(word,[]))

def lens(j):
    title=normalize(j["title"])
    body=normalize(j["jd"])
    if re.search(r"professor|instructor|faculty|tutor|trainer",title) and re.search(r"\b(ai|ml|machine learning)\b",title):return "mltraining"
    if re.search(r"professor|tutor|technical content",title):return "education"
    if "seo content" in title:return "strategy"
    if "mern" in title:return "web"
    if "analytics" in title:return "analytics"
    if "java/go" in title:return "systems"
    if re.search(r"trainer|instructor|faculty",title) and re.search(r"\b(ai|ml|machine learning)\b",title):return "mltraining"
    if "agentic ai" in body and "integration" in body:return "integration"
    if re.search(r"soft skills?|communication trainer",title):return "communication"
    if re.search(r"trainer|instructor|faculty|educator|teacher|curriculum",title):
        return "strategy" if "marketing" in title else "education"
    if re.search(r"full stack|fullstack|frontend|front end",title):return "web"
    if "founder" in title or "market research" in title:return "strategy"
    if "voice ai" in body or "speech recognition" in body:return "voice"
    if "automation" in title:return "automation"
    if "analyst" in title:return "analytics"
    if "database" in title:return "data"
    scores={k:sum(7*bool(has(title,w))+bool(has(body,w)) for w in words.split("|")) for k,words in SIGNALS.items()}
    return max(scores,key=scores.get) if any(scores.values()) else "backend"

def responsibility(jd):
    """Recognize duties independently of the employer's advertised title."""
    text=normalize(jd)
    rules=[
        ("instruction",r"deliver (?:comprehensive |technical |hands on )?training|teach students|conduct (?:training|classes)|develop curriculum"),
        ("frontend",r"reactjs|next\.js|react\.js|react js"),
        ("testing",r"testing and debugging|unit tests?|regression testing|test cases"),
        ("services",r"integrate third party|integrate apis|third party services|external systems"),
        ("database",r"relational mapping|database structures|working with databases|sql queries|database design"),
    ]
    return next((key for key,pattern in rules if re.search(pattern,text)),None)


def refine(j,p,plan):
    b=p["resume_bank"]
    name=lens(j)
    duty=responsibility(j["jd"]) if name in ("web","backend","systems","data") else None
    if duty=="instruction":name="education"
    heading,summary,lead=b["editorial"][name]
    # Variants describe verified work, never the duties of the prospective job.
    if duty in ("testing","database"):lead="E1"
    if duty=="services":lead="E3"
    title=normalize(j["title"])
    text=normalize(title+" "+j["jd"])
    words={w for group in b["skills"].values() for w in group.split(", ")}|set(OTHER)
    wanted={w for w in words if has(text,w)}
    def match(value):
        content=normalize(value)
        return sum(1+2*bool(has(title,w)) for w in wanted if has(content,w))
    track={"voice":"genai","education":"teaching","communication":"teaching","data":"database","backend":"database","web":"web","strategy":"strategy","ai":"genai","automation":"genai","analytics":"strategy","mltraining":"teaching","systems":"database","integration":"genai"}[name]
    work=[]
    for eid,versions in b["work"].items():
        choice=max(versions,key=lambda v:match(versions[v])+2*(v==track))
        if eid=="E2" and name=="voice":choice="genai"
        if eid=="E1" and name=="education":choice="teaching"
        if eid=="E1" and name=="analytics":choice="genai"
        if duty in ("testing","database") and eid=="E1" and "database" in versions:
            choice="database"
        if duty=="services" and eid=="E3" and "database" in versions:
            choice="database"
        work.append((eid,versions[choice]))
    order=j.get("order")
    if isinstance(order,list) and sorted(order)==["E1","E2","E3"]:
        work.sort(key=lambda pair:order.index(pair[0]))
    else:
        work.sort(key=lambda pair:(pair[0]==lead,match(pair[1])),reverse=True)
    extra={"voice":"database","education":"teaching","automation":"genai","analytics":"genai"}.get(name,track)
    # Keep the extra achievement only when it is distinct from the main work.
    if name in ("education","mltraining","communication") and not match(dict(work)["E3"]):
        work=[pair for pair in work if pair[0]!="E3"]
    if duty=="database":extra="database"
    if name=="voice":extra="genai"
    work.insert(1 if name!="voice" else len(work),("extra."+extra,b["extra"][extra]))

    work=enrich_work(work,b,name,text)
    if name=="integration":
        sequence=["E1","extra.genai","E3","E2"]
        work.sort(key=lambda item:sequence.index(item[0]) if item[0] in sequence else 2)
    projects=dict(b["projects"])
    personal={}
    for key,item in b.get("independent",{}).items():
        if item.get("status")!="built" or item.get("scope")!="personal" or not relevant(item,name,text):
            continue
        if key in projects:raise ValueError("Duplicate project ID")
        personal[key]=[item["name"]+" (Personal project)",item["stack"],*item["bullets"]]
    projects.update(personal)
    priority=["rag","vote","lms"]
    if name in ("education","communication","mltraining","strategy"):
        priority=["lms","rag","vote"]
    elif name=="data" and has(text,"MongoDB"):
        priority=["vote","rag","lms"]
    def project_score(key):
        evidence=" ".join(projects[key])
        return match(evidence)+sum(2 for term in ("authentication","retrieval","ingestion","assignments","fingerprint","Moodle","voting","Docker") if has(text,term) and has(normalize(evidence),term))
    keys=sorted(priority,key=project_score,reverse=True)[:2]
    if personal:
        best=max(personal,key=project_score)
        if name=="automation" or project_score(best)>project_score(keys[0]):
            keys=[best,keys[0]]
        elif project_score(best)>=project_score(keys[1]) or name=="integration":
            keys[1]=best
    training="web" if name in ("web","communication","strategy") else "ml"
    internships=[b["training"][k] for k in (training,"web" if training=="ml" else "ml")]
    if name=="data" or has(text,"normalization"):internships.append(b["training"]["db"])
    preference={
        "strategy":["Analytics","AI systems","Development"],"web":["Development","Languages","Data"],
        "genai":["AI systems","Languages","Development"],"teaching":["Education","Languages","Development"],
        "database":["Data","Development","Languages"]}[track]
    groups=b["skills"]
    emphasis={
      "voice":["speech synthesis","speech-to-text","Gemini","FFmpeg","PostgreSQL","AI evaluation"],
      "mltraining":["Python","AI grading","Moodle","RAG","Generative AI","AI evaluation","Gemini"],
      "education":["Moodle","teacher review","quiz generation","question-level feedback","AI grading"],
      "automation":["Gemini","FFmpeg","PostgreSQL","LLM orchestration","REST APIs","agentic workflows"],
      "integration":["LLM orchestration","agentic workflows","FastAPI","REST APIs","RAG","AI evaluation"],
      "systems":["Docker","CI/CD","RBAC","Git","GitHub Actions","REST APIs"],
      "backend":["Python","FastAPI","PostgreSQL","REST APIs","Docker"],
      "strategy":["Sentiment analysis","SEO","trend analysis","relevance classification","LLM orchestration"],
      "analytics":["Sentiment analysis","LLM orchestration","SQL","AI evaluation"],
      "ai":["Python","RAG","Gemini","FastAPI","AI evaluation","LLM orchestration"],
      "web":["React","TypeScript","Node.js","Next.js","PostgreSQL"],
      "data":["PostgreSQL","SQL","MongoDB","RBAC","row-level security"]
    }.get(name,[])
    if name=="education":emphasis+=["Python","SQL","JavaScript"]
    if name=="communication":emphasis=["Moodle","teacher review","question-level feedback","speech synthesis","speech-to-text"]
    if duty=="database":emphasis+=["SQL","PostgreSQL","MongoDB","RBAC"]
    if duty=="services":emphasis+=["REST APIs","FastAPI","SQL"]
    if duty=="testing":emphasis+=["RBAC","Git"]
    if name=="mltraining":preference=["Education","AI systems","Languages"]
    if name in {"integration","ai","automation","mltraining"}:
        emphasis+=["Python","semantic search","embeddings","document chunking","vector databases","unit testing","MCP"]
    if name in {"integration","backend","systems"}:
        emphasis+=["Git","Docker","CI/CD","PostgreSQL","unit testing"]
    if name=="voice":emphasis+=["voice cloning","audio muxing"]
    if name=="integration":emphasis+=["SQL","Generative AI","prompt engineering"]
    if name in {"strategy","communication","education","mltraining"}:
        emphasis+=["technical presentations","AI instruction"]
    ranked=sorted(groups,key=lambda g:(match(groups[g])+2*(g in preference),-preference.index(g) if g in preference else -10),reverse=True)
    skills=[]
    for g in ranked:
        terms=groups[g].split(", ")
        selected=[w for w in terms if w in wanted or w in emphasis]
        selected.sort(key=lambda w:w not in wanted)
        if selected:skills.append((g,", ".join(selected)))
    if not skills:
        skills=[(g,", ".join(groups[g].split(", ")[:3])) for g in preference[:2]]
    role=" ".join(j["title"].split())
    role=re.split(r"\s*\((?:only |fresher|[0-9])|\s*\|\s*|\s+vacancy in ",role,flags=re.I)[0].strip().rstrip(".")
    if re.search(r"upwork|freelanc|contra|truelancer",j.get("source",""),re.I):
        role={"web":"Full Stack Developer","database":"Backend Developer","strategy":"Analytics Developer",
              "genai":"AI Developer","teaching":"Technical Educator"}[track]
    heading="Target role: "+role
    if not j["title"].strip() or len(heading)>165:
        raise ValueError("Review the target role title")
    # Choose a supporting sentence from approved summaries by JD relevance.
    first,_,second=summary.partition(". ")
    options=[second]
    related={"web":["backend","data"],"backend":["web","data","systems"],"ai":["integration","automation","voice"],
             "education":["mltraining","communication"],"automation":["voice","integration"],
             "data":["systems","backend"],"integration":["ai","automation"],"mltraining":["education"]}
    for alternative in related.get(name,[]):
        detail=b["editorial"][alternative][1].partition(". ")[2]
        if detail and not detail.startswith(("It ","This ","These ")):options.append(detail)
    if second:summary=first+". "+max(options,key=match)
    # Pair complete approved sentences for the responsibilities of this posting.
    anchors={"testing":("backend","systems"),"database":("backend","data"),
             "services":("integration","systems"),"frontend":("web","web"),
             "instruction":("education","education")}
    if duty in anchors:
        intro,detail=anchors[duty]
        if intro in b["editorial"] and detail in b["editorial"]:
            start=b["editorial"][intro][1].partition(". ")[0]
            end=b["editorial"][detail][1].partition(". ")[2]
            if end:summary=start+". "+end
    approved=b.get("summaries",{})
    summary=approved.get(duty) or approved.get(name) or summary
    if b.get("skill_layout"):
        chosen={term for _,v in skills for term in v.split(", ")}
        skills=[]
        for group, terms in b["skill_layout"].items():
            items=[w for w in terms if w in chosen]
            if items:skills.append((group,", ".join(items)))
            chosen.difference_update(items)
        if chosen:skills.append(("Other tools",", ".join(sorted(chosen))))
    plan["personal_names"]=[projects[k][0] for k in keys if k in personal]
    education=[p["institution"]]+[v.replace(" | ","\t") if v.count(" | ")==1 else "\t".join(v.rsplit(" | ",1)) for v in p["education"]]
    plan.update(duty=duty,candidate=p["name"],education=education,award=p["resume_evidence"]["E4"],internships=internships)
    plan.update(lens=name,headline=heading,focus=summary,work=work,skills=skills,projects=[projects[k] for k in keys],
                training=b["training"][training],wanted=sorted(wanted),project_ids=keys,track=track)
    return plan

def practice(gaps):
    """Keep prospective work entirely outside the exported candidate copy."""
    choices=[
        ({"LangGraph","LangChain","CrewAI","Semantic Kernel","AutoGen"},
         "Build a retrieval workflow with a tool call and a human review step. Test unsupported answers and publish a runnable example."),
        ({"FAISS","ChromaDB","Pinecone","pgvector"},
         "Index a public document collection and measure retrieval on a labeled question set."),
        ({"Flask","Django","Pytest"},
         "Implement a small job search API with tests for invalid inputs and duplicate results."),
    ]
    for terms,idea in choices:
        matched=sorted(terms.intersection(gaps))
        if matched:
            return "Optional practice only (not completed) — choose one of "+", ".join(matched)+". "+idea
    return ""


def report(blob,plan,profile):
    doc=Document(io.BytesIO(blob))
    content=normalize(" ".join(p.text for p in doc.paragraphs if not p.text.startswith("Target role: ")))
    b=profile["resume_bank"]
    # Independently re-read the actual file and compare it with the evidence bank.
    pool=" ".join(list(b["skills"].values())+list(b["training"].values())+
        [v for group in b["work"].values() for v in group.values()]+list(b["extra"].values())+
        [line for project in b["projects"].values() for line in project])
    supported=[w for w in plan["wanted"] if has(normalize(pool),w)]
    covered=[w for w in supported if has(content,w)]
    gaps=[w for w in plan["wanted"] if w not in supported]
    omitted=[w for w in supported if w not in covered]
    pct=round(100*len(covered)/len(supported),1) if len(supported)>=5 else None
    score=f"{pct:g}% ({len(covered)}/{len(supported)})" if pct is not None else f"{len(covered)}/{len(supported)} (too few terms for a percentage)"
    return ("Verified skill coverage: "+score+"\n"
        +"Job terms demonstrated: "+str(len(covered))+"/"+str(len(plan["wanted"]))+"\n"
        +"Supported and included: "+(", ".join(covered) or "None detected")+"\n"
        +"Missing evidence: "+(", ".join(gaps) or "None detected")+"\n"
        +"Verified skills omitted: "+(", ".join(omitted) or "None")+"\n"
        +"Selected evidence: "+plan["lens"]+" · "+", ".join(plan["project_ids"])+" · "+plan["training"]+"\n"
        +"Primary duties: "+(plan.get("duty") or plan["lens"])+"\nCounts recognized terms only. Check eligibility, required experience and qualifications separately. No employer ATS prediction."+("\n"+practice(gaps) if practice(gaps) else ""))
