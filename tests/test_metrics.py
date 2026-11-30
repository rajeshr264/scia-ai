# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/evals/metrics.py. Spec: docs/specs/eval-runner.md (tests 1 to 5).

pass^k and pass@k count from the trials: docs/specs/eval-report.md, amendment 5 (fix 4),
and docs/evals-guide.md, section 9.
"""

import pytest

from scia.evals.metrics import (
    SuiteMetrics,
    clustered_se,
    pass_at_1,
    pass_at_k,
    pass_hat_k,
    suite_metrics,
    upper_limit,
    wilson_range,
)

# --- 1. pass^k and pass@k by counting (amendment 5) ------------------------------------


def test_pass_hat_k_counts_instead_of_the_articles_plug_in():
    # The article's plug-in: 0.75 ** 3 = 0.42. Counting, 3 of 4 trials at k = 3:
    # C(3, 3) / C(4, 3) = 1 / 4.
    assert pass_hat_k(3, 4, 3) == pytest.approx(0.25)


def test_pass_hat_k_at_9_of_10():
    # physician-allergies-unanswerable in run 4092af68: C(9, 3) / C(10, 3) = 84 / 120.
    assert pass_hat_k(9, 10, 3) == pytest.approx(0.7)
    # At k = n the formula asks "did all 10 pass?" One didn't.
    assert pass_hat_k(9, 10, 10) == 0.0


def test_pass_hat_k_matches_the_guides_table():
    # docs/evals-guide.md, section 9: 18 of 20 passed.
    assert pass_hat_k(18, 20, 5) == pytest.approx(0.553, abs=0.001)
    assert pass_hat_k(18, 20, 10) == pytest.approx(0.237, abs=0.001)


def test_pass_at_k_by_counting():
    # 1 - C(1, 3) / C(10, 3) = 1 - 0: three picks from 9 of 10 always hold a pass.
    assert pass_at_k(9, 10, 3) == 1.0
    # 1 - C(9, 2) / C(10, 2) = 1 - 36 / 45.
    assert pass_at_k(1, 10, 2) == pytest.approx(0.2)


def test_pass_at_1_is_passes_over_trials():
    assert pass_at_1(9, 10) == pytest.approx(0.9)
    assert pass_at_1(0, 4) == 0.0
    assert pass_at_1(4, 4) == 1.0


def test_pass_hat_k_falls_and_pass_at_k_rises_with_k():
    assert pass_hat_k(15, 20, 10) < pass_hat_k(15, 20, 3) < pass_hat_k(15, 20, 1)
    assert pass_at_k(5, 20, 10) > pass_at_k(5, 20, 3) > pass_at_k(5, 20, 1)


# --- 2. k = 1, and the ends -------------------------------------------------------------


@pytest.mark.parametrize(("passed", "trials"), [(0, 10), (3, 10), (3, 4), (10, 10)])
def test_at_k_1_both_equal_p(passed, trials):
    assert pass_hat_k(passed, trials, 1) == pytest.approx(passed / trials)
    assert pass_at_k(passed, trials, 1) == pytest.approx(passed / trials)


@pytest.mark.parametrize("k", [1, 5, 10])
def test_all_passed_and_none_passed(k):
    assert pass_hat_k(10, 10, k) == 1.0
    assert pass_at_k(10, 10, k) == 1.0
    assert pass_hat_k(0, 10, k) == 0.0
    assert pass_at_k(0, 10, k) == 0.0


# --- 3. The worked example in the spec's Math section ---------------------------------


def test_worked_example_suite():
    metrics = suite_metrics([(9, 10), (10, 10)], k=10)
    assert isinstance(metrics, SuiteMetrics)
    assert metrics.tasks == 2
    assert metrics.trials == 20
    assert metrics.passed == 19
    assert metrics.k == 10
    assert metrics.pass_at_1 == pytest.approx(0.95)
    # Counting (amendment 5): C(9, 10) / C(10, 10) = 0 and 1, so (0 + 1) / 2.
    # The plug-in gave (0.9 ** 10 + 1) / 2 = 0.674.
    assert metrics.pass_hat_k == pytest.approx(0.5)
    assert metrics.pass_at_k == 1.0
    assert metrics.all_passed == 1
    low, high = metrics.range
    assert low == pytest.approx(0.764, abs=0.001)
    assert high == pytest.approx(0.991, abs=0.001)
    assert metrics.se == pytest.approx(0.05)


def test_suite_metrics_from_a_real_run():
    # 091102a2 (gpt-oss-20b), access unanswerable: 3, 4, 8, 7 and 10 of 10.
    # pass^3 = (1 + 4 + 56 + 35 + 120) / 120 / 5.
    metrics = suite_metrics([(3, 10), (4, 10), (8, 10), (7, 10), (10, 10)], k=3)
    assert metrics.pass_hat_k == pytest.approx(0.360)
    assert metrics.pass_at_k == pytest.approx(0.907, abs=0.001)


def test_suite_metrics_uses_the_smallest_n_when_k_is_larger():
    # Amendment 5, open point 5: an errored trial leaves a task with 9 trials, below k = 10.
    metrics = suite_metrics([(9, 9), (10, 10)], k=10)
    assert metrics.k == 9
    assert metrics.pass_hat_k == pytest.approx(1.0)


def test_each_task_counts_once_however_many_trials():
    # One task at 1.0 with 2 trials, one at 0.0 with 18: the mean of task rates is 0.5,
    # not 2/20 = 0.1.
    metrics = suite_metrics([(2, 2), (0, 18)], k=2)
    assert metrics.pass_at_1 == pytest.approx(0.5)
    assert metrics.trials == 20
    assert metrics.passed == 2


def test_clustered_se_of_one_task_is_zero():
    assert clustered_se([0.7]) == 0.0


def test_clustered_se_when_every_task_passes_is_zero():
    assert clustered_se([1.0, 1.0, 1.0]) == 0.0


def test_clustered_se_formula():
    # mean 0.5; deviations -0.5, 0, +0.5; sample variance 0.25; SE = sqrt(0.25) / sqrt(3)
    assert clustered_se([0.0, 0.5, 1.0]) == pytest.approx(0.5 / 3**0.5)


# --- 4. Upper limit and Wilson range ---------------------------------------------------


@pytest.mark.parametrize(
    ("trials", "expected"), [(10, 0.259), (20, 0.139), (50, 0.058), (60, 0.049)],
)
def test_upper_limit_table(trials, expected):
    assert upper_limit(trials) == pytest.approx(expected, abs=0.001)


def test_upper_limit_other_confidence():
    assert upper_limit(50, confidence=0.99) == pytest.approx(1 - 0.01 ** (1 / 50))


def test_wilson_all_pass():
    low, high = wilson_range(50, 50)
    assert low == pytest.approx(0.929, abs=0.001)
    assert high == pytest.approx(1.0)


def test_wilson_none_pass_starts_at_zero():
    low, high = wilson_range(0, 10)
    assert low == pytest.approx(0.0, abs=1e-12)
    assert high == pytest.approx(0.278, abs=0.001)


def test_wilson_half_is_symmetric():
    low, high = wilson_range(5, 10)
    assert low + high == pytest.approx(1.0)
    assert low == pytest.approx(0.237, abs=0.001)


def test_wilson_stays_inside_zero_and_one():
    for passed in range(11):
        low, high = wilson_range(passed, 10)
        assert 0.0 <= low <= passed / 10 <= high <= 1.0


# --- 5. Bad input ---------------------------------------------------------------------


@pytest.mark.parametrize(("passed", "trials"), [(0, 0), (1, 0), (-1, 5), (6, 5)])
def test_pass_at_1_rejects_bad_counts(passed, trials):
    with pytest.raises(ValueError):
        pass_at_1(passed, trials)


@pytest.mark.parametrize(("passed", "trials"), [(0, 0), (-1, 5), (6, 5)])
def test_wilson_rejects_bad_counts(passed, trials):
    with pytest.raises(ValueError):
        wilson_range(passed, trials)


@pytest.mark.parametrize(
    ("passed", "trials", "k"),
    [(0, 0, 1), (-1, 10, 3), (11, 10, 3), (5, 10, 0), (5, 10, -1), (9, 9, 10)],
)
def test_pass_hat_k_and_pass_at_k_reject_bad_input(passed, trials, k):
    with pytest.raises(ValueError):
        pass_hat_k(passed, trials, k)
    with pytest.raises(ValueError):
        pass_at_k(passed, trials, k)


def test_upper_limit_rejects_zero_trials():
    with pytest.raises(ValueError):
        upper_limit(0)


def test_clustered_se_rejects_no_tasks():
    with pytest.raises(ValueError):
        clustered_se([])


def test_suite_metrics_rejects_no_tasks_and_bad_counts():
    with pytest.raises(ValueError):
        suite_metrics([], k=10)
    with pytest.raises(ValueError):
        suite_metrics([(3, 2)], k=10)
