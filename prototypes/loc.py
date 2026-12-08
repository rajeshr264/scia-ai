"""Lines of code, one rule for every bake-off option: a line counts if it holds a Python
token that is not a comment, and is not part of a docstring. Blank lines, comment-only
lines and docstrings do not count.

    uv run python prototypes/loc.py <file> [<file> ...]"""

import ast
import io
import sys
import tokenize
from pathlib import Path

SKIP = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
        tokenize.ENCODING, tokenize.ENDMARKER}


def docstring_lines(tree: ast.AST) -> set[int]:
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(
                    getattr(body[0], "value", None), ast.Constant) and isinstance(
                    body[0].value.value, str):
                lines |= set(range(body[0].lineno, body[0].end_lineno + 1))
    return lines


def count(path: Path) -> int:
    text = path.read_text(encoding="utf-8")
    skip = docstring_lines(ast.parse(text))
    code: set[int] = set()
    # a token spanning lines (a long string, such as SQL) counts on every line it covers
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type not in SKIP:
            code |= set(range(tok.start[0], tok.end[0] + 1)) - skip
    return len(code)


if __name__ == "__main__":
    total = 0
    for name in sys.argv[1:]:
        n = count(Path(name))
        total += n
        print(f"{n:6d}  {name}")
    print(f"{total:6d}  total")
