# How it works

```
browser ── Next.js (one origin, strict CSP) ── FastAPI ── Postgres 17 (row-level security)
                                                  │            │ queue: rows with leases
                                            encrypted files ── worker ── parser process (cut off)
```

## One file, step by step

1. **Upload.** One file per request. The type is read from the bytes, not the name. The file is
   encrypted on disk and a task row is written in the same transaction as the candidate.
2. **Read** (`parsing/`). The worker gives the bytes to a new process that has no network, no
   secrets and hard limits. It returns lines in reading order, hidden text kept apart, and notes.
3. **Hide personal details** (`redact.py`). Rules only. Produces the blind text and a map between
   positions in the blind and the original text.
4. **Pick out facts** (`extract.py`, or `llm.py` when switched on). Works on the blind text only.
   Each item keeps its position in both texts and its page.
5. **Count experience** (`dates.py`). Plain code adds up the periods; overlaps count once.
6. **Store.** Texts and values are encrypted. Everything commits together with the task's status,
   so a crash leaves either all of the result or none.

## From a confirmed text to a ranking

1. **Confirm.** A person reads the blind text, blacks out what was missed and confirms it. Only
   then is a row written to `scoring_tasks`.
2. **Cut** (`ranking/passages.py`). One passage per job in the experience section, one per other
   section. Personal details, references and interests are not used. Long pieces are split, never
   cut off.
3. **Score** (`ranking/engine.py`, in the worker). Every requirement against every passage, by a
   small cross-encoder on the CPU. Each score is stored with the model version and the position of
   its passage.
4. **Rank** (`ranking/score.py`). The best passage per requirement gives the score and is the
   evidence. The total is the weighted mean; a must-have starts at weight 2, the rest at 1. This is
   arithmetic on stored scores, so changing a weight does not run the model.
5. **Show** (`GET /api/jobs/{id}/ranking`). Everyone is listed, also those not yet confirmed. A
   requirement without a clear match says "not verified" and shows the closest text. The screen
   comes in M4.

`pipeline.text_for_scoring` is the only way to get resume text for scoring. It raises an error for
an unconfirmed text, and a database trigger refuses scores for one.

A scoring task has no lease to renew: claiming it moves its due time two minutes ahead, so it comes
back if the worker dies. A result is stored only if the claim is still the current one.

## From the ranking to a decision

1. **Look.** The ranking, the evidence of one resume, or up to three side by side. Resumes have a number,
   never a name. Nothing is left out: what was not checked or could not be scored is listed too.
2. **Ask** (`decisions.py`). The recruiter picks a status. A LangGraph workflow checks it, saves the question
   and stops. Its state is in Postgres, so a restart changes nothing.
3. **Confirm.** A second request answers the question. The saved values are used, never new ones.
4. **Check again and do it.** Status, decision record and activity log are written in one transaction.

## Deleting

`deletion.py`. Rows go in one transaction; foreign keys and two triggers take along everything that hangs on them
and note the files. The worker removes the files, writes `deletions.log`, and looks every minute for what is past its
time. `scripts/backup.py` applies that log again after a restore.

## Demo

`POST /api/demo` makes an organisation with an end time and signs the visitor in. From there it is the ordinary app
with smaller limits.

## Language model

Off unless `LLM_EXTRACTION=true`. Then each resume is one call with a JSON schema, and one repair
if the answer does not fit. Values whose quote is not in the text are dropped. The worst-case cost
is booked against the organisation's daily cap before the call. Outage, cap or repeated failure
fall back to the rules, with a flag on the resume.
