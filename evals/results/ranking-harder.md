# Ranking results, harder set

**PROVISIONAL: labelled by AI, not by people**

The harder set: 8 lines of work that are not in the training data, 24 resumes each, many of them near misses on purpose. Jobs and resumes are made up, by two further AI agents. No writer or labeller saw the training data or any score. Agreement between two AI labellers is not human agreement: both are the same AI model in separate sessions, so it shows that the grades can be repeated, not that they are right.

16 jobs, 384 pairs of job and resume. Mean over jobs, with a bootstrap 95% interval over jobs.
Made by `make evaluate`.

| Method | nDCG@10 | MRR | Recall@10 | ms per resume |
|---|---|---|---|---|
| Random order | 0.346 [0.337, 0.356] | 0.458 [0.434, 0.480] | 0.416 [0.415, 0.418] | |
| BM25 keywords | 0.522 [0.459, 0.585] | 0.574 [0.411, 0.747] | 0.666 [0.584, 0.745] | 0 |
| Bi-encoder, not trained by us | 0.551 [0.479, 0.621] | 0.570 [0.406, 0.736] | 0.724 [0.655, 0.796] | 43 |
| Pretrained cross-encoder, scores 0 to 1 | 0.554 [0.508, 0.604] | 0.605 [0.449, 0.769] | 0.683 [0.599, 0.769] | 115 |
| Pretrained cross-encoder, raw scores | 0.574 [0.530, 0.618] | 0.676 [0.507, 0.839] | 0.716 [0.653, 0.782] | 115 |
| Fine-tuned, first attempt | 0.665 [0.577, 0.747] | 0.778 [0.604, 0.917] | 0.720 [0.639, 0.804] | 131 |
| Fine-tuned, second attempt | 0.770 [0.706, 0.825] | 0.927 [0.823, 1.000] | 0.857 [0.792, 0.919] | 266 |
| Large LLM as the ranker | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED |

Label status of every row: PROVISIONAL: labelled by AI, not by people.

## Comparisons

- Fine-tuned, second attempt against BM25 keywords: nDCG@10: better; MRR: better; Recall@10: better. nDCG@10 difference job by job: 0.249 [0.157, 0.335]
- Fine-tuned, second attempt against Bi-encoder, not trained by us: nDCG@10: better; MRR: better; Recall@10: no clear difference. nDCG@10 difference job by job: 0.219 [0.131, 0.307]
- Fine-tuned, second attempt against Pretrained cross-encoder, scores 0 to 1: nDCG@10: better; MRR: better; Recall@10: better. nDCG@10 difference job by job: 0.216 [0.134, 0.287]
- Fine-tuned, second attempt against Pretrained cross-encoder, raw scores: nDCG@10: better; MRR: no clear difference; Recall@10: better. nDCG@10 difference job by job: 0.196 [0.126, 0.254]
- Fine-tuned, second attempt against Fine-tuned, first attempt: nDCG@10: no clear difference; MRR: no clear difference; Recall@10: no clear difference. nDCG@10 difference job by job: 0.105 [0.034, 0.187]
- Switch rule (docs/TRAINING-2.md), nDCG@10, job by job: 0.216 [0.134, 0.287]
- Switch rule (docs/TRAINING-2.md), MRR, job by job: 0.322 [0.137, 0.492]

"Better" is written only when the two intervals do not overlap. The difference job by job is a finer test on the same jobs; it is shown for information and changes no wording.

## One requirement at a time (nDCG@10 of the resumes for that requirement)

| Method | nDCG@10 |
|---|---|
| BM25 keywords | 0.631 [0.592, 0.668] |
| Bi-encoder, not trained by us | 0.645 [0.599, 0.689] |
| Pretrained cross-encoder, scores 0 to 1 | 0.670 [0.637, 0.707] |
| Pretrained cross-encoder, raw scores | 0.694 [0.664, 0.730] |
| Fine-tuned, first attempt | 0.611 [0.560, 0.662] |
| Fine-tuned, second attempt | 0.763 [0.738, 0.787] |

## Is text found where it is, and only there?

| Method | Met (grade 3) and shown as found | Absent (grade 0) but shown as found |
|---|---|---|
| Pretrained cross-encoder, scores 0 to 1 | 57/661 (9%) | 10/1126 (1%) |
| Fine-tuned, first attempt | 593/661 (90%) | 701/1126 (62%) |
| Fine-tuned, second attempt | 180/661 (27%) | 36/1126 (3%) |

## By line of work (nDCG@10, 2 or 3 jobs each, so only a hint)

| Method | analyst | civil | dental | events | fundraising | library | safety | translation |
|---|---|---|---|---|---|---|---|---|
| Random order | 0.335 | 0.346 | 0.369 | 0.352 | 0.364 | 0.315 | 0.351 | 0.340 |
| BM25 keywords | 0.564 | 0.546 | 0.358 | 0.560 | 0.492 | 0.424 | 0.631 | 0.598 |
| Bi-encoder, not trained by us | 0.293 | 0.661 | 0.609 | 0.537 | 0.599 | 0.535 | 0.636 | 0.536 |
| Pretrained cross-encoder, scores 0 to 1 | 0.571 | 0.516 | 0.641 | 0.477 | 0.513 | 0.536 | 0.613 | 0.565 |
| Pretrained cross-encoder, raw scores | 0.590 | 0.635 | 0.618 | 0.617 | 0.576 | 0.432 | 0.617 | 0.507 |
| Fine-tuned, first attempt | 0.661 | 0.404 | 0.676 | 0.819 | 0.639 | 0.610 | 0.779 | 0.735 |
| Fine-tuned, second attempt | 0.600 | 0.821 | 0.743 | 0.789 | 0.824 | 0.744 | 0.827 | 0.816 |

## Agreement of the two labellers

PROVISIONAL: labelled by AI, not by people.
- requirements: weighted kappa 0.99, same grade in 548 of 576, two or more grades apart in 0
- overall: weighted kappa 0.99, same grade in 93 of 96, two or more grades apart in 0

## Speed on this machine, Pretrained cross-encoder, scores 0 to 1

- one resume: median 162 ms, slowest of 30 280 ms
- 100 resumes, one after another: 33.3 s, 31.9 CPU seconds
- 4080 pairs; arm64 CPU, 8 threads, no GPU

The local models have no price per use. The CPU seconds above, at your machine's price, are the cost per 100 resumes.
