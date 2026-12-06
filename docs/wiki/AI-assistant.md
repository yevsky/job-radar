# AI assistant

The **AI assistant** page (`/assistant`) is a chat that can work with the user's own data: read the profile, CVs and applications, search the web, analyse offers, and propose changes. It uses **tool calling**: the model asks the app to run a tool, the app runs it and sends the result back, and the model answers with that.

**The assistant never changes anything by itself.** A tool that writes becomes a *pending action* that the user must confirm.

## Tools

| Tool | Writes? | What it does |
|---|---|---|
| `get_profile` | | The user's position, level, skills and cities |
| `list_resumes` | | The user's CVs with what was read from them |
| `list_applications` | | Applications and saved offers, newest first |
| `get_stats` | | Application funnel and outcomes |
| `get_calendar` | | Interviews, applied dates, status changes and deadlines between two days |
| `list_job_offers` | | Offers stored in the app (not a web search) |
| `get_job_offer` | | One offer with its description: a stored offer, or a numbered result of the last search |
| `search_jobs` | | A web search, same as **Find jobs**; counts toward the daily limit. Results are numbered |
| `analyse_offer` | | The 0-100 match score with matched and missing skills |
| `save_offer` | Yes | Save an offer (or search result) to the user's saved offers |
| `set_application_status` | Yes | Move an application to another status |
| `add_offer_from_text` | Yes | Add a posting the user pasted in the chat to **My offers** |

Search results stay numbered inside the conversation, so "analyse result 3" or "save the second one" works in later messages. For `add_offer_from_text`, the app reads the posting from the user's own message; the model isn't allowed to copy it into the arguments.

## How one message is handled

1. The user's message is stored, and the recent history (at most 30 rows, tool rows included) is sent to the model with the tool list and the system prompt.
2. The model answers with text (the loop ends) or with tool calls.
3. A **read** tool runs at once. Its result (cut to 6,000 characters) goes back to the model, and a short line such as "Searched jobs: 8 results" is shown to the user.
4. A **write** tool doesn't run. It becomes a pending `chat_actions` row with a summary written by **code**, for example *Move "Backend Developer" at Codesky from applied to interview*. One call is one action, so "move both to interview" makes two.
5. The loop runs at most **6 model calls** per message, and at most 10 changes can wait for the user at once.

The response (`POST /chat/{id}/messages`) contains the new messages and `pending_actions`. The frontend shows each pending action as a card with **Confirm** and **Cancel**.

## Confirming a change

- `POST /chat/{id}/actions/{action_id}/confirm` checks the stored arguments again and runs the change. If it can't be done any more (for example the offer was deleted), the action becomes `failed` with the reason. The answer line is written by code, not by the model.
- `POST /chat/{id}/actions/{action_id}/cancel` cancels it.
- Sending a new message cancels any action still pending.
- An action that was already closed answers **409**.

Action statuses: `pending`, `confirmed`, `cancelled`, `failed`.

## Conversations

| Endpoint | What it does |
|---|---|
| `GET /chat` | The user's conversations, most recently active first |
| `POST /chat` | Start a new one |
| `GET /chat/{id}` | Its messages (tool lines included) and actions |
| `PATCH /chat/{id}` | Rename it (the default title is the first message, cut to 80 characters) |
| `DELETE /chat/{id}` | Delete it with everything in it |

Search results found in a chat are kept in that conversation's tool rows (so numbers keep working) and go away with it.

## Behaviour notes

- The assistant answers in the language of the user's latest message.
- The empty chat shows suggestions built from the profile (for example a search for the user's position and level) and a "paste a posting" starter.
- Answers are rendered as Markdown.
- Any provider from [AI analysis](AI-analysis.md) can drive the assistant; tool calling works the same way through the provider interface. A larger cloud model follows multi-step requests far better than a small local one.
- If the provider fails, the message answers **502** with the reason (never with secrets).
