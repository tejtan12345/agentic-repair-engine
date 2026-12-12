"""Trusted operator API. Restrict to loopback or an authenticated private network."""
import os, json
from pathlib import Path
from celery import Celery
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from engine import Router, repair, container_test
from benchmark_live import ORACLES, script
broker=os.getenv("REDIS_URL","redis://localhost:6379/0")
queue=Celery("repair",broker=broker,backend=broker)
queue.conf.update(task_serializer="json",result_serializer="json",accept_content=["json"],task_time_limit=900,result_expires=3600)
app=FastAPI(title="Agentic Repair Engine")
@queue.task
def execute(case):
    fixtures=json.loads((Path(__file__).parent/"benchmark/fixtures.json").read_text())
    f=next(x for x in fixtures if x["name"]==case)
    public=script(case,f["public"]); adversarial=script(case,ORACLES[case])
    def verify(files):
        public_ok = container_test(files, public)
        return public_ok, public_ok and container_test(files, adversarial)
    embed=None
    if os.getenv("EMBEDDINGS_DIR"):
        from embeddings import onnx_embedder
        embed=onnx_embedder(os.environ["EMBEDDINGS_DIR"])
    return repair({"target.py":f["source"]},f"Fix {case}; examples {f['public']}",verify,Router(),embed=embed)
class Job(BaseModel):
    case: str
@app.post("/jobs",status_code=202)
def submit(job:Job):
    if job.case not in ORACLES: raise HTTPException(400,"Unknown case")
    return {"id":execute.delay(job.case).id}
@app.get("/jobs/{job_id}")
def status(job_id:str):
    task=queue.AsyncResult(job_id)
    return {"state":task.state,"result":task.result if task.successful() else None}
