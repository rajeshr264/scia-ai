# B3 run b3-paid-2

- Command: `uv run prototypes/b3-rules-before-models/run_b3.py --run-id b3-paid-2 --real`
- Model: anthropic/claude-haiku-5-5 (real); seed 7; cases 200; started 2026-12-08T18:30:34Z; 205 s
- Real spend in this run: $0.1003
- Git commit `6a254ec33494c17c7b68cf6f751c0cee88060288` (dirty tree). Images: web `docker-pullable://scia@sha256:12aa99038a240cec30a2daf2d0f3fcd09efea7dad50b81808616b25e9a307375`; worker `docker-pullable://scia@sha256:12aa99038a240cec30a2daf2d0f3fcd09efea7dad50b81808616b25e9a307375`.

| Metric | (a) rule screen, then model | (b) model for every case |
|---|---|---|
| cases | 200 | 200 |
| model_calls | 328 | 400 |
| model_calls_per_100_cases | 164.0 | 200.0 |
| input_tokens | 117885 | 172504 |
| output_tokens | 53903 | 88534 |
| cost_usd | 0.03874 | 0.061517 |
| cost_per_case_usd | 0.000194 | 0.000308 |
| parse_failures | 2 | 21 |
| routes | {'model': 164, 'rule': 36} | {'model': 200} |
| labels | {'Maybe': 25, 'Negative': 99, 'Affirmative': 76} | {'Maybe': 41, 'Negative': 85, 'Affirmative': 74} |
| accuracy (overall) | 0.905 | 0.845 |
| sensitivity (overall) | 1.0 | 1.0 |
| specificity (overall) | 0.99 | 0.85 |

Per tag (accuracy / sensitivity / specificity; n/a: no case of that kind in the tag)

| Tag | n | (a) | (b) |
|---|---|---|---|
| cancer_remission | 5 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| clean | 24 | 0.96 / n/a / 0.96 | 0.96 / n/a / 0.96 |
| family_history | 5 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| isolated_pvcs | 5 | 1.00 / n/a / 1.00 | 0.80 / n/a / 0.80 |
| minor_psych | 4 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| multiple | 10 | 1.00 / 1.00 / n/a | 1.00 / 1.00 / n/a |
| negated | 6 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| prediabetes | 2 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| remote_pe | 3 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| rule_beats_sick | 18 | 1.00 / n/a / 1.00 | 0.67 / n/a / 0.67 |
| rule_clean | 18 | 1.00 / n/a / 1.00 | 0.67 / n/a / 0.67 |
| rule_out | 4 | 1.00 / n/a / 1.00 | 1.00 / n/a / 1.00 |
| single | 78 | 0.77 / 1.00 / n/a | 0.80 / 1.00 / n/a |
| three_comorbidities | 12 | 1.00 / 1.00 / n/a | 1.00 / 1.00 / n/a |
| two_comorbidities | 6 | 1.00 / n/a / 1.00 | 0.83 / n/a / 0.83 |
