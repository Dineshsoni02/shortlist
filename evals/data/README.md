# Labelled resumes

Every person, company and contact detail here is invented.

| Set | Resumes | Written by | Seen while writing the rules? |
|---|---|---|---|
| `dev/` | 16 | The AI agent that also wrote the rules | Yes |
| `round1/` | 30 | A separate AI agent that never saw the rules | Not for the first measurement. Its misses were then read to improve the rules, so it is development data now |
| `heldout/` | 24 | Another separate AI agent that never saw the rules, the code or the other sets | No. Committed unopened, before the second round of work on the rules. Measured once at commit 89856cf; the rules have not changed since |

`NN.txt` is the resume with inline labels `{{LABEL|text}}`. `NN.json` holds the gold roles,
education and skills.

Labels: NAME, OTHER_NAME, EMAIL, PHONE, URL, ADDRESS, DOB, AGE, GENDER, MARITAL, NATIONALITY
(also religion and caste).

No set is real. All authors are language models and no second person checked the labels.
Real resumes will be harder.
