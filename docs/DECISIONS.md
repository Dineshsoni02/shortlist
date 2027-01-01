# Decisions

Newest at the bottom of each section. Each entry: what was chosen, what was not, why.

## Foundation (M0)

**Queue in Postgres, not LangGraph or Redis.** Tasks are rows claimed with
`FOR UPDATE SKIP LOCKED` and held by a lease. The plan offered LangGraph for resuming after a
crash and per-file retries; the queue already does both in about 200 lines, and the results
commit in the same transaction as the task's status. LangGraph stays for the gated decision step
in M4, as the plan allows.

**A lease, not a lock.** A lock held for the length of the work would need an open transaction.
With a lease, a killed worker's task returns after at most `LEASE_SECONDS`. Each write repeats
"I still hold attempt N", so a worker that wakes up late cannot overwrite its replacement.

**Three database roles.** The owner runs migrations. The API role and the worker role own
nothing. The worker can see the whole queue but no documents until it sets an organisation, like
everyone else. Both processes refuse to start if their role could bypass row-level security.

**Sign-in under row-level security.** Before sign-in the organisation is unknown, so a normal
policy hides the user row. Chosen: two read-only policies that show one row to a caller who
already holds its email or session token. Rejected: `SECURITY DEFINER` functions, which work
only if their owner can bypass row security, which a hosted database may not allow.

**Foreign keys include `org_id`.** A row cannot point at another organisation's row even if the
code has a bug.

**One file per request, raw body.** Rejected: a multipart form with many files. This way one bad
file cannot fail the rest, each has real upload progress, and there is no multipart parser to
attack. The file name travels in a header because URLs end up in logs.

**File names are personal data.** People put their own name in them. They are encrypted in the
database, never logged, and left out of the idempotency table. The upload screen does show them,
because the recruiter has just picked those files; the blind ranking in M4 must not.

**Same file in two organisations is processed twice.** A shared cache would tell one
organisation that another already has a person's resume.

**Progress by polling the events table every half second.** Rejected for now: LISTEN/NOTIFY.
Polling is simpler and resumes exactly. Cost: two small queries a second per open page.

**An advisory lock orders events.** Identity values are handed out before commit, so without it
a reader could see event 7, remember it, and never see event 6 that committed later.

**Sessions in the database, not signed tokens.** Signing out really ends the session. Only a
hash of the token is stored.

**Rate limits in memory.** Right for one API process, wrong for several. Move them to Postgres
before running a second. Behind the Next.js proxy every visitor has the same address, and
Next.js passes on an `X-Forwarded-For` the visitor can forge, so the header is ignored unless
`TRUST_FORWARDED_FOR` is set for a proxy that overwrites it.

**The browser talks to one origin.** Next.js forwards `/api`. No CORS and plain `SameSite=Lax`
cookies. The API address is fixed when the web app is built; the container stage must pass it as
a build argument.

**Content-Security-Policy with a nonce.** Costs static rendering. These pages are behind sign-in,
so there was little to cache.

**Models own columns, migrations own the rest.** Policies, grants and constraints are written as
SQL in the migration; a test checks that the columns match the models.
