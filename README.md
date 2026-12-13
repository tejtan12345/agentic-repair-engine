# Agentic Repair Engine

Independent repository-level Python repair prototype. Original project remains unchanged.

## Compact repair path

The CLI and fixture API begin with one model call that combines diagnosis and a small source edit. The edit must identify an existing localized Python file and a unique literal span. Overlapping edits, invalid syntax and protected paths are rejected. A candidate that passes the public and independent suites ends the run. If the first candidate fails and the sample budget allows escalation, the engine requests optional diagnosis and samples the remaining full-file proposals in parallel. Duplicate candidates are verified once, public failures skip the independent suite, and an unresolved case abstains.

```mermaid
flowchart LR
  A[Rank relevant source] --> B[One compact edit request]
  B --> C[Validate and run both test suites]
  C -->|Pass| D[Return verified patch for review]
  C -->|Fail with budget| E[Diagnosis and parallel fallback proposals]
  E --> F[Deduplicate and verify]
  F -->|Pass| D
  F -->|No passing candidate| G[Abstain]
  C -->|Fail with no budget| G
```

A live Qwen2.5-Coder-1.5B GGUF run on three QuixBugs fixtures produced **one statically valid proposal in three model calls**. The JSON Schema variant took **7.67 seconds median** for generation plus static checks. The earlier JSON-object variant took **8.55 seconds median** with the same valid-proposal count. Each is a single three-case run, and neither measures end-to-end repair latency or verified accuracy. Docker was unavailable for this run. See [the schema trace](benchmark/compact-live.json) and [the JSON-object trace](benchmark/compact-json-object-live.json). With a compatible model endpoint running, use `python benchmark_compact.py` to reproduce the generation measurement.

## Numbered retry experiment

Pass `--guided` to the repository CLI to try the existing compact edit first, then use the rest of the candidate budget for feedback-driven numbered edits. The model receives the prior edit and a public-failure or validation category. Independent test details stay in the verifier. The default CLI retains the compact and full-file fallback pipeline.

The first matched run tested numbered edits from attempt one. On bitcount, GCD and quicksort, the compact control repaired 1/3 with 7 calls and the numbered-only arm repaired 0/3 with 9 calls. Both used the same Qwen model, Linux runner, fixtures, Docker tests, and three-call cap per bug. [Matched run](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/49042676197)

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

The core accepts a mapping of existing relative Python paths to source, and supports up to five changed files per proposal. Model outputs are data, never shell commands. Candidate selection is deterministic (edit score then canonical JSON). The API is intentionally fixture-only; the repository CLI below supports clean local Git checkouts and independently reviewed reference implementations. Repository integrations can also call the core with their own trusted verification harness. The operator supplies an independently authored oracle rather than allowing the patch model to define its own expected answers. A passing test suite is not proof of correctness.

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

Use an OpenAI-compatible local server; set MODEL_URL (default http://127.0.0.1:8080/v1), MODEL_NAME, DIAGNOSIS_MODEL, PATCH_MODEL, DIAGNOSIS_MODEL_URL and PATCH_MODEL_URL, and MODEL_KEY if required. Embedding retrieval is optional: pass sentence_embedder() from embeddings.py to repair. It uses a pinned MiniLM model and FAISS cosine search plus reciprocal-rank fusion. Install dependencies and obtain the model before use. Set EMBEDDINGS_DIR to enable the local ONNX model in the worker.

Run the scoped benchmark from repository root:

```sh
python benchmark_live.py --cases bitcount gcd --samples 2
```

Use a trusted Python container image, preferably pin by digest, and a dedicated worker host. The runner mounts candidate files read-only, uses a non-root uid, disables network/capabilities, limits process count, memory, CPU and wall clock. Docker is not a complete security boundary; do not expose the API publicly, run untrusted repositories on a sensitive host or provide secrets to containers. The worker and API use a private Redis connection. Do not run arbitrary trusted-test scripts supplied by untrusted callers.

## Repository CLI and independently validated tests

For a clean buggy Git checkout and a separately reviewed clean reference checkout, supply two distinct trusted test scripts (public and adversarial) and issue text:

    python repo_repair.py --repo BUGGY --reference REFERENCE --issue issue.txt --public public_check.py --adversarial oracle_check.py --output result.json --embeddings PATH_TO_MINILM

Both tests must pass on the independent reference and fail on the original before any model call. The reference and oracle are not sent to the model. Candidates must pass both suites. An unsuccessful gate abstains; the output records both commit IDs. The runner is Python-only and assumes a trusted Docker image with required dependencies preinstalled. It snapshots tracked Python files only; arbitrary projects with non-Python assets or build steps need a custom harness. Reference-gate logic is unit-tested with a simulated runner and passed actual Docker CI using a simulated model producing a two-file repair. A live arbitrary-repository repair is not yet measured.

## Benchmark evidence (2026-12-04)

| Experiment | Scope | Fully repaired | Held-out | Time | Calls |
|---|---|---:|---:|---:|---:|
| Historical ten-agent original | 8 | 6/8 | 43/47 | 43.08s median selection | 80 |
| New live model, JSON-constrained | 2 | 0 verified; unknown correctness | not run | 17.65s median full pipeline | 6 |
| Controlled candidate-ID fallback | 2 | 1/2 (one abstention) | 4/4 evaluated; 7 not run | 3.91s median sampling | 4 |

The first live attempt had JSON parse failures; the retry used response_format JSON object. Both cases abstained; all four patches were rejected by validation. The server was Qwen2.5-Coder-1.5B GGUF under llama.cpp. Docker was not installed on the evaluation machine, so candidate correctness and independent oracle execution could not be measured. These are genuine model calls and timing, but not a comparable repair accuracy or latency claim. See benchmark/live.json and benchmark/first-attempt.json for traces. A role-specific prompt retry also abstained on both cases (six calls, 21.76s median pipeline; benchmark/role-live.json). A stricter JSON Schema retry also abstained: two diagnosis calls failed JSON parsing, median pipeline 35.99s (benchmark/schema-live.json). The initial 4 core unit tests passed locally, including simulated two-file proposals and abstention. GitHub Actions subsequently passed both the core tests and the Docker integration test, which executes a deliberately buggy, overfit, and correct handwritten multi-file repair against separately authored tests. It is not live multi-file model accuracy evidence.

### Controlled model-choice fallback
A separate two-fixture experiment uses three explicitly enumerated source edits per case, not free-form model-written code. Two parallel live requests per case choose candidate IDs under a JSON enum schema. It recorded four valid calls, 2,263 total tokens, and a 3.91s median sampling pipeline (not comparable to the historical eight-case selection timing). The bitcount samples chose subtract; gcd samples chose swap. Replay in GitHub Actions tests only the sampled edits against public and independently specified oracles, then the untouched held-out split. The actual isolated CI replay confirmed both original programs failed public tests, the sampled bitcount patch failed public tests and was rejected, and the gcd swap passed both public and adversarial suites and all 4 held-out tests. Thus 1/2 fixtures were fully repaired, 1/2 abstained, 4/4 held-out tests were passed for the selected case and 7 held-out tests were not executed for the abstention. The replay log is archived in benchmark/controlled-replay.json with its [GitHub Actions job](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/47395322061/job/145259204127). The generation trace is benchmark/controlled-live.json; reproduce with python benchmark_controlled.py generate followed by python benchmark_controlled.py replay on a Docker-capable runner. This fallback is a restricted experiment, not general repository-level repair.

### Real SWE-bench Lite localization-only experiment
The official dev instance sqlfluff__sqlfluff-1625 was downloaded, with the SQLFluff repository checked out at the dataset base commit 14e1a23a3166b9a645a16de96f694c77a5d4abb7. 151 tracked non-test Python files were indexed. BM25 found the actual changed file at rank 1 in 0.135s; actual MiniLM ONNX + FAISS hybrid found it at rank 2 in 12.428s including embedding and index creation. The issue explicitly mentions rule L031, so this is a favorable lookup; it does not prove semantic retrieval superiority. The gold patch was read only after rankings. There was no patch attempt or official resolved score for this instance. See benchmark/swe-localization.json and swe_localize.py. Official resources: https://github.com/SWE-bench/SWE-bench and https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite.

Reproduce localization using the dataset-server dev row at offset 0 and the pinned checkout:

    git clone https://github.com/sqlfluff/sqlfluff.git
    git -C sqlfluff checkout 14e1a23a3166b9a645a16de96f694c77a5d4abb7
    curl "https://datasets-server.huggingface.co/rows?dataset=princeton-nlp%2FSWE-bench_Lite&config=default&split=dev&offset=0&length=1" -o swe-row.json
    python swe_localize.py --row swe-row.json --repo sqlfluff --embeddings PATH_TO_MINILM

Use tokenizer.json and onnx/model.onnx from all-MiniLM-L6-v2 revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41, saved as tokenizer.json and model.onnx in PATH_TO_MINILM. The actual run used faiss-cpu 1.16.0, ONNX Runtime 1.32.0, tokenizers 0.23.3 and NumPy 2.5.5.

## What is implemented vs pending

- Implemented and tested: BM25, deterministic filtering, multi-file representation and selection, abstention, concurrent model requests (model server may serialize), actual MiniLM/FAISS hybrid retrieval, Docker independent oracle integration on GitHub Actions.
- Implemented: Celery/Redis and Streamlit, CI and manually dispatched draft PR opener. The [verified CI run](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/47396032869) passed all three jobs: seven core unit tests; real Docker independent-oracle and two-file repository gates plus controlled benchmark replay; real FastAPI, Redis, Celery worker, Docker and Streamlit smoke test with a simulated model endpoint. Deployment and live model service operation remain unverified. Draft automation requires an existing operator-reviewed repair branch and repository permission to create PRs. Use python prepare_review.py RESULT.json --repo PATH --branch repair/NAME --base EXPECTED_SHA to prepare a clean local branch; inspect the diff, commit and push manually, then dispatch the draft workflow. No automatic commits or merges. The real [draft workflow dispatch](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/47396378120) was blocked by the repository policy disallowing Actions-created PRs. That security setting was not changed. An authorized operator created [draft PR #1](https://github.com/tejtan12345/agentic-repair-engine/pull/1) instead, containing the verified GCD patch artifact for human review only; it remains unmerged.
- Pending: free-form live model patches verified in an isolated environment, repository-scale live repair and coverage, independent adversarial test generation/validation beyond fixed reference oracles, official SWE-bench resolution, service deployment, successful automatic draft PR creation (repository policy blocks it), broader security review, cost/token reporting.

## Attribution

Original benchmark: https://github.com/tejtan12345/agentic-python-repair-lab at commit 4da932fe7e207f4a2ebfe14d1f2df6cdcf573860; the V2 branch documents a three-stage unmeasured selection experiment. Original measurements are archival, not new results. QuixBugs fixtures are from https://github.com/jkoppel/QuixBugs, pinned 4257f44b0ff1181dedaedee6a447e133219fcebf. The fixture data retains its original MIT notice in benchmark/QUIXBUGS_LICENSE.txt; the archived baseline results are attributed to the original project. New code is MIT licensed.

## Comparison-boundary fallback

With the optional stronger endpoint configured, the repository CLI can try at most six strict/inclusive comparison edits after model attempts fail. Enable this with the comparison-fallback flag. Every candidate must pass the usual public and independent regression suites. The benchmark additionally evaluates untouched held-out cases.

The recorded Linux/Docker run repaired all three scoped algorithms in seven model calls. The 1.5B model repaired bitcount, the 7B model repaired GCD, and the deterministic fallback repaired quicksort by preserving duplicate pivot values. Quicksort's 7B request timed out. Median decision and total benchmark times were 42.92 s and 44.86 s respectively, and quicksort took 68.95 s including the reproduction and holdout checks. These results cover three curated correctness fixtures. [Live benchmark and artifact](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/49046963915)

## Synthetic 1,000-case comparison benchmark

Run python benchmark_synthetic.py to reproduce the benchmark. It measures the deterministic comparison fallback across five generated bug families. Each candidate sees separate public and independent examples. Two held-out examples run after selection. The report includes verified repairs, abstentions, incorrect accepts, and timings. It exercises the existing comparison candidate generator with trusted local fixtures. The live model and Docker integration benchmarks are separate.

## CI failure repair

Save a failed Pytest log with traceback output and use the repository repair CLI:

```sh
python repo_repair.py --repo BUGGY --reference REFERENCE --issue issue.txt --ci-log pytest.log --public public_check.py --adversarial independent_check.py --output ci-review.json
```

Supply clean source and independently reviewed reference checkouts, a short issue description, and distinct trusted regression scripts. The log provides tracked source paths, lines and function names. Only those extracted locations and the operator's issue text supplement the model's source context. Missing traceback evidence returns an abstention. A verified review report includes the patch, unified diff, commit IDs and reproduction checks. The operator can review the result locally and use prepare_review.py to prepare a branch.

The isolated integration demo captures a real Pytest failure on a small invoice repository, replays it through the repair workflow, and runs public and independent assertions in Docker. The demo uses a scripted proposal to isolate the CI integration from model variability. The live model benchmark is tracked separately.

## Review workflow and guardrails

```mermaid
flowchart LR
    A[Pytest failure] --> B[Traceback and reproduction]
    B --> C[AST import graph and BM25 or FAISS]
    C --> D[1.5B compact multi-file edits]
    D --> E[Compile and public example checks]
    E --> F[Docker public and independent tests]
    F -->|Verified| G[Markdown review and candidate diff]
    F -->|Retry budget remains| H[Comparison edits and 7B escalation]
    H --> E
    F -->|No verified candidate| I[Abstain]
```

Run **python demo_ci_repair.py** with Docker for a scripted, verified review report. Add **--live** with MODEL_URL configured to generate the patch live. ESCALATION_MODEL_URL optionally enables a stronger final model. Both models support structured multi-hunk patches across localized files using the compact edit protocol. The whole-module rewrite experiment is optional and limited to one file.

The static hardcoding check matches newly added input-equality branches returning literal answers from simple public assertions. More complex test overfitting can evade this heuristic, so independent tests remain the acceptance gate. Run **python benchmark_traps.py** for five cases in each of three guardrail categories. [Synthetic fallback raw results](benchmark/synthetic-1000.json).

Resume wording supported by earlier evidence: built a Python CI repair assistant with traceback localization, bounded model escalation, and isolated regression verification. Repaired three scoped algorithm bugs in five model calls. The 68.95 s to 13.58 s improvement refers to quicksort alone. The 1,000-case synthetic run measured only deterministic comparison fallback.

## Expanded benchmark results

| Evaluation | Actual result | Evidence |
|---|---|---|
| Full QuixBugs Python | 6/40 passed the upstream suite, 34 abstained, 40 live model calls, 10.35 s median per task | [Eight-shard run](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/49070355277) |
| Guardrail traps | 15/15 abstained, five public-answer branches rejected and ten stopped before generation | [Docker run and review artifact](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/49069696242) |
| SWE-bench Lite SQLFluff pilot | One attempt. Relevant file outside top three and model timed out. No candidate was evaluated by the official harness. | [Pilot](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/49070253371) |

The 40-task score uses one live 1.5B call per bug and permits bounded comparison edits. It checks the upstream suite and does not measure independent held-out accuracy. QuixBugs trace failure categories are candidate events and can occur more than once per bug. The 30-task SWE-bench Lite evaluation and the matched original-engine comparison remain open. [Per-case summary](benchmark/expanded-summary.json)

## Repository benchmark follow-up

Inspired by [Aider's repository map](https://aider.chat/docs/repomap.html), the improved benchmark uses a Python AST symbol index, traceback path boosts, and a bounded source-only context. On the same 30 tasks, a changed file appeared in the top three on **20/30**, up from **9/30**. The 7B rerun resolved **0/30**, with two candidates reaching official evaluation. [7B run](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/49072000394) · [Raw outcomes](benchmark/swe-lite-30-v2-results.json)

A separate, task-informed protocol fallback resolved **scikit-learn__scikit-learn-13439** in the official SWE-bench harness with zero model calls. It generated a length method using evidence from the indexing implementation and existing size checks. This targeted result is separate from the blind model run. The repository CLI enables the verified fallback with **--protocol-fallback**. [Official evaluation run](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/49074370113)
