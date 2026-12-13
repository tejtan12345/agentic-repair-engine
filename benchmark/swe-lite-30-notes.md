
## SWE-bench Lite 30-task run

The [frozen cohort](benchmark/swe-lite-30-manifest.json) covers five source repositories and was evaluated with a single compact Qwen2.5-Coder-1.5B request per issue. The run resolved **0/30**. The engine abstained on 29 tasks. One candidate reached the official evaluator and did not resolve its task. All ten runner jobs completed.

The changed-file hit rate was 6/30 at rank one and 9/30 in the three shown files. Median wall time per task was 46.49 s including checkout, generation, and official evaluation where applicable. The abstentions comprised 18 model timeouts, 8 edit or validation errors, and 3 JSON parse errors. This is a curated subset result, so it should not be compared directly with full-suite leaderboard scores. [Raw per-task summary](benchmark/swe-lite-30-results.json) · [Workflow logs and shard artifacts](https://github.com/tejtan12345/agentic-repair-engine/actions/runs/49071382902)
