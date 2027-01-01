# Model card

**PROVISIONAL: labelled by AI, not by people.** That holds for every number on this page.

## In short

- **In use: our second fine-tuned model**, `shortlist-tuned-2`. It starts from
  `ms-marco-MiniLM-L6-v2`, a small cross-encoder (Apache-2.0); its top 3 of 6 layers were trained on
  made-up text.
- On a harder test set it ranks better than the published model: nDCG@10 0.770 against 0.554. On
  the first test set there is no clear difference: 0.903 against 0.856.
- **The same AI model wrote and graded the training data and both tests**, in separate sessions. Part
  of the gain can be that shared taste. Only labels by people can settle it.
- It was the second attempt, and by a rule written beforehand the last. **The first attempt ranked
  worse on the first set (0.747) and was not used.** Plan, rule and outcome: `TRAINING-2.md`.

## What it does

It reads one requirement and one passage of a resume and returns a number: higher means the passage
looks more like an answer to the requirement. The best passage per requirement is the evidence, and
the weighted mean over the requirements orders the list. The number is not a probability and is
never shown as a percentage.

**Meant for:** helping a person decide which resumes to read first, with the evidence in view.
**Not meant for:** rejecting anybody, deciding alone, comparing people across jobs, or any use on
real applicants before people have labelled a test set.

## Results

`make evaluate` prints both tables. Full output with comparisons: `evals/results/`.

**First set:** 15 jobs in 5 lines of work, 15 resumes each. Easy: random order already reaches a
Recall@10 of 0.668, and some of its lines of work also occur in the training data.

| Method | nDCG@10 | MRR | Recall@10 |
|---|---|---|---|
| Random order | 0.440 [0.429, 0.452] | 0.468 [0.446, 0.491] | 0.668 [0.666, 0.670] |
| BM25 keywords | 0.791 [0.734, 0.849] | 0.889 [0.767, 1.000] | 0.928 [0.844, 1.000] |
| Bi-encoder, not trained by us | 0.874 [0.840, 0.908] | 1.000 [1.000, 1.000] | 0.983 [0.950, 1.000] |
| Pretrained cross-encoder, scores 0 to 1 | 0.856 [0.824, 0.888] | 0.967 [0.900, 1.000] | 0.983 [0.950, 1.000] |
| Pretrained cross-encoder, raw scores | 0.873 [0.840, 0.904] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] |
| Fine-tuned, first attempt | 0.747 [0.669, 0.827] | 0.728 [0.572, 0.878] | 0.967 [0.900, 1.000] |
| Fine-tuned, second attempt | 0.903 [0.868, 0.935] | 0.967 [0.900, 1.000] | 0.983 [0.950, 1.000] |
| Large LLM as the ranker | NOT MEASURED | NOT MEASURED | NOT MEASURED |

**Second set, harder:** 16 jobs in 8 lines of work that are not in the training data, 24 resumes each,
many near misses. Written and frozen before the second training.

| Method | nDCG@10 | MRR | Recall@10 |
|---|---|---|---|
| Random order | 0.346 [0.337, 0.356] | 0.458 [0.434, 0.480] | 0.416 [0.415, 0.418] |
| BM25 keywords | 0.522 [0.459, 0.585] | 0.574 [0.411, 0.747] | 0.666 [0.584, 0.745] |
| Bi-encoder, not trained by us | 0.551 [0.479, 0.621] | 0.570 [0.406, 0.736] | 0.724 [0.655, 0.796] |
| Pretrained cross-encoder, scores 0 to 1 | 0.554 [0.508, 0.604] | 0.605 [0.449, 0.769] | 0.683 [0.599, 0.769] |
| Pretrained cross-encoder, raw scores | 0.574 [0.530, 0.618] | 0.676 [0.507, 0.839] | 0.716 [0.653, 0.782] |
| Fine-tuned, first attempt | 0.665 [0.577, 0.747] | 0.778 [0.604, 0.917] | 0.720 [0.639, 0.804] |
| Fine-tuned, second attempt | 0.770 [0.706, 0.825] | 0.927 [0.823, 1.000] | 0.857 [0.792, 0.919] |
| Large LLM as the ranker | NOT MEASURED | NOT MEASURED | NOT MEASURED |

Label status of both: PROVISIONAL: labelled by AI, not by people. Mean over jobs, bootstrap 95%
interval over jobs. "Better" is written only when two intervals do not overlap.

- Second attempt against the published model as the product ran it (scores 0 to 1): **better** on the
  harder set in all three measures; **no clear difference** on the first set.
- Against BM25 and the bi-encoder, nDCG@10: **better** on the harder set. On the first set better
  than BM25, no clear difference to the bi-encoder.
- Against the first attempt: no clear difference on the harder set, better on the first.
- The large language model was not run: there is no key. So "approaches the quality of a large
  model" is **not** something this project can say.

## What the screen may say

| Method | Set | Met (grade 3) and shown as found | Absent (grade 0) but shown as found |
|---|---|---|---|
| Published | first | 55/364 (15%) | 3/642 (0%) |
| | harder | 57/661 (9%) | 10/1126 (1%) |
| First attempt | first | 290/364 (80%) | 351/642 (55%) |
| | harder | 593/661 (90%) | 701/1126 (62%) |
| **Second attempt, in use** | first | 92/364 (25%) | 11/642 (2%) |
| | harder | 180/661 (27%) | 36/1126 (3%) |

**It recognises about one met requirement in four.** So the product says only "Likely about this" or
"Not verified", always shows the closest text, never says that something is missing, and has no
levels such as strong or weak. A person has to read it.

## Data

| | What | Made by | Graded by |
|---|---|---|---|
| First test | 15 jobs, 75 resumes, 225 pairs, 7 grades each | Two AI agents | One AI agent per half; another graded 60 pairs again |
| Harder test | 16 jobs, 192 resumes, 384 pairs, 7 grades each | Two further AI agents | Two others; another graded 96 pairs again |
| Validation | 8 jobs, 64 resumes, 128 pairs | One AI agent | Another |
| Training, close passages | 24 jobs, 96 requirements, 576 passages | Two other AI agents | The agent that wrote the passage |
| Training, unrelated passages | 2,849 pairs with grade 0, out of 3,840 | Taken from the line above | An AI agent left out every pair with any support |

- No real person's resume was used. Nothing uploaded to the product is ever used for training.
- No production language model was distilled.
- The split is by job. Writers and labellers did not see the training data, the code or any score.
  Both test sets were committed before the training they judge (`6dfb581`, `33515c0`).
- **All agents are the same AI model in separate sessions.** So two labellers agree almost perfectly
  (weighted kappa 0.97 to 1.00). That says the grades can be repeated. It does not say they are
  right, and it is not human agreement.
- The resumes of a line of work serve 2 or 3 jobs each, so the jobs are not fully independent and
  the true intervals are somewhat wider. A percentile bootstrap over so few jobs is also a little too
  narrow (`test_S_ML_04`).

## Training

Plain PyTorch. The top 3 of 6 layers: a ranking loss on pairs of passages plus a loss on the level of
the score, AdamW with warm-up, gradient clipping, early stopping.

**First attempt** (`ml/train.py`): only passages close to the requirement. Passage pairs in the right
order went from 45% to 89% on validation, and whole resumes ranked worse. It had never seen an
unrelated passage, and rated many of them high.

**Second attempt** (`ml/train2.py`): the same passages, plus 10 unrelated ones per requirement drawn
in each epoch. The epoch and the setting were chosen by ranking whole resumes of a validation set.
Learning rate 3e-5, 7 epochs, 137 s for everything that was tried, on the GPU of an Apple laptop.

MPS is not guaranteed to give the same last digits twice. On the CPU the same seed gives the same
weights (`test_S_ML_02`). Weights are saved in half precision.

## Limits and fairness

- **One narrow check was made, S-FAIR-01**: the same resume with other names, gender words and ages.
  It passed (`EVALS.md`). It does not show that groups of people are treated equally, and nothing
  here does.
- Personal details are removed before scoring, but not completely: 88% on unseen made-up resumes. A
  person has to confirm each text. College names, gaps and dates stay and can hint at age or origin.
- **Text aimed at the software moves it a little**: 33 of 555 places changed, more than with the
  published model (22).
- **Years are not added up across jobs** for the score. The total is shown next to the requirement.
- A resume that copies the wording of the job scores well.
- English only. Other languages are not tested.
- The published weights, where training started, were trained on MS MARCO, which Microsoft offers for
  non-commercial research only. Get legal advice before commercial use (`LICENSES.md`).

## Cost and speed

`make speed`, on an **Apple M1 Pro** (10 cores, 8 threads, CPU only), 6 requirements. Other programs
were busy on the machine every time. The last run is in `evals/results/speed.txt`. Both models have the
same size, so their times differ only by what else was running.

| Model | Load average | One resume, median | Slowest | 100 resumes | CPU seconds for 100 |
|---|---|---|---|---|---|
| Published | 31 to 35 | 88 ms | 158 ms | 8.8 s | 20.6 |
| Published | 52 to 60 | 214 ms | 1573 ms | 30.7 s | 29.2 |
| **In use** | 42 to 51 | 284 ms | 1082 ms | 32.6 s | 29.9 |

The budget, 1 s for one resume (median) and 60 s for 100, was met each time. It is not guaranteed on a
loaded machine: in one run of `make evaluate`, 100 resumes took 65.1 s.

**On GitHub's shared machine the budget was missed**: 1124 ms and 102.2 s, before the work was cut
by about 45% (less filling in the batches). It has not been timed there since.

Cost per 100 resumes: no fee, only the CPU time. Large language model: NOT MEASURED.

## When people have labelled

Follow `LABELLING.md`, set `RANKING_SET=human` in `.env` and run `make evaluate`. No code changes.
