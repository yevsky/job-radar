# Profile


The profile says **what the user is looking for**. It prefills the search form and is the "candidate" side of every [AI analysis](AI-analysis.md). It deliberately holds no name or bio (data minimisation); the career snapshot of a CV describes the person instead.

![Profile with the career snapshot](../img/screenshots/03-profile.png)

![What you are looking for](../img/screenshots/04-profile-preferences.png)

## What a profile holds

| Field | Limits | Used for |
|---|---|---|
| `desired_position` | up to 120 characters, e.g. "Backend developer" | The search phrase, role fit in analyses |
| `experience_level` | `trainee`, `junior`, `middle`, `senior`, `lead` | The level word in the search phrase, the level part of the score |
| `preferred_locations` | up to 10, free text; `Remote` is a valid value | Search cities, the location part of the score |
| `preferred_employment_types` | any of `full_time`, `part_time`, `contract`, `internship`, `b2b` | The employment type part of the score |
| `skills` | up to 50, each up to 50 characters | Matching required and nice-to-have skills |

Duplicates are dropped ignoring case, keeping the first spelling. Skills go into the shared `technologies` vocabulary; a new name creates a new entry.

## Endpoints

| Method and path | What it does |
|---|---|
| `GET /profile/me` | The profile (empty fields if none was saved yet) |
| `PUT /profile/me` | Set position and level |
| `PUT /profile/me/locations` | Replace the preferred locations |
| `PUT /profile/me/employment-types` | Replace the employment types |
| `PUT /profile/me/skills` | Replace the skills |
| `DELETE /profile/me` | Clear the profile and all preferences (the account stays) |

Each list has its own endpoint so the page can save one section without sending the rest.

## Filling the profile from a CV

The **My CVs** page (`/cvs`) lets a user upload up to **10 PDF CVs** (5 MB each), each with a label such as "Backend CV".

![My CVs](../img/screenshots/05-my-cvs.png)

1. **Upload** (`POST /resumes`, multipart `file` + `label`). The PDF text is read with `pypdf` in memory; the file itself is not stored.
2. **Extraction.** The AI reads the position, level, skills, locations, employment types and a short summary into `resumes.extracted`. Work periods are listed with their dates and **code** counts the years of IT experience, then caps the level by them (a CV with one year of work can't come out as `senior`).
3. **Career snapshot.** A second AI call writes `resumes.insights`: a first-person summary, industries, areas of expertise, recommended roles, what to learn next and advice. It is shown on the profile page.
4. **Apply.** Nothing goes into the profile until the user ticks fields and calls `POST /resumes/{id}/apply`. Position and level are replaced; skills, locations and employment types are **added** to what the user has (or skills can be replaced with `skills_mode: "replace"`).

If an AI call fails on upload, the CV is still saved and the step can be retried with `POST /resumes/{id}/extract` or `POST /resumes/{id}/insights`.

A CV can also be chosen for an analysis: its text is then read next to the profile, so a skill named only in the CV still counts.
