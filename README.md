# shortlist (working name)

A resume reading aid for recruiters. It scores each part of a resume against each thing a job asks
for, shows the exact passage behind every score, and leaves every decision to a person.

**Status:** built, tested on made-up resumes only, not deployed.

What it does, in order: reads PDF and Word resumes in a closed-off process, leaves out hidden text, hides
personal details, has a person confirm each text, compares it with the job's requirements, and shows an
order with the closest text for each requirement. A recruiter can change what matters most, compare up to
three resumes, and decide. Every decision is confirmed in a second step and can be looked up later.

## Limits. Read these first

- **Not for real applicants.** Every quality number comes from made-up resumes **labelled by AI, not by
  people**.
- **The order can be unfair, and it is not known how much.** One narrow check is made on every change: other names,
  gender words and ages hardly move the score. It says nothing about colleges, gaps, or groups of people.
- **Personal details are not hidden completely.** On unseen made-up resumes 237 of 269 were (88%). That is why a
  person has to confirm each text.
- **It overlooks a lot.** Only about one in four met requirements is marked "Likely about this". "Not verified" does not
  mean that something is missing.
- **A resume can try to talk to the software.** Most such sentences are not recognised, and they changed a resume's
  place in 33 of 555 tries.
- **The licence of the model is an open question.** It descends from weights trained on MS MARCO, which Microsoft
  offers for non-commercial research. Get legal advice before commercial use (`docs/LICENSES.md`).
- English only. No scans. No export of one person's data.

## Run it

`make setup` downloads about 180 MB of model weights. You need macOS or Linux, Docker, [uv](https://docs.astral.sh/uv/), Python 3.12 and Node 26.

**Windows:** use WSL2, for example with Ubuntu, and install everything above inside it. Clone the repository into
the Linux home folder, not under `/mnt/c`. This has not been tested. It does not run on Windows directly,
because resumes are opened in a process with limits that only macOS and Linux offer.

```sh
make setup        # installs everything, writes .env with random local credentials
make dev          # database, API, worker and web; open http://localhost:3020
make show-login   # in another terminal: the email and password to sign in with
make test         # lint, type checks, backend tests, browser tests
make evals        # measure reading, redaction and extraction on the labelled sets
make evaluate     # compare the ranking methods; a few minutes on a laptop
make evals-fairness   # the same resume as 12 different people
make speed        # is scoring within the time budget on this machine?
make load         # 300 resumes at once: time and bottleneck
make backup       # encrypted copy; restoring is in docs/RUNBOOK.md
make label NAME=you   # grade resumes by hand, see docs/LABELLING.md
```

To try it without signing in, open http://localhost:3020/demo.

`Ctrl+C` stops the apps, `make stop` stops the database. Made-up resumes to try are in
`evals/data/dev/files/`. Ports are 3020 (web), 8020 (API) and 5442 (database), all on
127.0.0.1. Set `WEB_PORT`, `API_PORT` or `DB_PORT` before `make setup` to change them.

To run a second copy next to this one, give it its own names:

```sh
COMPOSE_PROJECT_NAME=shortlist2 DB_PORT=5452 API_PORT=8030 WEB_PORT=3030 make setup
```

## Rules it keeps

- It never rejects anyone and never sends email. A person makes every decision.
- Uploads are never used for training.
- Automated hiring tools are regulated in many places, for example by the EU AI Act, New York
  City's Local Law 144 and India's data protection law. You must meet the rules that apply to
  you. This is not legal advice.

## Where things are

| Path | What |
|---|---|
| `backend/src/app/` | API, worker, document parsing |
| `web/` | Next.js app |
| `ml/` | Training, evaluation and labelling for the ranking model |
| `evals/` | Labelled made-up resumes and the scripts that measure against them |
| `docs/DECISIONS.md` | Every trade-off and why |
| `docs/MODEL_CARD.md` | The ranking model: results, data, limits |
| `docs/ARCHITECTURE.md` | What happens to a file, step by step |
| `docs/PRIVACY.md` | What is stored, and what leaves the machine |
| `docs/EVALS.md` | Every measured number, with the command that produced it |
| `docs/THREAT_MODEL.md` | What is defended and what is not |
| `docs/RUNBOOK.md` | Backup, restore and what to do when something is stuck |
| `docs/DEPLOY.md` | Steps for a server, prepared but never run |
| `docs/TRAINING-2.md` | The plan, rule and outcome of the second training |
| `docs/reports/` | What each milestone delivered |
