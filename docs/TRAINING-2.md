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

Not run yet.
