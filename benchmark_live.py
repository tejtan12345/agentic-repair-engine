"""Live scoped QuixBugs generation benchmark; no unsafe host execution."""
import json, argparse, math
from time import perf_counter
from pathlib import Path
from statistics import median
from engine import GuidedRouter, Router, repair, container_test

ORACLES={
 "bitcount":[([n],n.bit_count()) for n in [0,1,2,3,255,256,1023]],
 "gcd":[([a,b],math.gcd(a,b)) for a,b in [(0,0),(0,7),(7,0),(12,8),(8,12),(17,19),(32,32)]],
 "quicksort":[([a],sorted(a)) for a in [[],[1],[2,1],[4,4,4],[-1,0,-4],[9,1,9,2]]]
}
def script(name,cases):
    return f"from target import {name}\nfor args, expected in {cases!r}:\n    assert {name}(*args) == expected\n"
def run():
    parser=argparse.ArgumentParser()
    parser.add_argument("--cases",nargs="+",default=["bitcount","gcd"])
    parser.add_argument("--comparison-fallback", action="store_true")
    parser.add_argument("--escalation-rewrite", action="store_true")
    parser.add_argument("--escalation-url")
    parser.add_argument("--guided", action="store_true")
    parser.add_argument("--samples",type=int,default=2)
    parser.add_argument("--output",default="benchmark/live.json")
    args=parser.parse_args()
    fixtures=json.loads(Path("benchmark/fixtures.json").read_text())
    rows=[]
    for f in fixtures:
        name=f["name"]
        if name not in args.cases: continue
        oracle=ORACLES[name]
        escalation = Router(patch_url=args.escalation_url, rewrite=args.escalation_rewrite) if args.escalation_url else None
        router = GuidedRouter(escalation=escalation, comparison_fallback=args.comparison_fallback) if args.guided or escalation or args.comparison_fallback else Router()
        files={"target.py":f["source"]}
        public=script(name,f["public"])
        adversarial=script(name,oracle)
        def verify(candidate):
            public_ok = container_test(candidate, public)
            return public_ok, public_ok and container_test(candidate, adversarial)
        started = perf_counter()
        baseline_failed=not container_test(files,public)
        result=repair(files,f"Repair {name}; public examples: {f['public']!r}",verify,router,args.samples)
        held=container_test({"target.py":result["patch"]["target.py"]},script(name,f["holdout"])) if result["status"]=="verified" else None
        wall_seconds = perf_counter() - started
        rows.append({"wall_seconds": wall_seconds, "case":name,"model_calls":router.calls,"baseline_public_failed_or_unavailable":baseline_failed,"holdout_all_pass":held,**result})
        Path(args.output).write_text(json.dumps({"rows":rows,"scope":"QuixBugs subset; Docker required for correctness","median_pipeline_seconds":median(r["seconds"] for r in rows)},indent=2))
        print(name,result["status"],router.calls,flush=True)
if __name__=="__main__": run()
