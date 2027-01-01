# For coding agents

- Commands: `make setup`, `make dev`, `make test`. Run `make test` before every commit.
- Look up current docs before using a library API. Next.js docs are in
  `web/node_modules/next/dist/docs/`.
- Every tenant query filters by `org_id` in code; row-level security is the second lock.
- New route with an id in its path: `test_X_TEN_01` covers it automatically. Keep it passing.
- Never log file names, resume text, emails or phone numbers. `logs.py` has an allowlist.
- Model names live only in `backend/src/app/config.py`; prompts only in `prompts/`.
- Any number in any document needs the command that produced it.
- `evals/data/heldout/`: do not open it or tune anything against it. Run the evaluation only.
- No AI attribution in commits.
