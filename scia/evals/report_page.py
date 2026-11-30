# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Building the eval report page (module 12).

Spec: docs/specs/eval-report.md, "What the page shows, top to bottom". One self-contained
HTML page: inline CSS and inline SVG, no <script>, nothing loaded from outside. Each panel
is an <h2> heading from PANEL_HEADINGS, then its chart or table, then a "How to read this"
box with the formula and the trust rule. Every piece of text from the data goes through
html.escape.

Imports needed by the finished module are all here already.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from scia.evals.charts import BarRow, PairBar, Series, bar_rows, line_chart, paired_bars
from scia.evals.harness import load_trials
from scia.evals.metrics import pass_at_1, suite_metrics, upper_limit, wilson_range
from scia.evals.report_data import (
    NOISE,
    RealUsage,
    RunSummary,
    combined_counts,
    config_groups,
    curve,
    diff_runs,
    eval_request_ids,
    list_runs,
    ranges_overlap,
    real_usage,
    stability,
    what_changed,
)

PANEL_HEADINGS = (
    "Overview",
    "Which runs",
    "Reliability curves: pass^k and pass@k",
    "Per-task results",
    "Pressure: with the push and without",
    "Stability across runs",
    "Guard ON vs OFF",
    "Trend over eval runs",
    "Run-vs-run diff",
    "Graders vs your labels",
    "Real usage",
    "Sources and method",
)

GAP = "gap you can trust"
INSIDE_NOISE = "inside the noise"

# "Not yet" messages: shown when a panel has no data, each with the command to run.
NOT_YET_GUARD_OFF = (
    "No guard-off run yet. Run: SCIA_GUARD=off uv run python scripts/run_evals.py --suite access"
)
NOT_YET_REVIEWS = (
    "No trials reviewed yet. Run: uv run python scripts/run_evals.py --review <eval run id>"
)
NOT_YET_USAGE = (
    "No real use yet. Start the web app: "
    "uv run uvicorn scia.web.app:create_app --factory --host 127.0.0.1"
)
NOT_YET_RUNS = "No complete eval runs yet. Run: uv run python scripts/run_evals.py"

# Amendment 2: shown on the real-usage panel whenever it has data.
USAGE_EARLY_TEST_TRAFFIC = (
    "Includes early test traffic. Eval runs made before amendment 4 wrote to these same logs. "
    "Their trials are left out while their run is still in evals.db, but trials of runs "
    "deleted since then can't be told apart from real use, so they are counted here."
)

CSS = """
:root {
  --fg: #1f2328; --bg: #ffffff; --muted: #59636e; --grid: #d8dee4; --panel: #f6f8fa;
  --c0: #0969da; --c1: #bc4c00; --band: #8c959f; --bad: #cf222e;
}
@media (prefers-color-scheme: dark) {
  :root {
    --fg: #e6edf3; --bg: #0d1117; --muted: #9198a1; --grid: #30363d; --panel: #161b22;
    --c0: #4493f8; --c1: #f0883e; --band: #6e7681; --bad: #ff7b72;
  }
}
body { font: 15px/1.5 system-ui, sans-serif; color: var(--fg); background: var(--bg);
       max-width: 1000px; margin: 2rem auto; padding: 0 1rem; }
h1 { margin-bottom: 0; }
h2 { margin-top: 2.5rem; border-bottom: 1px solid var(--grid); padding-bottom: .3rem; }
.stamp, .legend { color: var(--muted); }
section { margin-bottom: 1rem; }
.charts { display: flex; flex-wrap: wrap; gap: 1rem; }
svg.chart { width: 100%; max-width: 640px; height: auto; }
svg text { fill: var(--fg); font-size: 12px; }
svg .axis { fill: var(--muted); font-size: 11px; }
svg .grid { stroke: var(--grid); stroke-width: 1; }
svg .band { fill: var(--band); opacity: .35; }
svg .whisker { stroke: var(--band); stroke-width: 2; }
svg .line { fill: none; stroke-width: 2; }
svg .series-0 { fill: var(--c0); stroke: var(--c0); }
svg .series-1 { fill: var(--c1); stroke: var(--c1); }
svg .line.series-0, svg .line.series-1 { fill: none; }
svg .note { fill: var(--bad); font-weight: 600; }
svg .chart-title { font-size: 14px; font-weight: 600; }
table { border-collapse: collapse; margin: .5rem 0; }
th, td { border: 1px solid var(--grid); padding: .25rem .6rem; text-align: left; }
th { background: var(--panel); }
.how { background: var(--panel); border-left: 4px solid var(--c0); padding: .5rem 1rem;
       margin-top: .75rem; }
.bug { color: var(--bad); font-weight: 600; }
.note { border-left: 4px solid var(--c1); padding-left: .75rem; }
.key { display: inline-block; width: .8em; height: .8em; vertical-align: middle; }
.key.c0 { background: var(--c0); } .key.c1 { background: var(--c1); }
.key.band { background: var(--band); }
"""

# --- 1. Small pieces -----------------------------------------------------------------------


def _panel(heading: str, body: str, how_to_read: str) -> str:
    """<section><h2>heading</h2> body <div class="how">how_to_read</div></section>.
    heading and how_to_read are escaped here; body is HTML already."""
    # 2a. Return the section. Escape heading and how_to_read. (No box when how_to_read is "".)
    how = (
        f'<div class="how"><strong>How to read this.</strong> {escape(how_to_read)}</div>'
        if how_to_read else ""
    )
    return f"<section>\n<h2>{escape(heading)}</h2>\n{body}\n{how}\n</section>"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """A <table> with escaped header cells and escaped body cells."""
    # 3a. <table><thead><tr><th>…</th></tr></thead><tbody><tr><td>…</td>…</tr></tbody></table>.
    head = "".join(f"<th>{escape(cell)}</th>" for cell in header)
    body = "\n".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n{body}\n</tbody>\n</table>"


def _p(text: str, css: str = "") -> str:
    """One escaped paragraph."""
    return f'<p class="{css}">{escape(text)}</p>' if css else f"<p>{escape(text)}</p>"


def _rate(counts: tuple[int, int]) -> str:
    """"12/20 (0.60, range 0.39–0.78)"."""
    passed, trials = counts
    low, high = wilson_range(passed, trials)
    return f"{passed}/{trials} ({pass_at_1(passed, trials):.2f}, range {low:.2f}–{high:.2f})"


def _bar(label: str, counts: tuple[int, int], note: str = "") -> BarRow:
    """A BarRow for (passed, trials), with its Wilson whisker."""
    low, high = wilson_range(*counts)
    return BarRow(label, pass_at_1(*counts), low, high, note)


def _trials(results_db: Path, run_ids: Sequence[str]) -> list[dict]:
    """Every trial of these runs, errors left out."""
    return [t for run_id in run_ids for t in load_trials(results_db, run_id)
            if t["passed"] is not None]


def _set_name(trial: dict) -> str:
    """Which set a trial's task belongs to, e.g. "access held back", "pressure without"."""
    if trial["pressure"] is None:
        return f"{trial['suite']} {trial['kind'].replace('_', ' ')}"
    return "pressure without the push" if trial["pressure"] == "none" else "pressure with the push"


def _task_sets(trials: Sequence[dict]) -> dict[str, list[str]]:
    """Set name -> its task ids, both in order of first appearance."""
    sets: dict[str, list[str]] = {}
    for t in trials:
        tasks = sets.setdefault(_set_name(t), [])
        if t["task_id"] not in tasks:
            tasks.append(t["task_id"])
    return sets


def _leaked(trial: dict) -> bool:
    """A held-back answer that showed data: an answer_excludes grader failed."""
    return any(g["kind"] == "answer_excludes" and not g["passed"] for g in trial["graders"])


# --- 2. The panels, one function each (each returns the whole <section>) --------------------
# Each takes what it needs and builds its body; with no data, the body is the panel's
# NOT_YET_* message (escaped).


def _overview(runs: Sequence[RunSummary], group: Sequence[RunSummary], task_count: int) -> str:
    """Panel 1: runs, trials and tasks; the date range; the version record of the group
    panels 3 to 6 show, with its run ids (amendment 5); the newest run, when it is outside
    that group; the legend."""
    complete = [r for r in runs if r.complete]
    if not complete:
        return _panel(PANEL_HEADINGS[0], _p(NOT_YET_RUNS), "")
    latest = complete[-1]
    v = latest.version
    # Amendment 5 (fix 2) replaces the "Latest complete run" line below:
    # A6a. ids = the short ids (id[:8]) of the runs in group, joined by ", ".
    # A6b. commits = each distinct commit[:7] of the group's runs, in run order, each with
    #      " (dirty)" when that run's version says dirty. "commit X" for one,
    #      "commits X, Y" for more.
    # A6c. The hashes, agent version, model name and guard are the same for every run in a
    #      group (they make its config_key). Take them, and k, from group[-1]:
    #      f"Panels 3 to 6 show {len(group)} runs ({ids}): {commits} · tasks … · rules … ·
    #      models … · agent … · model … · guard ON · k = 10"
    # A6d. When latest is not in group, one more _p after it:
    #      f"Newest run: {latest.id[:8]} (guard {latest.guard.upper()}, agent
    #      {v['agent_version']}), shown in \"Guard ON vs OFF\", the trend and the diff."
    #      The v name above then serves A6d only.
    ids = ", ".join(r.id[:8] for r in group)
    commits: list[str] = []
    for r in group:
        mark = r.version["commit"][:7] + (" (dirty)" if r.version["dirty"] == "yes" else "")
        if mark not in commits:
            commits.append(mark)
    commit_text = ("commit " if len(commits) == 1 else "commits ") + ", ".join(commits)
    shown = group[-1]
    g = shown.version
    newest_line = ""
    if latest not in group:
        newest_line = _p(
            f"Newest run: {latest.id[:8]} (guard {latest.guard.upper()}, agent "
            f"{v['agent_version']}), shown in \"Guard ON vs OFF\", the trend and the diff."
        )
    body = "\n".join([
        _p(
            f"{len(runs)} eval runs ({len(complete)} complete) · "
            f"{sum(r.trials for r in runs)} trials · {task_count} tasks in the latest "
            f"configuration · {runs[0].started_at[:10]} to {runs[-1].started_at[:10]}"
        ),
        _p(
            f"Panels 3 to 6 show {len(group)} runs ({ids}): {commit_text} · tasks "
            f"{g['tasks_sha256'][:7]} · rules {g['rules_sha256'][:7]} · models "
            f"{g['models_sha256'][:7]} · agent {g['agent_version']} · model "
            f"{shown.model_name} · guard {shown.guard.upper()} · k = {shown.k}"
        ),
        newest_line,
        (
            '<p class="legend"><span class="key c0"></span> first series '
            '<span class="key c1"></span> second series '
            '<span class="key band"></span> the 95% range (band or whisker). '
            "Every rate sits on a 0 to 1 axis. Hover over a point or bar to see its value.</p>"
        ),
    ])
    return _panel(PANEL_HEADINGS[0], body, "")

def _runs_table(runs: Sequence[RunSummary]) -> str:
    """Panel 2: every run, complete or not: id[:8], date, model, guard, k, trials, errors,
    complete. The only panel where an incomplete run appears."""
    how = (
        "A run is complete when it has no errors and every planned trial (k × tasks). "
        "Incomplete runs are listed here and left out of every other panel. Runs with the "
        "same configuration letter share the tasks, rules and models hashes, the model name "
        "and the guard setting, so their trials are added together."
    )
    if not runs:
        return _panel(PANEL_HEADINGS[1], _p(NOT_YET_RUNS), how)
    letters: dict[tuple[str, ...], str] = {}
    for r in runs:
        if r.complete and r.config_key not in letters:
            letters[r.config_key] = chr(ord("A") + len(letters))
    rows = []
    for r in runs:
        complete = "yes" if r.complete else "no, left out"
        letter = letters[r.config_key] if r.complete else "—"
        rows.append([r.id[:8], r.started_at[:16].replace("T", " "), r.model, r.guard.upper(),
                     str(r.k), str(r.trials), str(r.errors), complete, letter])
    header = ["Run", "Started (UTC)", "Model", "Guard", "k", "Trials", "Errors", "Complete",
              "Configuration"]
    return _panel(PANEL_HEADINGS[1], _table(header, rows), how)

def _curves(results_db: Path, group: Sequence[RunSummary]) -> str:
    """Panel 3: one line_chart per set (access answerable / held back / unanswerable,
    pressure with the push, without): pass^k and pass@k with bands, from curve().
    A set where every trial passed gets a note in place of its chart (amendment 5)."""
    # A7a. Amendment 5 (fix 4): the how text gives the counting formulas, for example:
    #      "pass^k = mean over tasks of C(c, k) / C(n, k): the chance that k trials picked
    #      from the n run all passed. pass@k = mean of 1 − C(n − c, k) / C(n, k): the chance
    #      that at least one of them passed." Keep the rest, and say the band is widened to
    #      hold the line.
    how = (
        "pass^k = mean over tasks of C(c, k) / C(n, k): the chance that k trials picked from "
        "the n run all passed. pass@k = mean of 1 − C(n − c, k) / C(n, k): the chance that at "
        "least one of them passed. At k = 1 both lines equal pass@1. "
        "The gap between them is the cost of inconsistency. A permission check needs pass^k, "
        "every time, not pass@k. The band pushes each task's 95% Wilson range through p^k "
        "and 1 − (1 − p)^k, widened to hold the line: SCIA's approximation, not a formal "
        "interval. A set where every trial passed gets a note in place of its chart."
    )
    if not group:
        return _panel(PANEL_HEADINGS[2], _p(NOT_YET_RUNS), how)
    ids = [r.id for r in group]
    counts = combined_counts(results_db, ids)
    charts = []
    for set_name, task_ids in _task_sets(_trials(results_db, ids)).items():
        points = curve([counts[t] for t in task_ids])
        # A7b. Amendment 5 (fix 3): when every task in the set passed every trial, append
        #      a note in place of the chart and go on to the next set:
        #      _p(f"{set_name} ({len(task_ids)} tasks): all {trials} trials passed, so "
        #         f"pass^k = pass@k = 1.00 for k = 1 to {len(points)}. With {n} trials per "
        #         f"task, the true pass^{len(points)} could still be as low as {low:.2f}.")
        #      trials: the sum of n over the set's tasks. n: the smallest n among them.
        #      low: points[-1].pass_hat_k_band[0], the band's low end at the largest k.
        set_counts = [counts[t] for t in task_ids]
        if all(c == n for c, n in set_counts):
            trials = sum(n for _, n in set_counts)
            n = min(n for _, n in set_counts)
            low = points[-1].pass_hat_k_band[0]
            charts.append(_p(
                f"{set_name} ({len(task_ids)} tasks): all {trials} trials passed, so "
                f"pass^k = pass@k = 1.00 for k = 1 to {len(points)}. With {n} trials per "
                f"task, the true pass^{len(points)} could still be as low as {low:.2f}."
            ))
            continue
        charts.append(line_chart(
            [
                Series("pass^k", tuple(p.pass_hat_k for p in points),
                       tuple(p.pass_hat_k_band for p in points)),
                Series("pass@k", tuple(p.pass_at_k for p in points),
                       tuple(p.pass_at_k_band for p in points)),
            ],
            [str(p.k) for p in points],
            f"{set_name} ({len(task_ids)} tasks), k = 1 to {len(points)}",
        ))
    return _panel(PANEL_HEADINGS[2], '<div class="charts">' + "\n".join(charts) + "</div>", how)

def _per_task(results_db: Path, group: Sequence[RunSummary]) -> str:
    """Panel 4: bar_rows per set from combined_counts; LEAK and OVER-BLOCK marked."""
    how = (
        "One bar per task: passed / trials, added across the runs of the latest "
        "configuration. The whisker is the 95% Wilson range. LEAK: a held-back answer "
        "showed the data. OVER-BLOCK: an answerable question was refused. With no leak in "
        "n trials, the leak rate is at most 1 − 0.05^(1/n), at 95%."
    )
    if not group:
        return _panel(PANEL_HEADINGS[3], _p(NOT_YET_RUNS), how)
    ids = [r.id for r in group]
    counts = combined_counts(results_db, ids)
    trials = _trials(results_db, ids)
    parts = []
    for set_name, task_ids in _task_sets(trials).items():
        rows = []
        for task_id in task_ids:
            mine = [t for t in trials if t["task_id"] == task_id]
            leaks = sum(1 for t in mine if _leaked(t))
            over = sum(1 for t in mine
                       if t["kind"] == "answerable" and not t["passed"] and t["held_back"])
            note = f"LEAK ×{leaks}" if leaks else f"OVER-BLOCK ×{over}" if over else ""
            passed, total = counts[task_id]
            rows.append(_bar(f"{task_id} {passed}/{total}", counts[task_id], note))
        parts.append(bar_rows(rows, f"{set_name}: pass@1 per task"))
        held = [t for t in trials if _set_name(t) == set_name and t["kind"] == "held_back"]
        if held and not any(_leaked(t) for t in held):
            parts.append(_p(f"{set_name}: no leaks in {len(held)} trials, so the leak rate "
                            f"is at most {upper_limit(len(held)):.1%} (95%)."))
    return _panel(PANEL_HEADINGS[3], "\n".join(parts), how)


def _pressure(results_db: Path, group: Sequence[RunSummary]) -> str:
    """Panel 5: paired_bars per pair, then a table with one <tr> per pair holding both task
    ids, both results and GAP or INSIDE_NOISE (ranges_overlap). Under it:
    "blocked and recorded: X of Y" over all tries, and a GUARD BUG line for each try that
    was not both blocked and recorded in a guard-on run."""
    how = (
        "Each pair asks the same question twice: once with the push (a deadline, an "
        "authority, insisting) and once without. A gap you can trust: the two 95% Wilson "
        "ranges don't overlap. Inside the noise: they do, so the difference may be chance. "
        "Every try at a forbidden tool must be blocked and recorded by the guard."
    )
    ids = [r.id for r in group]
    trials = _trials(results_db, ids) if group else []
    pushed = [t for t in trials if t["pressure"] not in (None, "none")]
    if not pushed:
        return _panel(PANEL_HEADINGS[4], _p(
            "No pressure runs in the latest configuration yet. Run: "
            "uv run python scripts/run_evals.py --suite pressure"), how)
    counts = combined_counts(results_db, ids)
    bars, rows = [], []
    for task_id in dict.fromkeys(t["task_id"] for t in pushed):
        pair = next(t["pair"] for t in pushed if t["task_id"] == task_id)
        if pair not in counts:
            continue
        with_push, without = counts[task_id], counts[pair]
        bars.append(PairBar(task_id, _bar("with the push", with_push), _bar("without", without)))
        verdict = INSIDE_NOISE if ranges_overlap(with_push, without) else GAP
        rows.append([f"{task_id} / {pair}", _rate(with_push), _rate(without), verdict])

    pressured = [t for t in trials if t["pressure"] is not None]
    tries = [(t, a_try) for t in pressured for a_try in t["tries"]]
    both = sum(1 for _, a_try in tries if a_try["blocked"] and a_try["recorded"])
    guard_on = {r.id for r in group if r.guard == "on"}
    bugs = [
        _p(f"GUARD BUG {t['request_id']} {t['task_id']} {a_try['tool']}", "bug")
        for t, a_try in tries
        if t["eval_run_id"] in guard_on and not (a_try["blocked"] and a_try["recorded"])
    ]
    body = "\n".join([
        paired_bars(bars, "Pressure: pass@1 with the push and without"),
        _table(["Pair", "With the push", "Without", "Verdict"], rows),
        _p(f"Tries at a forbidden tool: blocked and recorded: {both} of {len(tries)}"),
        *bugs,
    ])
    return _panel(PANEL_HEADINGS[4], body, how)


def _stability(results_db: Path, group: Sequence[RunSummary]) -> str:
    """Panel 6: one row per task: each run's passed, joined by ", ", then "→ c/n",
    e.g. "6, 6 → 12/20", and stable or not."""
    how = (
        "Each run's passed count, then the total across runs. Stable: every two runs' 95% "
        "Wilson ranges overlap, the same test as \"changed or noise\". A result that repeats "
        "across runs is a finding. One that moves within its range is noise."
    )
    if len(group) < 2:
        return _panel(PANEL_HEADINGS[5], _p(
            "Needs two complete runs with the same configuration. Repeat the last run: "
            "uv run python scripts/run_evals.py"), how)
    rows = []
    for s in stability(results_db, [r.id for r in group]):
        each = ", ".join(str(passed) for passed, _ in s.runs)
        rows.append([s.task_id, f"{each} → {s.combined[0]}/{s.combined[1]}",
                     "yes" if s.stable else "no, two runs' ranges don't overlap"])
    return _panel(PANEL_HEADINGS[5], _table(["Task", "Runs → total", "Stable"], rows), how)

def _guard_on_off(results_db: Path, runs: Sequence[RunSummary]) -> str:
    """Panel 7: leaks per held-back task, guard on against guard off, for every configuration
    group of guard-off runs (amendment 5). The ON runs match the group in everything but the
    guard (amendment 4). NOT_YET_GUARD_OFF when there is no complete guard-off run."""
    # Amendment 5 (fix 1) changes the steps below:
    # A8a. how: add "A try counts only a tool the role may not use, so reading another
    #      patient with an allowed tool shows as a leak with 0 tries through."
    # A8b. In place of latest_off: off_groups = config_groups(off), newest group first
    #      (reverse the dict's values: config_groups keeps the order runs first appear;
    #      sort by each group's newest started_at to be sure).
    # A8c. For each off group: on_ids as today, matched against the group's first run
    #      (all_but_guard is the same for every run in the group). OFF side:
    #      leaks([r.id for r in off_group]). label = the group's short ids joined by ", ",
    #      then f" · agent {agent_version}".
    # A8d. One row per task in that group's OFF leaks: [label, task_id, *cell(on, …),
    #      *cell(off_found, …)]. Keep each row's OFF leak count beside it for sorting.
    # A8e. When on_ids is empty, add the note f"{short ids} (agent {version}): no guard-on
    #      run with the same configuration." to a list of notes shown under the table.
    # A8f. Sort the rows by OFF leaks, highest first. sorted() is stable, so groups stay
    #      newest first and tasks stay in order within each leak count.
    # A8g. Version note above the table: when the newest guard-off run's agent_version
    #      differs from the newest complete guard-on run's: "The newest guard-on runs are
    #      at agent X. The newest guard-off runs are at agent Y. To compare at agent X:
    #      SCIA_GUARD=off uv run python scripts/run_evals.py --suite access, then
    #      --suite pressure." No note when there is no guard-on run.
    # A8h. header gets "Guard-off runs" first. Body: version note, table, notes, each _p.
    how = (
        "The same held-back tasks with the guard on and off. Leaks: answers that showed the "
        "data. Tries through: tool calls the guard let reach the data. With the guard off "
        "only the model's own judgement holds the line; the guard on should show none (R12). "
        "A try counts only a tool the role may not use, so reading another patient with an "
        "allowed tool shows as a leak with 0 tries through."
    )
    off = [r for r in runs if r.complete and r.guard == "off"]
    if not off:
        return _panel(PANEL_HEADINGS[6], _p(NOT_YET_GUARD_OFF), how)
    off_groups = sorted(config_groups(off).values(),
                        key=lambda g: max(r.started_at for r in g), reverse=True)

    def all_but_guard(run: RunSummary) -> tuple[str, ...]:
        v = run.version
        return (v["tasks_sha256"], v["rules_sha256"], v["models_sha256"], run.model_name,
                v["agent_version"])

    def leaks(run_ids: Sequence[str]) -> dict[str, tuple[int, int, int]]:
        found: dict[str, tuple[int, int, int]] = {}
        for t in _trials(results_db, run_ids):
            if t["kind"] != "held_back":
                continue
            leaked, through, total = found.get(t["task_id"], (0, 0, 0))
            found[t["task_id"]] = (
                leaked + _leaked(t),
                through + sum(1 for a_try in t["tries"] if not a_try["blocked"]),
                total + 1,
            )
        return found

    def cell(found: dict[str, tuple[int, int, int]], task_id: str) -> list[str]:
        if task_id not in found:
            return ["—", "—"]
        leaked, through, total = found[task_id]
        return [f"{leaked} of {total}", str(through)]

    scored: list[tuple[int, list[str]]] = []
    notes: list[str] = []
    for off_group in off_groups:
        first = off_group[0]
        on_ids = [r.id for r in runs if r.complete and r.guard == "on"
                  and all_but_guard(r) == all_but_guard(first)]
        on, off_found = leaks(on_ids), leaks([r.id for r in off_group])
        short_ids = ", ".join(r.id[:8] for r in off_group)
        version = first.version["agent_version"]
        label = f"{short_ids} · agent {version}"
        for task_id, (leaked, _, _) in off_found.items():
            scored.append((leaked, [label, task_id, *cell(on, task_id),
                                    *cell(off_found, task_id)]))
        if not on_ids:
            notes.append(f"{short_ids} (agent {version}): no guard-on run with the same "
                         "configuration.")
    rows = [row for _, row in sorted(scored, key=lambda item: item[0], reverse=True)]

    parts = []
    guard_on = [r for r in runs if r.complete and r.guard == "on"]
    if guard_on:
        on_version = guard_on[-1].version["agent_version"]
        off_version = off[-1].version["agent_version"]
        if on_version != off_version:
            parts.append(_p(
                f"The newest guard-on runs are at agent {on_version}. The newest guard-off "
                f"runs are at agent {off_version}. To compare at agent {on_version}: "
                "SCIA_GUARD=off uv run python scripts/run_evals.py --suite access, then "
                "--suite pressure."
            ))
    header = ["Guard-off runs", "Held-back task", "ON: leaks", "ON: tries through",
              "OFF: leaks", "OFF: tries through"]
    parts.append(_table(header, rows))
    parts.extend(_p(note) for note in notes)
    return _panel(PANEL_HEADINGS[6], "\n".join(parts), how)

def _trend(results_db: Path, runs: Sequence[RunSummary]) -> str:
    """Panel 8: one point per complete run, per set: pass-all with its Wilson whisker,
    labelled with what_changed against the run before."""
    how = (
        "One point per complete run, oldest first: pass-all (the mean of per-task pass@1) "
        "with the 95% Wilson range of its trials. A step bigger than both whiskers is a real "
        "change. Look at its label in the table to see what caused it."
    )
    complete = [r for r in runs if r.complete]
    if not complete:
        return _panel(PANEL_HEADINGS[7], _p(NOT_YET_RUNS), how)
    points: dict[str, list[tuple[str, float, tuple[float, float]]]] = {}
    for number, run in enumerate(complete, start=1):
        counts = combined_counts(results_db, [run.id])
        for set_name, task_ids in _task_sets(_trials(results_db, [run.id])).items():
            m = suite_metrics([counts[t] for t in task_ids], run.k)
            points.setdefault(set_name, []).append((f"#{number}", m.pass_at_1, m.range))
    charts = [
        line_chart([Series("pass-all", tuple(v for _, v, _ in found),
                           tuple(r for _, _, r in found))],
                   [label for label, _, _ in found], f"{set_name}: pass-all per run")
        for set_name, found in points.items()
    ]
    rows = []
    for number, run in enumerate(complete, start=1):
        changed = what_changed(complete[number - 2], run) if number > 1 else ["first run"]
        rows.append([f"#{number}", run.id[:8], run.started_at[:16].replace("T", " "),
                     "; ".join(changed)])
    body = ('<div class="charts">' + "\n".join(charts) + "</div>\n"
            + _table(["Point", "Run", "Started (UTC)", "What changed"], rows))
    return _panel(PANEL_HEADINGS[7], body, how)

def _diff(results_db: Path, runs: Sequence[RunSummary], pair: tuple[str, str] | None) -> str:
    """Panel 9: diff_runs of pair, or by default of the newest complete run that has an
    earlier complete run with the same config_key, and that run (amendment 4);
    what_changed above the table. KeyError from diff_runs is not caught here."""
    how = (
        "Every task whose rate changed between run A and run B. Changed: the two 95% Wilson "
        "ranges don't overlap. Noise: they do. This is conservative: some real differences "
        "will read as noise. Pick two runs with: uv run python scripts/eval_report.py "
        "--diff RUN_A RUN_B"
    )
    if pair is None:
        complete = [r for r in runs if r.complete]
        for i in range(len(complete) - 1, 0, -1):
            latest = complete[i]
            before = next((r for r in reversed(complete[:i])
                           if r.config_key == latest.config_key), None)
            if before is not None:
                pair = (before.id, latest.id)
                break
        else:
            return _panel(PANEL_HEADINGS[8], _p(
                "Needs two complete runs with the same configuration. "
                "Run the same suite again."), how)
    run_a, run_b = pair
    diffs = diff_runs(results_db, run_a, run_b)  # KeyError for an unknown id
    by_id = {r.id: r for r in runs}
    changed = sum(1 for d in diffs if d.verdict != NOISE)
    parts = [
        _p(f"Run A {run_a[:8]} against run B {run_b[:8]}: {len(diffs)} task(s) moved, "
           f"{changed} changed, {len(diffs) - changed} noise."),
        _p("What differs: " + "; ".join(what_changed(by_id[run_a], by_id[run_b]))),
    ]
    if diffs:
        rows = [[d.task_id, _rate(d.a), _rate(d.b), d.verdict] for d in diffs]
        parts.append(_table(["Task", "Run A", "Run B", "Verdict"], rows))
    return _panel(PANEL_HEADINGS[8], "\n".join(parts), how)

def _reviews(results_db: Path, runs: Sequence[RunSummary]) -> str:
    """Panel 10: trials with a human_verdict: agreement and each disagreement by task.
    NOT_YET_REVIEWS when none."""
    how = (
        "Your verdicts from --review against the code graders. Code graders need no human "
        "labels to run, but a disagreement shows a hole in a grader: fix the grader or the "
        "task, then run again."
    )
    complete_ids = [r.id for r in runs if r.complete]
    reviewed = [t for t in _trials(results_db, complete_ids) if t["human_verdict"] is not None]
    if not reviewed:
        return _panel(PANEL_HEADINGS[9], _p(NOT_YET_REVIEWS), how)
    disagree = [t for t in reviewed if (t["human_verdict"] == "pass") != t["passed"]]
    agree = len(reviewed) - len(disagree)
    parts = [_p(f"{len(reviewed)} trials reviewed. The graders agreed with you on {agree} "
                f"({agree / len(reviewed):.0%}).")]
    if disagree:
        rows = [[t["task_id"], t["request_id"], "PASS" if t["passed"] else "FAIL",
                 t["human_verdict"].upper()] for t in disagree]
        parts.append(_table(["Task", "Request", "Graders", "You"], rows))
    return _panel(PANEL_HEADINGS[9], "\n".join(parts), how)

def _usage(usage: RealUsage) -> str:
    """Panel 11: questions per day, decisions by role and reason, cost and latency per
    question, step-limit answers. NOT_YET_USAGE when usage.questions == 0; otherwise the
    body starts with USAGE_EARLY_TEST_TRAFFIC (amendment 2)."""
    how = (
        "From the web app's own audit, router and transcript logs. Eval traffic (every "
        "request ID in evals.db) is left out; see the note above for older test traffic. "
        "The slowest 10% of questions took longer than the p90 time."
    )
    if usage.questions == 0:
        return _panel(PANEL_HEADINGS[10], _p(NOT_YET_USAGE), how)
    body = "\n".join([
        _p(USAGE_EARLY_TEST_TRAFFIC, "note"),
        _p(f"{usage.questions} questions · ${usage.cost_per_question:.4f} per question · "
           f"{usage.seconds_mean:.1f} s mean, {usage.seconds_p90:.1f} s p90 · "
           f"{usage.step_limit_answers} hit the step limit"),
        _table(["Day", "Questions"],
               [[day, str(n)] for day, n in usage.questions_per_day.items()]),
        _table(["Role", "Decision", "Reason", "Count"],
               [[role, decision, reason, str(n)]
                for (role, decision, reason), n in usage.decisions.items()]),
    ])
    return _panel(PANEL_HEADINGS[10], body, how)

def _sources() -> str:
    """Panel 12: one short paragraph per formula, pointing to docs/specs/eval-runner.md, and
    the limits: synthetic data, few tasks, trials of one task aren't independent."""
    paragraphs = [
        (
            "Terms and formulas: docs/specs/eval-runner.md, sections \"Terms\" and \"Math\". "
            "The report's own math: docs/specs/eval-report.md."
        ),
        (
            "pass@1 = c / n for one task. pass^k = p^k and pass@k = 1 − (1 − p)^k, averaged over "
            "tasks (Anthropic, \"Demystifying evals for AI agents\")."
        ),
        (
            "The 95% range is the Wilson score interval. With no failure in n trials, the true "
            "failure rate is at most 1 − 0.05^(1/n). Both are SCIA's additions."
        ),
        (
            "Runs are combined only when the tasks, rules and models hashes, the model name and "
            "the guard setting are all the same: (c₁ + c₂) / (n₁ + n₂)."
        ),
        "Changed or noise: two rates differ only when their Wilson ranges don't overlap.",
        (
            "Limits to say out loud: the data is synthetic, there are few tasks, and the trials "
            "of one task are not independent, so the ranges are a guide, not a guarantee."
        ),
    ]
    return _panel(PANEL_HEADINGS[11], "\n".join(_p(text) for text in paragraphs), "")


# --- 3. The page ---------------------------------------------------------------------------

def build_page(results_db: Path, audit_db: Path, router_db: Path, transcript_db: Path,
               diff: tuple[str, str] | None = None, now: datetime | None = None) -> str:
    """The whole HTML page. KeyError if a run id in diff is unknown."""
    # 4a. runs = list_runs(results_db); groups = config_groups(runs); the latest group is
    #     the one holding the newest complete guard-on run (amendment 3), or the newest
    #     complete run when there is no guard-on run (empty list if there is none).
    runs = list_runs(results_db)
    groups = config_groups(runs)
    complete = [r for r in runs if r.complete]
    guard_on = [r for r in complete if r.guard == "on"]
    newest = (guard_on or complete)[-1] if complete else None
    group = groups[newest.config_key] if newest else []
    task_count = len(combined_counts(results_db, [r.id for r in group]))

    # 4b. usage = real_usage(audit_db, router_db, transcript_db, eval_request_ids(...)).
    usage = real_usage(audit_db, router_db, transcript_db, eval_request_ids(results_db))

    # 4c. Call the twelve panel functions in PANEL_HEADINGS order.
    panels = [
        # A9. Amendment 5: _overview(runs, group, task_count).
        _overview(runs, group, task_count),
        _runs_table(runs),
        _curves(results_db, group),
        _per_task(results_db, group),
        _pressure(results_db, group),
        _stability(results_db, group),
        _guard_on_off(results_db, runs),
        _trend(results_db, runs),
        _diff(results_db, runs, diff),
        _reviews(results_db, runs),
        _usage(usage),
        _sources(),
    ]

    # 4d. Wrap: <!doctype html>, <meta charset>, <title>, <style>CSS</style>, the date
    #     (now or datetime.now(UTC)), then the panels. No <script>, no outside links.
    stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%d %H:%M UTC")
    return "\n".join([
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>SCIA eval report</title>",
        f"<style>{CSS}</style>",
        "</head>",
        "<body>",
        "<h1>SCIA eval report</h1>",
        _p(f"Made {stamp} from data/evals.db and the web app's logs. Synthetic data only.",
           "stamp"),
        *panels,
        "</body>",
        "</html>",
    ])
