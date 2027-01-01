# Second and last training attempt: the plan

Written and committed before any new data was made and before any training. What comes out is added
at the end and in `MODEL_CARD.md`. Nothing above "Outcome" is changed afterwards.

**All labels here are PROVISIONAL: made by AI, not by people.**

## Hypothesis

The score of a resume is the best of about 16 passages, and most of them have nothing to do with the
requirement. The first training showed only six passages per requirement, all close to it. So the
model never learned to say "unrelated". A count on the first test set supports this: for
requirements graded absent, the fine-tuned model scored 436 of 3,679 passages above 0.5, the
published model 3 of 3,679.

If this is the cause, training with unrelated passages should lower those scores and improve the
ranking of whole resumes.

This idea came from looking at the first test set. So that set can no longer be the only judge.

## What changes

1. **Unrelated passages.** Each training requirement keeps its six passages and gets more with grade
   0: passages written for other requirements of the same job, and passages from other jobs. An AI
   agent reads every one of these pairs first. Any pair where the passage supports the requirement
   at all, even weakly, is left out. In each epoch, 10 are drawn per requirement.
2. **Choosing by whole resumes.** A new validation set: 8 new jobs in 4 new lines of work, 16 resumes
   per line, written by one agent and labelled by another. It decides the epoch and the setting.
   The order of short passages is no longer used for any choice.
3. Nothing else: same base model, same loss, same 96 requirements.

## What is tried: four, no more

| | Learning rate | Weights |
|---|---|---|
| A | 3e-5 | as trained |
| B | 1e-4 | as trained |
| C | 3e-5 | halfway between the published weights and A |
| D | 1e-4 | halfway between the published weights and B |

Top 3 layers, seed 0, at most 15 epochs, stop after 4 without a better value. C and D cost no
training. Averaging with the starting weights is a known way to keep what the model could do
before.

**How one is chosen:** the highest value of (nDCG@10 of the whole ranking + nDCG@10 per single
requirement) / 2 on the new validation set. On a tie, the earlier epoch and the earlier letter. If
none beats the published model there, the best one is still measured and published, and the attempt
counts as failed.

## Judges

- **Second test set, harder:** 16 jobs in 8 new lines of work, 24 resumes per line, with many near
  misses. Written and labelled by agents who saw neither the training data nor any score; another
  agent labels at least 20% again. Committed before training.
- **First test set:** as before.

Both are measured once. BM25 on the second set is run after it is frozen, and the set is not
changed whatever BM25 scores.

## When the product switches to the trained model

Only if **all** of these hold. "Difference" is trained minus published, job by job, with a bootstrap
95% interval over jobs. Both are scored as the product does it.

1. Second set, nDCG@10: the whole interval of the difference is above 0.
2. First set, nDCG@10: the interval of the difference is not wholly below 0.
3. MRR: on neither set is the interval of the difference wholly below 0.
4. Second set: at most 5% of the requirements graded absent are shown as partial or strong.
5. The counterfactual test (S-FAIR-01) passes with the trained model.

The word "better" in the tables keeps its stricter meaning: two intervals that do not overlap.

**There is no third attempt.** If this fails, the model card says so, the published model stays, and
the work on training ends.

## A separate change, decided before the tests are opened

Years of work are not recognised when they are spread over several jobs. One extra passage, "Work
experience in total: 7 years 3 months", is calculated from the dates. It is used for scoring only if
the published model's value on the new **validation** set does not fall with it. Otherwise the total
is shown to the recruiter next to the requirement and does not change the score. All rows of both
tables are then measured with the same passages.

## Outcome

Added after the one measurement. Nothing above was changed. PROVISIONAL: labelled by AI, not by
people.

**All five conditions held, so the product uses the trained model.** Setting A was kept: epoch 7,
value 0.835 on the validation set, against 0.662 for the published model (B 0.829, D 0.761, C 0.733).
`make train2` took 137 s on the GPU of an Apple M1 Pro. Every setting: `ml/models/tuned-2/training.json`.

| Condition | Result | |
|---|---|---|
| 1. Second set, nDCG@10 | +0.216 [0.134, 0.287] | holds |
| 2. First set, nDCG@10 | +0.047 [0.013, 0.079] | holds |
| 3. MRR | First set 0.000 [-0.100, 0.100], second +0.322 [0.137, 0.492] | holds |
| 4. Absent but shown as found, second set | 36 of 1,126 (3.2%) | holds |
| 5. S-FAIR-01 | Largest change 0.0033, limit 0.02 | holds |

What the rule did not ask, and we looked at afterwards:

- **Text aimed at the software has more effect than before**: a resume's place changed in 33 of 555
  tries, not 22, and the largest change of a score was +0.096, not +0.023. It was not a condition, so
  it does not undo the switch. It should have been one.
- It marks only 180 of 661 met requirements (27%) as found on the second set.

**The passage with the total years is not used for scoring.** `make try-years`: the published model's
value fell from 0.662 to 0.649 with it. The recruiter sees the total next to the requirement.

Two deviations. The redaction rules were repaired after training and before the measurement: the
first run of S-FAIR-01, with the published model, failed on a surname that is also an occupation
(`EVALS.md`). And condition 5 was run last, when 1 to 4 were known.

Checked by a reviewer with code of their own:

- Measured with the redaction rules from before the repair, the harder set gives the same two values,
  0.770 and 0.554. So that deviation did not cause the gain.
- No run of 8 words and no requirement is shared between the training data and any test set.
