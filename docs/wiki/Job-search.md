# Job search

**Find jobs** (`/search`) searches job boards on the web. The form is prefilled from the user's profile, every field can be changed, and the results are **not stored**: a result becomes an offer only when the user saves it.

![Find jobs](../img/screenshots/06-find-jobs.png)

## The search form

| Field | Meaning | Used by |
|---|---|---|
| `position` | Required, up to 120 characters. The level is part of it: "Junior Python developer" | Every source |
| `locations` | Up to 5 cities, or `Remote` | The city filter, plus the Tavily and JSearch queries |
| `country` | Two-letter code, default `JSEARCH_COUNTRY` (`pl`) | JSearch and The Jobs API |
| `posted_within` | `day`, `week` or `month` | Tavily and JSearch |
| `page` | 1-10, for "Show more results" | JSearch |

`GET /search/defaults` returns the form built from the profile: the position with the level word in front of it ("Junior Backend developer") and the preferred locations.

The sources receive **only** these job fields, never personal data. The phrase Tavily and JSearch get is the position plus the cities joined with `OR`, for example `Junior Python developer Warszawa OR Remote`; the response shows it in `query`, so the user sees exactly what left the server.

The frontend greys out a field that none of the chosen sources uses (each source declares its `features`).

## Sources

All sources implement one interface (`search_sources/base.py`): `search(query, limit)` returns one page of offers, and `test()` says whether the API key works. `SEARCH_SOURCES` in `.env` lists the sources the server uses. The sources of one search are asked at the same time (`asyncio.gather`), so a search takes as long as the slowest source, not the sum of all of them.

### Tavily

- Calls the Tavily Search API with `include_domains` set to `TAVILY_DOMAINS` (justjoin.it, nofluffjobs.com, pracuj.pl, linkedin.com) and asks for the maximum of 100 results, with each page's full text.
- Keeps only links to **one** offer. Each board has a known offer path (`/job-offer/...` on justjoin.it, `/jobs/view/...` on LinkedIn, ...); list and category pages are hidden as `list_page`.
- Hides postings whose page says they no longer take applications (`closed`) and expired links that a board redirects to a search page (`expired`).
- Reads the title, company, city and level from the page title and text.
- Tavily has no pages of its own, so everything comes on page 1.

### JSearch (OpenWeb Ninja)

- Calls OpenWeb Ninja's JSearch API directly (`api.openwebninja.com`, `x-api-key` header). It returns Google Jobs results.
- Sends `country` and `date_posted` as its own filters, and `page` (10 jobs per page). A full page means the next one may have more.
- JSearch's own experience filter is **not** used: Google Jobs rarely tags offers outside the US with experience, so it returned nothing for Poland. The level word in the phrase plus the app's own level filter do that job instead.
- Employment types are mapped to the app's (`FULLTIME` to `full_time`, `INTERN` to `internship`, ...).

### The [Jobs API](https://thejobsapi.com/) (optional)

**Try with free sample jobs.** Set `SEARCH_SOURCES='["thejobsapi_sample"]'` in `backend/.env`, restart the backend and select United States in Find jobs. Search for `engineer`. The sample contains 500 US postings refreshed at midnight UTC. It never sends a key.

**Connect your account.** Set `THEJOBSAPI_KEY` on the backend and use `thejobsapi` instead of `thejobsapi_sample` in the source list. Full search has a free 14-day trial, then requires a subscription. Select a country your account covers (US, CA, GB, DE or AU). The default country, Poland, is unsupported.

Each search requests one page of title matches, up to `SEARCH_RESULTS_PER_SOURCE` (maximum 100). JobRadar filters cities locally. Other sources can still provide later pages. Enabling the account source uses the server's shared allowance for each search that includes it. The admin connection check requests one US result.

### Fake

`fake` returns demo results from `backend/seed/demo_search_results.json` and needs no key. Tests use it too.

## The app's own filters

After every source answers, results are merged and filtered (`services/search.py`):

1. **Duplicates:** a link found by two sources (same normalized URL) is shown once, from the source listed first in `SEARCH_SOURCES`.
2. **Cities:** an offer that names a *different* known city is hidden (`other_city`). Unknown or regional locations are kept, and "Warsaw" fits "Warszawa". Remote offers are kept only if `Remote` was asked for.
3. **Level:** if the position names a level, offers **more than one step away** are hidden (`other_level`). The ladder is trainee, junior, middle, senior, lead, so a junior also sees trainee and middle offers. Offers whose level can't be told are kept. Level words are recognised in English and Polish (`junior`, `młodszy`, `staż`, `senior`, `starszy`, ...), and "3+ years" in a description is used when the title has no level.

The rule is "better one extra result than hiding a good one". Hidden results are not lost: the response counts them in `hidden` and lists them with their reason in `hidden_results`, and the page can show them.

A source that fails (timeout, wrong key) is listed in `errors`, and the others still return results.

## Daily limit and usage

- Each user may run `SEARCH_DAILY_LIMIT` searches per day (10 by default). An admin can give a user their own limit.
- Only **page 1** counts; "Show more results" for the same form is free.
- The limit is checked before any source is called, so a refused search costs nothing (**429**).
- Each counted search stores one `search_runs` row: who, when and how many results. Days are counted in UTC.
- `GET /search/usage` returns the limit, how many were used today and how many are left.

## Choosing sources

- `GET /search/sources` returns the sources available to the user, which of them they chose (`null` means all), each source's form features, and which ones an admin switched off (`turned_off`).
- `PUT /search/sources` saves the user's choice (`null` asks all of them again).
- If an admin switches every source off, search answers **503** and nothing is counted. See [Admin panel](Admin-panel.md).

## Saving a result

`POST /search/results` saves one result as a **private** offer (`source = search`, `found_via` = the source). Saving a link the user already has returns that offer (**200**).

When `AI_ENRICH_SAVED_RESULTS` is on, a newly saved result is **enriched**: the full posting page is read with Tavily Extract (or the result's own text is used), the AI parses it, and only the **empty** fields (location, level, employment type, technologies, ...) are filled. If that fails, the offer is still saved, with `enriched: false`.

`POST /search/analysis` scores a result against the profile without saving anything; see [AI analysis](AI-analysis.md).

## Debugging empty results

The probe script shows what a source returned and why each row was kept or hidden. It uses the key from `.env` and costs one request:

```powershell
cd backend
uv run python -m app.search_sources.probe tavily "Junior Python developer" Warszawa
```
