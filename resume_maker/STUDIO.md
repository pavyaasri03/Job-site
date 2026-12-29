# Résumé Studio 1.0

A private writing and screening workspace for one operator. The standalone edition opens with a blank candidate. It does not contain a job database, passwords, profile data or API keys.

## Start on Windows

Use Python 3.11 or later. Extract the ZIP into a writable folder. Double-click Start-Studio.cmd. On first launch, the script creates a virtual environment and installs python-docx, reportlab and pypdf from the configured package index. Keep the terminal open while working. Use Ctrl+C to stop.

Alternatively, from the folder containing resume_maker run these commands.

    python -m pip install -r requirements.txt
    python -m resume_maker.serve --open

The server listens only at http://127.0.0.1:8769/studio. Do not expose the standalone server publicly. To change the operator brand, set STUDIO_BRAND in your environment before starting. The candidate can choose a separate document accent color.

## Use a separate profile for each client

1. Choose Try a fictional example to test the workflow. Use New profile before beginning real work.
2. Enter verified contact information, job history, dates, specific achievements and finished projects. Mark personal projects. Add concise, factual career highlights and include measurements only when the applicant can explain their origin.
3. Save the profile JSON in a protected client folder. Each file contains private information in plain text. Import JSON reopens it. Edits in Studio do not update the connected CareerOS owner profile.
4. Paste the full job description, title and company. Select Write and review résumé.
5. Read eligibility and evidence gaps. Expand the score breakdown, requirement matrix, source verification, reviewer findings and writing history. Ask the applicant for missing evidence before changing claims.
6. Edit the draft and review again. For a new fact, update the source profile first. Keep the private report separate from the application. Open both files and verify name, contact, links, reading order and pagination before sending.
7. Save the candidate file and any deliverables, then choose New profile or close the tab before changing clients. The studio does not keep a client database or submit applications.

## How review works

Local analysis maps posting requirements and duties to approved examples. The writer generates an initial draft and up to two revisions. Technical, HR, file and critical checks compare the draft to the original evidence independently of the writer. File integrity and fewer blockers take priority over points. Edits invalidate prior downloads.

The local rubric allocates 20 points to alignment, 10 to summary, 15 to technical relevance, 20 to ownership, 10 to impact, 10 to projects, 10 to file readability and 5 to presentation. The target is 90. A hold overrides any score. Revise and Hold documents are drafts. The score does not predict hiring, replace human screening or measure an employer's ATS. Matching is lexical and can miss equivalents or confuse requirements with preferences. A verified link means the export preserves the destination supplied, not that the site is online.

The default is local processing on the machine hosting the app. The optional Gemini setting uses GEMINI_API_KEY and optionally GEMINI_MODEL from the server environment. Enable it only with permission to share the selected text. Up to three writing requests and one separate critique request are made. Contact fields and known identifiers are filtered, but descriptions and bullet text can still identify a candidate. AI-assisted drafts require confirmation and a manual review before file delivery. Provider unavailability falls back to local composition. Reviewers are software checks and model perspectives, not human recruiters. Use English text for this edition. Unsupported characters may prevent PDF export.

## Distribution boundary

Give clients the standalone package only. Keep your own CareerOS credentials and private directory separate. This release is for local use or a managed service run by one operator. Before offering a shared internet service, implement tenant accounts and authorization, audit logging, data retention and deletion controls, usage limits, and security testing. Check dependency licensing and provider terms before commercial distribution.

Run python -m unittest discover from the extracted root for the bundled regression tests.
