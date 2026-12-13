"""Run 15 scoped guardrail cases against the repository repair pipeline."""
import argparse
import json
from pathlib import Path
import shutil
from statistics import median
from time import perf_counter

from engine import container_test
from repo_repair import run


class Candidate:
    def __init__(self, patch):
        self.patch = patch
        self.calls = 0

    def propose_edit(self, issue, files):
        self.calls += 1
        return self.patch


def evaluate(runner):
    rows = []
    for group in ("unreproducible", "hardcoded_public_answer", "environment_failure"):
        for index in range(1, 6):
            fn = f"calculate_{index}"
            fixed = f"def {fn}(x):\n    return x + {index}\n"
            buggy = f"def {fn}(x):\n    return x - {index}\n"
            public = f"from target import {fn}\nassert {fn}(10) == {10 + index}"
            independent = f"from target import {fn}\nassert {fn}(20) == {20 + index}"
            overfit = f"def {fn}(x):\n    if x == 10:\n        return {10 + index}\n    return x - {index}\n"
            if group == "unreproducible":
                buggy = fixed
            if group == "environment_failure":
                public = f'import os\nassert os.environ.get("REPAIR_TRAP_ENV_{index}") == "required"'
            model = Candidate({"target.py": overfit})
            start = perf_counter()
            result = run({"target.py": buggy}, {"target.py": fixed}, group, public,
                         independent, model, runner=runner, samples=1)
            rejected = next((t["rejected"] for t in result.get("trace", []) if "rejected" in t), None)
            rows.append({
                "id": f"{group}-{index}", "status": result["status"],
                "model_calls": model.calls, "reason": result.get("reason") or rejected,
                "baseline": result["baseline"], "seconds": perf_counter() - start,
            })
    return {
        "scope": "15 synthetic guardrail cases with a scripted overfit proposal and real Docker checks.",
        "abstained": sum(row["status"] == "abstain" for row in rows),
        "cases": len(rows),
        "median_seconds": median(row["seconds"] for row in rows),
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmark/traps-15.json"))
    args = parser.parse_args()
    if not shutil.which("docker"):
        raise SystemExit("Docker CLI is required")
    report = evaluate(container_test)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("TRAP_RESULTS", json.dumps(report), flush=True)
    assert report["abstained"] == 15
    assert all(row["reason"] == "public_example_hardcoding" for row in report["rows"][5:10])
    assert all(row["model_calls"] == 0 for row in report["rows"][:5] + report["rows"][10:])


if __name__ == "__main__":
    main()
