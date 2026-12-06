# Testing and CI

The project has **1,201 backend tests** (pytest, counting parametrized cases) and **114 frontend tests** in 27 files (Vitest). Every push and pull request to `main` runs the same checks in GitHub Actions, and a pre-commit hook runs them locally before each commit.

## Backend tests

### Test database

The tests use a real PostgreSQL database called `job_radar_test`, on the same server and with the same user as `DATABASE_URL`. Create it once:

```powershell
docker exec -it job-radar-postgres createdb -U job_radar job_radar_test
```

At the start of a run, the tables are created from the models (`Base.metadata.create_all`, not Alembic) and the `user` and `admin` roles are inserted. At the end, everything is dropped.

### Isolation

Each test runs inside a transaction that is **rolled back** afterwards (the session uses savepoints), so tests never see each other's data and can run in any order. The `api` fixture is an httpx `AsyncClient` that calls the app in memory through `ASGITransport` (no server is started), with the `get_db` dependency using that same session. Tests are `async` functions run by pytest-asyncio (`asyncio_mode = "auto"`).

### Fakes instead of real APIs

No test calls a real AI model, search API or web page:

- `get_ai_provider` is replaced with `FakeAIProvider`; the `use_provider` fixture lets a test give scripted answers.
- `get_search_sources` is replaced with fake sources.
- `get_page_reader` is replaced with `FakePageReader`.

### Useful fixtures (`tests/conftest.py`)

| Fixture | Gives |
|---|---|
| `db` | A session inside a rolled-back transaction |
| `api` | An `AsyncClient` using that session |
| `registered_user_id` | A registered normal user |
| `access_token` | That user's access token |
| `admin_token` | An admin's access token |
| `use_provider` | Swap the AI provider for one test |

`tests/helpers.py` has `auth_header(token)` and `make_offer(...)`.

### Layout

Tests are grouped by area, mirroring the features: `admin/`, `ai/`, `analyses/`, `applications/`, `auth/`, `chat/`, `core/`, `job_offers/`, `models/`, `profile/`, `resumes/`, `search/`, `search_sources/`, `seed/`, `services/`. Most test the API through HTTP; pure logic (levels, locations, the score rubric, prompt building, structured answer parsing) is tested directly.

### Running

```powershell
just test                                   # all backend tests
cd backend
uv run pytest tests/search                  # one folder
uv run pytest tests/auth/test_refresh.py    # one file
uv run pytest -k "daily_limit"              # by name
uv run pytest --cov=app                     # with coverage
```

## Code quality

| Tool | Checks | Config |
|---|---|---|
| Ruff format | Formatting (single quotes, 100 characters per line) | `backend/pyproject.toml` |
| Ruff lint | pycodestyle, pyflakes, isort, bugbear, pyupgrade, naming, annotations, simplify, return, unused arguments, pathlib, ... | `backend/pyproject.toml` |
| mypy | Strict type checking | `backend/pyproject.toml` |

`just format` fixes formatting and what Ruff can fix by itself; `just check` runs format check, lint, mypy and pytest in that order.

## Frontend tests

- **Vitest** with **jsdom** and **React Testing Library**.
- Test files sit next to the code: `src/**/*.test.ts(x)`.
- They cover the API client (including the token refresh), pages such as the admin pages and the assistant, components such as the save button and the confirm dialog, and helpers such as score bands and week grouping.

```powershell
just frontend-test        # Vitest only
just frontend-check       # tsc, ESLint, Prettier check, Vitest
just check-all            # backend and frontend checks together
cd frontend
npm run test:watch        # watch mode
```

## Pre-commit hook

`.pre-commit-config.yaml` runs `just check` when backend files change and `just frontend-check` when frontend files change. Install it once per clone:

```powershell
cd backend
uv run pre-commit install
```

The hook stashes unstaged changes to tracked files before it runs, so it checks exactly what is being committed.

## GitHub Actions

| Workflow | Runs when | Steps |
|---|---|---|
| `backend-ci.yml` | `backend/**` changes on a push or PR to `main` | Postgres 17 service, uv, Python 3.12, `uv sync --locked --dev`, Ruff format check, Ruff lint, mypy, pytest |
| `frontend-ci.yml` | `frontend/**` changes on a push or PR to `main` | Node 22, `npm ci`, `npm run check`, `npm run build` |

The backend workflow sets dummy JWT settings and points `DATABASE_URL` at the service's `job_radar_test` database. No API keys are needed, because the tests use fakes.
