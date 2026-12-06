# Admin panel

Admins see an extra **Admin** section in the sidebar. Every page in it calls the `/admin` router, which is protected as a whole by `require_role('admin')`: a normal user gets **403** for every admin endpoint. How to make the first admin is described in [Getting started](Getting-started.md#5-make-yourself-an-admin).

## Admin dashboard (`/admin`)

`GET /admin/stats` returns the numbers for the whole app:

- **Users:** total, admins, new accounts in the last 7 days, and new accounts per week for the last 8 weeks.
- **Offers:** public, hidden by an admin, and private (saved from a search or added by a user).
- **Searches:** today, the last 7 days, and per day for the last 14 days (days without searches included).
- **AI:** number of analyses and assistant conversations.
- **Applications by status.**

The charts are hand-drawn SVG bars.

`GET /admin/ai-provider` shows which AI provider and model the server uses, its base URL, and whether it answers. It has no page yet; call it from Swagger.

## Users (`/admin/users`)

| Action | Endpoint |
|---|---|
| List every user with role and own search limit | `GET /admin/users` |
| Make a user an admin, or a normal user again | `PATCH /admin/users/{id}/role` with `{"role": "admin"}` |
| Give a user their own daily search limit (0-1000), or `null` for the default | `PUT /admin/users/{id}/search-limit` |
| Delete an account | `DELETE /admin/users/{id}` |

Deleting a user also deletes their profile, private offers, applications, CVs, analyses, chats, search runs and logins (through `ON DELETE CASCADE`). Public offers stay. An admin can't change their own role or delete their own account (**409**). Deleting asks for confirmation in the app's own dialog.

## Posted offers (`/admin/offers`)

Every public offer, hidden ones too, newest first (`GET /admin/job-offers`). Filters: `q` (title or company), `source`, `is_active`. An admin can:

- hide an offer from the Job board, or show it again (`PATCH /admin/job-offers/{id}` with `is_active`),
- delete it for good (`DELETE /admin/job-offers/{id}`), which also deletes applications to it and analyses of it.

Private offers never appear here, not even for admins.

## Import offers (`/admin/import`)

Upload a JSON or CSV file of public offers (`POST /admin/job-offers/import`). The rules (1 MB, 500 rows, comma or semicolon CSV, per-row validation, dedup by URL) and the report format are on the [Job offers and import](Job-offers-and-import.md#admin-import-json-or-csv) page. The page offers a CSV template to start from.

## Search sources (`/admin/sources`)

`SEARCH_SOURCES` in `.env` says which sources the server *can* use (it has their keys). This page says which of them are **switched on right now**, for every user at once.

| Action | Endpoint |
|---|---|
| List the sources, each switched on or off, with its form features and when it was last switched | `GET /admin/search-sources` |
| Also test each API (key valid, API reachable); costs one real request per source | `GET /admin/search-sources?check=true` |
| Switch a source on or off | `PUT /admin/search-sources/{name}` with `{"enabled": false}` |

How a switch works:

- A source with no row in `search_source_switches` is on. Each switch remembers the admin who flipped it and when.
- A switched-off source is left out of every user's searches, including searches from the AI assistant.
- Users' own choices (`PUT /search/sources`) stay saved and work again once the source is back on.
- If every source is off, search answers **503** ("Search is switched off by an admin right now") and no search is counted. The search page tells the user.
