# Personal data

| What | Where | Protected by |
|---|---|---|
| The uploaded file | Disk | Encryption |
| Its name, full text, blind text, extracted values, hidden text that was found | Postgres | Encryption and row-level security |
| Requirements, scores, positions of passages, who confirmed a text and when | Postgres | Row-level security |
| Experience in months, page numbers, flags, section types | Postgres | Row-level security |
| Recruiter email, password hash, session | Postgres | Row-level security |

Logs hold identifiers, never names, text or file names.

**Sent outside:** nothing, unless `LLM_EXTRACTION=true`. Then the blind text goes to the
Anthropic API. Redaction is not complete, so treat that as sending personal data.

**Retention.** `RETENTION_DAYS`, 90 by default. Whoever runs the installation decides the number
and answers for it: the default is a starting point, not legal advice. **Nothing is deleted
automatically yet.** The setting exists; the job that acts on it comes with M5.

**Confirming.** A person can black out words that removal missed. They are replaced in the blind
text, the extracted values and the flags. The original text stays stored, encrypted, and is never
shown or scored.

**Not built yet:** deleting a candidate or a job, the retention job, export (M5). Until then
delete the database volume and the files folder by hand. Use made-up resumes only.
