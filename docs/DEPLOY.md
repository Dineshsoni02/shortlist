# Deployment

**Prepared, not done.** Nothing here has been run on a server. The host, its cost and its place are the
owner's choice. Names in capitals are yours to fill in.

## Before anybody outside sees it

These are decisions for a person:

1. **MS MARCO.** The model descends from weights trained on data that Microsoft offers for non-commercial
   research. Get legal advice before any commercial use (`LICENSES.md`).
2. **The law.** Automated help in hiring is regulated in many places. Real applicants need more than this
   project has: labels by people, a proper audit, a legal basis, a way to answer requests.
3. **Real resumes.** Until both are settled, run the demo with made-up ones only.

## What it needs

| Part | Needs |
|---|---|
| Postgres 17 with `pgvector` | TLS, its own backups switched off or kept for at most `BACKUP_DAYS` |
| API | One process only: rate limits are in memory. 1 GB of memory |
| Worker | Linux, about 2 GB of memory, 2 or more CPU cores. The host should allow user namespaces, or the parser has limits but is not cut off from the network |
| Web | Node 26, the folder `.next/standalone` with `public` and `.next/static` copied in |
| A private disk | Shared by the API and the worker, for the encrypted files. Never served by a web server |
| Another private place | For `deletions.log` and the backups, apart from the database |

## Steps

1. Make the database. `DATABASE_URL_OWNER` is for these steps only; the API and the worker never get it.
   ```sh
   cd backend && uv sync --locked --no-dev
   python -m app.cli bootstrap    # makes the two roles without special rights
   python -m app.cli migrate      # tables, policies, and the tables of the decision step
   ```
2. Download the weights: `python ml/fetch.py`.
3. Set the variables, from a secret store and not from a file:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL_APP`, `DATABASE_URL_WORKER` | Each process gets only its own |
   | `FILE_ENCRYPTION_KEY` | 32 random bytes in base64. Keep a copy apart from everything else |
   | `UPLOAD_DIR`, `DELETION_LOG` | On the two private disks |
   | `ALLOWED_ORIGINS` | `https://YOUR-NAME` |
   | `COOKIE_SECURE` | Leave it out: the default is right for HTTPS |
   | `TRUST_FORWARDED_FOR` | `true` only behind a proxy that overwrites the header |
   | `DEMO_ENABLED` | `true` for the public demo. Without the paid model it has no cost per visitor |
   | `RETENTION_DAYS` | Your decision |

4. Build the web app with `API_URL` set: it is fixed at build time.
   `npm ci && npm run build`, then copy `public` and `.next/static` into `.next/standalone`.
5. Start `python -m app.main`, `python -m app.worker` and `node server.js`. Only the web app faces the
   internet, behind HTTPS.
6. Check: `/readyz` is up; `/demo` works from start to end; after "End demo" the file is gone from `UPLOAD_DIR`;
   the worker's first log line says how the parser is isolated.
7. Run `scripts/backup.py` once a day. It calls `docker compose`, so on a host without it, `pg_dump` and `pg_restore` in
   `_tool` have to be called directly. **Row-level security is forced on the owner too**: the role that dumps must be
   able to read past it, or the dump is empty or fails. Restore one backup before you rely on them (`RUNBOOK.md`).
8. Accounts: only `app.cli seed` can make one, and it is meant for local use. Sign-up does not exist. For a demo none is needed.

## Going back

Deploy the earlier version. Each migration can be rolled back one step, but `0004` and `0005` drop tables with data
when they are, so make a backup first.

## Not prepared

Container images, monitoring, alerts, more than one API process, a content delivery network, sign-up and password reset.
