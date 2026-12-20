PY := backend/.venv/bin/python
MODELS ?= heuristic
LIVE_MODELS ?= anthropic:claude-opus-5-5,anthropic:claude-haiku-5-5

.PHONY: setup dev api web seed test lint eval eval-record eval-replay samples up down

setup:            ## create the Python venv and install the web app
	cd backend && python3 -m venv .venv && .venv/bin/pip install -q -e ".[dev]"
	cd web && npm install

api:              ## run the API (SQLite + in-process jobs, no Docker needed)
	cd backend && .venv/bin/uvicorn redline.api.main:app --reload --port 8000

web:              ## run the Next.js dev server on :3000
	cd web && npm run dev

seed:             ## demo users + sample tender comparisons
	cd backend && .venv/bin/python -m redline.seed

test:             ## backend unit + API tests
	cd backend && .venv/bin/python -m pytest

lint:
	cd backend && .venv/bin/ruff check . --exclude .venv
	cd web && npm run lint

samples:          ## regenerate the sample PDFs and labels from evals/samples.py
	cd backend && .venv/bin/python -m evals.samples

eval:             ## run the eval suite (MODELS=heuristic,replay:anthropic:claude-opus-5-5 ...) and apply the CI gate
	cd backend && .venv/bin/python -m evals.run --models $(MODELS) --check evals/thresholds.yaml

eval-record:      ## live run against real models; records cassettes for CI replay (needs API keys)
	cd backend && .venv/bin/python -m evals.run --models heuristic,$(shell echo $(LIVE_MODELS) | sed 's/\([^,]*\)/record:\1/g')

eval-replay:      ## CI-equivalent: replay recorded responses, no API calls
	cd backend && .venv/bin/python -m evals.run --models heuristic,$(shell echo $(LIVE_MODELS) | sed 's/\([^,]*\)/replay:\1/g') --check evals/thresholds.yaml

up:               ## full stack: Postgres+pgvector, API, worker, web
	docker compose up --build --detach --wait && docker compose exec api python -m redline.seed

down:
	docker compose down
