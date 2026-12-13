"""Collect issue-directed Python symbols and assemble small source excerpts."""
import ast
from pathlib import PurePosixPath
import re
from collections import defaultdict

from engine import retrieve

PATH = re.compile(r"(?<![\w/])(?:[\w.-]+/)*[\w.-]+\.py\b")
SYMBOL = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
QUALIFIED = re.compile(r"\b(?:[A-Za-z_]\w*\.)+([A-Za-z_]\w*)\b")
BACKTICK = re.compile(r"`([A-Za-z_]\w*)`")
STACK = re.compile(r"File [\"']([^\"']+\.py)[\"'], line (\d+)")


def source_context(files, issue, *, limit=3, budget=7200, numbered=False):
    """Rank runnable source over examples using traceback, symbol and BM25 signals."""
    terms = set(SYMBOL.findall(issue) + QUALIFIED.findall(issue) + BACKTICK.findall(issue))
    terms -= {"print", "range", "len", "list", "dict", "array", "str", "int", "assert", "shape"}
    issue_paths = {p.replace("\\", "/") for p in PATH.findall(issue)}
    stacks = [(p.replace("\\", "/"), int(n)) for p, n in STACK.findall(issue)]
    windows = {}
    boosts = {}
    actual = {}

    for path, source in files.items():
        lines = source.splitlines()
        spans = defaultdict(set)
        for start in range(0, len(lines), 65):
            spans[start].add("")
        try:
            syntax = ast.parse(source)
        except SyntaxError:
            continue
        for node in ast.walk(syntax):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in terms:
                spans[max(0, node.lineno - 3)].add(node.name)
        for hint, line in stacks:
            if hint.endswith("/" + path) or hint == path:
                spans[max(0, line - 22)].add("traceback")
        explicit = any(h == path or h.endswith("/" + path) or path.endswith("/" + h) for h in issue_paths)
        for start, matches in spans.items():
            if start >= len(lines):
                continue
            key = f"{path}#{start}"
            excerpt = "\n".join(lines[start:start + 90])
            actual[key] = excerpt
            windows[key] = " ".join(matches) + "\n" + excerpt
            boosts[key] = (55 if explicit else 0) + (65 if "traceback" in matches else 0) + 48 * len(matches & terms)

    lexical = retrieve(windows, issue, k=85)
    rank = {key: index for index, key in enumerate(lexical)}
    ranked = sorted(set(lexical) | {key for key, boost in boosts.items() if boost},
                    key=lambda key: (rank.get(key, 95) - boosts[key], key))
    selected = {}
    for key in ranked:
        path = key.rsplit("#", 1)[0]
        if path in selected:
            continue
        size = min(2600, budget)
        if size < 400:
            break
        excerpt = actual[key]
        excerpt = excerpt if len(excerpt) <= size else excerpt[:size].rsplit("\n", 1)[0]
        if not excerpt:
            continue
        if numbered:
            start = int(key.rsplit("#", 1)[1])
            selected[path] = "\n".join(
                f"{line_no}: {line}" for line_no, line in enumerate(excerpt.splitlines(), start + 1)
            )
        else:
            selected[path] = excerpt
        budget -= len(excerpt)
        if len(selected) == limit:
            break
    return selected
