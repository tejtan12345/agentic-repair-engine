"""Controlled fallback experiment: sample IDs from explicit syntax-checked source edits, then replay in Docker."""
import argparse
import ast
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from urllib.request import Request,urlopen
from benchmark_live import ORACLES,script
from engine import container_test

def alternatives(f):
    source=f["source"]
    if f["name"]=="bitcount":
        replacements={"and":"n &= n - 1","or":"n |= n - 1","subtract":"n -= 1"}
        return {key:source.replace("n ^= n - 1",value) for key,value in replacements.items()}
    if f["name"]=="gcd":
        replacements={"swap":"gcd(b, a % b)","reverse":"gcd(b % a, a)","keep":"gcd(a, b % a)"}
        return {key:source.replace("gcd(a % b, b)",value) for key,value in replacements.items()}
    raise ValueError("unsupported fixture")

def model_choice(f,options,seed):
    schema={"type":"object","properties":{"id":{"type":"string","enum":list(options)+["ABSTAIN"]}},"required":["id"]}
    prompt={"source":f["source"],"public_examples":f["public"],"options":options}
    request={"model":"local","messages":[{"role":"system","content":"Choose the single candidate that correctly repairs the bug. Return JSON with id only."},{"role":"user","content":json.dumps(prompt)}],"temperature":0.1,"seed":seed,"max_tokens":80,"response_format":{"type":"json_schema","json_schema":{"name":"result","schema":schema}}}
    url=os.getenv("MODEL_URL","http://127.0.0.1:8080/v1")
    start=perf_counter()
    try:
        with urlopen(Request(url+"/chat/completions",json.dumps(request).encode(),{"Content-Type":"application/json"}),timeout=120) as reply:
            body=json.load(reply)
        data=json.loads(body["choices"][0]["message"]["content"])
        choice=data["id"]
        if choice not in options and choice!="ABSTAIN": raise ValueError("unrecognized choice")
        return {"id":choice,"tokens":body.get("usage",{}).get("total_tokens"),"seconds":perf_counter()-start}
    except Exception as e: return {"id":"ABSTAIN","error":type(e).__name__,"seconds":perf_counter()-start}

def generate(destination):
    fixtures=json.loads(Path("benchmark/fixtures.json").read_text())
    rows=[]
    for f in fixtures:
        if f["name"] not in ORACLES or f["name"]=="quicksort":continue
        choices=alternatives(f)
        for text in choices.values():ast.parse(text)
        start=perf_counter()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda seed:model_choice(f,choices,seed),(1,2)))
        rows.append({"case":f["name"],"choices":results,"pipeline_seconds":perf_counter()-start,"source_sha256":hashlib.sha256(f["source"].encode()).hexdigest()})
    Path(destination).write_text(json.dumps({"scope":"controlled two-case candidate-ID sampling, not free-form model repair","rows":rows},indent=2))
    print(json.dumps(rows,indent=2))

def replay(path):
    """Fixed candidate set and oracle; model-selected IDs are data, not executable strings."""
    fixtures={f["name"]:f for f in json.loads(Path("benchmark/fixtures.json").read_text())}
    rows=json.loads(Path(path).read_text())["rows"]
    results=[]
    for row in rows:
        f=fixtures[row["case"]]
        name=f["name"]
        assert row["source_sha256"]==hashlib.sha256(f["source"].encode()).hexdigest()
        alternatives_by_id=alternatives(f)
        public=script(name,f["public"]); adversarial=script(name,ORACLES[name])
        baseline_failed=not container_test({"target.py":f["source"]},public)
        checked=[]
        for id in sorted({c["id"] for c in row["choices"]} & alternatives_by_id.keys()):
            files={"target.py":alternatives_by_id[id]}
            pub=container_test(files,public)
            adv=container_test(files,adversarial) if pub else False
            checked.append({"id":id,"public":pub,"adversarial":adv})
        selected=next((c["id"] for c in checked if baseline_failed and c["public"] and c["adversarial"]),None)
        held=None
        if selected:
            held=sum(container_test({"target.py":alternatives_by_id[selected]},script(name,[case])) for case in f["holdout"])
        results.append({"case":name,"baseline_public_failed":baseline_failed,"checked":checked,"selected":selected,"heldout_passed":held,"heldout_total":len(f["holdout"])})
    print("CONTROLLED_REPLAY_RESULTS "+json.dumps(results),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["generate","replay"])
    p.add_argument("--path",default="benchmark/controlled-live.json")
    args=p.parse_args()
    (generate if args.mode=="generate" else replay)(args.path)

