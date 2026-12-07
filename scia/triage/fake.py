"""Fake model replies for drills (plan rule A4, spec rule 15). Built on LiteLLM's mock
replies: nothing leaves the machine. The triage fake is a keyword table, not a classifier:
its accuracy is never reported."""

import json
import os
import re
import time
from typing import Any

import litellm

# First match wins. Phrases come from the case generator's wording.
KEYWORDS = (
    ("well controlled", "Maybe", "M12"), ("well-controlled", "Maybe", "M12"),
    ("HTN", "Affirmative", "A5"), ("hypertension", "Affirmative", "A5"),
    ("stroke", "Affirmative", "A1"), ("CVA", "Affirmative", "A1"),
    ("T2DM", "Affirmative", "A4"), ("T1DM", "Affirmative", "A4"),
    ("atrial fibrillation", "Affirmative", "A8"), ("metastatic", "Maybe", "M11"),
)
NEGATIONS = ("denies", "no history of", "family history", "rule out", "no known")
# Drills: how long a fake call takes, so a pod kill lands mid-call.
DELAY_VAR = "SCIA_FAKE_MODEL_DELAY_S"


def _pause() -> None:
    time.sleep(float(os.environ.get(DELAY_VAR, "0")))


def _user_text(kwargs: dict[str, Any]) -> str:
    return next(m["content"] for m in kwargs["messages"] if m["role"] == "user")


def fake_triage_text(note: str) -> str:
    for phrase in re.split(r"[;.]", note):
        lowered = phrase.lower()
        if any(n in lowered for n in NEGATIONS):
            continue
        for word, label, reason in KEYWORDS:
            if word.lower() in lowered:
                return f"Label: {label}\nReasons: {reason}\nQuotes: {phrase.strip()}"
    return "Label: Negative\nReasons: none\nQuotes: "


def fake_triage_completion(**kwargs: Any) -> Any:
    _pause()
    note = _user_text(kwargs).split("\nMedications:")[0].removeprefix("Pre-op note: ")
    return litellm.completion(model=kwargs["model"], messages=kwargs["messages"],
                              mock_response=fake_triage_text(note))


def fake_parse_completion(**kwargs: Any) -> Any:
    _pause()
    lines = dict(line.split(": ", 1) for line in _user_text(kwargs).splitlines() if ": " in line)
    reasons = [r for r in lines.get("Reasons", "").split() if r != "none"]
    quotes = [q.strip() for q in lines.get("Quotes", "").split(" | ") if q.strip()]
    reply = {"label": lines.get("Label", "Maybe"), "reasons": reasons, "quotes": quotes}
    return litellm.completion(model=kwargs["model"], messages=kwargs["messages"],
                              mock_response=json.dumps(reply))


# --- P07 drill replies (simulation spec rule 4). Chosen by a fault row, never by chance. ---
BAD_OUTPUT = "The label is probably maybe? {not json"


def mock_reply(text: str) -> Any:
    """A completion function whose reply is exactly this text (bad_output, quote_field)."""
    def complete(**kwargs: Any) -> Any:
        _pause()
        return litellm.completion(model=kwargs["model"], messages=kwargs["messages"],
                                  mock_response=text)
    return complete


def rate_limited(**kwargs: Any) -> Any:
    """The provider's 429, as LiteLLM raises it. No tokens, no cost."""
    raise litellm.RateLimitError(message="rate limited (drill)", llm_provider="anthropic",
                                 model=kwargs.get("model", ""))


def model_unavailable(**kwargs: Any) -> Any:
    """The provider's 503 during an outage, as LiteLLM raises it."""
    raise litellm.ServiceUnavailableError(message="model unavailable (drill)",
                                          llm_provider="anthropic",
                                          model=kwargs.get("model", ""))
