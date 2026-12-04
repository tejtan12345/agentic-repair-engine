# Agentic Repair Engine

Independent repository-level Python repair prototype. Original project remains unchanged.

## Architecture

```mermaid
flowchart LR
  I[Issue and source files] --> R[BM25 plus optional embedding FAISS]
  R --> D[Diagnosis]
  D --> S[Parallel patch samples]
  S --> F[Deterministic scope and syntax filters]
  F --> P[Public tests in disposable container]
  P --> A[Independent oracle regression]
  A --> V{All pass?}
  V -->|Yes| H[Smallest passing patch / human review]
  V -->|No| N[Abstain]
```

The core accepts a mapping of existing relative Python paths to source, and supports up to five changed files per proposal. Model outputs are data, never shell commands. Candidate selection is deterministic (edit score then canonical JSON). The API is intentionally fixture-only; repository integrations can call the core with their own trusted verification harness. The operator supplies an independently authored oracle rather than allowing the patch model to define its own expected answers. A passing test suite is not proof of correctness.

## Reproduction

Python 3.12 recommended for optional packages. Core unit tests require only the standard library.

```sh
python -m unittest discover -s tests -v
python -m pip install -r requirements.txt
docker compose up -d redis
celery -A service.queue worker --loglevel=info --pool=solo
uvicorn service:app --host 127.0.0.1
streamlit run app.py
```

Use an OpenAI-compatible local server; set MODEL_URL (default http://127.0.0.1:8080/v1), MODEL_NAME, DIAGNOSIS_MODEL and PATCH_MODEL, and MODEL_KEY if required. Embedding retrieval is optional: pass sentence_embedder() from embeddings.py to repair. It uses a pinned MiniLM model and FAISS cosine search plus reciprocal-rank fusion. Install dependencies and obtain the model before use.

Run the scoped benchmark from repository root:

```sh
python benchmark_live.py --cases bitcount gcd --samples 2
```

Use a trusted Python container image, preferably pin by digest, and a dedicated worker host. The runner mounts candidate files read-only, uses a non-root uid, disables network/capabilities, limits process count, memory, CPU and wall clock. Docker is not a complete security boundary; do not expose the API publicly, run untrusted repositories on a sensitive host or provide secrets to containers. The worker and API use a private Redis connection. Do not run arbitrary trusted-test scripts supplied by untrusted callers.

## Benchmark evidence (2026-12-04)

| Experiment | Scope | Fully repaired | Held-out | Time | Calls |
|---|---|---:|---:|---:|---:|
| Historical ten-agent original | 8 | 6/8 | 43/47 | 43.08s median selection | 80 |
| New live model, JSON-constrained | 2 | 0 verified; unknown correctness | not run | 17.65s median full pipeline | 6 |

The first live attempt had JSON parse failures; the retry used response_format JSON object. Both cases abstained; all four patches were rejected by validation. The server was Qwen2.5-Coder-1.5B GGUF under llama.cpp. Docker was not installed on the evaluation machine, so candidate correctness and independent oracle execution could not be measured. These are genuine model calls and timing, but not a comparable repair accuracy or latency claim. See benchmark/live.json and benchmark/first-attempt.json for traces. The 4 unit tests passed locally, including a simulated two-file proposal and abstention; they are not live multi-file accuracy evidence.

The official SWE-bench Lite dataset and evaluation repository were inspected. Full evaluation or a real instance cannot be honestly scored without the Docker harness and dependencies. The QuixBugs two-case scope is an alternative experiment, **not SWE-bench**. Official resources: https://github.com/SWE-bench/SWE-bench and https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite.

## What is implemented vs pending

- Implemented and unit-tested: BM25, deterministic filtering, multi-file representation and selection, abstention, concurrent model requests (model server may serialize).
- Implemented but not exercised here: optional FAISS/MiniLM, Docker verification, Celery/Redis and Streamlit, CI and manually dispatched draft PR opener. Draft automation requires an existing operator-reviewed repair branch and repository permission to create PRs. No automatic commits or merges.
- Pending: actual isolated execution, repository-scale live repair and coverage, independent adversarial test generation/validation beyond fixed reference oracles, real SWE-bench, service deployment, end-to-end draft PR execution, broader security review, cost/token reporting.

## Attribution

Original benchmark: https://github.com/tejtan12345/agentic-python-repair-lab at commit 4da932fe7e207f4a2ebfe14d1f2df6cdcf573860; the V2 branch documents a three-stage unmeasured selection experiment. Original measurements are archival, not new results. QuixBugs fixtures are from https://github.com/jkoppel/QuixBugs, pinned 4257f44b0ff1181dedaedee6a447e133219fcebf. The fixture data retains its original MIT notice in benchmark/QUIXBUGS_LICENSE.txt; the archived baseline results are attributed to the original project. New code is MIT licensed.

