# Deployment

Not deployed. Hosting is Dinesh's choice and has not been researched yet (planned for M5).

Known needs: Postgres with `pgvector`; an API process; a worker process that can start
sandboxed child processes; a private disk or bucket for encrypted files; the three database
roles from `python -m app.cli bootstrap`.

- `API_URL` is fixed at web build time.
- Keep `COOKIE_SECURE` at its default (true) on HTTPS.
- Set `TRUST_FORWARDED_FOR=true` only behind a proxy that overwrites the header.
- `python -m app.cli seed` is for local use only.
