"""Trusted operator repository CLI: independent reference and baseline gates, no implicit Git writes."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path
from engine import GuidedRouter, Router, repair, container_test
from embeddings import onnx_embedder

def snapshot(path):
    root=Path(path).resolve()
    commit=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    status=subprocess.check_output(["git","-C",str(root),"status","--porcelain"],text=True)
    if status.strip(): raise ValueError("working tree must be clean")
    names=subprocess.check_output(["git","-C",str(root),"ls-files","-z","*.py"]).decode().split("\0")
    files={}
    for name in filter(None,names):
        raw=root/name
        if raw.is_symlink() or not raw.resolve().is_relative_to(root): raise ValueError("unsafe tracked source")
        files[name]=raw.read_text(encoding="utf-8")
    return commit,files

def run(files,reference,issue,public,adversarial,router,runner=container_test,embed=None,samples=3):
    # The independent trusted reference is read only by the test runner, never the model.
    checks={"reference_public":runner(reference,public),"reference_adversarial":runner(reference,adversarial),
            "buggy_public":runner(files,public),"buggy_adversarial":runner(files,adversarial)}
    if not checks["reference_public"] or not checks["reference_adversarial"] or checks["buggy_public"] or checks["buggy_adversarial"]:
        return {"status":"abstain","reason":"independent_oracle_or_reproduction_gate","baseline":checks}
    def verify(candidate):
        public_ok = runner(candidate, public)
        return public_ok, public_ok and runner(candidate, adversarial)
    from patch_checks import public_examples, suspicious_branches
    try:
        examples = public_examples(public)
    except SyntaxError:
        examples = set()

    def patch_policy(patch):
        # Independent test inputs are never used for model feedback or static matching.
        return not any(suspicious_branches(files[path], body, examples) for path, body in patch.items())

    result=repair(files,issue,verify,router,samples,embed,patch_policy=patch_policy)
    return {**result,"baseline":checks}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--repo",required=True); p.add_argument("--reference",required=True)
    p.add_argument("--issue",required=True,help="Text file containing issue")
    p.add_argument("--ci-log", help="Saved failing Pytest output or Python traceback")
    p.add_argument("--public",required=True,help="Operator-authored public regression script")
    p.add_argument("--adversarial",required=True,help="Independent regression script")
    p.add_argument("--output",required=True); p.add_argument("--samples",type=int,default=3)
    p.add_argument("--comparison-fallback", action="store_true")
    p.add_argument("--protocol-fallback", action="store_true", help="Try narrow verified Python protocol repairs")
    p.add_argument("--escalation-rewrite", action="store_true")
    p.add_argument("--escalation-url", help="Optional stronger OpenAI-compatible endpoint for the last attempt")
    p.add_argument("--escalation-model", help="Model ID served by the escalation endpoint")
    p.add_argument("--guided", action="store_true", help="Try numbered edits after the compact attempt")
    p.add_argument("--embeddings"); p.add_argument("--image",default="python:3.12-slim")
    args=p.parse_args()
    if not shutil.which("docker"): raise SystemExit("Docker required; refusing to execute on host")
    commit,files=snapshot(args.repo); reference_commit,reference=snapshot(args.reference)
    # Reference comes from independently reviewed implementation, never model output.
    public=Path(args.public).read_text(encoding="utf-8")
    adversarial=Path(args.adversarial).read_text(encoding="utf-8")
    if public==adversarial: raise SystemExit("Independent test must differ from public test")
    escalation = Router(patch_url=args.escalation_url, patch_model=args.escalation_model, rewrite=args.escalation_rewrite) if args.escalation_url else None
    router = GuidedRouter(escalation=escalation, comparison_fallback=args.comparison_fallback, protocol_fallback=args.protocol_fallback) if args.guided or escalation or args.comparison_fallback or args.protocol_fallback else Router()
    issue = Path(args.issue).read_text(encoding="utf-8")
    options = {
        "runner": lambda f, t: container_test(f, t, args.image),
        "embed": onnx_embedder(args.embeddings) if args.embeddings else None,
        "samples": args.samples,
    }
    if args.ci_log:
        from ci_repair import repair_from_ci
        log_path = Path(args.ci_log)
        with log_path.open("rb") as stream:
            stream.seek(max(0, log_path.stat().st_size - 100_000))
            log = stream.read().decode("utf-8", errors="replace")
        result = repair_from_ci(files, reference, log, issue, public, adversarial, router, **options)
    else:
        result = run(files, reference, issue, public, adversarial, router, **options)
    result.update({"base_commit":commit,"reference_commit":reference_commit,"model_calls":router.calls})
    Path(args.output).write_text(json.dumps(result,indent=2),encoding="utf-8")
if __name__=="__main__": main()
