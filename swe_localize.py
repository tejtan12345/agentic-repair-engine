"""One official SWE-bench Lite development instance: localization only, not repair."""
import argparse
import json
import re
import subprocess
from pathlib import Path
from time import perf_counter
from engine import retrieve
from embeddings import onnx_embedder

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--row",required=True,help="Official dataset-server rows JSON")
    p.add_argument("--repo",required=True,help="Repository checked out at base_commit")
    p.add_argument("--embeddings")
    p.add_argument("--output",default="benchmark/swe-localization.json")
    args=p.parse_args()
    row=json.loads(Path(args.row).read_text(encoding="utf-8"))["rows"][0]["row"]
    repo=Path(args.repo)
    sha=subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
    if sha!=row["base_commit"]: raise ValueError("Wrong base commit")
    paths=subprocess.check_output(["git","-C",str(repo),"ls-files","-z","*.py"]).decode().split("\0")
    files={name:(repo/name).read_text(encoding="utf-8",errors="replace") for name in paths if name and not name.startswith(("test/","tests/"))}
    query=row["problem_statement"]
    ranks={}
    for mode,embed in [("bm25",None),("hybrid",onnx_embedder(args.embeddings) if args.embeddings else None)]:
        if mode=="hybrid" and not embed: continue
        start=perf_counter()
        ranks[mode]={"files":retrieve(files,query,k=10,embed=embed),"seconds":perf_counter()-start}
    # Gold patch is accessed only after candidate ranking, to measure localization.
    gold=sorted(set(re.findall(r"^\+\+\+ b/(.+\.py)$",row["patch"],re.M)))
    for result in ranks.values():
        result["gold_files_found"]=sorted(set(gold)&set(result["files"]))
    report={"instance_id":row["instance_id"],"base_commit":sha,"python_files":len(files),"gold_changed_files":gold,"rankings":ranks,"scope":"localization-only; no repair or official resolution score"}
    Path(args.output).write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
if __name__=="__main__": main()
