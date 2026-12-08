# B3 paid runs: b3-paid-1, b3-paid-2, b3-paid-3

Made by `uv run prototypes/b3-rules-before-models/analyze_b3.py b3-paid-1 b3-paid-2 b3-paid-3` from the committed reports. Do not edit by hand.

Each cell: mean over the runs (min–max across runs; 95% Wilson interval, the widest of the runs; n cases per run). Flagged = Affirmative or Maybe. "traps" pools every other tag: cancer_remission, family_history, isolated_pvcs, minor_psych, multiple, negated, prediabetes, remote_pe, rule_out, three_comorbidities, two_comorbidities.

## Accuracy

| Group | (a) rule screen, then model | (b) model for every case |
|---|---|---|
| overall | 0.885 (0.865–0.905; CI 0.81–0.94; n 200) | 0.823 (0.805–0.845; CI 0.74–0.89; n 200) |
| rule_beats_sick | 1.000 (1.000–1.000; CI 0.82–1.00; n 18) | 0.648 (0.611–0.667; CI 0.39–0.84; n 18) |
| rule_clean | 1.000 (1.000–1.000; CI 0.82–1.00; n 18) | 0.630 (0.500–0.722; CI 0.29–0.88; n 18) |
| clean | 0.958 (0.958–0.958; CI 0.80–0.99; n 24) | 0.931 (0.875–0.958; CI 0.69–0.99; n 24) |
| single | 0.752 (0.744–0.769; CI 0.64–0.85; n 78) | 0.761 (0.731–0.795; CI 0.62–0.87; n 78) |
| traps | 0.957 (0.903–1.000; CI 0.80–1.00; n 62) | 0.968 (0.968–0.968; CI 0.89–0.99; n 62) |

## Sensitivity

| Group | (a) rule screen, then model | (b) model for every case |
|---|---|---|
| overall | 1.000 (1.000–1.000; CI 0.96–1.00; n 100) | 1.000 (1.000–1.000; CI 0.96–1.00; n 100) |
| rule_beats_sick | n/a | n/a |
| rule_clean | n/a | n/a |
| clean | n/a | n/a |
| single | 1.000 (1.000–1.000; CI 0.95–1.00; n 78) | 1.000 (1.000–1.000; CI 0.95–1.00; n 78) |
| traps | 1.000 (1.000–1.000; CI 0.85–1.00; n 22) | 1.000 (1.000–1.000; CI 0.85–1.00; n 22) |

## Specificity

| Group | (a) rule screen, then model | (b) model for every case |
|---|---|---|
| overall | 0.967 (0.940–0.990; CI 0.88–1.00; n 100) | 0.833 (0.820–0.850; CI 0.73–0.91; n 100) |
| rule_beats_sick | 1.000 (1.000–1.000; CI 0.82–1.00; n 18) | 0.648 (0.611–0.667; CI 0.39–0.84; n 18) |
| rule_clean | 1.000 (1.000–1.000; CI 0.82–1.00; n 18) | 0.630 (0.500–0.722; CI 0.29–0.88; n 18) |
| clean | 0.958 (0.958–0.958; CI 0.80–0.99; n 24) | 0.931 (0.875–0.958; CI 0.69–0.99; n 24) |
| single | n/a | n/a |
| traps | 0.942 (0.875–1.000; CI 0.74–1.00; n 40) | 0.950 (0.950–0.950; CI 0.83–0.99; n 40) |

Real spend, these runs: $0.2979.
