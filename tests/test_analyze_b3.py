"""B3 paid-run analysis: groups, counts and the Wilson interval."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "analyze_b3", ROOT / "prototypes" / "b3-rules-before-models" / "analyze_b3.py")
analyze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze)


def test_named_tags_stand_alone_and_the_rest_pool_as_traps():
    assert analyze.group_of("rule_beats_sick") == "rule_beats_sick"
    assert analyze.group_of("single") == "single"
    assert analyze.group_of("negated") == "traps"
    assert analyze.group_of("multiple") == "traps"


def test_counts_use_flagged_for_sensitivity_and_specificity():
    pairs = [("Affirmative", "Maybe"), ("Maybe", "Negative"), ("Negative", "Negative"),
             ("Negative", "Affirmative")]
    assert analyze.counts(pairs) == {"accuracy": (1, 4), "sensitivity": (1, 2),
                                     "specificity": (1, 2)}


def test_wilson_matches_known_values():
    low, high = analyze.wilson(10, 10)
    assert round(low, 3) == 0.722 and high == 1.0
    assert analyze.wilson(0, 0) is None


def test_cell_reports_mean_spread_and_widest_interval():
    runs = [{"accuracy": (9, 10)}, {"accuracy": (10, 10)}]
    assert analyze.cell(runs, "accuracy") == "0.950 (0.900–1.000; CI 0.60–1.00; n 10)"
    assert analyze.cell([{"sensitivity": (0, 0)}], "sensitivity") == "n/a"
