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
OTHER="Java|Go|C++|C#|AWS|Azure|Kubernetes|GCP|PyTorch|TensorFlow|LangChain|LangGraph|Pandas|NumPy|Scikit-learn|Tableau|Power BI|Excel|Spark|Kafka|Redis|Angular|Salesforce|SAP|AutoCAD|SolidWorks|CAD|PLM|Blender|Java Spring|DSA|data structures|computer vision|networking|network security|deep learning|neural networks|teaching experience|public speaking|project management|instructional design|Microsoft Certified Trainer|CRM|RPA|SIP|SIP trunking|Selenium|n8n|Make.com|Zapier|Linux|PHP|machine learning|hybrid retrieval|structured logging|data preprocessing|regression tests|GitLab|Snowflake".split("|")
ALIASES={"React":["react.js","reactjs"],"Node.js":["nodejs"],"Next.js":["nextjs"],"RAG":["retrieval augmented generation"],"REST APIs":["rest api","restful api","restful apis"],"RBAC":["role based access control"],"LLM orchestration":["llm orchestration"],"Generative AI":["genai"],"OOP":["object oriented programming"],"SEO":["search engine optimization"],"PostgreSQL":["postgres"]}

def normalize(t):
    return re.sub(r"[\s–—-]+"," ",t.casefold())

def has(text,word):
    return any(re.search(r"(?<![\w+#])"+re.escape(normalize(key))+r"(?![\w+#])",text) for key in [word]+ALIASES.get(word,[]))

def lens(j):
    title=normalize(j["title"])
    body=normalize(j["jd"])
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

def refine(j,p,plan):
    b=p["resume_bank"]
    name=lens(j)
    heading,summary,lead=b["editorial"][name]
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
        work.append((eid,versions[choice]))
    order=j.get("order")
    if isinstance(order,list) and sorted(order)==["E1","E2","E3"]:
        work.sort(key=lambda pair:order.index(pair[0]))
    else:
        work.sort(key=lambda pair:(pair[0]==lead,match(pair[1])),reverse=True)
    extra={"voice":"database","education":"teaching","automation":"genai","analytics":"genai"}.get(name,track)
    work.insert(1 if name!="voice" else 3,("extra."+extra,b["extra"][extra]))
    if name=="voice":work[3]=("extra.genai",b["extra"]["genai"])
    projects=b["projects"]
    second="lms" if name in ("education","communication","strategy","mltraining") else "vote"
    keys=["rag",second]
    if name in ("education","communication","mltraining") or name=="data" and has(text,"MongoDB"): keys.reverse()
    training="ml" if name in ("ai","voice","analytics","automation","education","integration","mltraining") else "web" if name in ("communication","web") else "db"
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
    if name=="mltraining":preference=["Education","AI systems","Languages"]
    ranked=sorted(groups,key=lambda g:(match(groups[g])+2*(g in preference),-preference.index(g) if g in preference else -10),reverse=True)
    skills=[]
    for g in ranked:
        terms=groups[g].split(", ")
        selected=[w for w in terms if w in wanted or w in emphasis]
        selected.sort(key=lambda w:w not in wanted)
        if len(skills)<3:
            for w in terms:
                if w not in selected and len(selected)<4:selected.append(w)
        if selected:skills.append((g,", ".join(selected)))
    if "PHP" in wanted and "lms" not in keys:keys[1]="lms"
    plan.update(lens=name,headline=heading,focus=summary,work=work,skills=skills,projects=[projects[k] for k in keys],
                training=b["training"][training],wanted=sorted(wanted),project_ids=keys,track=track)
    return plan

def report(blob,plan,profile):
    doc=Document(io.BytesIO(blob))
    content=normalize(" ".join(p.text for p in doc.paragraphs))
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
        +"Counts recognized terms only. Check eligibility, required experience and qualifications separately. No employer ATS prediction.")
