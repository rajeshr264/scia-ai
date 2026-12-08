# B3 run b3-fake-1

- Command: `uv run prototypes/b3-rules-before-models/run_b3.py --run-id b3-fake-1`
- Model: anthropic/claude-haiku-5-5 (fake); seed 7; cases 200; started 2026-12-08T16:14:50Z; 15 s
- Real spend in this run: $0.0000

| Metric | (a) rule screen, then model | (b) model for every case |
|---|---|---|
| cases | 200 | 200 |
| model_calls | 328 | 400 |
| model_calls_per_100_cases | 164.0 | 200.0 |
| input_tokens | 72994 | 108901 |
| output_tokens | 5193 | 6347 |
| cost_usd | 0.009896 | 0.014064 |
| cost_per_case_usd | 4.9e-05 | 7e-05 |
| parse_failures | 0 | 0 |
| routes | {'model': 164, 'rule': 36} | {'model': 200} |
| labels | {'Maybe': 10, 'Negative': 172, 'Affirmative': 18} | {'Maybe': 10, 'Negative': 167, 'Affirmative': 23} |

Fake model: labels come from a keyword table, so accuracy is not reported.

## Paid-run estimate

From fake run b3-fake-1: 728 calls, 181895 input tokens for 200 cases; bundled LiteLLM price $0.10 / $0.50 per million (in / out); output at max_tokens 1024.
Worst case $0.3909; floor $0.024; budget $2.5: 200 cases fit.
