# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Time questions through SCIA's HTTP API, then read where the time went (E6).

Spec: docs/specs/containerize-e6-timing.md. Hints: 1a-1c http_post, 2a-2f ask_many,
3a-3b _seconds, 4a-4d read_timing, 5a-5c summarize, 6a-6f main.

Two commands:

    uv run python scripts/timing_run.py ask --url http://localhost:8000 --staff s03 \\
        --patient <id> --question "..." --runs 5 --expect 124 --expect 79 > asked.jsonl
    kubectl exec -i -n scia deploy/scia-web -- \\
        /app/.venv/bin/python scripts/timing_run.py report < asked.jsonl

`ask` needs no key: it talks to SCIA, and SCIA holds the key. It never prints the token
or the answer. `report` reads only counts, times and cost: never the transcript's input
or output columns, which hold patient text.
"""

import argparse
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from scia.data.loader import open_readonly

ROOT = Path(__file__).resolve().parent.parent
HTTP_TIMEOUT = 300  # seconds to wait for one answer; far above any turn seen so far
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"  # how scia/transcript/store.py writes step times
SUMMARY_TIMES = ("wall_seconds", "model_seconds", "tool_seconds", "server_seconds")
SUMMARY_COUNTS = ("model_calls", "tool_calls")


@dataclass(frozen=True)
class Asked:
    """One question as the client saw it. No answer text and no token, by design."""

    request_id: str  # "" if the answer had none
    wall_seconds: float  # one POST /api/ask, measured on the client
    status: int  # HTTP status
    expected_found: bool  # every --expect text is in the answer, ignoring case


@dataclass(frozen=True)
class TurnTiming:
    """Where one question's time and money went, from router.db and transcript.db."""

    request_id: str
    model_calls: int
    model_seconds: float  # sum of router.db seconds
    slowest_model_call: float
    tool_calls: int
    tool_seconds: float  # sum of ended_at - started_at for tool_call steps
    input_tokens: int
    output_tokens: int
    cost_usd: float


def http_post(url: str, body: dict, headers: dict) -> tuple[int, dict]:
    """POST body as JSON; return the status and the JSON reply ({} if there is none)."""
    # 1a. data = json.dumps(body).encode("utf-8"). Make a urllib.request.Request with
    #     url, data, method="POST", and headers {"Content-Type": "application/json"}
    #     plus the headers given ({"Content-Type": ..., **headers}).
    # 1b. with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
    #     return response.status, json.loads(response.read()).
    # 1c. except urllib.error.HTTPError as error: return error.code, {}.
    #     urlopen raises for 4xx and 5xx; the caller only needs the code.
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, {}


def ask_many(
    base_url: str,
    staff_id: str,
    patient_id: str,
    question: str,
    runs: int,
    expect: Sequence[str] = (),
    post: Callable[[str, dict, dict], tuple[int, dict]] = http_post,
    clock: Callable[[], float] = time.perf_counter,
) -> list[Asked]:
    """Log in once, then ask the question runs times, one at a time (rules 1 to 6)."""
    # 2a. Rule 1: status, reply = post(f"{base_url}/api/login", {"staff_id": staff_id}, {}).
    # 2b. Rule 3: if status != 200, raise RuntimeError naming staff_id and the status.
    #     Never put the reply or the token in the message.
    # 2c. headers = {"Authorization": f"Bearer {reply['token']}"};
    #     body = {"patient_id": patient_id, "question": question}.
    # 2d. Rule 2: for each run: start = clock(); status, reply = post(.../api/ask, ...);
    #     wall = clock() - start. Read the clock only here, never around the login.
    # 2e. Rule 5: answer = str(reply.get("answer", "")).lower(). found is True only if
    #     status == 200 and every text in expect, lowered, is in answer. Append
    #     Asked(str(reply.get("request_id", "")), wall, status, found). The answer goes
    #     no further than this line.
    # 2f. Rule 4: if status != 200, break after appending. Return the list.
    status, reply = post(f"{base_url}/api/login", {"staff_id": staff_id}, {})
    if status != 200:
        raise RuntimeError(f"Login as {staff_id} failed with HTTP {status}")
    headers = {"Authorization": f"Bearer {reply['token']}"}
    body = {"patient_id": patient_id, "question": question}
    asked: list[Asked] = []
    for _ in range(runs):
        start = clock()
        status, reply = post(f"{base_url}/api/ask", body, headers)
        wall = clock() - start
        answer = str(reply.get("answer", "")).lower()
        found = status == 200 and all(text.lower() in answer for text in expect)
        asked.append(Asked(str(reply.get("request_id", "")), wall, status, found))
        if status != 200:
            break
    return asked


def _seconds(started_at: str, ended_at: str) -> float:
    """Seconds between two step times written in TIME_FORMAT."""
    # 3a. Parse both with datetime.strptime(text, TIME_FORMAT).
    # 3b. Return (end - start).total_seconds().
    start = datetime.strptime(started_at, TIME_FORMAT)
    end = datetime.strptime(ended_at, TIME_FORMAT)
    return (end - start).total_seconds()


def read_timing(router_db: Path, transcript_db: Path, request_id: str) -> TurnTiming:
    """Model and tool time, tokens and cost for one request (rules 7 to 9)."""
    # 4a. Rule 9: with closing(open_readonly(router_db)) as conn: SELECT seconds,
    #     input_tokens, output_tokens, cost_usd FROM calls WHERE request_id = ?.
    #     Rule 7: every row counts, ok or error, so no WHERE on status.
    # 4b. Rule 8: with closing(open_readonly(transcript_db)) as conn: SELECT started_at,
    #     ended_at FROM steps WHERE request_id = ? AND kind = 'tool_call'.
    #     Name the two columns: never SELECT *, never input or output.
    # 4c. Build TurnTiming: model_calls = number of call rows; sums of seconds, tokens
    #     and cost; slowest_model_call = max(..., default=0.0); tool_calls = number of
    #     tool rows; tool_seconds = sum of _seconds(start, end).
    # 4d. An unknown request_id gives empty lists, so every field is 0. No special case.
    with closing(open_readonly(router_db)) as conn:
        calls = conn.execute(
            "SELECT seconds, input_tokens, output_tokens, cost_usd FROM calls "
            "WHERE request_id = ?",
            (request_id,),
        ).fetchall()
    with closing(open_readonly(transcript_db)) as conn:
        tools = conn.execute(
            "SELECT started_at, ended_at FROM steps "
            "WHERE request_id = ? AND kind = 'tool_call'",
            (request_id,),
        ).fetchall()
    return TurnTiming(
        request_id=request_id,
        model_calls=len(calls),
        model_seconds=sum(seconds for seconds, _, _, _ in calls),
        slowest_model_call=max((seconds for seconds, _, _, _ in calls), default=0.0),
        tool_calls=len(tools),
        tool_seconds=sum(_seconds(start, end) for start, end in tools),
        input_tokens=sum(tokens for _, tokens, _, _ in calls),
        output_tokens=sum(tokens for _, _, tokens, _ in calls),
        cost_usd=sum(cost for _, _, _, cost in calls),
    )


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Min, median and max per time and count, the slowest call and the cost (rule 10)."""
    # 5a. A small helper inside: spread(name) returns {"min": ..., "median": ...,
    #     "max": ...} of row[name] over rows. statistics.median does the median.
    # 5b. summary = {"questions": len(rows)}, then summary[name] = spread(name) for
    #     each name in SUMMARY_TIMES + SUMMARY_COUNTS.
    # 5c. summary["slowest_model_call"] = the max over rows; summary["cost_usd"] = the
    #     sum over rows. Return summary.
    def spread(name: str) -> dict[str, float]:
        values = [row[name] for row in rows]
        return {"min": min(values), "median": statistics.median(values), "max": max(values)}

    summary: dict[str, Any] = {"questions": len(rows)}
    for name in SUMMARY_TIMES + SUMMARY_COUNTS:
        summary[name] = spread(name)
    summary["slowest_model_call"] = max(row["slowest_model_call"] for row in rows)
    summary["cost_usd"] = sum(row["cost_usd"] for row in rows)
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    """The ask and report commands. Returns 0."""
    # 6a. parser = argparse.ArgumentParser(...); commands = parser.add_subparsers(
    #     dest="command", required=True).
    #     "ask": --url, --staff, --patient, --question (all required), --runs (type=int,
    #     required), --expect (action="append", default=[]).
    #     "report": --router-db and --transcript-db, both type=Path, optional.
    #     args = parser.parse_args(argv).
    # 6b. ask: call ask_many(args.url, args.staff, args.patient, args.question, args.runs,
    #     expect=args.expect, post=http_post). Pass post=http_post here, by name: the
    #     test swaps the module's http_post for a fake, and a default argument would
    #     keep the real one.
    # 6c. ask: print(json.dumps(asdict(asked))) for each one. Return 0.
    # 6d. report: data_dir = Path(os.environ.get("SCIA_DATA_DIR") or ROOT / "data").
    #     router_db = args.router_db or data_dir / "router.db"; the same for transcript.db.
    # 6e. report: for each non-empty line of sys.stdin: asked = json.loads(line);
    #     row = asdict(read_timing(router_db, transcript_db, asked["request_id"]));
    #     row["wall_seconds"] = asked["wall_seconds"]; row["server_seconds"] =
    #     wall - model_seconds - tool_seconds. Print json.dumps(row); keep row in a list.
    # 6f. report: if there were rows, print json.dumps({"summary": summarize(rows)}).
    #     Return 0.
    parser = argparse.ArgumentParser(description="Time questions through SCIA (spec E6).")
    commands = parser.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("ask", help="ask one question several times")
    ask.add_argument("--url", required=True)
    ask.add_argument("--staff", required=True)
    ask.add_argument("--patient", required=True)
    ask.add_argument("--question", required=True)
    ask.add_argument("--runs", type=int, required=True)
    ask.add_argument("--expect", action="append", default=[])
    report = commands.add_parser("report", help="read the ask lines on stdin")
    report.add_argument("--router-db", type=Path)
    report.add_argument("--transcript-db", type=Path)
    args = parser.parse_args(argv)

    if args.command == "ask":
        asked_list = ask_many(
            args.url, args.staff, args.patient, args.question, args.runs,
            expect=args.expect, post=http_post,
        )
        for asked in asked_list:
            print(json.dumps(asdict(asked)))
        return 0

    data_dir = Path(os.environ.get("SCIA_DATA_DIR") or ROOT / "data")
    router_db = args.router_db or data_dir / "router.db"
    transcript_db = args.transcript_db or data_dir / "transcript.db"
    rows: list[dict[str, Any]] = []
    for line in sys.stdin:
        if not line.strip():
            continue
        asked_line = json.loads(line)
        row = asdict(read_timing(router_db, transcript_db, asked_line["request_id"]))
        row["wall_seconds"] = asked_line["wall_seconds"]
        row["server_seconds"] = row["wall_seconds"] - row["model_seconds"] - row["tool_seconds"]
        print(json.dumps(row))
        rows.append(row)
    if rows:
        print(json.dumps({"summary": summarize(rows)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
