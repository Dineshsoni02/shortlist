# Personal data

The page for visitors and applicants is `/privacy` in the app. This one is for whoever runs it.

| What | Where | Protected by |
|---|---|---|
| The uploaded file | Disk | Encryption |
| Its name, full text, blind text, extracted values, hidden text that was found | Postgres | Encryption and row-level security |
| Requirements, scores, positions of passages, who confirmed a text and when | Postgres | Row-level security |
| Decisions, who made them, open questions to confirm | Postgres | Row-level security |
| Saved state of an open question (ids and a status, nothing from the resume) | Postgres, schema `checkpoints` | The API role only; no row-level security |
| Experience in months, page numbers, flags, section types | Postgres | Row-level security |
| Recruiter email, password hash, session | Postgres | Row-level security |
| Backups | `var/backups` | The dump and the files are encrypted |
| Ids of what was deleted | `deletions.log` | Nothing personal in it |

Logs hold identifiers, never names, text or file names. No embedding is stored
(`test_no_embedding_is_ever_stored`).

**Sent outside:** nothing, unless `LLM_EXTRACTION=true`. Then the blind text goes to the
Anthropic API. Redaction is not complete, so treat that as sending personal data. A demo never uses
it.

## Deleting

- **By a person:** a resume or a whole job, in the app. Gone at once: the record, texts, values,
  scores, decisions, open questions and saved upload replies. The file follows within seconds,
  when the worker has removed it. A file that another job still uses stays until that one goes too.
- **By time:** `RETENTION_DAYS` after the upload, 90 by default. The worker looks every minute. Whoever
  runs the installation decides the number and answers for it: the default is a starting point, not
  legal advice.
- **Demo:** everything goes when the visitor ends it, or after `DEMO_MINUTES` (30).
- **Backups** keep what was deleted for up to `BACKUP_DAYS` (7). A restore applies the deletion log and the
  retention period again before the copy can be used.
- **What stays:** the activity log: that a resume with a certain random id was uploaded, confirmed,
  decided on or deleted, by whom and when. No name, no text.

Tests that look into the tables, files, saved state and logs: `test_deletion.py`.

Deleting a row does not overwrite the disk. Postgres and the disk reuse the space later. The contents
are encrypted, so what may remain is unreadable without the key; ids and dates are not encrypted.

## The original file

Opening it shows the name and photo. The link works for one minute, only in the same session, and the
download is logged. It is never shown in the ranking.

## Not built

Export of one person's data on request, and correcting what was read. Both would have to be done by
hand in the database.
