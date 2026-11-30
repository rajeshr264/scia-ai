# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The eval math: pass@1, pass^k, pass@k, and SCIA's ranges.

Terms and formulas: docs/specs/eval-runner.md, sections "Terms" and "Math".
n is the number of trials of one task, c how many passed, p = c / n.
pass@1, pass^k and pass@k come from Anthropic's "Demystifying evals for AI agents".
The Wilson range and the upper limit are SCIA's additions (PRD R13); the clustered
standard error comes from Hugging Face's agentic-evals post.

Imports needed by the finished module are all here already.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

Z_95 = 1.96


@dataclass(frozen=True)
class SuiteMetrics:
    """The numbers for one set of tasks. Each task counts once, however many trials it had."""

    tasks: int
    trials: int                 # all trials, errors left out
    passed: int
    pass_at_1: float            # mean of per-task p
    pass_hat_k: float           # mean of per-task C(c, k) / C(n, k) (amendment 5)
    pass_at_k: float            # mean of per-task 1 - C(n - c, k) / C(n, k)
    all_passed: int             # observed: tasks where every trial passed
    k: int                      # the k used: at most the smallest n (amendment 5)
    range: tuple[float, float]  # Wilson, over all trials
    se: float                   # standard error clustered by task


def _check_counts_and_k(passed: int, trials: int, k: int) -> None:
    """Raise ValueError unless trials >= 1, 0 <= passed <= trials and 1 <= k <= trials.

    Amendment 5 (docs/specs/eval-report.md): replaces _check_p_and_k.
    """
    # A1a. pass_at_1(passed, trials) already raises for bad trials or passed: call it and
    #      ignore what it returns.
    # A1b. ValueError if k < 1, or if k > trials (the counting formulas need k <= n).
    #      Same message style as pass_at_1: f"k must be between 1 and {trials}, got {k}".
    pass_at_1(passed, trials)
    if k < 1 or k > trials:
        raise ValueError(f"k must be between 1 and {trials}, got {k}")


def pass_at_1(passed: int, trials: int) -> float:
    """p = c / n. ValueError if trials < 1 or passed outside 0..trials."""
    if trials < 1:
        raise ValueError(f"trials must be at least 1, got {trials}")
    if passed < 0 or passed > trials:
        raise ValueError(f"passed must be between 0 and {trials}, got {passed}")
    return passed / trials

def pass_hat_k(passed: int, trials: int, k: int) -> float:
    """pass^k = C(c, k) / C(n, k): the chance that k trials picked from the n run all passed.

    ValueError if trials < 1, passed outside 0..trials, or k outside 1..trials.
    Amendment 5: counts from the trials (evals guide, section 9), not p ** k.
    """
    # A2a. _check_counts_and_k(passed, trials, k).
    # A2b. Return math.comb(passed, k) / math.comb(trials, k).
    #      math.comb(a, b) is 0 when b > a, so k > c gives 0: no way to pick k passes.
    _check_counts_and_k(passed, trials, k)
    return math.comb(passed, k) / math.comb(trials, k)

def pass_at_k(passed: int, trials: int, k: int) -> float:
    """pass@k = 1 - C(n - c, k) / C(n, k): the chance that at least one of k picked trials passed.

    ValueError as for pass_hat_k.
    """
    # A3a. _check_counts_and_k(passed, trials, k).
    # A3b. Return 1 - math.comb(trials - passed, k) / math.comb(trials, k).
    #      C(n - c, k) counts the picks made only of failures.
    _check_counts_and_k(passed, trials, k)
    return 1 - math.comb(trials - passed, k) / math.comb(trials, k)

def wilson_range(passed: int, trials: int) -> tuple[float, float]:
    """95% range for a pass rate (Wilson score). SCIA's addition (R13), not from the article."""
    p = pass_at_1(passed, trials) # It raises ValueError for bad counts.
    n = trials
    z = Z_95
    z2 = z * z
    denominator = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator
    #  max and min only trim tiny float overshoots below 0 or above 1.
    return (max(0.0, center - half), min(1.0, center + half))

def upper_limit(trials: int, confidence: float = 0.95) -> float:
    """When no trial failed: 1 - (1 - confidence) ** (1 / trials). SCIA's addition (R13)."""
    if trials < 1:
        raise ValueError(f"trials must be at least 1, got {trials}")
    return 1 - (1 - confidence) ** (1 / trials)

def clustered_se(p_values: Sequence[float]) -> float:
    """Standard error of the mean of per-task pass@1, clustered by task (Hugging Face).
    sqrt(sum((p - mean) ** 2) / (T - 1)) / sqrt(T). 0.0 for one task."""
    T = len(p_values)
    if T == 0:
        raise ValueError("clustered_se needs at least one task")
    if T == 1:
        return 0.0
    mean = sum(p_values) / T
    variance = sum((p - mean) ** 2 for p in p_values) / (T - 1)
    return math.sqrt(variance) / math.sqrt(T)


def suite_metrics(counts: Sequence[tuple[int, int]], k: int) -> SuiteMetrics:
    """counts: one (passed, trials) per task. Each task counts once, however many trials it had."""
    if not counts:
        raise ValueError("suite_metrics needs at least one task")
    ps = [pass_at_1(c, n) for c, n in counts] # This also checks every count.
    total_passed = sum(c for c, _ in counts)
    total_trials = sum(n for _, n in counts)
    all_passed = sum(1 for c, n in counts if c == n)
    tasks = len(counts)
    # A4a. k_used = the smaller of k and the smallest n in counts (amendment 5, open
    #      point 5: an errored trial can leave a task with fewer than k trials).
    # A4b. In the two lines below, average pass_hat_k(c, n, k_used) and
    #      pass_at_k(c, n, k_used) over the (c, n) in counts, not over ps.
    # A4c. And k=k_used, so the caller sees the k actually used.
    k_used = min(k, min(n for _, n in counts))
    return SuiteMetrics(
        tasks=tasks,
        trials=total_trials,
        passed=total_passed,
        pass_at_1=sum(ps) / tasks,
        pass_hat_k=sum(pass_hat_k(c, n, k_used) for c, n in counts) / tasks,
        pass_at_k=sum(pass_at_k(c, n, k_used) for c, n in counts) / tasks,
        all_passed=all_passed,
        k=k_used,
        range=wilson_range(total_passed, total_trials),
        se=clustered_se(ps),
    )
