"""Generate a reviewable prediction for a fixed, reviewed SQL formatting task."""
import argparse
import ast
from collections import Counter
import json
from pathlib import Path
import subprocess
from time import perf_counter

from ci_repair import review_diff
from engine import Router, retrieve, validate

INSTANCE = "sqlfluff__sqlfluff-1733"
UPSTREAM = "sqlfluff/sqlfluff"
BASE = "a1579a16b1d8913d9d7c7d12add374a290bcc78c"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from datasets import load_dataset

    dataset = load_dataset("princeton-nlp/SWE-bench_Lite", split="dev")
    row = next(item for item in dataset if item["instance_id"] == INSTANCE)
    if (row["repo"], row["base_commit"]) != (UPSTREAM, BASE):
        raise SystemExit("Reviewed instance metadata changed")
    root = args.checkout.resolve()
    revision = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if revision != BASE:
        raise SystemExit("Unexpected checked-out revision")
    issue = row["problem_statement"]
    files = {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
             for path in sorted((root / "src/sqlfluff").rglob("*.py")) if not path.is_symlink()}
    ranked = retrieve(files, issue, k=10)
    evidence = {path: files[path] for path in ranked[:4] if len(files[path]) <= 8000}
    router = Router()
    failures = Counter()
    candidate = None
    started = perf_counter()
    if evidence:
        try:
            patch = router.propose_edit(issue, evidence)
            validate(files, patch)
            candidate = patch
        except (ValueError, OSError, SyntaxError) as exc:
            failures[type(exc).__name__] += 1
    else:
        failures["context_exceeded"] += 1
    gold_paths = {line[6:] for line in row["patch"].splitlines() if line.startswith("+++ b/")}
    result = {
        "instance": INSTANCE, "base": BASE, "ranked": ranked,
        "model_evidence": list(evidence), "calls": router.calls,
        "generation_seconds": perf_counter() - started,
        "top_1_file_hit": bool(set(ranked[:1]) & gold_paths),
        "top_3_file_hit": bool(set(ranked[:3]) & gold_paths),
        "status": "candidate_for_official_evaluation" if candidate else "abstain",
        "failure_categories": dict(failures),
    }
    diff = review_diff(files, candidate or {})
    prediction = {"instance_id": INSTANCE, "model_name_or_path": "repair-engine-1.5b", "model_patch": diff}
    args.output.write_text(json.dumps(prediction) + "\n", encoding="utf-8")
    Path("swe-sqlfluff-result.json").write_text(json.dumps(result, indent=2) + "\n")
    print("SWE_PROPOSAL", json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
