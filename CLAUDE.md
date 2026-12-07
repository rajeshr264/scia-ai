# SCIA

A clinical harness: a web page where clinic staff ask questions about one patient's record. It gives hospital staff a curated experience around an AI model, the way Claude Code does for developers. A guard, written in plain code, decides what each role may see. Synthetic data only.

Read `docs/PRD.md` and `docs/adr/` before any task. Requirement numbers (R1, R2, ...) come from the PRD.

## How we work: test-first, one module at a time

1. **Spec.** Draft a short spec and wait for the Developer's approval. Save the approved spec to `docs/specs/<module>.md`.
2. **Tests.** Write the unit tests from the approved spec. They must fail before any code exists.
3. **Stubs.** Create the module files with function names, inputs, outputs and a one-line hint in each body. No working code.
4. **Code.** Claude Code writes the code that passes the test; show code only when he asks. This includes any code left waiting in snippet blocks. The Developer owns the specs, architecture decisions, paid-run approvals and docs (decision D16, [durable workflows plan](docs/plans/durable-workflows.md)).
5. **Done.** All tests pass, then commit.

A spec names the files and function signatures, says what is out of scope, and ends with one check that proves the module works.

## Rules

- Show the test output. Never just say the tests pass.
- Use `uv` for all Python work: `uv add` for packages, `uv run` for scripts. No `pip`, `poetry` or `conda`. `pyproject.toml` and `uv.lock` go into git.
- Run tests with `uv run pytest`.
- The guard is code. Never put a permission check in a prompt or a skill.
- The API key comes from the `ANTHROPIC_API_KEY` environment variable. Never ask for it, print it or write it to a file.
- The OpenRouter key comes from the `OPENROUTER_API_KEY` environment variable. The Developer keeps it in a file and loads it into the environment himself. Never open, read or print that file, and never ask where it is.
- Database files, the audit log and the transcript store stay out of git.
- All model calls go through the router module (R9).
- For past debugging and design history, read docs/devlog/

## This repo is public

- Synthetic data only. Never commit real names, real records, keys, tokens or session transcripts. Check screenshots and logs for these before they go in.
- Changes come only from the Developer. Outside pull requests are suggestions: never merge one. Make the change fresh on a new branch and credit the person in the commit message.
- Never edit a number in the docs by hand. A changed number comes from a new eval run, and the doc names the model and the date.
- When the model, prompt, rules or tasks change, follow `docs/upkeep.md`, and update the Status section of the README.

## Docs

- Use relative markdown links, such as `[ADR-002](002-chat-shape.md)`. No `[[double bracket]]` links.
- Write "the Developer", not a name.
- ADRs change over time. When a decision changes, record it in the same ADR as a dated update under Decision. Keep the earlier text, so the history stays visible. No new ADR for a changed decision.
- A new ADR is only for a brand-new topic, and only when the Developer decides so. A new topic can also go into one or more existing ADRs instead.
- Claude may draft any ADR section, including the Decision. The Developer always reviews it before it counts as decided.
- Plain words, short sentences.
