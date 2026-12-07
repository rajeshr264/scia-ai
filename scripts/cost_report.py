# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Cost report for one triage run: per case, per step, per run, retries, unlogged attempts.

    SCIA_DATABASE_URL=... uv run python scripts/cost_report.py --tag r6-

Spec: docs/specs/cost-tracking.md. Reads the router log (calls) and triage_cases for the
workflows whose IDs start with <tag>triage-. Exit 1 if a total does not add up."""

import argparse
import os
import sys

from scia.store.db import connect
from scia.triage.cost import cost_report, format_report


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tag", default="", help="workflow ID prefix of the run")
    p.add_argument("--top", type=int, default=5)
    args = p.parse_args()
    like = f"{args.tag}triage-%"
    with connect(os.environ["SCIA_DATABASE_URL"]) as conn:
        calls = conn.fetch_dicts(
            "SELECT request_id, cost_usd FROM calls WHERE request_id LIKE ?", (like,))
        cases = conn.fetch_dicts(
            "SELECT workflow_id, cost_usd, failed_step FROM triage_cases"
            " WHERE workflow_id LIKE ?", (like,))
    report = cost_report(calls, cases)
    print(format_report(report, args.top))
    return 0 if all(ok for _, ok in report.checks) else 1


if __name__ == "__main__":
    sys.exit(main())
