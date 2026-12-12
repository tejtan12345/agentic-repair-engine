"""Time compact proposals on scoped correctness fixtures without executing them."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from engine import Router, validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="benchmark/compact-live.json")
    args = parser.parse_args()
    fixtures = json.loads(Path("benchmark/fixtures.json").read_text(encoding="utf-8"))
    rows = []
    for fixture in fixtures:
        name = fixture["name"]
        if name not in {"bitcount", "gcd", "quicksort"}:
            continue
        router = Router()
        files = {"target.py": fixture["source"]}
        start = perf_counter()
        row = {"case": name}
        try:
            patch = router.propose_edit(f"Repair {name}. Public examples: {fixture['public']!r}", files)
            validate(files, patch)
            row.update(valid_proposal=True, proposal=patch)
        except Exception as exc:
            row.update(valid_proposal=False, error=type(exc).__name__)
        row.update(seconds=perf_counter() - start, model_calls=router.calls)
        rows.append(row)
        print(name, row["valid_proposal"], round(row["seconds"], 3), flush=True)
    report = {
        "scope": "Live compact generation and static validation only. Candidates were not executed.",
        "median_seconds": median(row["seconds"] for row in rows),
        "rows": rows,
    }
    Path(args.output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
