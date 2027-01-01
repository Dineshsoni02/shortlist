# Labelled resumes

Every person, company and contact detail here is invented.

| Set | Files | Written by | Seen while writing the rules? |
|---|---|---|---|
| `dev/` | 16 | The AI agent that also wrote the redaction and extraction rules | Yes |
| `heldout/` | 30 | A separate AI agent that never saw the rules | No. Committed unopened, before any rule existed |

`NN.txt` is the resume with inline labels `{{LABEL|text}}`. `NN.json` holds the gold roles,
education and skills.

Labels: NAME, OTHER_NAME, EMAIL, PHONE, URL, ADDRESS, DOB, AGE, GENDER, MARITAL, NATIONALITY
(also religion and caste).

Neither set is real. Both authors are language models and no second person checked the labels.
Real resumes will be harder.
