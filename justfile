set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]
set working-directory := "backend"

check:
    uv run ruff format --check .
    uv run ruff check .
    uv run mypy .
    uv run pytest

lint:
    uv run ruff check .

typecheck:
    uv run mypy .

test:
    uv run pytest

format:
    uv run ruff format .
    uv run ruff check . --fix

run-backend:
    uv run fastapi dev app/main.py

migrate:
    uv run alembic upgrade head

seed:
    uv run python -m app.scripts.seed

seed-demo:
    uv run python -m app.scripts.seed_demo

try-ai:
    uv run python -m app.scripts.try_ai

try-analysis:
    uv run python -m app.scripts.try_analysis

run-frontend:
    npm --prefix ../frontend run dev

run-frontend-mock:
    npm --prefix ../frontend run dev:mock

frontend-check:
    npm --prefix ../frontend run check

frontend-test:
    npm --prefix ../frontend test

frontend-format:
    npm --prefix ../frontend run format

frontend-build:
    npm --prefix ../frontend run build

[parallel]
run: run-backend run-frontend

check-all: check frontend-check

format-all: format frontend-format
