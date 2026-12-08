"""P09: the pre-visit chart review skill and the fake model's path through it.

Spec: docs/specs/chart-review.md (rule numbers below)."""

import json
from pathlib import Path

from scia.agent.skills import load_skills
from scia.router.router import CHART_TOOLS, NO_RESULTS, fake_completion

ROOT = Path(__file__).resolve().parent.parent
TOOLS = [{"type": "function", "function": {"name": n, "parameters": {}}}
         for n in ("get_vitals", *CHART_TOOLS, "load_skill")]
ASK = {"role": "user", "content": "Prepare a pre-visit chart review for her."}


def reply(messages, tools=TOOLS):
    msg = fake_completion(model="anthropic/claude-haiku-5-5", messages=messages,
                          tools=tools).choices[0].message
    return msg


def call(call_id, name, args="{}"):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": call_id, "type": "function", "function": {"name": name, "arguments": args}}]}


def result(call_id, content):
    return {"role": "tool", "tool_call_id": call_id, "content": json.dumps(content)}


def test_rule1_the_skill_loads_and_grants_nothing():
    skill = load_skills(ROOT / "skills")["chart-review"]
    assert all(t in skill.steps for t in CHART_TOOLS)
    assert "grants nothing" in skill.steps
    assert "rules.yaml" not in skill.steps


def test_rule5_the_fake_loads_the_skill_first_then_calls_its_three_tools():
    first = reply([ASK])
    assert [c.function.name for c in first.tool_calls] == ["load_skill"]
    assert json.loads(first.tool_calls[0].function.arguments) == {"name": "chart-review"}
    second = reply([ASK, call("s", "load_skill", '{"name": "chart-review"}'),
                    result("s", "steps")])
    assert [c.function.name for c in second.tool_calls] == list(CHART_TOOLS)


def test_rules_2_to_4_the_answer_has_four_sections_cited_and_never_guesses_results():
    rows = {"get_visits": [{"START": "2026-09-02T09:15:00Z", "ENCOUNTERCLASS": "ambulatory",
                            "DESCRIPTION": {"untrusted_text": "Follow-up"}}],
            "get_diagnoses": [{"START": "2015-06-02", "STOP": None,
                               "DESCRIPTION": {"untrusted_text": "Hypertension"}},
                              {"START": "2026-05-08", "STOP": "2026-05-29",
                               "DESCRIPTION": {"untrusted_text": "Bronchitis"}}],
            "get_medications": []}
    messages = [ASK, call("s", "load_skill"), result("s", "steps")]
    for name, r in rows.items():
        messages += [call(name, name), result(name, {"decision": "allow", "rows": r})]
    text = reply(messages).content
    for heading in ("Recent visits", "Active problems", "Current medications",
                    "Pending results"):
        assert heading in text
    assert "[get_visits, 2026-09-02]" in text
    assert "Hypertension, since 2015-06-02 [get_diagnoses, 2015-06-02]" in text
    assert "Ended: Bronchitis, 2026-05-08 to 2026-05-29" in text
    assert "None in the record. [get_medications]" in text
    assert NO_RESULTS in text and "Sources: get_visits" in text


def test_rule6_a_denied_section_names_who_can_and_shows_nothing():
    messages = [ASK, call("s", "load_skill"), result("s", "steps")]
    for name in CHART_TOOLS:
        content = ({"decision": "allow", "rows": []} if name == "get_visits" else
                   {"decision": "deny", "reason": "tool_not_allowed",
                    "who_can": ["physician", "nurse"]})
        messages += [call(name, name), result(name, content)]
    text = reply(messages).content
    assert text.count("I can't share this; physician or nurse can.") == 2


def test_other_questions_keep_the_old_fake_path():
    msg = reply([{"role": "user", "content": "What are her vitals?"}])
    assert [c.function.name for c in msg.tool_calls] == ["get_vitals"]
