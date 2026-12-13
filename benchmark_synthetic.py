"""Benchmark bounded comparison edits on 1,000 generated Python correctness bugs."""
import argparse
import json
import random
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter

from engine import comparison_candidates, validate


def cases(seed):
    rng = random.Random(seed)
    for limit in rng.sample(range(-10000, 10001), 200):
        offset = rng.randint(1, 100)
        below, above = limit - offset, limit + offset
        inputs = [(below,), (limit,), (above,), (limit - 1,), (limit + 1,)]
        yield "upper_boundary", f"def target(x): return x < {limit}", inputs, [True, True, False, True, False]
        yield "lower_boundary", f"def target(x): return x > {limit}", inputs, [False, True, True, False, True]
        yield "strict_boundary", f"def target(x): return x <= {limit}", inputs, [True, False, False, True, False]
        yield "arithmetic", f"def target(x): return x - {offset}", inputs, [x + offset for (x,) in inputs]
        yield "indexing", f"def target(xs): return xs[0] + {limit}", [
            ((limit, above),), ((above, below, limit),), ((below, above, limit),),
            ((limit, limit, above),), ((above, limit, below),),
        ], [x + limit for x in (above, limit, limit, above, below)]


def check(source, inputs, expected):
    # Only repository-authored fixture templates and their single-token edits run here.
    namespace = {"__builtins__": {}}
    exec(compile(source, "synthetic_fixture.py", "exec"), namespace)
    return all(namespace["target"](*args) == result for args, result in zip(inputs, expected))


def run(seed):
    totals = Counter(verified=0, abstained=0, incorrect_accept=0)
    groups = {}
    timings = []
    for family, source, inputs, expected in cases(seed):
        group = groups.setdefault(family, Counter(verified=0, abstained=0, incorrect_accept=0))
        for counts in (totals, group):
            counts["cases"] += 1
        assert not check(source, inputs, expected), f"Fixture does not reproduce: {family}"
        # Public and independent checks use disjoint examples. Holdout runs after selection.
        public = slice(0, 2)
        independent = slice(2, 3)
        holdout = slice(3, 5)
        files = {"target.py": source}
        started = perf_counter()
        chosen = None
        for patch in comparison_candidates(files):
            candidate = validate(files, patch)["target.py"]
            totals["candidates_checked"] += 1
            group["candidates_checked"] += 1
            if check(candidate, inputs[public], expected[public]) and check(
                candidate, inputs[independent], expected[independent]
            ):
                chosen = candidate
                break
        timings.append((perf_counter() - started) * 1000)
        if chosen is None:
            status = "abstained"
        elif check(chosen, inputs[holdout], expected[holdout]):
            status = "verified"
        else:
            status = "incorrect_accept"
        totals[status] += 1
        group[status] += 1
    return {
        "seed": seed,
        "scope": "Deterministic comparison fallback only. Five synthetic template families, 200 instances per family. No model calls, Docker overhead or external source execution.",
        "totals": dict(totals),
        "by_family": {name: dict(group) for name, group in groups.items()},
        "median_candidate_and_check_ms": median(timings),
        "p95_candidate_and_check_ms": sorted(timings)[949],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=1212)
    parser.add_argument("--output", type=Path, default=Path("benchmark/synthetic-1000.json"))
    args = parser.parse_args()
    report = json.dumps(run(args.seed), indent=2) + "\n"
    args.output.write_text(report, encoding="utf-8")
    print(report, end="")
