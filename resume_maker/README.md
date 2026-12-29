# Resume Studio

Open /studio inside CareerOS or run python -m resume_maker.serve --open from the repository root. See [the operator guide](STUDIO.md) for setup, candidate import, brand customization, review logic and limitations.

The dashboard, queue and new job alerts use the Studio writer for configured profiles with complete job descriptions. The earlier file-based Word exporter remains available for legacy profiles and exports.

# Résumé Maker

Run from the parent directory with Python and python-docx installed.

    python -m resume_maker private/job.json

Use a private JSON file with title, company, full jd and optional source. The default profile is private/profile.json with contact details embedded or stored in private/contact.txt. Keep the verified editorial bank, job files and outputs outside the public package. Use --profile and --output to change paths. The CLI writes an editable Word document and separate private review. The dashboard uses the same generator.

## Export sequence

1. Put the target role below the name. Keep the actual employer and job title in Experience.
2. Create three named HTTPS relationships and reopen the Word file to compare exact destinations. Site availability requires a separate browser check.
3. Match the posting to a professional summary assembled from approved statements.
4. Prioritize verified requirements and relevant existing skills. Record gaps privately.
5. Select and order verified wording variants for each work achievement.
6. Rank existing projects by task, technology and role. Use the strongest two.
7. Preserve the institution, degree lines, CGPAs and dates from the profile.
8. Close with the award and both internships. Keep languages visible.

The generator rejects mismatched links, education changes, missing selected content and inconsistent bullet order. Matching uses a limited vocabulary. Check prerequisites and the full posting before sending. The private report measures term coverage only.
