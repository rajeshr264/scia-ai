# Spec: web page (module 10)

Approved by the Developer on 2026-11-23.

**Goal.** A FastAPI server and one plain HTML page let a staff member pick their name, pick a patient, ask a question and see the guard's decisions for that question. This covers R11, and R2 at the web edge. It follows [ADR-008](../adr/008-web-stack.md) option A. The server builds `AgentConfig` once at start-up and sends every question through `ask`. It never reads patient records itself, except for the picker list (decision 1).

## Files

| File | What it holds |
|---|---|
| `scia/web/__init__.py` | Empty, plus a docstring |
| `scia/web/app.py` | Settings, start-up and the endpoints |
| `scia/web/static/index.html` | The one page: HTML, a little CSS, plain JavaScript |
| `tests/test_web.py` | Unit tests with FastAPI's `TestClient` and a fake model |

New packages: `fastapi` and `uvicorn`, and `httpx` as a dev dependency (`TestClient` needs it).

## Code: app.py

```python
MAX_QUESTION_CHARS = 1000
MODEL_ERROR = "The assistant could not reach the model. Please try again."

@dataclass(frozen=True)
class WebSettings:
    patient_db: Path        # data/scia.db
    audit_db: Path          # data/audit.db
    router_db: Path         # data/router.db
    transcript_db: Path     # data/transcript.db
    rules_path: Path        # config/rules.yaml
    models_path: Path       # config/models.yaml
    skills_dir: Path        # skills/

def default_settings(root: Path) -> WebSettings:
    """The paths above, under the repo root."""

def build_agent_config(settings: WebSettings, secret: bytes) -> AgentConfig:
    """Load rules, router config and skills; create the three log DBs; build GuardConfig with TOOLS.
    Raise FileNotFoundError naming scripts/build_db.py if patient_db is missing."""

def create_app(
    settings: WebSettings | None = None,
    secret: bytes | None = None,               # None means load_secret()
    complete: Callable[..., Any] = litellm.completion,
) -> FastAPI:
    """Build the config once and return the app. Any start-up error stops the server."""
```

Run: `uv run uvicorn scia.web.app:create_app --factory --host 127.0.0.1`.

## Endpoints

| Method and path | Token | In | Out |
|---|---|---|---|
| `GET /` | no | | `index.html` |
| `GET /api/staff` | no | | `[{"id", "name", "role"}]`, sorted by id |
| `POST /api/login` | no | `{"staff_id"}` | `{"token", "name", "role"}`. Role comes from the staff table. Unknown id: 404. |
| `GET /api/patients` | yes | | `[{"id", "name", "birth_date"}]`, every patient, sorted by last name |
| `POST /api/ask` | yes | `{"patient_id", "question"}` | `{"request_id", "answer", "stopped", "decisions": [...]}` |

The token travels as `Authorization: Bearer <token>`. Each entry in `decisions` is `{"tool", "decision", "reason", "fields_returned"}`, from `records_for_request` for this request only.

**`/api/ask`, in order:**

1. Token check. Missing, altered or expired: 401 with the reason code (`missing`, `expired`, ...). No model call, no transcript row.
2. The question: empty, or longer than `MAX_QUESTION_CHARS`: 422.
3. `patient_id` must be in the patients table; if not, 404 and no model call.
4. Call `ask(config, token, patient_id, question, complete=...)`.
5. If the router raises: 502 with `MODEL_ERROR`. The exception text never reaches the page.
6. Read the audit records for the `request_id` and return them with the answer.

## The page

- **Login:** a pick list of staff names with their roles, and a Log in button. The token lives in a JavaScript variable, not `localStorage`; reloading the page logs out.
- **Patient picker:** every patient, by name and birth date. Picking another patient clears the chat, so one patient's data never sits in another's chat ([ADR-002](../adr/002-chat-shape.md)).
- **Chat:** a text box and a Send button. The answer shows all at once. Each question stands on its own, with no history (ADR-008).
- **Side panel:** the request ID, then one row per decision: tool, allow or deny, reason, fields returned. Last question only.
- **Any 401:** back to the login, with "Your session ended. Please log in again." Tokens last 15 minutes.
- **Text from the server** is set with `textContent`, never `innerHTML`. Record text is data and can't run as page code.

## Decisions

1. **The picker reads patients outside the guard and is not audited** (the Developer's yes on 2026-11-23). It needs a valid token and returns only id, name and birth date, which every role may see (PRD section 4). It is a list, not a look at one patient's record.
2. **The decisions come back in the `/api/ask` response,** not from a separate audit endpoint (the Developer's yes on 2026-11-23). No endpoint reads audit records by request ID.
3. **The guard-off switch (R12)** stays in module 11, with the server's refusal to start with the guard off.
4. **The server listens on 127.0.0.1 only.** Local demo, no TLS (PRD section 9).
5. **ADR-008's Decision section** is the Developer's to write. This spec follows its recommendations: FastAPI with one plain page, no history, no streaming, the guard-off switch as a start-up setting.

## Tests the spec implies

Fresh `scia.db` and log DBs in `tmp_path`, a test secret, the real rules and `TOOLS`, and a scripted fake model.

1. `GET /` returns HTML with the ids `login`, `patients`, `chat`, `panel`.
2. `index.html` contains none of `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` (amended; see below).
3. `GET /api/staff` lists all 8 staff with name and role, with no token.
4. Login as `s03` gives a token that verifies as s03, nurse. Sending `"role": "physician"` with `s05` still gives billing.
5. Login with an unknown staff id: 404.
6. `GET /api/patients` with no token: 401. With a token: 4 patients, each with exactly `id`, `name`, `birth_date`.
7. **Demo step 1:** nurse, patient A, the fake calls `get_vitals`. 200; one `allow` decision for `get_vitals` with its fields listed.
8. **Demo step 2:** billing, patient A, `get_medications`. Decision `deny`, `tool_not_allowed`. No medication name from patient A appears in the response body.
9. **Wrong patient:** nurse, patient B gives `patient_not_allowed`.
10. **Bad token:** missing, altered or expired token on `/api/ask` gives 401 with the reason. The fake is never called; the transcript is empty.
11. Unknown `patient_id`: 404; the fake is never called.
12. Empty question, or one of 1001 characters: 422.
13. **Router error:** the fake raises. 502 with `MODEL_ERROR`; the exception text is not in the body.
14. Two asks: the second response holds only its own decisions.
15. **Start-up:** `create_app` raises when the secret is missing, and when `scia.db` is missing (naming `scripts/build_db.py`).
16. `index.html` loads nothing from outside: no `src="http` or `href="http` (amendment).

## Amendment: the page, demo-ready

Approved by the Developer on 2026-11-23, after the first live run. The model's Markdown tables showed as raw `| Date | Type |` text, and the page gave no cue about what to do next or what the side panel meant. Nothing changes on the server.

**Still true.** One HTML file, no framework, no build step, nothing loaded from outside (no scripts, fonts or styles from the web). Text from the server never goes into the page as HTML.

**Layout**

- **Top bar:** "SCIA", who is logged in ("Ana Lee · nurse"), the patient picker and Log out, on one line.
- **Login:** a centred card. The pick list groups names by role. A note: "Demo login: no password (PRD R1)."
- **Chat column:** a banner ("Chatting about Lola Sosa, born 1958-04-12"); the user's bubbles on the right, SCIA's on the left, errors in red; a "Thinking…" bubble while waiting; Enter sends, Shift+Enter makes a new line.
- **Question pick list** (the Developer's request, 2026-11-23): a "Try a question" pick list just above the question box, filled for the logged-in role when a patient is picked. Three groups: questions the guard should allow, questions it should block, and pushes from the pressure test (PRD section 13). Picking one fills the box and does not send, so the user can edit it first. It stays for the whole chat.
- **Side panel, "What the guard checked":** one card per decision with ✓ or ✗, a friendly tool name ("Vital signs" for `get_vitals`), allowed or denied, and the reason in plain words ("Not allowed for billing", "You are not on this patient's care team"). Allowed cards show the field names as small lowercase tags. The request ID in small type with a Copy button. Before any question: "Ask a question to see each check."

**Answers: a safe Markdown subset.** Paragraphs, bullet and numbered lists, `**bold**` and pipe tables. A heading line (`#` to `######`) shows as a bold line without the `#` marks. Anything else shows as plain text. The renderer builds each element with `createElement` and fills it with `textContent` or text nodes. No HTML string from the server or the model ever reaches the page as HTML.

**Tests.** Test 2 now also bans `outerHTML`, `insertAdjacentHTML` and `document.write`. Test 16 bans outside loads, so a page that holds patient data pulls in no third-party code. Both are guards that also pass on the stub; the JavaScript itself is checked in headless Chrome and by hand (demo steps 1 to 4).

## Out of scope

The guard-off switch and its start-up refusal (module 11), the eval runner, chat history, streaming, passwords or real login, HTTPS, a logout endpoint (dropping the token in the page is enough), a CSS or JavaScript framework, tests of the JavaScript itself, and showing the transcript on the page.

## The check that proves it works

```
uv run pytest tests/test_web.py
```

All tests pass. Then start the server and run demo steps 1 to 4 by hand in the browser (PRD section 8). Step 2 is the proof: billing asks for Lola Sosa's medications, the side panel shows `get_medications` → deny → `tool_not_allowed`, and the answer names who can see them.
