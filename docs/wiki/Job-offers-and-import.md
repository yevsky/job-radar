# Job offers and import


A job offer in JobRadar is either **public** (everyone sees it on the Job board) or **private** (only the user who added it sees it). The difference is one column: `job_offers.owner_id` is `NULL` for public offers and the user's id for private ones.

## Where offers come from

| Source (`source`) | Public or private | How it arrives |
|---|---|---|
| `posted` | Public | Published on JobRadar: the demo offers from `just seed` and admin imports |
| `search` | Private | A search result the user saved (`found_via` = `tavily`, `jsearch`, ...) |
| `manual` | Private | Added by the user by hand, or by pasting a posting (also via the assistant) |
| `browser` | Private | Reserved for a planned browser extension |

All public offers are `posted`. A saved search result keeps the description the source returned with it, and its empty fields can be filled by the AI from the full posting page (see [Job search](Job-search.md)).

## Pages

- **Job board** (`/offers`): the offers posted on the site by admins (imports and the seed offers), active ones only, newest first, with filters.
- **My offers** (`/my-offers`): every offer the user added, plus every public offer they saved or applied to, each with its application status if it has one. Tabs split them by kind.
- **Offer details** (`/offers/:id`): the offer, its AI summary, the "How you match" card and a panel to save or track it.
- **Add offer** (`/offers/new`): a form, or a box to paste a whole posting that the AI turns into the form's fields.

![Job board](../img/screenshots/07-job-board.png)

## Job board filters

`GET /job-offers` takes `limit` (1-100, default 20), `offset`, and any of:

| Query parameter | Matches |
|---|---|
| `technology` (repeatable) | Offers that list the technology |
| `location` | Location text contains it |
| `experience_level` (repeatable) | Any of the levels |
| `employment_type` (repeatable) | Any of the types |

The response is a page: `items` plus the `total` count, so the frontend can page through results.

![My offers](../img/screenshots/11-my-offers.png)

## Adding an offer by hand

`POST /job-offers` takes the offer fields (`title`, `company_name`, `url` are required; `location`, `experience_level`, `employment_type`, `deadline`, `technologies`, `description` are optional) and creates a private offer. If the user already has an offer with the same link, that offer is returned with **200** instead of a duplicate.

### Pasting a posting

![Add an offer by pasting a posting](../img/screenshots/10-add-offer.png)

`POST /job-offers/parse` takes the pasted `text` (50-20,000 characters) and optionally its `url`. The AI reads it into a **draft** with the same fields. Nothing is saved: the user checks and corrects the fields, then saves with `POST /job-offers`. If the AI fails, the response is **502** and the user can fill the form by hand.

### Deleting

`DELETE /job-offers/{id}` deletes an offer the user added (**403** for a public offer, **404** for someone else's private one). Removing a saved private offer from "saved" also deletes it, with its analyses and summary; a public offer stays on the board.

## Admin import (JSON or CSV)

Admins add public offers in bulk on **Import offers** (`/admin/import`), which calls `POST /admin/job-offers/import` with a file.

- **Limits:** 1 MB and 500 offers per file.
- **JSON:** a list of offer objects with the fields above.
- **CSV:** a header row with `title`, `company_name`, `url` and any of `location`, `experience_level`, `employment_type`, `deadline`, `technologies`, `description`, then one offer per line. Commas **and** semicolons work as the separator (Excel in Poland saves with `;`). The `technologies` cell is split on `,`, `;` or `|`. Empty cells count as missing.
- **Each row is validated on its own:** an invalid row is reported with its number and the reason, and the other rows still import.
- **Deduplication:** URLs are normalized (lower-case scheme and host, no `www.`, no trailing `/`, no `#fragment`, no tracking parameters, sorted query). An offer whose URL already exists is **updated** (marked active, `last_seen_at` set) instead of duplicated. A URL repeated inside the same file is skipped.

The response is a report: how many offers were `created`, `updated`, `skipped`, and the list of `errors`. The import page also offers a CSV template to download.

## Hiding and deleting public offers

On **Posted offers** (`/admin/offers`), admins can search by title or company, filter by active state, hide an offer (`PATCH /admin/job-offers/{id}` with `is_active: false`) so it disappears from the board, show it again, or delete it for good. See [Admin panel](Admin-panel.md).
