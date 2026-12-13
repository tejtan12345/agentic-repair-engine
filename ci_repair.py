"""Turn saved Python CI failures into source locations and review evidence."""
import ast
from difflib import unified_diff
import re

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
LOCATION = re.compile(r'File "([^"]+\.py)", line (\d+)|([^\s:"<>]+\.py):(\d+):')


def locate(log, files):
    """Match traceback paths against the snapshot without opening paths in the log."""
    locations = {}
    for match in LOCATION.finditer(ANSI.sub("", log)):
        raw_path, raw_line = match.groups()[:2] if match.group(1) else match.groups()[2:]
        raw_path = raw_path.replace("\\", "/")
        paths = [p for p in files if raw_path == p or raw_path.endswith("/" + p)]
        if not paths:
            continue
        path = max(paths, key=len)
        line = int(raw_line)
        if not 1 <= line <= len(files[path].splitlines()):
            continue
        try:
            tree = ast.parse(files[path])
            enclosing = [
                node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.lineno <= line <= node.end_lineno
            ]
        except SyntaxError:
            enclosing = []
        nearest = max(enclosing, key=lambda node: node.lineno, default=None)
        locations[path, line] = {"path": path, "line": line, "function": nearest.name if nearest else None}
    return list(locations.values())[-12:]


def review_diff(files, patch):
    return "".join(
        line for path, new in sorted(patch.items())
        for line in unified_diff(
            files[path].splitlines(keepends=True), new.splitlines(keepends=True),
            fromfile="a/" + path, tofile="b/" + path,
        )
    )


def repair_from_ci(files, reference, log, issue, public, independent, router, **options):
    from repo_repair import run

    if not re.search(r"\b(?:FAILED|FAILURES|AssertionError|Traceback)\b", ANSI.sub("", log)):
        return {"status": "abstain", "reason": "no_python_failure_marker", "locations": []}
    locations = locate(log, files)
    if not locations:
        return {"status": "abstain", "reason": "no_tracked_traceback_location", "locations": []}
    context = "\n".join(
        f"{row['path']} at line {row['line']} in {row['function'] or 'module'}"
        for row in locations
    )
    # Preserve the operator's bug report and omit raw CI log contents from model requests.
    result = run(files, reference, f"{issue}\nTracked traceback locations:\n{context}",
                 public, independent, router, **options)
    result["locations"] = locations
    if result["status"] == "verified":
        result["unified_diff"] = review_diff(files, result["patch"])
    elif "reason" not in result:
        result["reason"] = "no_candidate_passed_both_test_suites"
    return result
