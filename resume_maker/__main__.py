"""Local export from a saved job and a private CareerOS profile."""
import argparse
import json
from pathlib import Path
from .generator import generate
from .editorial import report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("--profile", type=Path, default=Path("private/profile.json"))
    parser.add_argument("--output", type=Path, default=Path("private/resumes"))
    args = parser.parse_args()
    profile = json.loads(args.profile.read_text(encoding="utf-8-sig"))
    job = json.loads(args.job.read_text(encoding="utf-8-sig"))
    if len(job["jd"].strip()) < 200 or not profile.get("resume_bank", {}).get("editorial"):
        parser.error("Provide the full description and verified evidence bank.")
    contact = profile.get("contact") or args.profile.with_name("contact.txt").read_text(encoding="utf-8-sig").strip()
    blob, _, plan = generate(job, profile, contact)
    review = report(blob, plan, profile)
    args.output.mkdir(parents=True, exist_ok=True)
    import hashlib
    key = hashlib.sha256(args.job.read_bytes()).hexdigest()[:12]
    (args.output / f"{key}.docx").write_bytes(blob)
    (args.output / f"{key}.private.txt").write_text(review, encoding="utf8")
    print(args.output / f"{key}.docx")


if __name__ == "__main__":
    main()
