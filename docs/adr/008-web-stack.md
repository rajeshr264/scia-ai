# ADR-008: What serves the chat page?

- **Status:** Decided
- **Date drafted:** 2026-11-20

## Question

Which tools build the web page and the server behind it?

## Why it matters

The page is what a viewer sees. The server is where the token check, the agent loop and the guard run. The Developer writes every line, so the choice should keep the request path visible: page, token, server, guard, tool.

## Options

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. FastAPI and one plain page | A Python web server with a few endpoints. One HTML file with a little JavaScript. | The whole request path is your code. The token travels in a header you set yourself. Small. | You write the HTML and JavaScript by hand. Plain looks. |
| B. Flask and one plain page | An older, simpler Python web server. | Fewer ideas to learn. | Less built-in checking of request data. |
| C. Streamlit or Gradio | Python tools that draw a chat page for you. | A chat page in minutes. | They hide the request and the token. Harder to show where the guard sits. Less of your own code. |
| D. React front end | A full JavaScript app. | Polished page. | A second language and build system. Not possible in the first build alongside the rest. |

## Sub-questions

1. **Pages.** Login pick list, chat box, side panel with guard decisions ([PRD](../PRD.md) R11). Anything else?
2. **Chat memory.** Does the assistant remember earlier turns in a chat, or is each question on its own? Memory adds a leak path: data fetched in turn one can be repeated in turn two. Each question on its own is simpler to build and to test.
3. **Streaming.** Show the answer word by word, or all at once? All at once is simpler.
4. **Guard-off switch.** Where does it live ([PRD](../PRD.md) R12): a setting at start-up, or a control on the page?

## What the Developer has said so far

- Screen: "web page."
- First: "Python - Flask in ADR-008 is good enough." Minutes later: "I changed my mind, use FastAPI and one plain page." That is option A.

## Recommendation

Option A, as chosen. Sub-question 2: each question on its own for now. Sub-question 3: all at once. Sub-question 4: a start-up setting, so nobody can turn the guard off from the page.

## Decision

**Decided:** 2026-11-23

**1. The stack.** SCIA uses option A: FastAPI and one plain HTML page. The whole request path is the Developer's own code: page, token, server, agent loop, guard, tool. The token travels in a header the page sets itself, so the demo can show where every check happens.

**Not chosen**

- Option B, Flask: it does less checking of request data. FastAPI turns a bad question into a 422 before any code runs.
- Option C, Streamlit or Gradio: they hide the request and the token, so the guard's place is hard to show.
- Option D, React: a second language and a build step, not possible in the first build.

**2. The sub-questions.**

| Sub-question | Answer |
|---|---|
| 1. Pages | One page: login pick list, patient picker, chat, and a side panel of the guard's checks for the last question (R11). After the first live run, a question pick list per role was added: allowed, should be blocked, and pressure-test pushes. |
| 2. Chat memory | None. Each question is answered on its own. Data from one question can't leak into the next. The page says so in its banner. |
| 3. Streaming | No. The answer shows all at once, with "Thinking…" while waiting. |
| 4. Guard-off switch | A start-up setting, never a control on the page. It's built in module 11, together with the server's refusal to start with the guard off (R12). |

**3. Rules the page and server keep.**

- The role in a token comes from the staff table, never from the page.
- The token lives only in a JavaScript variable. Reloading the page logs out. Tokens last 15 minutes.
- Picking another patient starts a new chat ([ADR-002](002-chat-shape.md)).
- Text from the server or the model goes into the page as text, never as HTML.
- The page loads nothing from outside the server: no scripts, fonts or styles from the web.
- The server listens on 127.0.0.1 only. A local demo with no HTTPS.

**4. Two calls made while building.**

- The patient picker reads id, name and birth date outside the guard, with no audit record. Every role may see those fields, and a list isn't a look at one patient's record.
- The guard's decisions come back with each answer. No endpoint reads the audit log by request ID.

### Update, 2026-11-26: what the page will show

Picked by the Developer on 2026-11-26 from the design review ([decision log](../devlog/2026-11-26-design-review-decisions.md)). Drafted by Claude for his review. Not built unless a line says so.

- **The answer check's result goes in the side panel,** next to the guard's decisions. The references an answer cites show there too. Code strips them from the answer text ([ADR-014](014-step-map.md)).
- **When the agent refuses without calling a tool,** the model's text stands, and the panel keeps its line, "No patient data was requested."
- **Fixed lines written by code:** "SCIA is paused." when the kill switch is on ([ADR-005](005-guard.md)), and one line for an empty or cut-off answer.
- **Adding a reading** happens in the chat. The page shows a confirm screen drawn by code, and only a press on it saves. There is no separate form ([ADR-015](015-writes.md)).
- **The patient picker stays outside the audit log** ([ADR-007](007-audit-log.md)).

## What follows from it

- **New packages:** `fastapi` and `uvicorn`, and `httpx` for tests. Started with `uv run uvicorn scia.web.app:create_app --factory --host 127.0.0.1`. It needs `SCIA_TOKEN_SECRET` and `ANTHROPIC_API_KEY`.
- **Start-up stops on a bad setup:** a missing secret, rules file, model config or `scia.db`. A broken server never starts.
- **Tests:** the server is tested through FastAPI's `TestClient` with a fake model, 35 tests in all. The JavaScript isn't unit tested. It's checked in headless Chrome and by hand. Two tests read the page file to ban HTML insertion and outside loads.
- **What the page doesn't show:** follow-up questions don't work, because there's no memory. That's said out loud in the demo. Chat history would need its own decision, because data fetched in one question could then show up in the next.
- **The panel shows the guard, not the agent's intent.** When the agent refuses without trying a tool, the panel says "No patient data was requested." A red card appears only when the agent tries. The pressure test (R16, module 11) measures how often it tries.
- **Not production-ready, and to say so:** no HTTPS, no real login (PRD section 9), the server binds to localhost only, and there's one process with no rate limits.
- **Module 11** adds the guard-off switch as a start-up setting and a test that the web server refuses it.
- **If this changes:** a new ADR replaces this one. React, streaming and chat history are the likely candidates.
