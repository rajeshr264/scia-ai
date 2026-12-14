"""Put prototypes/rag-basic on the import path, so the tests can import rag and run_t2."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
