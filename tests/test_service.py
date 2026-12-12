import json
import os
import threading
import time
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

@unittest.skipUnless(os.getenv("REPAIR_SERVICE_TEST")=="1", "Service integration is opt-in")
class ServiceIntegration(unittest.TestCase):
    def test_queue_api_dashboard(self):
        from celery.contrib.testing.worker import start_worker
        from fastapi.testclient import TestClient
        from service import app, queue
        from streamlit.testing.v1 import AppTest
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                req=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if req["response_format"]["type"] == "json_schema":
                    obj = {"edits": [{"path": "target.py", "old": "n ^= n - 1", "new": "n &= n - 1"}]}
                else:
                    self.send_error(500, "unexpected fallback")
                    return
                raw=json.dumps({"choices":[{"message":{"content":json.dumps(obj)}}]}).encode()
                self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
            def log_message(self,*args): pass
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        previous=os.environ.get("MODEL_URL")
        os.environ["MODEL_URL"]=f"http://127.0.0.1:{server.server_port}/v1"
        try:
            with start_worker(queue,perform_ping_check=False,pool="solo"):
                client=TestClient(app)
                self.assertEqual(client.post("/jobs",json={"case":"unknown"}).status_code,400)
                response=client.post("/jobs",json={"case":"bitcount"})
                self.assertEqual(response.status_code,202)
                job_id=response.json()["id"]
                for _ in range(60):
                    result=client.get("/jobs/"+job_id).json()
                    if result["state"] in ("SUCCESS","FAILURE"): break
                    time.sleep(1)
                self.assertEqual(result["state"],"SUCCESS")
                self.assertEqual(result["result"]["status"],"verified")
                fixture_path = Path(__file__).resolve().parents[1] / "benchmark" / "fixtures.json"
                fixtures = json.loads(fixture_path.read_text(encoding="utf-8"))
                buggy = next(row["source"] for row in fixtures if row["name"] == "bitcount")
                self.assertEqual(result["result"]["patch"]["target.py"], buggy.replace("n ^= n - 1", "n &= n - 1"))
                self.assertEqual(result["result"]["unique_verifications"], 1)
                self.assertEqual(len(result["result"]["trace"]), 1)
            self.assertFalse(AppTest.from_file(str(Path(__file__).resolve().parent.parent/"app.py")).run().exception)
        finally:
            server.shutdown(); server.server_close()
            if previous is None: os.environ.pop("MODEL_URL",None)
            else: os.environ["MODEL_URL"]=previous
