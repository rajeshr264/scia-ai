# B4 prototype: triage steps on the OpenAI Agents SDK with Temporal's integration

Bake-off B4 of the [durable workflows plan](../../docs/plans/durable-workflows.md). Memo: [b4-agent-framework](../../docs/decisions/memos/b4-agent-framework.md).

- `b4/workflow.py`: `AgentTriageWorkflow`. It runs the same steps as SCIA's triage up to the first notice. The two model calls are Agents SDK agents; the plugin runs each as a Temporal Activity (`invoke_model_activity`). SCIA's own activities do the rest.
- `b4/worker.py`: a worker with `OpenAIAgentsPlugin(model_provider=LitellmProvider())`. It keeps SCIA's payload codec, and a LiteLLM callback writes one router-log row per call that returned, with LiteLLM's cost.
- `run_b4.py`: starts the worker, starts the cases, optionally SIGKILLs the worker's process group while a model call runs, restarts it, then reads Temporal history, the router log, results and inbox.

Versions are pinned in [`requirements.txt`](requirements.txt): temporalio-openai-agents 2.0.0, openai-agents 0.24.0 with the `litellm` extra, litellm 1.110.2 (the versions run `b4c` used). Run b4c itself used unpinned `--with` flags that resolved to these versions.

Fake model only. Needs port-forwards to Temporal (7233) and Postgres (55432), plus `SCIA_DATABASE_URL` and `SCIA_CODEC_KEY`:

```sh
uv run --with-requirements prototypes/b4-agent-framework/requirements.txt \
  prototypes/b4-agent-framework/run_b4.py --run-id <new> --cases 10 --seed 7 --kill
```
