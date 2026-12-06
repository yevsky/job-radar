# Architecture

JobRadar AI is a single-page React app that talks to a FastAPI backend over a JSON REST API. The backend keeps everything in PostgreSQL and calls outside services for two things only: searching the web for offers and running AI models.

```
 Browser (React SPA, :5173)
      |  /api/...  (Vite proxy strips /api)
      v
 FastAPI backend (:8000) ──── PostgreSQL 17 (Docker)
      |            |
      |            └── AI provider: Ollama (local) | OpenAI | Gemini | Anthropic
      └── Search sources: Tavily Search + Extract | JSearch (OpenWeb Ninja)
```

## Repository layout

```
job-radar/
├── backend/          FastAPI app, Alembic migrations, tests, seed data
├── frontend/         React + TypeScript + Vite app
├── docs/             database.md, git_conventions.md, ER diagram
├── .github/workflows backend-ci.yml, frontend-ci.yml
├── docker-compose.yml  postgres (always), ollama (profile "ai")
└── justfile          project commands
```

## Backend: organized by layer

The backend code in `backend/app/` is grouped by **layer**, not by feature. A feature such as applications has one file in each layer (`routers/application.py`, `schemas/application.py`, `services/application.py`, `models/application.py`).

| Folder | Responsibility |
|---|---|
| `routers/` | HTTP only: paths, status codes, turning service errors into `HTTPException` |
| `schemas/` | Pydantic models for requests and responses, and the AI answer formats |
| `services/` | Business logic; `async` functions that take a SQLAlchemy `AsyncSession` |
| `models/` | SQLAlchemy ORM models (one file per table group) and enums |
| `db/` | Engine, session factory, declarative `Base`, the `get_db` dependency |
| `core/` | Shared helpers: settings (`config.py`), password hashing, JWT, level and location parsing |
| `ai/` | The AI provider interface, its implementations, prompts and structured output parsing |
| `search_sources/` | The search source interface, Tavily, JSearch, a fake source, and the page reader |
| `scripts/` | `seed.py` and small manual tryout scripts |
| `dependencies.py` | FastAPI dependencies: current user, role check, AI provider, search sources, page reader |

### Asynchronous backend

Routers, services, the database access and the calls to outside services are all asynchronous (`async`/`await`). The database is reached through SQLAlchemy's asyncio extension and the psycopg driver, and the AI providers and search sources use async HTTP clients. While one request waits for a model or a search API, the server keeps handling others. The search sources of one search are asked at the same time (`asyncio.gather`), and CPU-bound work (password hashing, reading a PDF) runs in a worker thread (`asyncio.to_thread`).

### How a request flows

1. A router function receives the validated request body (a Pydantic schema) and its dependencies: `DbSession`, `CurrentUser` or `CurrentAdmin`, and where needed `AI`, `SearchSources` or `Pages`.
2. It calls a service function. Services raise their own exceptions (`OfferNotFoundError`, `SearchLimitError`, ...), never `HTTPException`.
3. The router maps each exception to a status code and returns a response schema.

### Dependencies worth knowing

| Dependency | Gives |
|---|---|
| `DbSession` | An `AsyncSession` for the request |
| `CurrentUser` | The user from the `Authorization: Bearer` token, or 401 |
| `CurrentAdmin` / `require_role('admin')` | The same, but 403 unless the user is an admin |
| `AI` | The provider chosen in `AI_PROVIDER` (built once at startup) |
| `SearchSources` | Every source listed in `SEARCH_SOURCES` (admin pages) |
| `EnabledSearchSources` | The same minus the ones an admin switched off (anything a user runs) |
| `Pages` | The Tavily Extract page reader, or `None` without a Tavily key |

Tests override `get_ai_provider`, `get_search_sources` and `get_page_reader` with fakes, so no test calls a real API.

## Frontend

The frontend lives in `frontend/src/` and is grouped by feature (`features/search`, `features/applications`, ...). Every backend call goes through `src/api/client.ts`, with one file per backend router in `src/api/`. In development, Vite proxies `/api/*` to FastAPI, so the browser sees one origin and the backend needs no CORS setup. Details on the [Frontend](Frontend.md) page.

## External services

| Service | Used for | Setting |
|---|---|---|
| Tavily Search | Searching job boards (`TAVILY_DOMAINS`) for offer pages | `TAVILY_API_KEY` |
| Tavily Extract | Reading the full posting page behind a saved search result | `TAVILY_API_KEY` |
| JSearch (OpenWeb Ninja) | Google Jobs results for a country | `JSEARCH_API_KEY`, `JSEARCH_COUNTRY` |
| Ollama / OpenAI / Gemini / Anthropic | Parsing postings and CVs, analyses, summaries, the assistant | `AI_PROVIDER`, `AI_MODEL`, key |

## Key design decisions

- **No bulk scraping.** The app never copies job boards. Offers come from a search the user runs, a link or posting the user adds, or an admin import. Search results are not stored; a result is kept only when the user saves it.
- **Saved offers are applications.** Saving an offer creates an application with status `saved`, so the whole life cycle lives in one table.
- **The model reads, code decides.** The AI extracts facts (requirements, skills, fields); scores, matched and missing skills are computed by code. See [AI analysis](AI-analysis.md).
- **Every AI answer is validated.** Answers are parsed into Pydantic schemas; an answer that doesn't fit is sent back once with the errors.
- **Writes from the assistant need confirmation.** The chat can only propose a change; it runs when the user presses Confirm. See [AI assistant](AI-assistant.md).
- **Data minimisation.** No names or bios in profiles, no stored CV files (only their text), refresh tokens stored as hashes.
