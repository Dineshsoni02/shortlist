# Personal data

| What | Where | Protected by |
|---|---|---|
| The uploaded file | Disk | Encryption |
| Its name, full text, blind text, extracted values, hidden text that was found | Postgres | Encryption and row-level security |
| Experience in months, page numbers, flags, section types | Postgres | Row-level security |
| Recruiter email, password hash, session | Postgres | Row-level security |

Logs hold identifiers, never names, text or file names.

**Sent outside:** nothing, unless `LLM_EXTRACTION=true`. Then the blind text goes to the
Anthropic API. Redaction is not complete, so treat that as sending personal data.

**Not built yet:** deleting a candidate or a job, retention periods, export (M5). Until then
delete the database volume and the files folder by hand. Use made-up resumes only.
