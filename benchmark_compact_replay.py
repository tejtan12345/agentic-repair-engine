"""Replay archived live proposals for ordinary Python bugs in Docker."""
import json
import shutil
from pathlib import Path
from statistics import median
from time import perf_counter

from benchmark_live import ORACLES, script
from engine import container_test, validate


def main():
    if shutil.which("docker") is None:
        raise SystemExit("Docker is required")
    fixtures = {
        row["name"]: row
        for row in json.loads(Path("benchmark/fixtures.json").read_text(encoding="utf-8"))
    }
    live = json.loads(Path("benchmark/compact-live.json").read_text(encoding="utf-8"))
    results = []
    for row in live["rows"]:
        name = row["case"]
        fixture = fixtures[name]
        files = {"target.py": fixture["source"]}
        public = script(name, fixture["public"])
        independent = script(name, ORACLES[name])
        started = perf_counter()
        result = {"case": name, "generation_seconds": row["seconds"], "status": "abstained"}
        if row["valid_proposal"]:
            candidate = validate(files, row["proposal"])
            result["baseline_public_failed"] = not container_test(files, public)
            result["public_pass"] = container_test(candidate, public)
            result["independent_pass"] = result["public_pass"] and container_test(candidate, independent)
            if result["baseline_public_failed"] and result["independent_pass"]:
                held = fixture["holdout"]
                result["holdout_total"] = len(held)
                result["holdout_passed"] = sum(
                    container_test(candidate, script(name, [case])) for case in held
                )
                result["status"] = "repaired" if result["holdout_passed"] == len(held) else "holdout_failed"
        result["verification_seconds"] = perf_counter() - started
        results.append(result)
    report = {
        "scope": "Recorded live compact proposals, replayed in Docker. Generation and verification ran on separate hosts. Fallback was outside this compact-only benchmark.",
        "cases": len(results),
        "fully_repaired": sum(row["status"] == "repaired" for row in results),
        "abstained": sum(row["status"] == "abstained" for row in results),
        "model_calls": sum(row["model_calls"] for row in live["rows"]),
        "median_generation_seconds": median(row["generation_seconds"] for row in results),
        "rows": results,
    }
    Path("benchmark/compact-replay.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("COMPACT_REPLAY_RESULTS", json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
