"""Evaluate all pinned QuixBugs Python tasks using upstream tests in Docker."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from time import perf_counter

from engine import GuidedRouter, Router, container_test, repair

PIN = "4257f44b0ff1181dedaedee6a447e133219fcebf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--escalation-url")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.checkout.resolve()
    actual = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if actual != PIN:
        raise SystemExit("Unexpected upstream revision")
    names = sorted(p.stem.removeprefix("test_") for p in (root / "python_testcases").glob("test_*.py"))
    if len(names) != 40:
        raise SystemExit(f"Expected 40 upstream test modules, got {len(names)}")
    paths = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z"], text=True).split("\0")
    include = ("python_programs/", "correct_python_programs/", "python_testcases/", "json_testcases/")
    fixture = {path: (root / path).read_text(encoding="utf-8")
               for path in paths if path == "conftest.py" or
               (path.startswith(include) and path.endswith((".py", ".json", ".txt")))}
    rows = []

    def check(files, name, correct=False, diagnostic=None):
        test = f"python_testcases/test_{name}.py"
        flags = ["-q", "--rootdir=/src", "--confcutdir=/src", "-p", "no:cacheprovider", test] + (["--correct"] if correct else [])
        entry = (
            "import os,sys,pytest\nsys.path[:0] = ['/src', '/src/python_testcases']\n"
            "os.chdir('/src')\n"
            f"raise SystemExit(pytest.main({flags!r}))\n"
        )
        return container_test(files, entry, "repair-quixbugs:pytest", diagnostic=diagnostic)

    for name in names[args.shard::args.shards]:
        start = perf_counter()
        path = f"python_programs/{name}.py"
        row = {"case": name, "status": "unsupported", "model_calls": 0}
        reference_diagnostic = {}
        if path not in fixture:
            row["reason"] = "missing_buggy_source"
        elif not check(fixture, name, correct=True, diagnostic=reference_diagnostic):
            row["reason"] = "reference_suite_failed_or_unavailable"
            row["reference_diagnostic"] = reference_diagnostic
        elif check(fixture, name):
            row["status"] = "abstain"
            row["reason"] = "bug_did_not_reproduce"
        else:
            escalation = Router(patch_url=args.escalation_url) if args.escalation_url else None
            router = GuidedRouter(escalation=escalation, comparison_fallback=True)
            def verify(candidate):
                # A single upstream suite is scored here. Independent gates are evaluated separately.
                passed = check({**fixture, **candidate}, name)
                return passed, passed
            result = repair({path: fixture[path]}, f"Repair the ordinary algorithmic bug in {name}. "
                            "Preserve the documented function contract.", verify, router, args.samples)
            row.update(status="upstream_suite_pass" if result["status"] == "verified" else "abstain",
                       model_calls=router.calls, trace=result["trace"])
            row["failure_categories"] = dict(Counter(
                str(event.get("rejected", "upstream_suite_failed"))
                for event in result["trace"] if event.get("rejected") or event.get("public") is False
            ))
        row["wall_seconds"] = perf_counter() - start
        rows.append(row)
        args.output.write_text(json.dumps({"upstream_revision": PIN, "rows": rows}, indent=2) + "\n")
        print("QUIX_CASE", json.dumps({k: v for k, v in row.items() if k != "trace"}), flush=True)


if __name__ == "__main__":
    main()
