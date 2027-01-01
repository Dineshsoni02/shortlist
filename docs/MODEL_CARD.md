# Model card

**PROVISIONAL: labelled by AI, not by people.** That holds for every number on this page.

## In short

- **In use: the pretrained model, not ours.** `ms-marco-MiniLM-L6-v2`, a small cross-encoder, as
  published (Apache-2.0).
- **Our fine-tuned model is worse and is not used.** nDCG@10 0.747 against 0.856. It is kept in
  `ml/models/tuned/` so that the result can be checked.
- The untrained bi-encoder, which costs a fraction, is level with the model in use: no clear
  difference.

## What it does

It reads one requirement and one passage of a resume and returns a number: higher means the passage
looks more like an answer to the requirement. The best passage per requirement is the evidence, and
the weighted mean over the requirements orders the list. The number is not a probability and is
never shown as a percentage.

**Meant for:** helping a person decide which resumes to read first, with the evidence in view.
**Not meant for:** rejecting anybody, deciding alone, comparing people across jobs, or any use on
real applicants before people have labelled a test set.

## Results

`make evaluate` prints this table. Full output with comparisons:
`evals/results/ranking-provisional.md`.

| Method | nDCG@10 | MRR | Recall@10 |
|---|---|---|---|
| Random order | 0.440 [0.429, 0.452] | 0.468 [0.446, 0.491] | 0.668 [0.666, 0.670] |
| BM25 keywords | 0.791 [0.734, 0.849] | 0.889 [0.767, 1.000] | 0.928 [0.844, 1.000] |
| Bi-encoder, not trained by us | 0.874 [0.840, 0.908] | 1.000 [1.000, 1.000] | 0.983 [0.950, 1.000] |
| Pretrained cross-encoder, scores 0 to 1 | 0.856 [0.824, 0.888] | 0.967 [0.900, 1.000] | 0.983 [0.950, 1.000] |
| Pretrained cross-encoder, raw scores | 0.873 [0.840, 0.904] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] |
| Fine-tuned cross-encoder | 0.747 [0.669, 0.827] | 0.728 [0.572, 0.878] | 0.967 [0.900, 1.000] |
| Large LLM as the ranker | NOT MEASURED | NOT MEASURED | NOT MEASURED |

Label status: PROVISIONAL: labelled by AI, not by people. Mean over 15 jobs, bootstrap 95% interval
over jobs. "Better" and "worse" are written only when two intervals do not overlap.

- Fine-tuned against pretrained: nDCG@10 **no clear difference** by that rule (the intervals
  touch), MRR **worse**. Compared job by job, nDCG@10 is lower by 0.109 [0.024, 0.195].
- Fine-tuned against the bi-encoder, and against the raw pretrained scores: **worse** in nDCG@10
  and MRR.
- Pretrained against BM25 and the bi-encoder: no clear difference.
- The large language model was not run: there is no key. So "approaches the quality of a large
  model" is **not** something this project can say.

**This test is easy.** Each job has 15 resumes, of which about 9 clearly do not fit. Random order
already reaches a Recall@10 of 0.668, and several methods reach 1.000 in MRR or Recall@10, which
leaves no room to show an improvement there. Only nDCG@10 separates the methods.

## The bands

| Method | Met (grade 3) and shown as partial or strong | Absent (grade 0) but shown so |
|---|---|---|
| Pretrained cross-encoder, scores 0 to 1 | 55/364 (15%) | 3/642 (0%) |
| Fine-tuned cross-encoder | 290/364 (80%) | 351/642 (55%) |

A recruiter would read words, not scores. For the model in use the limits were set by hand, because
on the validation passages its scores do not follow the grades.

**When it says "partial" or "strong" it is nearly always right; but it says so for only 15% of the
requirements that are met.** A low score does not mean that something is missing. So for this model
the product never says "not found". It says "not verified: no clear match" and shows the closest
text. This wording was chosen after seeing the table; no limit was changed.

The fine-tuned model finds more (80%), but also claims 55% of what is not there.

## Data

| | What | Made by | Graded by |
|---|---|---|---|
| Test | 15 jobs in 5 lines of work, 75 resumes, 225 pairs, 7 grades each | Two AI agents | One AI agent per half; another graded 4 jobs (60 pairs) again |
| Training | 24 jobs, 96 requirements, 576 passages | Two other AI agents | The agent that wrote the passage |
| Validation | 8 more jobs, 32 requirements, 192 passages | The same two | The same |

- No real person's resume was used. Nothing uploaded to the product is ever used for training.
- **Training grades come from how each passage was written**: the agent wrote a passage for a grade.
  Nobody checked them. No production language model was distilled.
- The split is by job. Writers and labellers did not see each other's work, the product's code or
  any score. The test set was committed (`6dfb581`) before the first training run.
- **All agents are the same AI model in separate sessions.** So the two labellers agree almost
  perfectly (weighted kappa 0.97 on requirements, 1.00 overall). That says the grades can be
  repeated. It does not say they are right, and it is not human agreement.
- The same 15 resumes serve all 3 jobs of a line of work, so the 15 jobs are not fully independent
  and the true intervals are somewhat wider. A percentile bootstrap over only 15 jobs is also a
  little too narrow (`test_S_ML_04`).
- Some lines of work, such as nursing and back-end development, occur in training and in the test,
  with different jobs and texts.

## Training

Plain PyTorch, `ml/train.py`. The top 3 of 6 layers were trained: a ranking loss on pairs of
passages plus a loss on the level of the score, AdamW with warm-up, gradient clipping, early
stopping on validation. Three settings were written down before the first run and tried once each;
the one with the lowest validation loss was kept. All settings and logs: `ml/models/tuned/training.json`.

- Time: 28.6 + 25.0 + 25.1 s, 79 s in all, on the GPU of an Apple laptop (MPS).
- On validation it looked like a success: passage pairs in the right order went from 45% to 89%,
  kappa with the grades from -0.16 to 0.79.
- MPS is not guaranteed to give the same last digits twice. On the CPU the same seed gives the same
  weights (`test_S_ML_02`).
- No mixed precision in training: not tested, so left out. Weights are saved in half precision.

**Why it got worse, as far as we can tell.** The training passages are about 30 words, and many
wrong ones repeat the words of the requirement on purpose. The pretrained model falls for these:
45% is below chance. Training taught the model to distrust shared words. In the whole resumes of
the test, shared words are mostly honest. This is a guess from the data. It was not tested, and the
model was not trained again, because choosing by the test result would spoil the test set.

**What would have to change** before another try: training passages cut from whole resumes by the
product's own code, a validation set of whole resumes, and a new test set, best labelled by people.

## Limits and fairness

- **Not tested for fairness.** The test that swaps names and gendered words comes with M5. Nothing
  here shows that the ranking treats groups equally.
- Personal details are removed before scoring, but not completely: 88% on unseen made-up resumes. A
  person has to confirm each text. College names, gaps and dates stay and can hint at age or origin.
- **Years are not added up across jobs.** Each job is its own passage, so "5 years of X" spread over
  three jobs is not recognised.
- A resume that copies the wording of the job scores well.
- English only. Other languages are not tested.
- The pretrained weights were trained on MS MARCO, which Microsoft offers for non-commercial
  research only. Get legal advice before commercial use (`LICENSES.md`).

## Cost and speed

`make speed`, on an **Apple M1 Pro** (10 cores, 8 threads, CPU only), 6 requirements. Other programs
were busy on the machine in both runs. The last run is in `evals/results/speed.txt`.

| Load average | One resume, median | Slowest | 100 resumes | CPU seconds for 100 |
|---|---|---|---|---|
| 31 to 35 | 88 ms | 158 ms | 8.8 s | 20.6 |
| 52 to 60 | 214 ms | 1573 ms | 30.7 s | 29.2 |

The budget, 1 s for one resume (median) and 60 s for 100, was met in both. It is not guaranteed on a
loaded machine: in one run of `make evaluate`, 100 resumes took 65.1 s.

**On GitHub's shared machine the budget was missed**: 1124 ms and 102.2 s, before the work was cut
by about 45% (less filling in the batches). It has not been timed there since.

Cost per 100 resumes: no fee, only the CPU time. Large language model: NOT MEASURED.

## When people have labelled

Follow `LABELLING.md`, set `RANKING_SET=human` in `.env` and run `make evaluate`. No code changes.
