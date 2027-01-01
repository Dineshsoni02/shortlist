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

`pipeline.text_for_scoring` is the only way for later milestones to get resume text. It returns
the blind text, and only after a person has confirmed it (`documents.checked_at`). Nothing sets
that column yet: the screen for it belongs to M2.

## Language model

Off unless `LLM_EXTRACTION=true`. Then each resume is one call with a JSON schema, and one repair
if the answer does not fit. Values whose quote is not in the text are dropped. The worst-case cost
is booked against the organisation's daily cap before the call. Outage, cap or repeated failure
fall back to the rules, with a flag on the resume.
