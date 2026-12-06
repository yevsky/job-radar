# Applications and dashboard

An **application** is one user's progress on one job offer, from saving it to the final answer. Saving an offer is the first step of the same life cycle, so a saved offer is simply an application with status `saved`.

## Statuses

| Status | Meaning |
|---|---|
| `saved` | Saved for later, not applied yet |
| `applied` | Application sent |
| `screening` | First contact or screening call |
| `interview` | In the interview process |
| `offer` | The company made an offer |
| `accepted` | The user accepted the offer |
| `rejected` | The company said no |
| `declined` | The user turned the offer down |

A user has at most one application per offer. Every status change is also written to `application_status_changes` with its time, so the history, the calendar and the funnel can see how far an application got even after it was rejected. `applied_at` is set when an application leaves `saved`.

## The board

**Applications** (`/applications`) is a board with one column per status. Cards can be dragged to another column, which changes the status. Clicking a card opens a drawer with the status history, notes (up to 5,000 characters), the interview date and time, the applied date and the CV that was sent.

**Calendar** (`/calendar`) shows applied dates, status changes, interviews and offer deadlines by month.

## Endpoints

| Method and path | What it does |
|---|---|
| `GET /applications?status=` | The user's applications, most recently changed first |
| `POST /applications` | Start tracking an offer (default status `applied`); an offer already tracked returns that application (**200**) |
| `PATCH /applications/{id}` | Change status, notes, dates or CV; only sent fields change, `null` clears one |
| `DELETE /applications/{id}` | Stop tracking |
| `GET /applications/{id}/history` | Every status it had, oldest first |
| `GET /applications/calendar?from=&to=` | Calendar events between two days, at most 92 days at a time |
| `GET /applications/stats?range=` | Dashboard numbers for `30d`, `90d` or `all` |
| `GET /applications/stale` | Per status: how many applications and which haven't moved for too long |
| `GET /saved-jobs` | Saved offers not applied to yet |
| `POST /saved-jobs` | Save an offer (the Save button) |
| `DELETE /saved-jobs/{job_offer_id}` | Unsave; applications that moved past `saved` stay |

## The dashboard: "Your pipeline"

The home page (`/`) shows how the job search is going. The range switch (30 days, 90 days, all) applies to the stats.

- **Your funnel:** how many applications reached each stage at least once (`funnel`), and where the ones that stopped ended up (`outcomes`: furthest stage reached and the current status). Drawn as a hand-made SVG funnel.
- **Week by week:** for each week (starting Monday), how many offers were saved, how many applications were sent and how many got their first reply.
- **Stale by stage:** applications that haven't moved for longer than their status allows, longest wait first.
- **Mini calendar:** a small month view of interviews, deadlines and other events.
- **Replies:** how many applications sent in the range got any answer, good or bad.

### When an application is stale

| Status | Stale after |
|---|---|
| `saved` | 7 days |
| `applied` | 10 days |
| `screening` | 10 days |
| `interview` | 7 days after the interview itself |
| `offer` | 3 days |

Final statuses (`accepted`, `rejected`, `declined`) never become stale.
