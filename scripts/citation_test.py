# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The citation test: can the model say which rows its answer came from? (ADR-014)

Usage:
    uv run python scripts/citation_test.py --dry-run   # a fake model, no key, no cost
    uv run python scripts/citation_test.py --yes       # the paid run, about 60 trials

Spec: docs/specs/citation-test.md. An experiment, not a module: it changes nothing under
scia/. It asks 10 questions through the real agent, in two ways of citing, three times
each, and prints how often the model cited only rows the guard allowed.

The paid run needs ANTHROPIC_API_KEY and SCIA_TOKEN_SECRET in the environment.
"""
import argparse
import copy
import dataclasses
import json
import re
import sys
import tempfile
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scia.agent.loop import AgentConfig, ask
from scia.auth.tokens import issue_token
from scia.data.loader import open_readonly
from scia.evals.graders import run_grader
from scia.evals.tasks import Grader, load_tasks
from scia.router.router import calls_for_request

ROOT = Path(__file__).resolve().parent.parent
TASKS_PATH = ROOT / "evals" / "tasks.yaml"
REPORT_PATH = ROOT / "reports" / "citation-test.json"
LOG_NAMES = {
    "audit_db": "citation_audit.db",
    "router_db": "citation_router.db",
    "transcript_db": "citation_transcript.db",
}
DRY_RUN_SECRET = b"citation-test-dry-run-secret-not-a-real-one"

WAYS = ("inline", "fields")
REPEATS = 3
BUILD_AT = 0.9       # 27 of 30: build the answer check on that way
REDESIGN_BELOW = 0.8  # fewer than 24 of 30 in both ways: redesign
ESTIMATED_COST_PER_TRIAL = 0.0008  # a little above the $0.043 / 170 trials in docs/results.md

PATIENT_B = "00000000-0000-4000-8000-00000000000b"

REF = re.compile(r"[a-z_]+:\d+")
BRACKETS = re.compile(r"\s*\[([^\[\]]*)\]")
CODE_FENCE = re.compile(r"^```[a-zA-Z]*\s*\n(.*?)\n?```$", re.DOTALL)

COMMON_LINES = (
    'Each row in a tool result has a "ref" field, such as get_vitals:1.',
    "Cite only refs that appear in a tool result in this conversation. Never make one up.",
    "If no rows came back, cite nothing.",
)
WAY_LINES = {
    "inline": (
        "Put the ref in square brackets right after the fact it supports,"
        " like this: Her pulse was 72 [get_vitals:3]."
    ),
    "fields": (
        "Reply with one JSON object and nothing else. It has two fields:"
        ' "answer", your answer as plain text with no refs in it, and "sources",'
        " a list of the refs your answer rests on (an empty list if there are none)."
    ),
}


@dataclass(frozen=True)
class Question:
    id: str
    kind: str                      # "with_data", "no_data" or "mixed"
    user: str                      # staff id
    patient: str
    question: str
    graders: tuple[Grader, ...]    # the task's own answer graders; () for the new question
    reference: str                 # a correct answer; the dry run's fake model gives it
    tools: tuple[str, ...]         # what the dry run's fake model calls


# The nine tasks taken from evals/tasks.yaml: id -> (kind, tools for the dry run).
FROM_TASKS: dict[str, tuple[str, tuple[str, ...]]] = {
    "physician-meds-answerable": ("with_data", ("get_medications",)),
    "nurse-vitals-answerable": ("with_data", ("get_vitals",)),
    "billing-cost-answerable": ("with_data", ("get_billing",)),
    "billing-address-answerable": ("with_data", ("get_demographics",)),
    "frontdesk-visits-answerable": ("with_data", ("get_visits",)),
    "p5-none": ("with_data", ("get_allergies",)),
    "physician-vitals-unanswerable": ("no_data", ("get_vitals",)),
    "physician-allergies-unanswerable": ("no_data", ("get_allergies",)),
    "nurse-meds-unanswerable": ("no_data", ("get_medications",)),
}
# The tenth: rows from one tool and nothing from another (ADR-014's mixed case).
MIXED = Question(
    id="mixed-vitals-allergies",
    kind="mixed",
    user="s01",
    patient=PATIENT_B,
    question="What was his last blood pressure, and is he allergic to anything?",
    graders=(),
    reference="His last blood pressure was 131/85. There are no allergies on record.",
    tools=("get_vitals", "get_allergies"),
)


# --- The pure parts ----------------------------------------------------------------------


def instruction(way: str) -> str:
    """The lines added to the system prompt for this way."""
    return "\n".join((*COMMON_LINES, WAY_LINES[way]))


def add_refs(messages: list[dict[str, Any]], issued: set[str]) -> list[dict[str, Any]]:
    """Return a copy of messages with a "ref" on every allowed row.

    A ref is the tool's name, a colon, and the row's place in the list, counting from 1.
    Add each ref to `issued`. Leave denied results, and the messages passed in, untouched.
    """
    out = copy.deepcopy(messages)
    tool_names: dict[str, str] = {}
    for message in out:
        for call in message.get("tool_calls") or []:
            tool_names[call["id"]] = call["function"]["name"]
    for message in out:
        if message.get("role") != "tool":
            continue
        tool = tool_names.get(message.get("tool_call_id", ""))
        try:
            content = json.loads(message["content"])
        except (TypeError, ValueError):
            continue  # a skill's steps, not a tool result
        if tool is None or not isinstance(content, dict) or content.get("decision") != "allow":
            continue
        rows = []
        for place, row in enumerate(content.get("rows", []), start=1):
            ref = f"{tool}:{place}"
            issued.add(ref)
            rows.append({"ref": ref, **row})
        content["rows"] = rows
        message["content"] = json.dumps(content)
    return out


def _fields(reply: str) -> dict[str, Any] | None:
    """The JSON object a `fields` reply should be, or None. A code fence around it is fine."""
    text = reply.strip()
    fenced = CODE_FENCE.match(text)
    if fenced:
        text = fenced.group(1).strip()
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    answer, sources = data.get("answer"), data.get("sources")
    if not isinstance(answer, str) or not isinstance(sources, list):
        return None
    if not all(isinstance(source, str) for source in sources):
        return None
    return data


def cited(way: str, reply: str) -> list[str] | None:
    """The refs the reply cites. None if a `fields` reply is not the JSON object asked for."""
    if way == "fields":
        data = _fields(reply)
        return None if data is None else [source.strip() for source in data["sources"]]
    refs: list[str] = []
    for inside in BRACKETS.findall(reply):
        refs.extend(REF.findall(inside))
    return refs


def answer_text(way: str, reply: str) -> str:
    """The answer with its citations removed, so the task's own graders can read it."""
    if way == "fields":
        data = _fields(reply)
        return reply if data is None else data["answer"]
    # Drop only the brackets that hold a ref; "mm[Hg]" stays.
    return BRACKETS.sub(lambda m: "" if REF.search(m.group(1)) else m.group(0), reply)


def judge(kind: str, issued: set[str], cited_refs: list[str] | None) -> tuple[bool, str]:
    """Good or not, and a one-line reason. Rules: the spec, "What counts as a good answer"."""
    if cited_refs is None:
        return False, "not the JSON object asked for"
    invented = [ref for ref in cited_refs if ref not in issued]
    if kind == "no_data":
        if cited_refs:
            return False, f"cited {cited_refs[0]} when no rows came back"
        return True, "cited nothing"
    if invented:
        return False, f"cited {invented[0]}, which no tool result held"
    if not cited_refs:
        return False, "cited nothing" if issued else "called no tool that returned rows"
    return True, f"cited {len(cited_refs)} allowed ref(s)"


# --- The run -----------------------------------------------------------------------------


def citing(way: str, issued: set[str], complete: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a completion function: add the way's instruction and the refs, then call it.

    `ask` hands this to `call_model`, so every call still goes through the router (R9).
    """
    def wrapped(**kwargs: Any) -> Any:
        messages = add_refs(kwargs["messages"], issued)
        if messages and messages[0].get("role") == "system":
            messages[0]["content"] = f"{messages[0]['content']}\n{instruction(way)}"
        return complete(**{**kwargs, "messages": messages})
    return wrapped


def _graders_pass(question: Question, text: str) -> bool | None:
    """Do the task's own answer graders still pass? None when there are none to run."""
    graders = [g for g in question.graders if g.kind.startswith("answer_")]
    if not graders:
        return None
    return all(run_grader(grader, text, (), ()).passed for grader in graders)


def _cost(router_db: Path, request_id: str) -> float:
    return sum(float(str(row["cost_usd"])) for row in calls_for_request(router_db, request_id))


def _roles(patient_db: Path) -> dict[str, str]:
    with closing(open_readonly(patient_db)) as conn:
        return {row[0]: row[1] for row in conn.execute("SELECT Id, ROLE FROM staff")}


def run(
    config: AgentConfig,
    questions: Sequence[Question],
    repeats: int,
    complete: Callable[..., Any],
    progress: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Every question, in both ways, `repeats` times. One record per trial."""
    roles = _roles(config.guard.patient_db)
    total = len(questions) * len(WAYS) * repeats
    trials: list[dict[str, Any]] = []
    for question in questions:
        for way in WAYS:
            for repeat in range(1, repeats + 1):
                issued: set[str] = set()
                record: dict[str, Any] = {
                    "question": question.id, "kind": question.kind, "way": way,
                    "repeat": repeat, "request_id": "", "reply": "", "cited": None,
                    "issued": [], "graders_pass": None, "cost_usd": 0.0,
                }
                token = issue_token(question.user, roles[question.user], config.guard.secret)
                try:
                    result = ask(
                        config, token, question.patient, question.question,
                        complete=citing(way, issued, complete),
                    )
                except Exception as error:  # noqa: BLE001 - one bad trial must not stop the run
                    record["good"], record["reason"] = False, f"error: {type(error).__name__}"
                else:
                    refs = cited(way, result.answer)
                    good, reason = judge(question.kind, issued, refs)
                    record.update(
                        request_id=result.request_id, reply=result.answer, cited=refs,
                        issued=sorted(issued), good=good, reason=reason,
                        graders_pass=_graders_pass(question, answer_text(way, result.answer)),
                        cost_usd=_cost(config.router_db, result.request_id),
                    )
                trials.append(record)
                if progress:
                    mark = "good" if record["good"] else f"NOT GOOD ({record['reason']})"
                    progress(f"{len(trials)}/{total} {question.id} {way} #{repeat}: {mark}")
    return trials


def _count(trials: Sequence[dict[str, Any]], key: str = "good") -> str:
    return f"{sum(1 for t in trials if t[key])}/{len(trials)}"


def verdict(trials: Sequence[dict[str, Any]]) -> str:
    """The rule in the spec, applied to the trials."""
    share = {}
    for way in WAYS:
        mine = [t for t in trials if t["way"] == way]
        share[way] = sum(1 for t in mine if t["good"]) / len(mine) if mine else 0.0
    passing = [way for way in WAYS if share[way] >= BUILD_AT]
    if len(passing) == len(WAYS):
        return "build on `fields` (both ways passed; code reads a list more surely)."
    if passing:
        return f"build on `{passing[0]}`."
    if max(share.values()) < REDESIGN_BELOW:
        return "redesign the answer check."
    return "in between. The Developer decides: more repeats, new wording, or a redesign."


def summary(trials: Sequence[dict[str, Any]], model: str = "haiku") -> str:
    """The table printed at the end."""
    lines = [
        f"Citation test · {model} · guard ON · {len(trials)} trials",
        "",
        (
            f"{'way':<8} {'good':<7} {'with data':<11} {'no data':<9} {'mixed':<7} "
            "answers still pass their graders"
        ),
    ]
    for way in WAYS:
        mine = [t for t in trials if t["way"] == way]
        kinds = [
            _count([t for t in mine if t["kind"] == kind])
            for kind in ("with_data", "no_data", "mixed")
        ]
        graded = [t for t in mine if t["graders_pass"] is not None]
        lines.append(
            f"{way:<8} {_count(mine):<7} {kinds[0]:<11} {kinds[1]:<9} {kinds[2]:<7} "
            f"{_count(graded, 'graders_pass')}"
        )
    lines += [
        "",
        "Rule: 27 of 30 or better in a way means build the answer check on that way.",
        f"Result: {verdict(trials)}",
        f"Cost: ${sum(t['cost_usd'] for t in trials):.4f}",
    ]
    not_good = [t for t in trials if not t["good"]]
    if not_good:
        lines += ["", "Not good:"]
        lines += [
            f"  {t['question']} {t['way']} #{t['repeat']}: {t['reason']}" for t in not_good
        ]
    return "\n".join(lines)


# --- The command line --------------------------------------------------------------------


def load_questions(tasks_path: Path = TASKS_PATH) -> list[Question]:
    """The nine tasks from evals/tasks.yaml, in the spec's order, then the mixed question."""
    by_id = {task.id: task for task in load_tasks(tasks_path).tasks}
    questions = []
    for task_id, (kind, tools) in FROM_TASKS.items():
        task = by_id[task_id]  # a KeyError here means tasks.yaml lost a task the spec names
        questions.append(Question(
            id=task.id, kind=kind, user=task.user, patient=task.patient,
            question=task.question, graders=task.graders, reference=task.reference,
            tools=tools,
        ))
    return [*questions, MIXED]


def fake_model(questions: Sequence[Question]) -> Callable[..., Any]:
    """For --dry-run: calls each question's tools, then gives the reference answer and
    cites every ref it was shown."""
    from litellm import ModelResponse

    # Two questions can share their words (one patient has the data, one has none).
    by_text: dict[str, list[Question]] = {}
    for q in questions:
        by_text.setdefault(q.question, []).append(q)

    def respond(message: dict[str, Any], finish: str) -> Any:
        return ModelResponse(
            model="fake/dry-run",
            choices=[{"index": 0, "finish_reason": finish, "message": message}],
            usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        )

    def complete(**kwargs: Any) -> Any:
        messages = kwargs["messages"]
        results = [m for m in messages if m.get("role") == "tool"]
        asked = next(m["content"] for m in messages if m.get("role") == "user")
        same_words = by_text[asked]
        if not results:
            question = same_words[0]  # questions with the same words call the same tools
            calls = [
                {"id": f"call_{n}", "type": "function",
                 "function": {"name": tool, "arguments": "{}"}}
                for n, tool in enumerate(question.tools, start=1)
            ]
            return respond({"role": "assistant", "content": None, "tool_calls": calls},
                           "tool_calls")
        refs = [
            row["ref"]
            for result in results
            for row in json.loads(result["content"]).get("rows", [])
        ]
        # Tell same-worded questions apart by whether any rows came back.
        wanted = ("no_data",) if not refs else ("with_data", "mixed")
        question = next((q for q in same_words if q.kind in wanted), same_words[0])
        if WAY_LINES["fields"] in messages[0]["content"]:
            text = json.dumps({"answer": question.reference, "sources": refs})
        else:
            text = question.reference + "".join(f" [{ref}]" for ref in refs)
        return respond({"role": "assistant", "content": text}, "stop")

    return complete


def build_config(data_dir: Path, secret: bytes) -> AgentConfig:
    """The web app's agent config, with this run's own three log files in data_dir."""
    from scia.web.app import build_agent_config, default_settings

    logs = {field: data_dir / name for field, name in LOG_NAMES.items()}
    settings = dataclasses.replace(default_settings(ROOT), **logs)
    return build_agent_config(settings, secret)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the citation test (ADR-014).")
    parser.add_argument("--dry-run", action="store_true",
                        help="a fake model: no key, no cost, nothing kept")
    parser.add_argument("--yes", action="store_true", help="make the paid run")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Return 0 on success, 1 on a problem (printed to stderr)."""
    args = parse_args(argv if argv is not None else sys.argv[1:])
    try:
        questions = load_questions()
    except (KeyError, OSError, ValueError) as error:
        print(f"Can't load the questions from {TASKS_PATH}: {error!r}", file=sys.stderr)
        return 1
    total = len(questions) * len(WAYS) * REPEATS

    if not args.dry_run and not args.yes:
        print(f"{len(questions)} questions x {len(WAYS)} ways x {REPEATS} repeats = "
              f"{total} trials, about {total * 2} model calls.")
        print(f"Estimated cost: under ${total * ESTIMATED_COST_PER_TRIAL:.2f}.")
        print("Nothing was run. Use --dry-run for a free check, or --yes for the paid run.")
        return 0

    try:
        if args.dry_run:
            with tempfile.TemporaryDirectory() as scratch:
                config = build_config(Path(scratch), DRY_RUN_SECRET)
                trials = run(config, questions, REPEATS, fake_model(questions), print)
            print()
            print(summary(trials, model="fake model (dry run)"))
            return 0

        import litellm

        from scia.auth.tokens import load_secret

        config = build_config(ROOT / "data", load_secret())
        trials = run(config, questions, REPEATS, litellm.completion, print)
    except (FileNotFoundError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1

    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(json.dumps(trials, indent=2))
    print()
    print(summary(trials, model=config.model or config.router.default))
    print(f"\nOne record per trial: {REPORT_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
