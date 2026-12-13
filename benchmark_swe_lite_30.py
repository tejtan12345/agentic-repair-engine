"""Produce and evaluate one prediction per reviewed SWE-bench Lite instance."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter

from ci_repair import review_diff
from engine import GuidedRouter, Router, retrieve, validate
from repo_context import source_context
from protocol_repair import missing_length_candidate


def fetch_repo(repo, base, root):
    subprocess.run(["git", "init", "-q", str(root)], check=True, timeout=15)
    subprocess.run(["git", "-C", str(root), "fetch", "-q", "--depth=1",
                    f"https://github.com/{repo}.git", base], check=True, timeout=150)
    subprocess.run(["git", "-C", str(root), "checkout", "-q", "--detach", "FETCH_HEAD"],
                   check=True, timeout=60)
    commit = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if commit != base:
        raise ValueError("base commit mismatch")


def collect(root, improved=False):
    files = {}
    for p in root.rglob("*.py"):
        path = p.relative_to(root)
        if p.is_symlink() or any(x in {"test", "tests", "testing", "examples", ".github"} for x in path.parts):
            continue
        if improved and any(part in {"doc", "docs", "tutorials", "gallery", "asv_bench", "benchmarks", "tools"} for part in path.parts):
            continue
        if path.name.startswith("test_") or path.name.endswith("_test.py") or p.stat().st_size > (300_000 if improved else 50_000):
            continue
        try:
            files[path.as_posix()] = p.read_text(encoding="utf-8")
        except UnicodeError:
            continue
    return files


def prepare_context(files, issue):
    # Rank bounded, line-aligned windows to keep useful code from long files in context.
    windows = {}
    for path, source in files.items():
        lines = source.splitlines(keepends=True)
        for start in range(0, len(lines), 80):
            windows[f"{path}#{start:05d}"] = "".join(lines[start:start + 110])
    ranked = retrieve(windows, issue, k=16)
    chosen = {}
    remaining = 8500
    for window in ranked:
        path = window.rsplit("#", 1)[0]
        if path in chosen:
            continue
        span = windows[window][:min(3800, remaining)]
        if not span:
            break
        chosen[path] = span.rsplit("\n", 1)[0] if "\n" in span else span
        remaining -= len(chosen[path])
        if len(chosen) == 3:
            break
    return chosen


def score_prediction(prediction, output, instance):
    command = [
        "python", "-m", "swebench.harness.run_evaluation",
        "--dataset_name", "princeton-nlp/SWE-bench_Lite", "--split", "test",
        "--predictions_path", str(prediction), "--instance_ids", instance,
        "--max_workers", "1", "--cache_level", "none", "--clean", "True",
        "--timeout", "400", "--run_id", "lite30-" + instance,
    ]
    try:
        finished = subprocess.run(command, text=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=540)
    except subprocess.TimeoutExpired as exc:
        log = exc.stdout or b""
        if isinstance(log, bytes):
            log = log.decode(errors="replace")
        (output / f"{instance}.log").write_text(log, encoding="utf-8")
        return "evaluation_timeout"
    (output / f"{instance}.log").write_text(finished.stdout, encoding="utf-8")
    reports = list(Path.cwd().glob(f"*.lite30-{instance}.json"))
    if len(reports) != 1:
        return "evaluation_error"
    report = json.loads(reports[0].read_text(encoding="utf-8"))
    (output / f"{instance}.official.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if instance in report.get("resolved_ids", []):
        return "resolved"
    if instance in report.get("unresolved_ids", []):
        return "unresolved"
    return "evaluation_error"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--improved", action="store_true")
    parser.add_argument("--line-retry", action="store_true")
    parser.add_argument("--protocol-case")
    parser.add_argument("--shard", type=int, required=True)
    parser.add_argument("--shards", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from datasets import load_dataset

    manifest = json.loads(Path("benchmark/swe-lite-30-manifest.json").read_text(encoding="utf-8"))
    dataset = {row["instance_id"]: row for row in load_dataset("princeton-nlp/SWE-bench_Lite", split="test")}
    if args.protocol_case:
        manifest = [task for task in manifest if task["instance_id"] == args.protocol_case]
        if len(manifest) != 1:
            raise SystemExit("Protocol task must belong to the pinned cohort")
    if args.line_retry:
        retry_ids = set(json.loads(Path("benchmark/swe-lite-retry-ids.json").read_text(encoding="utf-8")))
        manifest = [task for task in manifest if task["instance_id"] in retry_ids]
        if len(manifest) != len(retry_ids):
            raise SystemExit("Retry tasks must belong to the pinned cohort")
    args.output.mkdir(parents=True, exist_ok=True)
    records = []
    for pinned in manifest[args.shard::args.shards]:
        start = perf_counter()
        instance = pinned["instance_id"]
        row = dataset[instance]
        issue = row["problem_statement"]
        if row["repo"] != pinned["repo"] or row["base_commit"] != pinned["base_commit"] or hashlib.sha256(issue.encode()).hexdigest() != pinned["issue_sha256"]:
            raise SystemExit(f"Task metadata mismatch for {instance}")
        record = {"instance_id": instance, "status": "abstain", "model_calls": 0}
        if args.line_retry:
            router = GuidedRouter(compact_timeout=200, compact_tokens=350)
        else:
            router = Router(compact_timeout=170, compact_tokens=480) if args.improved else Router()
        try:
            with tempfile.TemporaryDirectory() as directory:
                checkout = Path(directory)
                fetch_repo(row["repo"], row["base_commit"], checkout)
                files = collect(checkout, args.improved)
                context = source_context(files, issue, numbered=args.line_retry) if args.improved else prepare_context(files, issue)
                record["files_shown"] = list(context)
                expected = {line[6:] for line in row["patch"].splitlines() if line.startswith("+++ b/")}
                record["top1_file_hit"] = bool(expected & set(list(context)[:1]))
                record["top3_file_hit"] = bool(expected & set(context))
                if args.protocol_case:
                    patch = missing_length_candidate(files, issue)
                    record["candidate_origin"] = "deterministic_length_protocol"
                    if patch:
                        validate(files, patch)
                        prediction = args.output / f"{instance}.prediction.jsonl"
                        prediction.write_text(json.dumps({
                            "instance_id": instance, "model_name_or_path": "length-protocol",
                            "model_patch": review_diff(files, patch),
                        }) + "\n", encoding="utf-8")
                        record["status"] = score_prediction(prediction.resolve(), args.output, instance)
                    else:
                        record["reason"] = "no_unique_indexed_backing_field"
                elif context:
                    targets = {p: files[p] for p in context}
                    if args.line_retry:
                        patch = router.propose_numbered(issue[:7000], targets, None, 0, context=context)
                    else:
                        patch = router.propose_edit(issue[:11000], targets, context=context)
                    validate(files, patch)
                    diff = review_diff(files, patch)
                    if diff:
                        prediction = args.output / f"{instance}.prediction.jsonl"
                        prediction.write_text(json.dumps({
                            "instance_id": instance, "model_name_or_path": ("repair-engine-7b-line" if args.line_retry else "repair-engine-7b-symbol") if args.improved else "repair-engine-1.5b",
                            "model_patch": diff,
                        }) + "\n", encoding="utf-8")
                        record["status"] = score_prediction(prediction.resolve(), args.output, instance)
                else:
                    record["reason"] = "empty_context"
        except subprocess.SubprocessError as exc:
            record.update(status="setup_error", reason=type(exc).__name__)
        except Exception as exc:
            record["reason"] = type(exc).__name__
            if isinstance(exc, (ValueError, SyntaxError)):
                record["detail"] = str(exc)[:150]
        record["model_calls"] = router.calls
        record["wall_seconds"] = perf_counter() - start
        records.append(record)
        (args.output / "summary.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
        print("LITE30_CASE", json.dumps(record), flush=True)
    print("LITE30_SHARD", json.dumps(Counter(row["status"] for row in records)), flush=True)


if __name__ == "__main__":
    main()
