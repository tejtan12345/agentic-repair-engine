"""Reproduce a failing invoice example and produce a Markdown repair review."""
import argparse
import os
from pathlib import Path
import shutil

from ci_repair import repair_from_ci
from engine import GuidedRouter, Router


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use configured model endpoints")
    parser.add_argument("--output", type=Path, default=Path("ci-demo-review.md"))
    args = parser.parse_args()
    if not shutil.which("docker"):
        raise SystemExit("Docker CLI is required")
    files = {"invoice.py": "def total(amount, tax):\n    return amount / tax\n"}
    reference = {"invoice.py": "def total(amount, tax):\n    return amount + tax\n"}

    class Scripted:
        calls = 0
        def propose_edit(self, issue, source):
            self.calls += 1
            return reference

    endpoint = os.getenv("ESCALATION_MODEL_URL")
    escalation = Router(patch_url=endpoint, patch_model=os.getenv("ESCALATION_MODEL")) if endpoint else None
    model = GuidedRouter(escalation=escalation, comparison_fallback=True) if args.live else Scripted()
    public = "from invoice import total\nassert total(10, 0) == 10"
    independent = "from invoice import total\nassert total(20, 2) == 22"
    log = 'Traceback\n  File "invoice.py", line 2, in total\nZeroDivisionError'
    result = repair_from_ci(files, reference, log, "Invoice total should add amount and tax.",
                            public, independent, model, samples=3 if args.live else 1)
    report = [
        "# CI repair review", f"Proposal mode — {'live model' if args.live else 'scripted'}",
        f"Decision — **{result['status']}**", f"Model requests — {model.calls if args.live else 0}",
        "## Reproduction checks",
        *(f"- {name.replace('_', ' ')} — {'passed' if passed else 'failed'}"
          for name, passed in result.get("baseline", {}).items()),
    ]
    if result["status"] == "verified":
        report.extend(["## Verified diff", "```diff", result["unified_diff"].rstrip(), "```"])
    else:
        report.append(f"Reason — {result.get('reason', 'no candidate verified')}")
    args.output.write_text("\n\n".join(report) + "\n", encoding="utf-8")
    print(result["status"], args.output)
    return 0 if result["status"] == "verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())
