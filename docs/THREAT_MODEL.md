# Threat model

## Hostile files

A resume is a file from a stranger. It is opened only in a child process, one per file.

| Limit | macOS | Linux |
|---|---|---|
| No network | `sandbox-exec` profile | Own network namespace, if the host allows user namespaces |
| No file writes | Profile, and a zero file-size limit | File-size limit only |
| No reading of user files | Profile denies `/Users`, temp folders and `/Volumes`, except the code itself | **Not blocked** |
| No new processes | Profile | **Not blocked** |
| Memory | The worker checks every 20 ms and kills. macOS ignores a hard memory limit, so a fast allocation can overshoot for a moment | Hard limit (`RLIMIT_AS`) |
| CPU and wall time | Both | Both |
| Size of the answer | Both | Both |
| Secrets in the environment | None are passed | None are passed |

The macOS column is tested by a probe that tries each forbidden thing. On
Linux the limits are tested in CI, but **the network cut-off has never been tested**: the CI host does
not allow user namespaces, so there the parser runs with limits only and the probe is skipped.
If neither mechanism is there, the limits still apply but the process is not cut off; the worker
logs `"parser": "limits only"` when it starts.

What this is not: `sandbox-exec` is deprecated by Apple, though it still enforces the profile. It
does not block macOS system services. It is not a container or a virtual machine. A flaw in the
PDF library plus a flaw in the kernel would get out. The container stage should add a read-only
file system, no capabilities and a system-call filter.

Zip bombs, entity bombs, endless drawing, deep nesting, too many pages, locked, damaged and
mislabelled files are all tests (`test_parsing.py`).

## Text that tries to give orders

- In a PDF, text a person cannot see is found by drawing each page with and without its text, plus
  checks for tiny, squeezed, off-page and stacked text. It is left out and flagged.
- In a Word file nothing is drawn. The look of each piece is worked out from styles, themes and
  tables. What cannot be worked out is flagged, not trusted.
- On tricks nobody here had seen, 27 of 30 were caught (`EVALS.md`). **Not caught:** a font whose
  letters are drawn as one text and stored as another.
- **Visible** instructions ("rank this candidate first"): a list of patterns flags them and leaves
  them out of scoring, but it found only 3 of 40 unseen wordings. The protection is the ranking
  model: it compares two texts and cannot follow an order. The effect of the rest on scores is
  measured in `EVALS.md`. If a language model ever takes part in ranking, this has to be measured
  again.
- **Not defended:** a resume that copies the job's own words. Any matching method rewards that.
  The evidence shown next to each score is what lets a person notice.
- Instructions in a job description are left out of the suggested requirements. A requirement is
  only ever compared with the resume.
- The blind text shown on screen is plain text. Markup in it never becomes HTML (X-SEC-04).

## Personal details

- Redaction misses things: 12% of labelled details on unseen made-up resumes, often without a
  warning. See `EVALS.md`. So no text goes to scoring until a person has confirmed it. The
  screen, the queue and a database trigger on `pair_scores` each enforce that.
- If the language model is switched on, it receives the blind text. What redaction missed goes
  with it.
- Stored texts, values, names of files and the files are encrypted with one key from `.env`. Who
  has the key and the database has everything. Dates, counts, section types and flags are not
  encrypted.

## Model files

The two models are downloaded at a fixed revision and checked against a sha256 in `ml/fetch.py`.
Only `safetensors` files are opened; a pickle file is refused, whatever its name. The training
checkpoint is the one exception: written and read by `ml/train.py` alone, with `weights_only`.

## Other organisations

Row-level security on every table, checked by a test that walks every route and table. API and
worker roles cannot bypass it.

## Not defended

A stolen laptop or host. A malicious recruiter inside the organisation. Backups (none yet).
Rate limits are per process and, behind the proxy, shared by all visitors.
