# Development workflow

This page sums up how changes get into the repository. The full rules are in [`docs/git_conventions.md`](../git_conventions.md).

## Branches

- `main` is the stable branch and is **protected**: changes reach it only through pull requests.
- There is no `develop` branch; this is a single-developer thesis project.
- Each change gets its own branch named `<type>/<short-description>` in lowercase kebab-case, for example `feat/ai-analysis`, `fix/login-validation`, `chore/run-frontend-and-backend`.

## Change types

The same types are used for branches, commits, issues and pull requests:

| Type | For |
|---|---|
| `feat` | A new feature |
| `fix` | A bug fix |
| `refactor` | Restructuring without behaviour changes |
| `chore` | Setup, configuration, dependencies, maintenance |
| `ci` | GitHub Actions workflows |
| `docs` | Documentation |
| `test` | Adding or improving tests |

## Commit messages

A simplified Conventional Commits format: `<type>: <short description>`, in English, imperative mood, starting with a lowercase letter.

```text
feat: add user registration endpoint
fix: handle invalid login credentials
test: add authentication tests
refactor: move auth logic to service layer
```

## Issues and pull requests

Work is planned in GitHub **milestones** (auth, roles, profile, job offers, import, search, AI analysis, frontend, AI assistant, admin, ...), with one issue per feature.

- **Issue title:** `<type>: <lowercase short description>`, e.g. `feat: match analysis in two steps`.
- **Issue body:** a short paragraph on why, then `Tasks:` and `Acceptance criteria:` lists.
- **Pull request title:** the same as the issue.
- **Pull request body:** `Closes #N`, then a `## Summary` with bullet points; tests are one bullet ("Tests: ...").

Pull requests are merged with **squash merge**, or with **rebase and merge** when the separate commits are worth keeping.

## Before opening a pull request

1. `just format`
2. `just check` (and `just frontend-check` for frontend changes); the pre-commit hook does this for you on commit
3. For a model change, add an Alembic migration from `backend/` and read it before committing
4. Update `docs/database.md` when the schema changes

CI runs the same checks on the pull request; see [Testing and CI](Testing-and-CI.md).

## Code style in short

- Backend organized **by layer** (routers, schemas, services, models). See [Architecture](Architecture.md).
- Routers stay thin: services hold the logic and raise their own exceptions, which routers map to HTTP status codes.
- Every function is typed (mypy strict); Ruff enforces formatting and lint rules.
- Docstrings say *why* and what a function promises, in plain English.
