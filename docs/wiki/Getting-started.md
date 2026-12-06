# Getting started

This page takes you from a fresh clone to a running app. The commands are written for Windows PowerShell, which the project is developed on; they work the same in a Linux or macOS shell.

## Requirements

| Tool | Used for |
|---|---|
| [Docker](https://www.docker.com/) | PostgreSQL (and optionally Ollama) |
| [uv](https://docs.astral.sh/uv/) | Python 3.12 and the backend dependencies |
| [just](https://just.systems/) 1.42 or newer | Short project commands (`just run`, `just check`, ...) |
| [Node.js](https://nodejs.org/) 22 | The frontend |

Docker is only needed for the database. A PostgreSQL 17 installed directly on your computer works too: point `DATABASE_URL` at it.

## 1. Start the database

From the repository root, copy `.env.example` to `.env` (database name, user and password for the container), then:

```powershell
docker compose up -d postgres
```

The container is called `job-radar-postgres` and listens on port 5432. Its data lives in the `postgres_data` volume, so it survives restarts.

## 2. Configure the backend

Copy `backend/.env.example` to `backend/.env` and fill it in. The important settings:

| Setting | What it does |
|---|---|
| `DATABASE_URL` | Postgres connection, e.g. `postgresql+psycopg://job_radar:job_radar_dev@localhost:5432/job_radar` |
| `JWT_SECRET_KEY` | Secret for signing access tokens; use a long random string |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime (30) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | How long "stay logged in" lasts after the last visit (30) |
| `REFRESH_COOKIE_SECURE` | `true` only behind HTTPS; `false` on `http://localhost` |
| `SEARCH_SOURCES` | JSON list of search sources, e.g. `'["tavily","jsearch"]'`; `'["fake"]'` needs no key |
| `TAVILY_API_KEY`, `JSEARCH_API_KEY` | Keys for the real search sources |
| `TAVILY_DOMAINS` | Job boards Tavily searches on |
| `JSEARCH_COUNTRY` | Country code for JSearch (`pl`) |
| `SEARCH_RESULTS_PER_SOURCE`, `SEARCH_DAILY_LIMIT` | Results per source per page, searches per user per day |
| `AI_PROVIDER` | `fake`, `ollama`, `openai`, `gemini` or `anthropic` |
| `AI_MODEL` | e.g. `qwen2.5:3b` for Ollama |
| `AI_BASE_URL` | Empty for the provider's usual address |
| `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` | Key for the chosen cloud provider |
| `AI_TIMEOUT_SECONDS` | A local model on a CPU can need minutes (300) |
| `AI_ENRICH_SAVED_RESULTS` | Fill empty fields of a saved search result from its page |

With `SEARCH_SOURCES='["fake"]'` and `AI_PROVIDER=fake` the whole app runs without any API key, using demo answers.

## 3. Create the tables and load demo data

```powershell
just migrate
just seed
```

`just migrate` runs `uv run alembic upgrade head` in the `backend` folder.

`just seed` imports the demo offers from `backend/seed/job_offers.json` as public (`posted`) offers. Running it again updates them instead of duplicating them.

For screenshots or a presentation, `just seed-demo` also creates a demo account, `demo@jobradar.dev` / `demo12345`, with a filled profile, about 20 applications in every status over the last six weeks, interviews coming up and two private offers. Every date is relative to today, and running it again recreates the account.

## 4. Run the app

```powershell
cd frontend
npm install
cd ..
just run
```

`just run` starts the FastAPI dev server and the Vite dev server together (Ctrl+C stops both):

- Frontend: http://localhost:5173
- API docs (Swagger): http://127.0.0.1:8000/docs

`just run-backend` or `just run-frontend` starts only one of them. To try the frontend without a backend, run `just run-frontend-mock`: every page uses demo data and any login works.

## 5. Make yourself an admin

New accounts get the `user` role. There is no sign-up for admins: register normally, then change your role once in the database:

```powershell
docker exec -it job-radar-postgres psql -U job_radar -d job_radar -c "UPDATE users SET role_id = (SELECT id FROM roles WHERE name = 'admin') WHERE email = 'you@example.com';"
```

After that, other users can be promoted from the admin panel.

## Optional: a local AI model with Ollama

Ollama runs open models on your own machine, so CVs and postings never leave it. Either install the Ollama app, or start it in Docker (an NVIDIA GPU is used when available):

```powershell
docker compose --profile ai up -d ollama
docker exec -it job-radar-ollama ollama pull qwen2.5:3b
```

Then in `backend/.env`: `AI_PROVIDER=ollama`, `AI_MODEL=qwen2.5:3b`. See [AI analysis](AI-analysis.md) for the other providers.

## The `just` commands

| Command | What it runs |
|---|---|
| **Backend** | |
| `just check` | Ruff format check, Ruff lint, mypy, pytest |
| `just lint`, `just typecheck`, `just test` | One of the checks |
| `just format` | Ruff format and autofix |
| `just run-backend` | `uv run fastapi dev app/main.py` |
| `just migrate` | `uv run alembic upgrade head` |
| `just seed` | Load the demo offers |
| `just seed-demo` | Create the demo account with its history |
| `just try-ai` | Send a sample posting to the AI provider from `.env` |
| `just try-analysis` | Analyse a sample offer and print every step of the score |
| **Frontend** | |
| `just run-frontend` | `npm run dev` in `frontend/` |
| `just run-frontend-mock` | The frontend with demo data, no backend needed |
| `just frontend-check` | tsc, ESLint, Prettier check, Vitest |
| `just frontend-test` | Vitest only |
| `just frontend-format` | Prettier |
| `just frontend-build` | Production build |
| **Both** | |
| `just run` | Backend and frontend dev servers together |
| `just check-all` | `just check` and `just frontend-check` |
| `just format-all` | `just format` and `just frontend-format` |

All backend recipes run in the `backend` folder. For running the tests, see [Testing and CI](Testing-and-CI.md).
