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

## Reading resumes (M1)

**pypdfium2 for PDF.** pypdf gives text without reliable positions and cannot draw a page, and both
are needed here. PyMuPDF can do both but is AGPL. Docling was not used: it needs torch, and two
columns and tables can be solved with positions. Cost: reading order is our own code.

**Our own small DOCX reader, on lxml.** python-docx skips text boxes and does not say what is
hidden. Ours reads the XML with entities off and a size limit checked before unpacking.

**Hidden text is found by drawing the page twice,** with and without text. If nothing changes where
the text should be, a person cannot see it. Rejected: comparing colours, which misses text behind
a picture and flags white text on a dark header.

**No OCR.** A scan is refused with a reason. OCR would be one more large parser for hostile input.

**A new process for every file.** Cost: start-up time. Reading one resume of the development set
takes 0.25 s at the median, start-up included. A reused process could carry one file's damage
into the next.

**Personal details are removed before extraction, not after.** The plan says extract, then redact.
In that order a language model would see names and addresses it does not need. Cost: when redaction
removes too much, extraction loses it too.

**Redaction is rules only.** No model weights may be installed in this run, and the standards say
redaction must not rest on a language model alone. Cost: names and nationalities it does not know
are missed. See `EVALS.md`.

**Nothing reaches scoring until a person confirmed the blind text.** The first design held only
flagged resumes. On unseen resumes half had a miss and no flag, so the flag cannot carry that
weight. Cost: a person has to look at every resume. The user should decide if that is acceptable.

**Rules extract; the model is optional.** The system must run without a key. On unseen resumes the
rules are mediocre. Whether a model does better has not been measured.

**The daily cap books the worst case first** and settles afterwards, so parallel workers cannot
pass it together. Cost: near the cap the model is refused a little early.

**The held-out misses were read but not acted on.** Fixing them would be easy and would turn the
blind number into a tuned one. Improving the rules needs a third set to measure with.

## Scoring (M2)

**A person's check is enforced in three places.** `text_for_scoring` raises an error, nothing is
queued, and a database trigger refuses the score. The lead accepted 88% removal on that condition.
The person can also black out words; the replacement has the same length, so stored positions stay
right.

**No name-recognition model added.** It might catch more names. Whether it does is NOT MEASURED:
the old held-out misses have been read, so a claim needs a new blind set, and the person's check is
needed either way.

**One passage per job or section, and the best one counts.** Evidence and score can then never
disagree. Cost: a requirement met only by several jobs together, such as total years, is not
recognised. Adding a "total experience" passage from `dates.py` is the obvious next step.

**Long passages are split, never cut.** At most 200 tokens, so that with the longest requirement
allowed (300 characters) every pair fits 512 tokens whatever the script.

**A model written by hand instead of `transformers`.** About 150 lines, checked against the scores
on the model page. It keeps a large dependency out of the worker. Cost: another model family needs
new code.

**A second small queue.** The file queue is tied to one task per file. Scoring is per candidate and
can happen many times. Claiming moves the due time ahead, so there is no lease to renew.

**Ranking is calculated on request** from `pair_scores`. The plan lists a `rankings` table; storing
the order would only create a second truth to keep up to date. Explanations likewise.

**Instruction sentences: patterns kept, but not relied on.** They found 3 of 40 unseen wordings. They
stay because a flag helps the recruiter and false alarms are rare. They were not extended to fit
the 40.

**LangGraph only for the gated decision in M4.** The pipeline has no use for it.

**Retention is a setting, 90 days by default.** The owner of an installation sets and answers for
it. The job that deletes comes in M5.

**Requirements are suggested by rules** and saved only by a person. How good the suggestions are is
NOT MEASURED.

## The trained model (M3)

These entries describe the first attempt. The model in use today came later: "The second training"
below.

**The fine-tuned model is not used.** It ranks worse than the one it started from. Keeping it in use
because it was the plan's "contribution" would harm the person reading the list.

**It was not trained again after the test.** An obvious idea for a better run exists (see the model
card). Trying it against the same test set would be tuning on it.

**Three top layers trained, not all.** The saved file is 11 MB and fits in git, and 576 passages are
few. All six layers were not tried.

**The pretrained model stays in use although the bi-encoder is level with it and about four times
cheaper.** Reason: no clear difference either way, and the cross-encoder is what the plan, the
evidence view and the tests are built around. With labels by people this should be decided again,
and the cheaper one should win a tie.

**The product does not say "not found" with the model in use.** Measured, it recognises 15% of the
requirements that are met, so "not found" would be untrue for most of them. It says "no clear
match" and shows the closest text. Cost: S-EVD-03 in its strict form waits for a model whose low
scores mean something.

**Speed.** Budget on a CPU, for 6 requirements: 1 second for one resume, 60 seconds for 100.
`make speed` checks it and names the machine. CI cannot: on a shared machine a time limit fails at
random. There, `test_S_ML_07` counts the work instead: pairs, batches, and tokens run per token of
text. A limit of 10 seconds per resume only catches a large mistake. Pairs of similar length now run
together in batches of 8, which removed most of the filling. No quantisation: not needed.

**Intervals over jobs, 10,000 draws, fixed seed.** The difference job by job is printed as well but
does not change the wording.

## The second training (M4)

**The trained model is in use**, because the rule written before the training was met in all five
points (`TRAINING-2.md`). Rejected: waiting for labels by people. They may never come, the rule was
agreed, and the model can be changed back with one setting. Cost: the gain may partly be the taste of
the one AI model that wrote and graded everything.

**No third attempt**, whatever idea comes up. Each look at the same tests makes them worth less.

**The more sensitive model was kept although text aimed at the software moves it more** (33 of 555
places, before 22). The rule did not name this. Changing the rule after seeing the result would be
worse. The number is on the screen.

**No levels of certainty on the screen.** Strong, partial and weak did not hold up. There are two
states, "Likely about this" and "Not verified", and always the closest text.

**Total years are shown, not scored.** Scoring them made the validation value fall.

## Decisions by people (M4)

**LangGraph only for the decision step,** with the saved state in Postgres. It gives the pause that
survives a restart. Everything else stays in the queue. Cost: 18 more packages.

**The order of work is in code, not chosen by a model.** So there is no loop that could run away; the
limit of steps is there all the same.

**Confirming is a second request by the same person.** A second person would be safer. Small teams do not
have one, so it would be skipped or faked.

**trajcheck runs in the tests only.** It checks the recorded steps: no status change without an approval
before it. The wheel is in `backend/vendor/` with its hash in the lock file, because it is published nowhere.

**Weights are saved as they are moved,** not with a button, because they only change the arithmetic. They
belong to the job, so colleagues see the same order.

## Deletion (M5)

**Rows at once, files by the worker.** A file cannot be part of a transaction. A trigger notes it, so no way of
deleting can forget it. Once an hour the worker also looks for files that nothing points to.

**Deletions are repeated after a restore,** from a log outside the database. Rejected: taking the person out
of old backups, which would mean rewriting them.

**A restore goes only into a new database.** It can never overwrite anything.

**The activity log stays after a deletion.** Somebody has to be able to show that the deletion happened. It
holds random ids only.

**The demo is an ordinary organisation that ends.** The same rules, screens and deletion apply, so there
is no second code path that could leak. Cost: a visitor has to confirm a text like a recruiter.

## Fairness (M5)

**The limit for S-FAIR-01, written before the first run.** The same resume is rewritten as 12 people
with other names, gender words and birth dates, and goes through the product's own steps with nobody
checking the text. No total score, from 0 to 1, may differ by more than 0.02 between two of them.
More than that blocks a release. How often the place in the list depends on the person is reported
next to it. Everybody reads the number that came out, not only "passed".
