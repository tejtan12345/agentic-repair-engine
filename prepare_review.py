"""Prepare a local review branch from an operator-approved verified result.

Does not push, open a PR, execute candidate code, or merge. Run from a clean checkout.
"""
import argparse
import json
import re
import subprocess
from pathlib import Path
from engine import validate

def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True).strip()

def prepare(root,result,branch,expected_base):
    root=Path(root).resolve()
    if not re.fullmatch(r"repair/[A-Za-z0-9._-]+",branch): raise ValueError("invalid branch")
    if result.get("status")!="verified" or not result.get("patch"): raise ValueError("unverified result")
    if result.get("base_commit",expected_base)!=expected_base: raise ValueError("result base mismatch")
    if git(root,"status","--porcelain") or git(root,"rev-parse","HEAD")!=expected_base:
        raise ValueError("dirty checkout or unexpected base")
    tracked=set(git(root,"ls-files").splitlines())
    patch=result["patch"]
    files={}
    for path in patch:
        p=(root/path).resolve()
        if path not in tracked or not p.is_relative_to(root) or (root/path).is_symlink(): raise ValueError("untracked or unsafe path")
        files[path]=p.read_text(encoding="utf-8")
    validate(files,patch)
    subprocess.run(["git","-C",str(root),"switch","-c",branch],check=True)
    for path,text in patch.items():
        (root/path).write_text(text,encoding="utf-8")
    subprocess.run(["git","-C",str(root),"diff","--check"],check=True)
    print(git(root,"diff"))
    print("Review changes manually before commit/push. Then dispatch Draft repair review in Actions.")
def main():
    p=argparse.ArgumentParser()
    p.add_argument("result");p.add_argument("--repo",default=".");p.add_argument("--branch",required=True);p.add_argument("--base",required=True)
    args=p.parse_args()
    prepare(args.repo,json.loads(Path(args.result).read_text()),args.branch,args.base)
if __name__=="__main__": main()


