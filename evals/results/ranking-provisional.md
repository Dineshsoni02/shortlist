# Ranking results, provisional set

**PROVISIONAL: labelled by AI, not by people**

Jobs and resumes are made up, by two further AI agents. Agreement between two AI labellers is not human agreement: here both are the same AI model in separate sessions, reading resumes written to be clear, so it shows that the grades can be repeated, not that they are right.

15 jobs, 225 pairs of job and resume. Mean over jobs, with a bootstrap 95% interval over jobs.
Made by `make evaluate`.

| Method | nDCG@10 | MRR | Recall@10 | ms per resume |
|---|---|---|---|---|
| Random order | 0.440 [0.429, 0.452] | 0.468 [0.446, 0.491] | 0.668 [0.666, 0.670] | |
| BM25 keywords | 0.791 [0.734, 0.849] | 0.889 [0.767, 1.000] | 0.928 [0.844, 1.000] | 0 |
| Bi-encoder, not trained by us | 0.874 [0.840, 0.908] | 1.000 [1.000, 1.000] | 0.983 [0.950, 1.000] | 83 |
| Pretrained cross-encoder, scores 0 to 1 | 0.856 [0.824, 0.888] | 0.967 [0.900, 1.000] | 0.983 [0.950, 1.000] | 414 |
| Pretrained cross-encoder, raw scores | 0.873 [0.840, 0.904] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 414 |
| Fine-tuned cross-encoder | 0.747 [0.669, 0.827] | 0.728 [0.572, 0.878] | 0.967 [0.900, 1.000] | 406 |
| Large LLM as the ranker | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED |

Label status of every row: PROVISIONAL: labelled by AI, not by people.

## Comparisons

- Fine-tuned cross-encoder against BM25 keywords: nDCG@10: no clear difference; MRR: no clear difference; Recall@10: no clear difference. nDCG@10 difference job by job: -0.045 [-0.164, 0.079]
- Fine-tuned cross-encoder against Bi-encoder, not trained by us: nDCG@10: worse; MRR: worse; Recall@10: no clear difference. nDCG@10 difference job by job: -0.127 [-0.215, -0.043]
- Fine-tuned cross-encoder against Pretrained cross-encoder, scores 0 to 1: nDCG@10: no clear difference; MRR: worse; Recall@10: no clear difference. nDCG@10 difference job by job: -0.109 [-0.195, -0.024]
- Fine-tuned cross-encoder against Pretrained cross-encoder, raw scores: nDCG@10: worse; MRR: worse; Recall@10: no clear difference. nDCG@10 difference job by job: -0.127 [-0.211, -0.045]

"Better" is written only when the two intervals do not overlap. The difference job by job is a finer test on the same jobs; it is shown for information and changes no wording.

## One requirement at a time (nDCG@10 of the resumes for that requirement)

| Method | nDCG@10 |
|---|---|
| BM25 keywords | 0.745 [0.717, 0.772] |
| Bi-encoder, not trained by us | 0.775 [0.739, 0.806] |
| Pretrained cross-encoder, scores 0 to 1 | 0.759 [0.728, 0.792] |
| Pretrained cross-encoder, raw scores | 0.803 [0.783, 0.823] |
| Fine-tuned cross-encoder | 0.685 [0.638, 0.732] |

## Are the bands right?

| Method | Met (grade 3) and shown as partial or strong | Absent (grade 0) but shown so |
|---|---|---|
| Pretrained cross-encoder, scores 0 to 1 | 55/364 (15%) | 3/642 (0%) |
| Fine-tuned cross-encoder | 290/364 (80%) | 351/642 (55%) |

## By line of work (nDCG@10, 3 jobs each, so only a hint)

| Method | accounts | backend | maintenance | nursing | sales |
|---|---|---|---|---|---|
| Random order | 0.427 | 0.464 | 0.439 | 0.437 | 0.435 |
| BM25 keywords | 0.806 | 0.754 | 0.832 | 0.655 | 0.910 |
| Bi-encoder, not trained by us | 0.853 | 0.859 | 0.903 | 0.884 | 0.869 |
| Pretrained cross-encoder, scores 0 to 1 | 0.845 | 0.837 | 0.873 | 0.821 | 0.904 |
| Pretrained cross-encoder, raw scores | 0.799 | 0.879 | 0.917 | 0.864 | 0.909 |
| Fine-tuned cross-encoder | 0.608 | 0.718 | 0.713 | 0.924 | 0.771 |

## Agreement of the two labellers

PROVISIONAL: labelled by AI, not by people.
- requirements: weighted kappa 0.97, same grade in 337 of 360, two or more grades apart in 1
- overall: weighted kappa 1.00, same grade in 60 of 60, two or more grades apart in 0

## Speed on this machine, Pretrained cross-encoder, scores 0 to 1

- one resume: median 100 ms, slowest of 30 132 ms
- 100 resumes, one after another: 9.4 s, 21.5 CPU seconds
- 3432 pairs; arm64 CPU, 8 threads, no GPU

The local models have no price per use. The CPU seconds above, at your machine's price, are the cost per 100 resumes.
