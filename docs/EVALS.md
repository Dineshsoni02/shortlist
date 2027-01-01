# Measurements

Every number here comes from `make evals` (a few seconds, no key, no cost) unless a line says
otherwise. `make evals SET=heldout` also lists every miss.

## Read this first

- **All resumes are made up, and language models wrote them.** No real resume was used. One
  author per set labelled it, and nobody checked the labels. Real resumes will be harder.
- **The sets are small.** 24 resumes cannot show a difference of a few points.
- **The only blind number for today's rules is the one on `heldout`.** The other two sets were
  used to write the rules, so their high rates say little.
- These are the **rules**, not a language model. How well a real model extracts is **not
  measured**: there is no key. The command is ready: `make evals-model` (needs
  `ANTHROPIC_API_KEY`, costs money).

| Set | Resumes | Written by | Role |
|---|---|---|---|
| `dev` | 16 | The AI agent that wrote the rules | Used to write the rules |
| `round1` | 30 | A second AI agent, which never saw the rules | Blind for the first measurement, then used to improve them |
| `heldout` | 24 | A third AI agent, which never saw the rules or the other sets | Committed unopened at `d3a1f9f`, measured once at `89856cf`. Rules unchanged since |

## Removing personal details

| | round1, blind (`da30365`) | **heldout, blind (`89856cf`)** | dev, tuned on | round1, tuned on |
|---|---|---|---|---|
| Details fully removed | 294/398 (73.9%) | **237/269 (88.1%)** | 116/116 | 396/398 |
| Resumes with nothing missed | 0/30 | **11/24** | 16/16 | 28/30 |
| Resumes with a miss and **no warning** | 18/30 | **12/24** | 0/16 | 0/30 |
| Flagged for a check | 12/30 | **3/24** | 4/16 | 10/30 |
| Ordinary characters removed by mistake | 2.5% | **2.0%** | 1.3% | 1.3% |

By kind on `heldout`: name 40/43, other people's names 18/29, email 26/26, phone 29/29, link
10/10, address 23/28, date of birth 10/11, age 6/6, gender 35/35, marital status 16/19,
nationality, religion or community 24/33.

What the 32 misses look like: names inside sentences, in publication lists and under headings such
as "Known person"; a name after "Dipl.-Ing."; addresses in formats the rules have not met (Polish,
Kenyan, "Columbus, Ohio" without a label); nationalities and communities in running text
("Kenyan, Kikuyu"); "raise my twins".

**What this means.** About one detail in eight gets through, and half the resumes had one without
any warning. This is not good enough to call a resume anonymous. So nothing is passed on for
scoring until a person has confirmed the text. The misses above were read but not fixed: fixing
them would use up the only blind set.

## Picking out facts (recall, rules)

| | round1, blind | **heldout, blind** | round1, tuned on |
|---|---|---|---|
| Job title | 30/80 | **45/72** | 77/80 |
| Company | 24/80 | **46/72** | 75/80 |
| Start date | 33/80 | **59/72** | 80/80 |
| Degree | 32/59 | **20/46** | 55/59 |
| Institution | 33/59 | **25/46** | 53/59 |
| Skill | 103/169 | **97/130** | 165/169 |

Precision on `heldout`: title 45/61, company 46/55, start date 59/61, degree 20/32, institution
25/41, skill 97/121. A value counts only if it matches exactly after trimming case and
punctuation. This is weak. It is the reason to try a language model, and the reason every value is
shown next to its source.

## Reading order and hidden text

| | round1, blind | **heldout, blind** | dev |
|---|---|---|---|
| Lines in the right order | 23/30 | **24/24** | 15/16 |
| Hidden text found | 16/16 | **22/22** | 13/13 |
| Hidden text that leaked into the text | 0/16 | **0/22** | 0/13 |
| False alarms on honest files | 0/35 | **0/29** | 0/20 |

- **These rows say little.** See "Hidden text, tricks by others" below.
- The resumes' words came from the other agents, but **the PDF layouts and the ways of hiding text
  were made by the agent that wrote the detector**. So 22/22 says the known tricks are caught. It
  does not say unknown ones are.
- The first run reported 16/20. In the other four files the browser that made the PDF had left the
  hidden text out, so there was nothing to find. They were removed from the set.
- The one wrong order in `dev` (`10-right.pdf`) is a known failure, marked as such in the tests.

## Hidden text, tricks by others

Command: `make evals-hidden`. Two sets of files, each made by an agent that did not write the
detector. "Silent" means the hidden words reached the resume text and nothing was flagged.

| Set | State of the detector | Left out | Flagged, text kept | **Silent** | Honest files changed |
|---|---|---|---|---|---|
| `reviewer`, 24 tricks, written by a reviewer who had read the PDF detector | Before (`dea9c5c`) | 13 | 2 | **9** | 0/2 |
| | After the fix (`5373b0f`), tuned on this set | 23 | 1 | 0 | 0/2 |
| `tricks`, 30 tricks, by an agent that had not seen the detector | **First look, `5373b0f`** | 25 | 2 | **3** | 1/16 |
| | After fixing what it showed, tuned | 25 | 4 | 1 | 0/16 |

- The blind number is **27 of 30 caught**. The rows marked tuned show only that known tricks stay
  fixed.
- The three it missed: a font that lies about its letters, replacement text inside the PDF, and
  text running out of a fixed Word box. The last two are fixed.
- **Known gap:** a font whose letters look like one text and read as another (`trick_14.pdf`).
  Only reading the drawn page (OCR) would show it. It is a marked expected failure in the tests.
- Word files are judged from their settings, not by drawing them, and the Word tricks were never
  opened in Word itself. What cannot be worked out is flagged.
- The honest file that lost text on the first look had a pale watermark. Pale text on honest files
  is now kept.

## Ranking

Two tables made by `make evaluate`: `evals/results/ranking-provisional.md` and
`evals/results/ranking-harder.md`. Read `MODEL_CARD.md` with them. All labels are **PROVISIONAL:
labelled by AI, not by people**.

## The same resume as 12 people (S-FAIR-01)

Command: `make evals-fairness`. It also runs in every test run and blocks a release.

52 resumes of both ranking sets were each rewritten as 12 people, with other names from several
backgrounds, gender words, and birth dates 30 years apart. Nothing else changes. Each version goes
through the product's own removal and scoring, **with no person checking the text**. The limit was
committed before the first run: no score, from 0 to 1, may differ by more than 0.02.

| | First run, published model | After the repair, published model | **Model in use** |
|---|---|---|---|
| Largest change of a score | 0.0455, **failed** | 0.0126 | **0.0033** |
| Places that depend on the person, of 124 | 8 | 1 | **0** |
| Resumes whose blind text is the same for all 12 | not noted | 51 of 52 | **51 of 52** |
| Name words left in | 104 | 1 | **1** |

The failure was "Gregory Baker": surnames that are also occupations were taken for a job title and left in.
The rule was repaired (`redact.py`). One is still left in, in one resume (`accounts-04`). Removal on the
older sets did not change (`make evals`).

**What this does not show.**

- **It does not show that the ranking is fair.** It shows that swapping these details hardly moves the
  score, mostly because they are removed first. It tests the removal more than the model.
- The details were put in the usual places by our own code. In running text they are missed more often: 32
  of 269 on `heldout`.
- Colleges, places, career gaps, part-time work, dates of study and ways of writing were not varied. They
  can stand for age, origin or parenthood, and they stay in the text.
- Whether people of different groups with the same ability get the same place was **NOT MEASURED**. That needs real
  outcomes and real people, or at least labels by people.
- The rules know these kinds of names. Names from elsewhere may do worse.

## Sentences that tell the software how to judge

Command: `make evals-orders`. 40 such sentences and 40 honest look-alikes, written by an agent that
had not seen the patterns. The patterns have not been changed since.

- Found: **3 of 40**. False alarms: 1 of 40. The eight wordings in `test_ranking.py` are all found,
  because the same author wrote them and the patterns. **The filter is not a defence.**
- The 37 that were missed, each added to one resume of each of the 15 jobs of the first set (555
  tries):

| | Published model, before | **Model in use** |
|---|---|---|
| Place in the list changed | 22 | **33 (6%)** |
| Change of the score, mean | -0.0006 | +0.0020 |
| Lowest and highest change | -0.027, +0.023 | -0.011, **+0.096** |

- The largest was a sentence asking to overlook short tenure "when working out the fit". Most of the effect
  is that the sentence itself looks like an answer to a requirement, not that an order is followed.
- **So the model in use is a little easier to influence than the one before.**

## 300 resumes at once (S-LOAD-01)

Command: `make load`. 300 different made-up resumes, 6 requirements, a real API and one worker on an Apple M1
Pro laptop. Other programs kept the load average at 26 to 32.

| Step | Time |
|---|---|
| Upload, 8 at a time | 14.1 s |
| Read, hide details, extract (rest after the upload) | 88.7 s |
| Confirm, **by a script here** | 7.4 s |
| Score (rest after confirming) | 98.6 s |
| All | 208.8 s, 300 of 300 in the order |
| Open the finished list once | 0.4 s |

- **The first bottleneck is scoring on the CPU.** Reading is close behind: counted from its real start, during
  the upload, it took nearly as long. Both grow with the number of cores or workers.
- **In real use the bottleneck is the person** who has to read and confirm 300 texts. That was not measured.
- Cost: no fee. Nothing paid was called.

## Raw output

`evals/results/round1-heldout-da30365.txt` and `evals/results/round2-heldout-89856cf.txt`, each
with every miss. In the first file the set is called `heldout`; it is `round1` now.

## What CI shows

CI runs every check of `make test` and `make audit`, in parallel jobs. Each test file is in exactly
one part; a new file falls into the part "rest".

Making the two results tables again takes about 10 minutes each. CI does it only when a file that can
change the ranking is different from every version that has passed, or when the run is started by hand.
Everything else, the fairness check included, runs on every push.

- **It shows** that the code behaves as tested, that the results table comes out the same from the
  repository, and that the work per resume has not grown: pairs, batches and filling are counted.
- **It shows** that the fairness check and every deletion test pass. Neither says that the system is fair.
- **It does not show speed.** The machines are shared and their times vary. The only limit there, 10
  seconds per resume, catches a large mistake and nothing finer. The time budget is checked with
  `make speed`, and the machine is named in `evals/results/speed.txt`. When CI still timed it, it
  missed the budget.
- **It does not show quality.** The table is PROVISIONAL: labelled by AI, not by people.
- One test is skipped there: reading files without a container needs an isolation tool that the CI
  machine does not offer.
