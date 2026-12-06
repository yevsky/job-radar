# Database Schema

![ER diagram of the database schema](./img/db-schema.png)

This document describes the PostgreSQL schema of JobRadar as created by the Alembic migrations in `backend/alembic/versions` (models in `backend/app/models`). It has 20 tables in seven areas: accounts and roles, the user's profile and preferences, job offers and technologies, applications and their history, search, the AI module (CVs and match analyses) and the AI assistant.

Job offers are **not bulk-scraped** from job boards. An offer reaches the application in one of these ways:

- an admin imports a CSV or JSON file, or `just seed` loads the demo offers: these are **public** offers (`source = posted`, `owner_id` is null) that every user sees on the job board,
- a user keeps a result of a search (Tavily or JSearch): it becomes that user's **private** offer (`source = search`, `found_via` names the search source),
- a user adds an offer by hand or from a pasted posting: also a private offer (`source = manual`).

All timestamps are `timestamp with time zone` and are written in UTC.

## Overview

1. **Accounts and access** — `roles`, `users`, `refresh_tokens`
2. **Profile and preferences** — `user_profiles`, `user_preferred_locations`, `user_preferred_employment_types`, `user_technologies`
3. **Job offers** — `job_offers`, `technologies`, `job_offer_technologies`
4. **Applications** — `applications` (saved offers included), `application_status_changes`
5. **Search** — `search_runs`, `search_source_switches`
6. **AI module** — `resumes` (CVs), `ai_analyses` (match results); offer summaries are columns of `job_offers`
7. **AI assistant** — `chat_conversations`, `chat_messages`, `chat_actions`

## Enums

### `employment_type`
The type of contract of a job offer, or one the user prefers.

| Value | Description |
|---|---|
| `full_time` | Full-time employment (umowa o pracę) |
| `part_time` | Part-time employment |
| `contract` | Other civil contracts (e.g. umowa zlecenie) |
| `internship` | Internship |
| `b2b` | Business-to-business contract (common in the Polish IT market) |

### `experience_level`
The seniority of a job offer, or the user's own level.

| Value | Description |
|---|---|
| `trainee` | Trainee / intern |
| `junior` | Junior |
| `middle` | Mid-level |
| `senior` | Senior |
| `lead` | Lead |

### `source_kind`
How a job offer reached the application.

| Value | Description |
|---|---|
| `search` | A search result the user kept; `found_via` names the search source |
| `browser` | Reserved for a browser extension that sends a posting from any site (not built yet) |
| `manual` | Added by the user by hand or from a pasted posting |
| `posted` | Published on JobRadar itself: offers imported by an admin and the demo offers loaded by `just seed` |

### `application_status`
The stage of a user's application to an offer.

| Value | Description |
|---|---|
| `saved` | Saved for later, not applied yet |
| `applied` | Application sent |
| `screening` | First contact or screening call |
| `interview` | In the interview process |
| `offer` | Received an offer |
| `accepted` | Offer accepted |
| `rejected` | Rejected by the company |
| `declined` | The user turned the offer down |

## Tables

### `roles`
User roles. The migration `041087a2badb` creates the two rows `user` and `admin`.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `name` | varchar(50) | Unique, not null |

### `users`
Accounts and their login data.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `email` | varchar(320) | Unique, not null |
| `hashed_password` | varchar(255) | Not null; Argon2 hash (pwdlib) |
| `role_id` | integer | FK → `roles.id`, not null |
| `search_daily_limit` | integer | This user's daily search limit, set by an admin; `NULL` means the default `SEARCH_DAILY_LIMIT` |
| `search_sources` | varchar(50)[] | The search sources this user chose (`tavily`, `jsearch`); `NULL` means every enabled source |
| `created_at` | timestamptz | |
| `updated_at` | timestamptz | |

### `refresh_tokens`
Keeps a user logged in on one browser until they log out. The browser holds the token in an HttpOnly cookie and trades it for a new access token; each use replaces it with a new one. Only a SHA-256 hash is stored, so a copy of the database can't be used to log in.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `user_id` | integer | FK → `users.id`, not null, ON DELETE CASCADE, indexed |
| `token_hash` | varchar(64) | Unique, not null; SHA-256 of the token |
| `expires_at` | timestamptz | Not null; `REFRESH_TOKEN_EXPIRE_DAYS` (30) after it was issued |
| `revoked_at` | timestamptz | Set when the token is used (replaced) or on logout; a revoked token coming back revokes all of the user's tokens |
| `created_at` | timestamptz | |

### `user_profiles`
What the user is looking for, one-to-one with `users`. It holds no name or bio (data minimisation); the CV's career snapshot (`resumes.insights`) describes the person instead.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `user_id` | integer | FK → `users.id`, unique, ON DELETE CASCADE |
| `experience_level` | experience_level | |
| `desired_position` | varchar(120) | The role the user is looking for, e.g. "Python developer"; fills the search form |
| `created_at` | timestamptz | |
| `updated_at` | timestamptz | |

### `user_preferred_locations`
Locations the user prefers. `Remote` is a valid value.

| Column | Type | Notes |
|---|---|---|
| `user_id` | integer | FK → `users.id`, ON DELETE CASCADE, part of the composite PK |
| `location` | varchar(100) | Part of the composite PK |

### `user_preferred_employment_types`
Employment types the user prefers.

| Column | Type | Notes |
|---|---|---|
| `user_id` | integer | FK → `users.id`, ON DELETE CASCADE, part of the composite PK |
| `employment_type` | employment_type | Part of the composite PK |

### `technologies`
One vocabulary of technologies and skills ("Python", "React", "Docker") shared by offers and users. A new row is added when an offer or a user names a technology that is not in the table yet.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `name` | varchar(50) | Unique, not null |

### `user_technologies`
The user's skills (many-to-many between `users` and `technologies`).

| Column | Type | Notes |
|---|---|---|
| `user_id` | integer | FK → `users.id`, ON DELETE CASCADE, part of the composite PK |
| `technology_id` | integer | FK → `technologies.id`, ON DELETE CASCADE, part of the composite PK |

### `job_offers`
Job offers, public and private.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `owner_id` | integer | FK → `users.id`, ON DELETE CASCADE, indexed. `NULL` for a public offer; set for a private offer, which only its owner sees |
| `title` | varchar(200) | Not null |
| `company_name` | varchar(200) | Not null |
| `source` | source_kind | Not null |
| `found_via` | varchar(50) | The search source that found the offer (`tavily`, `jsearch`); `NULL` unless `source = search` |
| `location` | varchar(100) | Indexed |
| `employment_type` | employment_type | Indexed |
| `experience_level` | experience_level | Indexed |
| `url` | varchar(2048) | Not null; normalised (tracking parameters removed) |
| `description` | text | The posting's text, when known: from an import, a pasted posting or the offer's page read when a search result is saved |
| `is_active` | boolean | Not null, default `true`, indexed. An admin can hide a public offer by setting it to `false` |
| `deadline` | timestamptz | Last day to apply, if known |
| `last_seen_at` | timestamptz | When an import last contained this offer |
| `summary` | jsonb | The AI summary of the posting (overview, responsibilities, must have, nice to have, benefits, salary, work mode, missing info). One per offer, the same for every user; a new summary replaces the old one |
| `summary_with` | varchar(100) | Provider and model that wrote the summary, e.g. `ollama/qwen2.5:3b` |
| `summary_prompt_version` | varchar(50) | e.g. `offer-summary-v1` |
| `summarized_at` | timestamptz | |
| `created_at` | timestamptz | |
| `updated_at` | timestamptz | |

Unique on (`owner_id`, `url`) with `NULLS NOT DISTINCT`: one public offer per URL, plus at most one private copy per user.

### `job_offer_technologies`
Technologies an offer names (many-to-many between `job_offers` and `technologies`).

| Column | Type | Notes |
|---|---|---|
| `job_offer_id` | integer | FK → `job_offers.id`, ON DELETE CASCADE, part of the composite PK |
| `technology_id` | integer | FK → `technologies.id`, ON DELETE CASCADE, part of the composite PK |

### `applications`
One user's progress on one offer, from saving it to the final answer. A saved offer is an application with status `saved`.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `user_id` | integer | FK → `users.id`, not null, ON DELETE CASCADE, indexed |
| `job_offer_id` | integer | FK → `job_offers.id`, not null, ON DELETE CASCADE, indexed |
| `status` | application_status | Not null |
| `resume_id` | integer | The CV that was sent (an id from `resumes`); a plain integer, not a foreign key |
| `notes` | text | |
| `applied_at` | timestamptz | Null while `saved`; set when the status moves on |
| `interview_at` | timestamptz | Next interview, shown on the calendar |
| `created_at` | timestamptz | |
| `updated_at` | timestamptz | |

Unique on (`user_id`, `job_offer_id`): one application per user and offer.

### `application_status_changes`
Every status an application had, with the time of the change. The history, the calendar and the dashboard statistics are computed from it.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `application_id` | integer | FK → `applications.id`, not null, ON DELETE CASCADE, indexed |
| `status` | application_status | Not null |
| `changed_at` | timestamptz | |

### `search_runs`
One row per search a user ran, used for the daily limit and the admin statistics. The search results are **not** stored.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `user_id` | integer | FK → `users.id`, not null, ON DELETE CASCADE |
| `created_at` | timestamptz | When the search ran |
| `result_count` | integer | Not null; how many results the search returned |

Indexed on (`user_id`, `created_at`) to count a user's searches today.

### `search_source_switches`
An admin's on/off switch for one search source, for all users at once. `SEARCH_SOURCES` in `.env` says which sources the server can use; this table says which of them are on now. A source without a row is on.

| Column | Type | Notes |
|---|---|---|
| `name` | varchar(50) | Primary key, e.g. `tavily`, `jsearch` |
| `is_enabled` | boolean | Not null; `false` leaves the source out of every search |
| `updated_by_id` | integer | FK → `users.id`, ON DELETE SET NULL; the admin who changed it last |
| `updated_at` | timestamptz | |

### `resumes`
A user's CV ("Backend CV"): the text read from the uploaded PDF and what the AI read from it. **The PDF itself is not stored**; it is read in memory and discarded.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `user_id` | integer | FK → `users.id`, not null, ON DELETE CASCADE, indexed |
| `label` | varchar(100) | Not null; the user's name for the CV |
| `file_name` | varchar(255) | Not null; name of the uploaded file |
| `text` | text | Not null; text of every page of the PDF |
| `extracted` | jsonb | What the AI read: position, level, job dates, skills, locations, employment types, summary. `NULL` if the AI failed (it can be retried) |
| `extracted_with` | varchar(100) | Provider and model, e.g. `ollama/qwen2.5:3b` |
| `insights` | jsonb | The career snapshot: summary, industries, areas of expertise, recommended roles, what to learn next and advice. Written by a second AI call; `NULL` if it failed |
| `insights_with` | varchar(100) | Provider and model of the snapshot |
| `applied_to_profile_at` | timestamptz | When the user last copied data from this CV into the profile |
| `created_at` | timestamptz | |

Unique on (`user_id`, `label`). At most 10 CVs per user (checked by the application).

### `ai_analyses`
One match analysis of an offer for a user ("How you match"). Every run adds a row and the application shows the newest one. Analyses of search results that were not saved are not stored.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `user_id` | integer | FK → `users.id`, not null, ON DELETE CASCADE |
| `job_offer_id` | integer | FK → `job_offers.id`, not null, ON DELETE CASCADE, indexed |
| `resume_id` | integer | FK → `resumes.id`, ON DELETE SET NULL; the CV the model read, `NULL` if none |
| `score` | smallint | Not null; 0–100 (check constraint), computed by code from a fixed rubric |
| `breakdown` | jsonb | Not null; points of each rubric part (required skills, nice to have, level, location, employment type, role fit) |
| `summary` | text | Not null; the model's short summary |
| `reasons` | jsonb | Not null; list of strings |
| `red_flags` | jsonb | Not null; list of strings |
| `matched_skills` | jsonb | Not null; the user's skills the offer asks for |
| `missing_skills` | jsonb | Not null; required skills the user doesn't have |
| `provider` | varchar(50) | Not null, e.g. `ollama` |
| `model` | varchar(100) | Not null, e.g. `qwen2.5:3b` |
| `prompt_version` | varchar(50) | Not null, e.g. `offer-analysis-v4` |
| `created_at` | timestamptz | |

Indexed on (`user_id`, `job_offer_id`, `created_at`) to find a user's newest analysis of an offer.

### `chat_conversations`
One conversation with the AI assistant.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `user_id` | integer | FK → `users.id`, not null, ON DELETE CASCADE, indexed |
| `title` | varchar(80) | The user's first message, cut to 80 characters; `NULL` until then |
| `created_at` | timestamptz | |
| `updated_at` | timestamptz | Last message or action; the list is sorted by it |

### `chat_messages`
One message of a conversation. A `tool` row is one tool call of the assistant: `content` is the line the user sees ("Searched jobs: 8 results") and `data` holds the call id, the arguments, the result the model read and, for a search, the found results (so "save result 3" works later). These are the only stored search results, and they are deleted with the conversation.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `conversation_id` | integer | FK → `chat_conversations.id`, not null, ON DELETE CASCADE, indexed |
| `role` | varchar(20) | Not null: `user`, `assistant` or `tool` |
| `content` | text | Not null |
| `tool_name` | varchar(50) | Tool rows only, e.g. `search_jobs` |
| `data` | jsonb | Tool rows only |
| `created_at` | timestamptz | |

### `chat_actions`
A change the assistant proposed (save or add an offer, change an application's status). It runs only after the user confirms it.

| Column | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `conversation_id` | integer | FK → `chat_conversations.id`, not null, ON DELETE CASCADE, indexed |
| `tool` | varchar(50) | Not null, e.g. `set_application_status` |
| `arguments` | jsonb | Not null; checked again when the user confirms |
| `summary` | text | Not null; written by code, e.g. `Move "Backend Developer" at Codesky from applied to interview` |
| `status` | varchar(20) | Not null: `pending`, `confirmed`, `cancelled` or `failed` |
| `result` | text | What happened, or why it failed |
| `created_at` | timestamptz | |
| `resolved_at` | timestamptz | When it was confirmed, cancelled or failed |

## Relationships

- `users.role_id` → `roles.id` (N:1)
- `user_profiles.user_id` → `users.id` (1:1)
- `user_preferred_locations`, `user_preferred_employment_types` → `users` (1:N)
- `user_technologies` links `users` ↔ `technologies` (M:N)
- `job_offers.owner_id` → `users.id` (1:N, private offers only)
- `job_offer_technologies` links `job_offers` ↔ `technologies` (M:N)
- `applications` links `users` ↔ `job_offers` (one row per user and offer)
- `application_status_changes` → `applications` (1:N)
- `search_runs`, `resumes`, `refresh_tokens`, `chat_conversations` → `users` (1:N)
- `ai_analyses` links `users` ↔ `job_offers` (N rows per user and offer), optionally → `resumes`
- `chat_messages`, `chat_actions` → `chat_conversations` (1:N)
- `search_source_switches.updated_by_id` → `users.id` (optional)

Deleting a user deletes their profile, preferences, skill links, private offers, applications (with their history), search runs, CVs, analyses, conversations and refresh tokens. Deleting an offer deletes its applications, analyses and technology links. Deleting a CV keeps the analyses made with it (`resume_id` becomes `NULL`). Rows in `technologies` and `roles` are never deleted with a user.

## Design Notes

- **No bulk scraping.** Public offers come from admin imports; users find offers through the Tavily and JSearch APIs or add them themselves. The page of an offer is read only when a user saves a search result, to fill its empty fields.
- **Public and private offers in one table.** `owner_id` separates them, and the unique (`owner_id`, `url`) constraint with `NULLS NOT DISTINCT` deduplicates both. An import that finds a known URL again updates the row (`is_active`, `last_seen_at`) instead of adding a new one.
- **No `job_sources` table.** There are four fixed ways an offer can arrive, so the `source_kind` enum replaces a lookup table. The job board can be read from the `url` domain.
- **Saved offers are applications with status `saved`.** Saving is the first stage of the same life cycle. Every status change is also written to `application_status_changes`, so the funnel can count how far each application got even after it was rejected.
- **Free-text locations.** Location strings differ between job boards ("Warszawa", "Warsaw, PL", "Remote/Warsaw"), so they are compared after normalisation in code instead of through a `locations` table.
- **Search results are not stored.** A search keeps only a `search_runs` row. A result is saved only when the user keeps it, as a private offer. The daily limit counts `search_runs` rows since midnight UTC. If an admin switches every source off, search answers 503 and no run is counted.
- **CV text, not the file.** Only the text of a CV is kept, with the AI's reading of it as JSON. Nothing is copied into the profile until the user picks what to apply.
- **The model reads, code scores.** The model lists the offer's requirements and judges the role fit; the score is computed by code from a fixed rubric and stored with its `breakdown`. `provider`, `model` and `prompt_version` are stored with every AI result, so each one can be traced to what produced it.
- **JSON columns** (`summary`, `extracted`, `insights`, analysis lists, chat `data` and `arguments`) are always read and written whole with their row and never filtered, so they are not split into tables.
- **Assistant changes wait for the user.** A tool that changes data writes a `chat_actions` row instead of changing anything; the change runs only when the user confirms it.
