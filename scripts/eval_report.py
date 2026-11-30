# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Write the eval report page (module 12).

Usage:
    uv run python scripts/eval_report.py [--out reports/evals.html] [--diff RUN_A RUN_B]

Spec: docs/specs/eval-report.md, "The command line". Reads data/evals.db and the web app's
three logs (data/audit.db, data/router.db, data/transcript.db). No model calls, no API key,
no token secret.

Imports needed by the finished script are all here already.
"""

import argparse
import sys
from pathlib import Path

from scia.evals.report_data import list_runs
from scia.evals.report_page import build_page

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"  # tests point this at tmp_path; read it inside main, not at import
DEFAULT_OUT = ROOT / "reports" / "evals.html"


def parse_args(argv: list[str]) -> argparse.Namespace:
    """--out (Path, default DEFAULT_OUT) and --diff (two run ids, nargs=2)."""
    # 1a. argparse with the two options from the docstring.
    parser = argparse.ArgumentParser(description="Write the eval report page.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help="where to write the page (default: reports/evals.html)")
    parser.add_argument("--diff", nargs=2, metavar=("RUN_A", "RUN_B"),
                        help="compare these two eval runs instead of the two latest")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Return 0 after writing the page and printing its path; 1 on a problem (stderr)."""
    # 2a. args = parse_args(argv if argv is not None else sys.argv[1:]).
    args = parse_args(argv if argv is not None else sys.argv[1:])

    # 2b. results_db = DATA_DIR / "evals.db". If it is missing: print a message naming
    #     scripts/run_evals.py to stderr, return 1.
    results_db = DATA_DIR / "evals.db"
    if not results_db.exists():
        print("No data/evals.db yet. Run: uv run python scripts/run_evals.py", file=sys.stderr)
        return 1

    # 2c. Amendment 4: check the --diff ids first (unknown: message, return 1), then
    #     build_page(results_db, DATA_DIR / "audit.db", DATA_DIR / "router.db",
    #     DATA_DIR / "transcript.db", diff=...). Any other KeyError is a bug: not caught.
    diff = (args.diff[0], args.diff[1]) if args.diff else None
    if diff is not None and not set(diff) <= {run.id for run in list_runs(results_db)}:
        print("No eval run with that id in data/evals.db.", file=sys.stderr)
        return 1
    page = build_page(results_db, DATA_DIR / "audit.db", DATA_DIR / "router.db",
                      DATA_DIR / "transcript.db", diff=diff)

    # 2d. Make args.out's folder, write the page (utf-8), print the path, return 0.
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(page, encoding="utf-8")
    print(args.out)
    return 0

if __name__ == "__main__":
    sys.exit(main())
