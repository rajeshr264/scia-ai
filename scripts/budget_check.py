#!/usr/bin/env python3
"""Check usage saved by the status line. Run between tasks.

Exit codes: 0 = keep working, 2 = at or over the limit (write handoff
notes and stop), 3 = no usable data (work in small steps, check again).
Usage: python3 scripts/budget_check.py [--limit 80]
"""

import json
import sys
import time
from pathlib import Path

limit = 80.0
if "--limit" in sys.argv:
    limit = float(sys.argv[sys.argv.index("--limit") + 1])

path = Path(".claude/usage.json")
if not path.exists():
    print("NO_DATA: .claude/usage.json missing (status line not set up, or not a subscriber)")
    sys.exit(3)

u = json.loads(path.read_text())
age_min = (time.time() - u.get("saved_at", 0)) / 60
five, week = u.get("five_hour_pct"), u.get("seven_day_pct")

def when(ts):
    return time.strftime("%a %H:%M", time.localtime(ts)) if ts else "unknown"

print(f"5-hour window: {five}% used, resets {when(u.get('five_hour_resets_at'))}")
print(f"7-day window:  {week}% used, resets {when(u.get('seven_day_resets_at'))}")
print(f"data age: {age_min:.0f} min")

if five is None and week is None:
    print("NO_DATA: usage fields absent")
    sys.exit(3)
if age_min > 15:
    print("STALE: data older than 15 minutes; treat as unknown")
    sys.exit(3)
if max(v for v in (five, week) if v is not None) >= limit:
    print(f"STOP: a window is at or over {limit:.0f}%")
    sys.exit(2)
print("OK: keep working")
sys.exit(0)
