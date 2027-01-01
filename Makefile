.PHONY: setup db dev show-login lint types unit e2e test audit licenses stop evals evals-hidden evals-orders evals-model weights evaluate evaluate-llm speed train train2 try-years label evals-fairness load backup restore
PY = cd backend && uv run --env-file ../.env

setup:            ## install everything and write .env
	python3.12 scripts/setup_env.py
	cd backend && uv sync --locked && uv run python ../ml/fetch.py
	cd web && npm ci && npx playwright install --only-shell chromium
	git config core.hooksPath scripts/hooks

db:
	docker compose up -d --wait

dev: db           ## start database, API, worker and web; Ctrl+C stops the apps
	backend/.venv/bin/python scripts/run.py dev

show-login:       ## print the local sign-in details
	@grep '^SEED_USER' .env

lint:
	cd backend && uv run ruff format --check . ../scripts ../evals ../ml && uv run ruff check . ../scripts ../evals ../ml
	cd web && npx eslint .

types:
	cd backend && uv run mypy
	cd web && npm run -s typecheck

unit: db          ## backend unit, integration and security tests; PART= runs one part, as CI does
	$(PY) pytest $(PARTS_$(or $(PART),all))

# Every test file belongs to exactly one part: "rest" has all that the others do not name.
MODEL_TESTS = tests/test_evaluate.py tests/test_evaluate_tuned.py
FILE_TESTS = tests/test_queue.py tests/test_parsing.py tests/test_pipeline.py
PARTS_all =
PARTS_first = $(MODEL_TESTS) -k provisional
PARTS_harder = $(MODEL_TESTS) -k harder
PARTS_files = $(FILE_TESTS)
PARTS_rest = $(addprefix --ignore=,$(MODEL_TESTS) $(FILE_TESTS))

e2e: db           ## browser tests against a production build
	backend/.venv/bin/python scripts/run.py e2e

test: lint types unit e2e   ## everything

audit:
	mkdir -p var
	cd backend && uv export -q --no-dev --no-emit-project --format requirements-txt -o ../var/requirements.txt && uv run pip-audit -r ../var/requirements.txt --disable-pip
	cd web && npm audit --omit=dev --audit-level=high

stop:             ## stop the database container (data is kept)
	docker compose stop

evals:            ## measure on the labelled sets; SET=dev for one, with its misses
	$(PY) python ../evals/measure.py $(if $(SET),$(SET) --misses)

evals-hidden:     ## hidden-text tricks written by others
	$(PY) python ../evals/hidden.py

evals-orders:     ## sentences that tell the software how to judge, and their effect
	$(PY) python ../ml/orders_eval.py

evals-fairness:   ## the same resume as 12 different people; fails if a score moves too much
	$(PY) python ../ml/fairness.py

evals-model:      ## the same extraction measures with the paid model; needs ANTHROPIC_API_KEY
	$(PY) python ../evals/measure.py --model

weights:          ## download the two pretrained models (180 MB, checked)
	backend/.venv/bin/python ml/fetch.py

evaluate:         ## compare the ranking methods; RANKING_SET=human uses labels by people
	$(PY) python ../ml/evaluate.py

evaluate-llm:     ## the large model as ranker; costs money, capped: MODEL= USD_IN= USD_OUT=
	$(PY) python ../ml/llm_ranker.py --model "$(MODEL)" --usd-in "$(USD_IN)" --usd-out "$(USD_OUT)" $(if $(CAP_USD),--cap $(CAP_USD))

speed:            ## is scoring within the time budget on this machine?
	$(PY) python ../ml/speed.py

train:            ## fine-tune the ranking model; continues if it was stopped
	$(PY) python ../ml/train.py

try-years:        ## does a passage with the total years help? validation set only
	$(PY) python ../ml/try_years.py

train2:           ## the second attempt, see docs/TRAINING-2.md
	$(PY) python ../ml/train2.py

load: db          ## 300 made-up resumes through an API and worker of their own: time and bottleneck
	backend/.venv/bin/python scripts/run.py load

backup:           ## encrypted copy of the database and files; copies older than BACKUP_DAYS are deleted
	$(PY) python ../scripts/backup.py backup

restore:          ## into a new, empty database: FROM=file INTO=name; then applies later deletions
	$(PY) python ../scripts/backup.py restore "$(FROM)" "$(INTO)"

label:            ## grade resumes by hand: NAME=yourname, SECOND=1 for the second person
	$(PY) python ../ml/label.py --name "$(NAME)" $(if $(SECOND),--second)

licenses:         ## regenerate docs/LICENSES.md
	backend/.venv/bin/python scripts/licenses.py
