# AI analysis

The AI module reads job postings and CVs, writes summaries, and scores how well a user matches an offer. Its main rule: **the model reads, code decides.** The model extracts facts from text; anything that must be exact or repeatable (scores, which skills match, years of experience) is computed by code.

## What the AI does in the app

| Feature | Endpoint | Stored? |
|---|---|---|
| Read a pasted posting into offer fields | `POST /job-offers/parse` | No, it's a draft |
| Fill empty fields of a saved search result from its page | inside `POST /search/results` | On the offer |
| Read a CV (position, level, skills, ...) | `POST /resumes`, `POST /resumes/{id}/extract` | `resumes.extracted` |
| Career snapshot of a CV | `POST /resumes/{id}/insights` | `resumes.insights` |
| Summarise a posting | `POST /job-offers/{id}/summary` | `job_offers.summary` |
| Match analysis of a saved offer | `POST /job-offers/{id}/analysis` | `ai_analyses` (one row per run) |
| Match analysis of a search result | `POST /search/analysis` | No, like the search itself |
| The chat assistant | `POST /chat/{id}/messages` | Chat tables, see [AI assistant](AI-assistant.md) |

CV reading and summaries are described on the [Profile](Profile.md) page and below.

## Providers

Every AI backend implements one interface (`ai/base.py`): plain chat, structured answers and tool calling. `AI_PROVIDER` picks one at startup.

| `AI_PROVIDER` | How it's called | Example `AI_MODEL` |
|---|---|---|
| `fake` | No model; fixed answers for development and tests | |
| `ollama` | Local model through Ollama's OpenAI-compatible API (`http://localhost:11434/v1`) | `qwen2.5:3b` |
| `openai` | OpenAI API | |
| `gemini` | Gemini's OpenAI-compatible endpoint | `gemini-2.5-flash` |
| `anthropic` | Anthropic Messages API with its own client | `claude-opus-5-5` |

Ollama, OpenAI and Gemini share one OpenAI-compatible client; only the base URL, model and key differ. Anthropic has its own provider because its API differs (separate system prompt, required `max_tokens`, content blocks). A cloud provider without its API key stops the app at startup with a clear message. Admins can check that the provider answers with `GET /admin/ai-provider`.

A local model keeps CVs and postings on the user's machine; a cloud model answers faster and more precisely. `AI_TIMEOUT_SECONDS` (300 by default) leaves room for a local model on a CPU.

## Structured answers

Every answer the app stores is parsed into a Pydantic schema (`schemas/ai.py`):

1. The JSON object is cut out of the answer (code fences and sentences around it are dropped).
2. It's validated against the schema.
3. If it doesn't fit, the model gets one more try with the validation errors.
4. If the second answer doesn't fit either, the request fails with **502** and nothing is stored.

Schemas are lenient where text is long and every field is optional (a CV): a value that doesn't fit is dropped or cut instead of failing the whole answer.

Every prompt has a version (`offer-analysis-v4`, `resume-extract-v3`, `offer-summary-v1`, ...) in `ai/prompts.py`, and stored results record the provider, model and prompt version that produced them.

## The match score (0-100)

![How you match](../img/screenshots/09-offer-match.png)

The analysis ("How you match" on the offer page) runs in **two model calls**:

1. **Requirements.** The model lists the posting's requirements, each with a kind (skill, experience, language, education, trait) and whether it's required, and maps skills to the user's skills.
2. **Judgement.** Code works out which skills the user covers and which are missing, and gives the model these facts. The model writes a 0-10 role fit, a short summary, reasons and red flags. Because it gets the facts, it can't call a skill both covered and missing.

Then **code** computes the score from a fixed rubric:

| Part | Points | How |
|---|---|---|
| Required skills | 45 | Share of the required skills the user covers; half if the posting lists none |
| Nice-to-have skills | 10 | Share covered; full points if there are none |
| Experience level | 20 | Same level 20, one step apart 10, further 0; 10 if unknown |
| Location | 10 | A preferred city (any spelling) or remote 10; 5 if unknown; else 0 |
| Employment type | 5 | A preferred type 5; 3 if unknown; else 0 |
| Role fit | 10 | The model's 0-10 judgement |

A skill counts as covered only if it's really in the user's list (or named in the CV chosen for the analysis). A skill the model made up counts as no match. The offer's own technology list is added to the requirements, because it's more reliable than a small model's reading of the text.

The same answers always give the same score, and every point can be explained: the response has the `breakdown`, `matched_skills`, `missing_skills`, `reasons` and `red_flags`. The frontend shows the score as a ring: **70+** strong, **45-69** partial, below 45 weak.

An analysis needs a profile with at least a desired position or a skill (**422** otherwise). Each run of `POST /job-offers/{id}/analysis` adds a row, so results stay comparable after a prompt change; `GET` returns the newest.

## Posting summaries

![Offer page with the AI summary](../img/screenshots/08-offer-summary.png)

`POST /job-offers/{id}/summary` writes a structured summary of the posting: overview, responsibilities, must have, nice to have, benefits, salary, work mode and missing information. No profile goes into it, so an offer has **one** summary shared by everyone who can see it; running it again replaces it. An offer without a description gets **422**.

## Privacy

- The model never gets the user's email or account data; analyses send only the profile fields and, if chosen, the CV text.
- CV files are not stored, only their text.
- With Ollama, nothing leaves the machine.
