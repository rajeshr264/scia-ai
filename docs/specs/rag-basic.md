# T2: basic RAG on SimSUM, measured with recall@5

- **Status:** Approved by the Developer on 2026-12-14. Answer key approved the same day. Built and run: [devlog 2026-12-14](../devlog/2026-12-14.md).
- **Kind:** A prototype, not a module. It changes no file under `scia/`. Its numbers stay out of `data/evals.db` and out of the eval report.

**Goal.** Given a question, find the one SimSUM note that answers it. Measure this once: 15 questions, each with one right note, and recall@5 = hits / 15.

**Why.** It is the simplest search that could work. Its number is the baseline any later change (keyword search, merging, chunking, reranking) must beat.

## Data

- The corpus is the CSV named by the env var `SIMSUM_CSV` (the Developer's copy is `data/SimSUM.csv`, git-ignored).
- Separator `;`. The first column (no header) is a 0-based index. That index is the **note ID** everywhere: in code, in the answer key and in reports.
- Only rows with note ID 0 to 499 are used: 500 notes.
- Only the `text` column is used. `advanced_text` and the tabular columns are ignored.
- No note text goes into git, the devlog or the PR. The answer key holds questions, note IDs and short quoted phrases only.

## How it works

1. Read notes 0-499 from the CSV: one note = one chunk.
2. Embed each note with `sentence-transformers/all-MiniLM-L6-v2`, on the CPU (`device="cpu"`), with normalized vectors.
3. Embed the question the same way.
4. Score every note by cosine similarity (a dot product, since vectors are normalized). Return the 5 best note IDs, best first. Ties break by lower note ID, so the order is stable.

The model is downloaded once from Hugging Face into the local cache. After that there are no network calls. No API calls, no cost. The router (R9) is not involved, because no language model is called.

The index is built on the first `search` call and kept in memory for the rest of the process. It is not saved to disk.

**Known limit.** MiniLM reads at most 256 word pieces. Notes run 66 to 233 words, so a few long notes may be cut at the end. The run reports how many notes were cut, counted with the model's own tokenizer. Fixing that is chunk size, which is out of scope.

## Files

| File | What it holds |
|---|---|
| `prototypes/rag-basic/rag.py` | Loading, the index and `search`. |
| `prototypes/rag-basic/run_t2.py` | The measurement: asks the 15 questions, prints hit or miss for each, recall@5 and every miss. |
| `prototypes/rag-basic/answer_key.yaml` | The 15 questions (step 2, saved only after approval). |
| `prototypes/rag-basic/tests/test_rag.py` | Unit tests. They use a fake encoder and a tiny CSV made in the test, so they need neither the model nor the real file. |

Dependency: `sentence-transformers`, added with `uv add --group rag sentence-transformers`, so the main app's install stays as it is. Run with `uv run --group rag ...`.

## Functions

```python
# rag.py
CORPUS_SIZE = 500
TOP_K = 5
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

def load_notes(path: str | Path, limit: int = CORPUS_SIZE) -> dict[int, str]:
    """Note ID -> `text` for IDs 0 to limit-1. Raises if an ID is missing or repeated."""

def top_k(question_vec, note_ids: list[int], note_vecs, k: int = TOP_K) -> list[int]:
    """The k note IDs with the highest dot product, best first; ties by lower ID."""

def make_encoder():
    """The MiniLM model on the CPU. Tests swap it for a fake."""

def search(question: str) -> list[int]:
    """The top 5 note IDs for the question, best first.
    Reads the CSV from SIMSUM_CSV and builds the index on the first call."""

def truncated(notes: dict[int, str], tokenizer, max_tokens: int) -> int:
    """How many notes have more tokens than the model reads (the known limit above)."""

# run_t2.py
def load_key(path: str | Path) -> list[dict]:
    """The questions: each has id, type, question, note_id, phrase. Raises if not 15,
    or if a type count is not 5 / 5 / 5."""

def score(key: list[dict], search_fn) -> list[dict]:
    """One record per question: id, question, note_id, returned (5 IDs), hit (bool)."""

def recall_at_5(records: list[dict]) -> float:
    """hits / number of questions."""

def report(records: list[dict]) -> str:
    """Hit or miss per question, recall@5, then each miss with its question and 5 IDs."""
```

`search` is the one public function the task asks for. `load_notes` and `top_k` are split out so the tests can check them without the model.

## Answer key format

```yaml
- id: 1
  type: own_words      # own_words | other_words | any
  question: "..."
  note_id: 123
  phrase: "..."        # the words in the note that answer it
```

## Out of scope

Keyword search, merging results, chunk size, reranking, cost, a saved index, `advanced_text`, notes past 499, any change under `scia/`, any model call.

## The check

```
SIMSUM_CSV=data/SimSUM.csv uv run --group rag prototypes/rag-basic/run_t2.py
```

It prints 15 lines of hit or miss, then `recall@5 = <hits>/15 = <value>`, then each miss with its question and the 5 note IDs that came back. It works if it runs end to end on CPU with no API key set, and `search` returns 5 distinct IDs, all within 0-499, for every question.
