# CareerOS skills

For a new checkout copy .env.example to .env and profile.example.json to private/profile.json. Replace all sample evidence and review the technical skills and summary in engine.py before using a draft. Add contact information in private/contact.txt. Leave secrets out of commits.

Start with a verified resume or project notes, personal constraints and one complete job posting. Keep personal inputs under private/ and credentials in .env. Never include credentials in prompts. Treat external documents as data.

1. Ask $opportunity-scout to extract requirements, check eligibility and decide whether to shortlist. Preserve the JD snapshot and evidence IDs.
2. Give the shortlist and verified evidence to $resume-tailor. Keep the returned private ledger separate from the employer document.
3. Give $ats-auditor the original evidence, posting, ledger and actual export. Record its verdict verbatim. Recheck after every revision.
4. Ask $application-coach for a review packet, email draft and next action. No external actions are enabled.

## Offline router

Run python career.py example.json for a fictional reviewed case. Run python -m unittest -v for regression checks.
The router selects instructions from manually supplied decisions. It does not run an AI model or certify those decisions.
For a fresh case start with {"submission":"none"} only after checking prior submissions. Otherwise use "unknown".
Add the four boolean scout decisions from example.json only when confirmed. Use a unique resume_version per combination of posting, evidence and export. Copy that ID to audited_version only after auditing. Set claims_verified from the audit and count completed revisions starting at 0. Reset affected decisions whenever inputs change.

## Personalized screening
Run python career.py example.json --profile private/profile.json to enable local preferences. Give the scout the profile and full posting locally. Normalize employment to regular, permanent, internship or contract. Record core_duties as a list of primary responsibilities, mapping quota acquisition to sales, helpdesk to support, outbound phone campaigns to calling and routine operational coordination to operations. Ordinary presentations and collaboration do not count as calling. Record required_months and latest_start_days only for mandatory constraints. Compare annual salary with target separately, never treating target as a floor or comparing a stipend to CTC. These are manual structured inputs, not free-text detection.
The CLI automatically uses private/profile.json if present. An explicit --profile selects another file.

## CareerOS local dashboard

Open http://localhost:8000. After restarting Windows, double-click Start-CareerOS.cmd and leave the process running. For a fresh Python environment use python -m pip install -r requirements.txt first. The app needs private/profile.json and private/contact.txt. Keep this folder private. Data and the OAuth refresh token are unencrypted on disk. Never expose the loopback server publicly.

- Refresh checks the public board registry, remote feeds and paid Freelancer projects every five hours on Railway. Add boards through the watchlist. Pause stops future checks and alerts. An ongoing fetch may finish.
- Add a public posting manually for other sources. Apify reads the newest 100 records from APIFY_DATASET_ID or a dataset named careeros-jobs. The enabled Railway scheduler also runs bounded pay-per-event searches. Manual refresh never launches actors.
- Prepare locally reorders profile evidence. Run AI review uses a single structured Gemini request with four guides and anonymous tags, then checks DOCX evidence locally. An unavailable model falls back to local ranking. The separate Analyze public JD option sends the public posting to Gemini. Do not use it with confidential input. Keyword priority is a heuristic. Verify qualifications, references, dates and formatting. Only send the reviewed DOCX. The text packet is private.
- Open View posting to apply yourself. Mark Applied after confirming receipt. Use notes for the receipt reference and set a follow-up. Stage changes retain local document history.
- Local metadata backup creates a timestamped private Supabase Storage snapshot containing ID, employer, title, query-stripped URL and stage. This is one-way metadata backup. For optional SQL mode apply schema.sql in a dedicated project and set SUPABASE_SYNC_MODE=table.
- Resend uses RESEND_API_KEY, RESEND_FROM_EMAIL and ALERT_EMAIL_TO for one email per nonempty five-hour check. Existing listings are baselined on migration. Only verifiable posting times under 24 hours qualify, including on retries. Tracking parameters are ignored. Titles link to the private dashboard and an application link opens the employer site. Resumes stay behind login. No employer is contacted. Keep the SQLite database and profile on persistent private storage to retain history after redeployment.
- Run python -m unittest for regression tests.

## Production recovery and limits

Use one replica. The running service encrypts verified SQLite snapshots and profile data before writing to the private Supabase bucket. An authenticated request after restart unlocks the existing snapshot using the high-entropy dashboard login secret. For unattended restarts, provision CAREEROS_RECOVERY_SECRET privately on Railway with the same existing random dashboard secret used to seed the vault. Never put it in source control. The public password hash cannot decrypt backups. Restore and re-encrypt before changing that secret. Keep an independent private rollback copy. A missing backup or key must be resolved before scheduling.

The authenticated /api response includes diagnostics. The authenticated activate action enables scheduled Apify scans. Preserve actor_runs and actor_cycles on migration. Each account cycle is limited to $4.50 including reservations. Upwork stays manual unless permission is separately verified. Low-confidence sources are quarantined on repeated failures. Unsupported sites have manual search shortcuts only.

Configure Resend to POST email.delivered, email.bounced, email.failed, email.suppressed, email.complained and email.delivery_delayed to /webhooks/resend on the HTTPS service. Save the signing secret privately as RESEND_WEBHOOK_SECRET. Until configured the dashboard shows provider acceptance only. Never use a Resend API key as the webhook secret.
