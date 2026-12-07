"""Compare two simulation runs (simulation spec rule 11). Prints every difference in
pass/fail per check and end state per case; prints nothing and exits 0 when they match.

    uv run scripts/sim_compare.py docs/devlog/sim-runs/<run A>/report.json \
        docs/devlog/sim-runs/<run B>/report.json
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scia.sim.plan import compare


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in argv)
    if a["run"]["seed"] != b["run"]["seed"]:
        print(f"seeds differ: {a['run']['seed']} and {b['run']['seed']}", file=sys.stderr)
        return 2
    diff = compare(a, b)
    for line in diff:
        print(line)
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
