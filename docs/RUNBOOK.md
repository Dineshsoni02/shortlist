# Runbook

| Task | Command |
|---|---|
| Start everything | `make dev` |
| Is it up? | `curl localhost:8020/healthz` and `/readyz` (database and worker) |
| Apply migrations | `cd backend && uv run --env-file ../.env python -m app.cli migrate` |
| Roll back one migration | `cd backend && uv run --env-file ../.env alembic downgrade -1` |

**Logs** are JSON on stdout. Match an error in the browser (`x-request-id` header) to
`request_id`. Worker lines carry `task_id` and `file_id`.

**A file is stuck.** Look at `processing_jobs`: `running` with a `lease_expires_at` in the past
means no worker is alive to sweep it. Start one. After three attempts a task is marked failed.

**The worker stops with "No ranking model".** Run `make weights`.

**A resume is never ranked.** It needs a confirmed text and the job needs requirements. In
`GET /api/jobs/{id}/ranking` its `state` says which: `needs_check`, `waiting` or `failed`. After
three failed attempts, confirming the text again starts over.

**Change the ranking model.** `SCORING_MODEL` is the path of a `config.json` under `ml/models/`.
Scores already stored keep their model version and are not redone; save new wording or confirm
again to score anew.

**A resume says "Cannot read".** The reason is on the row. Nothing retries it: the same bytes would
fail again. Ask for another version of the file.

**Turn the language model on.** Set `LLM_EXTRACTION=true` and `ANTHROPIC_API_KEY` in `.env`, and
`LLM_DAILY_CAP_USD` per organisation. Read `PRIVACY.md` first. Files already read are not read again.

**Lost `FILE_ENCRYPTION_KEY`** means the files and encrypted columns cannot be read again. There
is no recovery. Back it up separately from the database.

**Backups** are not set up yet (X-OPS-03, M5).
