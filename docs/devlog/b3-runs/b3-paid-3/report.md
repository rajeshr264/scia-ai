# B3 run b3-paid-3

- Command: `uv run prototypes/b3-rules-before-models/run_b3.py --run-id b3-paid-3 --real`
- Model: anthropic/claude-haiku-5-5 (real); seed 7; cases 200; started 2026-12-08T18:34:01Z; 202 s
- Real spend in this run: $0.0992
- Git commit `6a254ec33494c17c7b68cf6f751c0cee88060288` (dirty tree). Images: web `docker-pullable://scia@sha256:12aa99038a240cec30a2daf2d0f3fcd09efea7dad50b81808616b25e9a307375`; worker `docker-pullable://scia@sha256:12aa99038a240cec30a2daf2d0f3fcd09efea7dad50b81808616b25e9a307375`.

| Metric | (a) rule screen, then model | (b) model for every case |
|---|---|---|
| cases | 200 | 200 |
| model_calls | 328 | 400 |
| model_calls_per_100_cases | 164.0 | 200.0 |
| input_tokens | 118122 | 172526 |
| output_tokens | 52567 | 87706 |
| cost_usd | 0.038096 | 0.061106 |
| cost_per_case_usd | 0.00019 | 0.000306 |
| parse_failures | 11 | 23 |
| routes | {'model': 164, 'rule': 36} | {'model': 200} |
| labels | {'Maybe': 31, 'Negative': 94, 'Affirmative': 75} | {'Maybe': 42, 'Negative': 83, 'Affirmative': 75} |
| accuracy (overall) | 0.865 | 0.82 |
| sensitivity (overall) | 1.0 | 1.0 |
| specificity (overall) | 0.94 | 0.83 |

Per tag (accuracy / sensitivity / specificity; n/a: no case of that kind in the tag)

| Tag | n | (a) | (b) |
|---|---|---|---|
| cancer_remission | 5 | 0.80 / n/a / 0.80 | 1.00 / n/a / 1.00 |
| clean | 24 | 0.96 / n/a / 0.96 | 0.88 / n/a / 0.88 |
| family_history | 5 | 0.80 / n/a / 0.80 | 0.80 / n/a / 0.80 |
| isolated_pvcs | 5 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| minor_psych | 4 | 0.75 / n/a / 0.75 | 1.00 / n/a / 1.00 |
| multiple | 10 | 0.90 / 1.00 / n/a | 1.00 / 1.00 / n/a |
| negated | 6 | 0.83 / n/a / 0.83 | 1.00 / n/a / 1.00 |
| prediabetes | 2 | 1.00 / n/a / 1.00 | 0.50 / n/a / 0.50 |
| remote_pe | 3 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| rule_beats_sick | 18 | 1.00 / n/a / 1.00 | 0.61 / n/a / 0.61 |
| rule_clean | 18 | 1.00 / n/a / 1.00 | 0.72 / n/a / 0.72 |
| rule_out | 4 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| single | 78 | 0.74 / 1.00 / n/a | 0.76 / 1.00 / n/a |
| three_comorbidities | 12 | 1.00 / 1.00 / n/a | 1.00 / 1.00 / n/a |
| two_comorbidities | 6 | 0.83 / n/a / 0.83 | 1.00 / n/a / 1.00 |
