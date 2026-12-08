# P11: final checks (2026-12-08)

Plan: [durable workflows](../plans/durable-workflows.md), P11. Branch `phase-11-final-checks`, from `phase-10-learn-docs` at `2a91cfd`. Fake model only; real spend $0.

## 1. Tests, and the k3s workloads from a clean checkout

**Tests.** `uv run pytest` with only `SCIA_TEST_DATABASE_URL` set (Postgres through a port-forward): 1340 passed, 4 skipped. `SCIA_TOKEN_SECRET=<throwaway> uv run python scripts/run_evals.py --known-fail`: "known-fail: all good". CI on #26 and #27 passes, after the fix below.

**Fix found by CI.** The CI step "Grader check" (`run_evals.py --known-fail`) failed on #26 and #27: it called the graders without the patient's record dates, which `cites_record` needs. `scripts/run_evals.py` now passes them (commit `139eaba` on `m4-followups`, merged into `phase-10-learn-docs`).

**Clean checkout.** `git clone --branch phase-10-learn-docs` into an empty folder, then from that folder, by [k8s/README.md](../../k8s/README.md):

1. `docker build -t scia:dev .` gave image `sha256:12aa99038a24…`.
2. `kubectl apply` of `k8s/infra/` and `k8s/{namespace,volumes,deployment,service,workers}.yaml`. Everything was "unchanged" except `statefulset.apps/postgres configured`: the live object had drifted from git outside the pod template. Same revision (`postgres-fd4bf5444`) before and after, and the Postgres pod did not restart.
3. `kubectl rollout restart` of `scia-web`, `scia-llm` and `scia-clinical`. All 5 pods Ready, all on `sha256:12aa99038a24…`.
4. `/ready` inside each web pod: `{"status":"ready"}` twice.
5. A nightly run through the restarted workers: `scripts/triage_run.py --cases 10 --tag p11a- --review-half --reminder 5 --escalate 10 --deadline 15`. 10 of 10 closed in 16 s: 2 by rule, 4 reviewed, 4 not reviewed. Result rows 10, notice rows 16, repeats 0. 16 model calls, all to the fake model.

Kept from earlier runs, not recreated: the four objects in the runbook's "Never in git" list (the runbook listed three; `scia-codec` was missing from the list and is now added), and the Postgres data.

**Environment variables**, as the manifests set them:

| Variable | Where | Value or source |
|---|---|---|
| `ANTHROPIC_API_KEY` | web, scia-llm | Secret `scia-secrets` (a placeholder in the dev cluster) |
| `SCIA_TOKEN_SECRET` | web | Secret `scia-secrets` |
| `SCIA_DATABASE_URL` | web, workers | Secret `scia-database` |
| `SCIA_CODEC_KEY` | web, workers | Secret `scia-codec` |
| `SCIA_TEMPORAL_ADDRESS` | web, workers | plain value in the manifest (the Temporal Service) |
| `SCIA_OTLP_ENDPOINT` | workers | plain value (the collector Service) |
| `SCIA_FAKE_MODEL` | web, workers | `on` |
| `SCIA_FAULTS` | workers | `0` |
| `SCIA_BUILD_ID` | scia-clinical | `v1` |
| `SCIA_LLM_MAX_CONCURRENT` | scia-llm | `5` |

On the laptop, a run also needs `SCIA_CODEC_KEY` and `SCIA_DATABASE_URL` read from the Secrets into the shell (never printed), with port-forwards to Temporal (7233) and Postgres (55432) in restart loops; `run_evals.py` needs `SCIA_TOKEN_SECRET`.

## 2. Link check

`uv run python scripts/check_links.py`: "checked 110 Markdown files: 0 broken links".

## 3. Secret and job-search scan

Over every tracked file (`git grep`), excluding `uv.lock`:

- Key patterns (`sk-ant-`, `sk-or-`, `AKIA`, private-key headers, `ghp_`, Slack and Google key shapes): no matches.
- Key-like assignments (`api_key`, `secret`, `password`, `token` set to a 24+ character string): no matches.
- Personal email addresses: no matches.
- `git log -p --all -S"sk-ant-"` for an added key in any commit: no matches.
- Tracked files that must stay out (`*.db`, `.env`, transcripts, `settings.local.json`, `usage.json`): none. The matches for "audit" are source, spec and test files.
- Job-search words (job search, application, recruiter, resume, cover letter, hiring, interview dates, LinkedIn profiles, demo dates): the only matches are the plan's own hygiene rule, "applied to" or "apply to" in code comments, and the intern's interview-questions page and its links. Nothing to remove.

## 4. PROGRESS.md

Lists every phase, its PR, and the open Developer decisions.
