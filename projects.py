"""Public, remote paid projects. No bids, sign-in, or client enrichment."""
import re
from urllib.parse import urlencode,quote
import discovery,recent

def normalize(p,now):
    if p.get("status")!="active" or p.get("frontend_project_status")!="open" or p.get("local") is not False:return
    if any(p.get(k) for k in ("hireme","nonpublic","repost_id","deleted","group_ids","invited_freelancers","enterprise_ids")):return
    posted=recent.timestamp(p.get("time_submitted"))
    if not recent.fresh(posted,now):return
    budget=p.get("budget") or {}
    currency=(p.get("currency") or {}).get("code")
    low,high=budget.get("minimum"),budget.get("maximum")
    if currency not in {"USD","INR","EUR","GBP","AUD","CAD"} or not low or low<=0 or not high or high<low:return
    slug=p.get("seo_url","")
    if not re.fullmatch(r"[\w-]+/[\w-]+",slug):return
    title=discovery.clean(p.get("title"))
    desc=discovery.clean(p.get("description"))
    if not title or len(desc)<200 or re.search(r"\b(?:only (?:from|in)|local only|must (?:reside|live|be based)|(?:US|UK|Europe|USA) only|money transfer|buy an account|exploit|malware|phishing|captcha|fake reviews|credential|contract to hire|telegram|whatsapp)\b",desc,re.I):return
    if re.search(r"\b(?:recruit|voice recording|music video|data entry|adult|lead generation|gambling|trading bot|cold calls?|onlyfans|social media manager|security research|sast|hacking)\b",title,re.I):return
    if not re.search(r"\b(?:python|fastapi|api|chatbot|automation|technical writ\w*|tutor\w*|documentation|software|full.stack|backend|react|javascript|machine learning|rag|llm|django|curriculum|ai agent\w*|developer)\b",title,re.I):return
    kind="/hr" if p.get("type")=="hourly" else ""
    return dict(company="Freelancer client",title=title,source="Freelancer",location="Worldwide",
        jd=f"Paid project · Budget {currency} {low:g}-{high:g}{kind}. Check client eligibility and platform fees before bidding.\n"+desc,
        url="https://www.freelancer.com/projects/"+quote(slug),posted=posted)

def discover(now):
    found={}
    errors=[]
    for q in ("Python","AI automation","FastAPI","technical writing","tutor"):
        try:
            url="https://www.freelancer.com/api/projects/0.1/projects/active/?"+urlencode(dict(query=q,limit=30,full_description="true"))
            rows=discovery.fetch(url,None)["result"]["projects"]
            for p in rows:
                j=normalize(p,now)
                if j:found[j["url"]]=j
        except Exception:
            errors.append("Freelancer unavailable · "+q)
    return list(found.values()),errors
