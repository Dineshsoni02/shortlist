# shortlist (working name)

A resume reading aid for recruiters. It will score each part of a resume against each thing a
job asks for, show the exact passage behind every score, and leave every decision to a person.

**Status:** under construction. Today it reads PDF and Word resumes, leaves out hidden text, removes
personal details and picks out jobs, education and skills, each with its source. There is no
ranking yet. Removal is not complete: on unseen made-up resumes it caught 237 of 269 details
(88%). `docs/EVALS.md` has every number, `docs/reports/` what each milestone delivered.

## Run it

You need macOS or Linux, Docker, [uv](https://docs.astral.sh/uv/), Python 3.12 and Node 26.

```sh
make setup        # installs everything, writes .env with random local credentials
make dev          # database, API, worker and web; open http://localhost:3020
make show-login   # in another terminal: the email and password to sign in with
make test         # lint, type checks, backend tests, browser tests
make evals        # measure reading, redaction and extraction on the labelled sets
```

`Ctrl+C` stops the apps, `make stop` stops the database. Made-up resumes to try are in
`evals/data/dev/files/`. Ports are 3020 (web), 8020 (API) and 5442 (database), all on
127.0.0.1. Set `WEB_PORT`, `API_PORT` or `DB_PORT` before `make setup` to change them.

To run a second copy next to this one, give it its own names:

```sh
COMPOSE_PROJECT_NAME=shortlist2 DB_PORT=5452 API_PORT=8030 WEB_PORT=3030 make setup
```


## What it does and does not do

- It never rejects anyone and never sends email. A person makes every decision.
- It does not claim to be fair. Removing names and similar details does not remove hints such
  as college names or career gaps.
- Uploads are never used for training.
- Automated hiring tools are regulated in many places, for example by the EU AI Act, New York
  City's Local Law 144 and India's data protection law. You must meet the rules that apply to
  you. This is not legal advice.

## Where things are

| Path | What |
|---|---|
| `backend/src/app/` | API, worker, document parsing |
| `web/` | Next.js app |
| `evals/` | Labelled made-up resumes and the scripts that measure against them |
| `docs/DECISIONS.md` | Every trade-off and why |
| `docs/ARCHITECTURE.md` | What happens to a file, step by step |
| `docs/PRIVACY.md` | What is stored, and what leaves the machine |
| `docs/EVALS.md` | Every measured number, with the command that produced it |
| `docs/THREAT_MODEL.md` | What is defended and what is not |
