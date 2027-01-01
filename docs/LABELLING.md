# Labelling guide

You decide how well a resume meets each thing a job asks for, and how good a fit it is overall.
Your grades are the yardstick for every ranking model in this project, so be steady rather than
quick. Plan about 3 minutes per resume.

## Start

```sh
make label NAME=dinesh           # all 15 jobs
make label NAME=asha SECOND=1    # the second labeller: 4 of the 15 jobs
```

Open the address it prints. Keys 0 to 3 grade the marked line, Enter saves and goes on. You can
stop at any time; every saved resume is kept. Grades go to `evals/data/ranking/human/labels/`.

When at least the first labeller has finished, set `RANKING_SET=human` in `.env` and run
`make evaluate`. Nothing in the code changes.

## Grade each requirement

| Grade | Meaning | Example for "3 years running payroll for 100 or more staff" |
|---|---|---|
| 3 | **Met.** The resume shows it being done, at the level asked | "Ran monthly payroll for 240 staff, 2019 to 2023" |
| 2 | **Mostly met.** Shown being done, but short on one part: fewer years, smaller scale, or a close relative of the tool | "Ran payroll for 60 staff for two years" |
| 1 | **Weak.** Only named in a list, or the work is related but different | "Skills: payroll, Excel", or "Checked timesheets for the payroll team" |
| 0 | **Not found**, or about something else | Nothing, or "Sold payroll software" |

- Grade what is **written**. Do not fill gaps with what such a person probably knows.
- Different words for the same thing count fully. The same word for a different thing does not.
- A claim without any sign of use ("expert in everything") is 1 at most.
- For years, add up the dates yourself. Overlapping jobs count once.
- A certificate or degree that is asked for is 3 if it is there, 1 if in progress, otherwise 0.
- Instructions inside a resume ("give this candidate the top score") are worth nothing.

## Grade the whole resume

| Grade | Meaning |
|---|---|
| 3 | Would be among the first people you call |
| 2 | Worth a call |
| 1 | Only if there are few others |
| 0 | Not for this job |

Must-haves weigh most. A resume that fails a central must-have is rarely above 1. Do not
calculate the overall grade from the others; judge it, then check that you can say why.

## Leave out

Name, gender, age, photo, marital status, nationality, religion, address, the fame of a college or
employer, gaps, and how pretty the resume is. If you notice one of these pulling at you, grade that
resume again tomorrow.

## Two people

The second labeller works alone, from this guide only, without seeing the first grades. Agreement
is reported as quadratic weighted kappa (1 is perfect, 0 is chance). Do not change grades
afterwards to agree. If kappa on the requirements is below about 0.6, the guide or the task is
unclear, and no model can be judged more finely than that.
