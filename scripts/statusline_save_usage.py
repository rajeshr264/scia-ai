#!/usr/bin/env python3
"""Claude Code status line script: shows usage and saves it to a file.

Claude Code sends session data as JSON on stdin each time it updates the
status line. For claude.ai Pro, Max and Ultra subscribers, that JSON has
rate_limits.five_hour and rate_limits.seven_day with used_percentage and
resets_at. This script saves those numbers to .claude/usage.json so that
scripts/budget_check.py can read them between tasks.
"""

import json
import os
import sys
import time
from pathlib import Path

data = json.load(sys.stdin)
limits = data.get("rate_limits") or {}
five = limits.get("five_hour") or {}
week = limits.get("seven_day") or {}

record = {
    "saved_at": int(time.time()),
    "five_hour_pct": five.get("used_percentage"),
    "five_hour_resets_at": five.get("resets_at"),
    "seven_day_pct": week.get("used_percentage"),
    "seven_day_resets_at": week.get("resets_at"),
}

project = data.get("workspace", {}).get("project_dir") or os.getcwd()
out = Path(project) / ".claude" / "usage.json"
out.parent.mkdir(parents=True, exist_ok=True)
tmp = out.with_suffix(".tmp")
tmp.write_text(json.dumps(record))
tmp.replace(out)  # atomic swap, so a reader never sees half a file

fmt = lambda v: "n/a" if v is None else f"{v:.0f}%"
print(f"5h {fmt(record['five_hour_pct'])} | 7d {fmt(record['seven_day_pct'])}")
