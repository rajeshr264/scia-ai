# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Turn SCIA's kill switch in Postgres to run or stop, or show it (P02, guard amendment 1).

Spec: docs/specs/postgres-state.md. Reads SCIA_DATABASE_URL and never prints it.

    uv run python scripts/kill_switch.py stop
    kubectl exec -n scia deploy/scia-web -- /app/.venv/bin/python scripts/kill_switch.py show

Prints one JSON line: the state and, after a change, the time it was made (UTC).
"""

import json
import os
import sys
from datetime import UTC, datetime

from scia.store.db import read_run_state, set_run_state


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in ("run", "stop", "show"):
        print("usage: kill_switch.py run|stop|show", file=sys.stderr)
        return 2
    url = os.environ.get("SCIA_DATABASE_URL", "")
    if not url:
        print("SCIA_DATABASE_URL is not set", file=sys.stderr)
        return 2
    if argv[0] != "show":
        set_run_state(url, argv[0])
        print(json.dumps({"state": argv[0], "changed_utc": datetime.now(UTC).isoformat()}))
        return 0
    print(json.dumps({"state": read_run_state(url)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
