# Convenience targets. Every one is a plain command, so `make` is optional (impl §2.1).

.PHONY: up down db sync lint typecheck test check api worker eval llm-check

up:           ## start db, api and worker in Docker
	docker compose up --build

down:
	docker compose down

db:           ## start only the database
	docker compose up -d db

sync:         ## install backend dependencies
	cd backend && uv sync

lint:
	cd backend && uv run ruff check .

typecheck:
	cd backend && uv run mypy app

test:
	cd backend && uv run pytest tests

check: lint typecheck test   ## what CI runs for the backend

api:          ## run the API locally on :8000
	cd backend && uv run uvicorn app.main:app --reload --no-access-log

worker:       ## run the worker locally
	cd backend && uv run python -m app.worker

eval:         ## assembled-system evals (scripted model) -> Docs/evals.md
	cd backend && uv run pytest -c pyproject.toml ../evals -m eval -p no:cacheprovider
	cd backend && PYTHONPATH=.. uv run python -m evals.report

llm-check:    ## verify Gemini/Groq/Anthropic keys, model names and tool calling (needs keys in .env)
	cd backend && uv run python -m app.scripts.llm_check
