"""Offline routing for one opportunity. No API calls or submission authority."""
import argparse
import json
from pathlib import Path

SKILLS = Path(__file__).resolve().parent / ".agents" / "skills"


def screen(job, profile):
    """Check normalized scout findings. Duties are core responsibilities only."""
    if not isinstance(job, dict):
        return "Review missing job details"
    kind = job.get("employment")
    duties = job.get("core_duties")
    if kind in ("contract", "contract-to-hire", "freelance"):
        return "Exclude contract work"
    if isinstance(duties, list):
        for duty in profile["excluded_duties"]:
            if duty in duties:
                return f"Exclude core duty: {duty}"
    if kind not in profile["allowed"] or not isinstance(duties, list) or not duties:
        return "Review employment type and core duties"
    if job.get("required_months", 0) > profile["experience_months"]:
        return "Review mandatory experience gap"
    if job.get("latest_start_days", profile["notice_days"]) < profile["notice_days"]:
        return "Review joining deadline"
    return None


def route(case, profile=None):
    if not isinstance(case, dict):
        raise ValueError("Expected a JSON object")
    status = case.get("submission", "unknown")
    if status != "none":
        return "application-coach", "Reconcile history or follow up. Do not resubmit."
    if profile is not None:
        reason = screen(case.get("job"), profile)
        if reason:
            return "opportunity-scout", reason
    if not all(case.get(k) is True for k in ("open", "full_jd", "eligible", "shortlisted")):
        return "opportunity-scout", "Verify source, eligibility and shortlist decision."
    if not case.get("resume_version"):
        return "resume-tailor", "Prepare the resume and private evidence ledger."
    if case.get("audited_version") != case["resume_version"]:
        return "ats-auditor", "Audit the current export against the JD and evidence."
    verdict = case.get("verdict")
    if verdict == "Revise":
        passes = case.get("revisions")
        if type(passes) is int and 0 <= passes < 2:
            return "resume-tailor", "Correct audit findings and assign a new version."
        return None, "Human review required. Verify the revision history."
    if verdict != "Ready for review" or case.get("claims_verified") is not True:
        return None, "Hold for evidence or unresolved audit findings."
    return "application-coach", "Prepare a private review packet and unsent email draft."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()
    local = SKILLS.parents[1] / 'private' / 'profile.json'
    if args.profile is None and local.exists():
        args.profile = local
    try:
        profile = json.loads(args.profile.read_text(encoding="utf-8-sig")) if args.profile else None
        skill, action = route(json.loads(args.case.read_text(encoding="utf-8-sig")), profile)
        print(action)
        if skill:
            print((SKILLS / skill / "SKILL.md").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
