# Frontend

The frontend is a single-page app in `frontend/`: **React 19**, **TypeScript**, **Vite 7** and **React Router 7**. It uses no UI or chart library: styling is plain CSS with design tokens, and the charts are hand-drawn SVG.

## Running it

```powershell
cd frontend
npm install
npm run dev        # http://localhost:5173, talks to FastAPI on :8000
npm run dev:mock   # no backend needed, every page uses demo data, any login works
```

`just run` from the repository root starts it together with the backend. Other scripts: `npm run build`, `npm run typecheck`, `npm run lint`, `npm run format`, `npm test`, and `npm run check` (all checks, as in CI).

Settings go in `frontend/.env.local` (see `.env.example`):

| Variable | Meaning |
|---|---|
| `VITE_BACKEND_URL` | Where FastAPI runs (default `http://localhost:8000`) |
| `VITE_API_MODE` | `auto` (default), `mock` or `real`, see below |

## Folder layout

```
src/
  api/          typed endpoint functions, one file per backend router, + client.ts
  mocks/        in-memory demo data for mock mode
  components/   AppLayout (sidebar), ConfirmDialog, icons, small shared UI
  features/     one folder per page or feature
  lib/          hooks and helpers (theme, formatting, labels, useAsync, ...)
  styles/       tokens.css (light/dark), base.css, components.css
  app/nav.ts    the sidebar links
  App.tsx       the routes
```

## Pages

| Path | Page | Feature folder |
|---|---|---|
| `/login`, `/register` | Log in, create an account | `auth` |
| `/` | Dashboard ("Your pipeline") | `dashboard` |
| `/assistant` | AI assistant | `assistant` |
| `/profile` | Profile and career snapshot | `profile` |
| `/cvs` | My CVs | `resumes` |
| `/search` | Find jobs | `search` |
| `/offers` | Job board (public offers) | `offers` |
| `/offers/new` | Add an offer by hand or by pasting | `offers` |
| `/offers/:id` | Offer details, summary, "How you match" | `offers`, `match` |
| `/my-offers` | My offers | `my-offers` |
| `/applications` | Applications board | `applications` |
| `/calendar` | Calendar | `calendar` |
| `/admin`, `/admin/users`, `/admin/offers`, `/admin/import`, `/admin/sources` | Admin panel | `admin` |

Every page except log in and register is wrapped in `RequireAuth`. The Admin section of the sidebar is shown only to admins.

## Talking to the backend

- The browser calls `/api/...`. Vite proxies it to `VITE_BACKEND_URL` and strips `/api`, so the browser sees one origin and FastAPI needs no CORS setup in development.
- Every call goes through `src/api/client.ts`. Each `src/api/*.ts` file has the endpoint functions with TypeScript types that mirror the backend's Pydantic schemas.
- The access token from `POST /auth/login` is kept in `localStorage` and sent as `Authorization: Bearer`. On a **401**, the client calls `POST /auth/refresh` once (the HttpOnly cookie goes with it), and retries the request with the new token. Requests that fail at the same moment share one refresh. If the refresh fails too, the user is logged out. See [Authentication and roles](Authentication-and-roles.md).

### API modes

| `VITE_API_MODE` | Behaviour |
|---|---|
| `auto` | Real backend. Endpoints wrapped in `planned()` fall back to demo data when FastAPI answers 404 "Not Found" or 405, and the page shows a "Demo data" badge |
| `mock` | Everything is demo data from `src/mocks/`, including login |
| `real` | Real backend only, no demo data |

`auto` mode was used while the backend was being built after the frontend: a page switched to real data by itself once its endpoint existed.

## Design

![The dashboard in the dark theme](../img/screenshots/15-dashboard-dark.png)

- **Two themes**, light ("Lilac": cool violet greys, white cards, violet accent) and dark (near-black sidebar, charcoal cards, pastel accents). They share fonts, sizes, radii and spacing; only colours and shadows change. The choice is remembered in `localStorage`, and the system preference is used the first time.
- **Fonts:** Inter for text, Plus Jakarta Sans for headings.
- **Charts** (funnel, weekly bars, admin bars, score ring) are SVG drawn in the components. The funnel colours were checked for colour blindness in both themes, and every mark has a text label.
- **No browser pop-ups.** Confirmations use the app's own `ConfirmDialog` instead of `alert` or `confirm`.

## Tests

Component and helper tests use **Vitest** with jsdom and live next to the code as `*.test.ts(x)`. See [Testing and CI](Testing-and-CI.md).
