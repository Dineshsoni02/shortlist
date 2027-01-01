.PHONY: setup db dev show-login lint types unit e2e test audit licenses stop evals evals-hidden evals-model
PY = cd backend && uv run --env-file ../.env

setup:            ## install everything and write .env
	python3.12 scripts/setup_env.py
	cd backend && uv sync --locked
	cd web && npm ci && npx playwright install --only-shell chromium
	git config core.hooksPath scripts/hooks

db:
	docker compose up -d --wait

dev: db           ## start database, API, worker and web; Ctrl+C stops the apps
	backend/.venv/bin/python scripts/run.py dev

show-login:       ## print the local sign-in details
	@grep '^SEED_USER' .env

lint:
	cd backend && uv run ruff format --check . ../scripts ../evals && uv run ruff check . ../scripts ../evals
	cd web && npx eslint .

types:
	cd backend && uv run mypy
	cd web && npm run -s typecheck

unit: db          ## backend unit, integration and security tests
	$(PY) pytest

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

evals-model:      ## the same extraction measures with the paid model; needs ANTHROPIC_API_KEY
	$(PY) python ../evals/measure.py --model

licenses:         ## regenerate docs/LICENSES.md
	backend/.venv/bin/python scripts/licenses.py
