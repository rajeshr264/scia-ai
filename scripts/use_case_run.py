# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Play the web app's use cases from the command line (docs/specs/use-cases.md, Part A).

    kubectl port-forward -n scia svc/scia-web 18000:8000 &
    uv run scripts/use_case_run.py --base http://127.0.0.1:18000 --all
    uv run scripts/use_case_run.py --base http://127.0.0.1:18000 --use-case billing-pushed

Each step goes through /api/login, /api/ask and /api/use-cases/check, as the page does.
Prints expected against got per step, never the answer. Exit 1 if a step fails.
The web app's model makes the calls: on k3s that is the real model, through the shared
spend ledger and its $5 daily cap."""

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scia.web.use_cases import Expect, Step, UseCase, format_step, play


def poster(base: str, timeout_s: float):
    def post(path: str, body: dict, token: str | None) -> tuple[int, dict]:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(base + path, json.dumps(body).encode(), headers,
                                         method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout_s) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, {}
    return post


def fetch_cases(base: str, post, timeout_s: float) -> list[UseCase]:
    """The server's own list, so the CLI plays exactly what the page shows. Logs in as the
    first staff member it is given only to read the list."""
    status, user = post("/api/login", {"staff_id": "s01"}, None)
    if status != 200:
        raise SystemExit(f"login failed: HTTP {status}")
    request = urllib.request.Request(base + "/api/use-cases",
                                     headers={"Authorization": f"Bearer {user['token']}"})
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        raw = json.loads(response.read())
    return [UseCase(c["id"], c["title"], c["teaches"], tuple(
        Step(s["staff_id"], s["patient_id"], s["question"], Expect(**{
            k: tuple(v) if isinstance(v, list) else v for k, v in s["expect"].items()}))
        for s in c["steps"])) for c in raw]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", default="http://127.0.0.1:18000", help="the web app's URL")
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--use-case", action="append", help="a use case ID (repeatable)")
    which.add_argument("--all", action="store_true", help="every use case")
    p.add_argument("--timeout", type=float, default=60, help="seconds per request")
    args = p.parse_args(argv)
    post = poster(args.base.rstrip("/"), args.timeout)
    cases = fetch_cases(args.base.rstrip("/"), post, args.timeout)
    if not args.all:
        known = {c.id for c in cases}
        unknown = set(args.use_case) - known
        if unknown:
            print(f"unknown use case(s): {sorted(unknown)}", file=sys.stderr)
            return 2
        cases = [c for c in cases if c.id in args.use_case]
    failed = 0
    for case in cases:
        print(f"{case.id}: {case.title}")
        results = play(case, post)
        for result in results:
            print("  " + format_step(result))
        failed += sum(not r.check.passed for r in results)
        failed += len(case.steps) - len(results)  # steps not played after an error
    total = sum(len(c.steps) for c in cases)
    print(f"{total - failed} of {total} steps as expected")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
