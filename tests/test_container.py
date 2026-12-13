"""Integration tests: real Docker execution with trusted handwritten source only."""
import os
import unittest
import shutil
from engine import container_test

@unittest.skipUnless(os.getenv("REPAIR_DOCKER_TEST")=="1", "Docker integration is opt-in")
class Integration(unittest.TestCase):
    def test_independent_oracle(self):
        self.assertIsNotNone(shutil.which("docker"))
        public="from calc import total\nassert total(2,3)==5"
        independent="from calc import total\nassert total(-2,3)==1\nassert total(0,0)==0"
        buggy={"calc.py":"def total(a,b): return a-b"}
        overfit={"calc.py":"def total(a,b): return 5"}
        fixed={"calc.py":"from helper import add\ndef total(a,b): return add(a,b)","helper.py":"def add(a,b): return a+b"}
        self.assertFalse(container_test(buggy,public))
        self.assertTrue(container_test(overfit,public))
        self.assertFalse(container_test(overfit,independent))
        self.assertTrue(container_test(fixed,public))
        self.assertTrue(container_test(fixed,independent))
    def test_repository_reference_gate(self):
        from repo_repair import run
        class FixedModel:
            def ask(self,role,prompt):
                return {"cause":"wrong constants"} if role=="diagnosis" else {"calc.py":"from helper import add\ndef total(a,b):return add(a,b)","helper.py":"def add(a,b):return a+b"}
        buggy={"calc.py":"from helper import add\ndef total(a,b):return add(a,b)-1","helper.py":"def add(a,b):return a-b"}
        reference={"calc.py":"from helper import add\ndef total(a,b):return add(a,b)","helper.py":"def add(a,b):return a+b"}
        public="from calc import total\nassert total(2,3)==5"
        adversarial="from calc import total\nassert total(-2,3)==1"
        result=run(buggy,reference,"wrong total",public,adversarial,FixedModel(),samples=2)
        self.assertEqual(result["status"],"verified")
        self.assertEqual(len(result["patch"]),2)
        self.assertEqual(result["baseline"],{"reference_public":True,"reference_adversarial":True,"buggy_public":False,"buggy_adversarial":False})

    def test_quicksort_comparison_fallback_on_all_suites(self):
        import json
        from pathlib import Path
        from benchmark_live import ORACLES, script
        from engine import repair

        class NoModelProposal:
            comparison_fallback = True
            def propose_numbered(self, issue, files, feedback, attempt):
                raise ValueError("simulated model abstention")

        name = "quicksort"
        fixtures = json.loads((Path(__file__).resolve().parents[1] / "benchmark/fixtures.json").read_text())
        fixture = next(row for row in fixtures if row["name"] == name)
        files = {"target.py": fixture["source"]}
        public = script(name, fixture["public"])
        independent = script(name, ORACLES[name])

        def verify(candidate):
            passes_public = container_test(candidate, public)
            return passes_public, passes_public and container_test(candidate, independent)

        self.assertFalse(container_test(files, public))
        result = repair(files, name, verify, NoModelProposal(), samples=1)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["trace"][-1]["stage"], "comparison_fallback")
        self.assertTrue(container_test(result["patch"], script(name, fixture["holdout"])))
        print("QUICKSORT_VERIFIED", len(fixture["public"]), len(ORACLES[name]), len(fixture["holdout"]))

    def test_pytest_failure_to_docker_review(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path
        from ci_repair import repair_from_ci

        buggy = {"invoice.py": "def total(amount, tax):\n    return amount / tax\n"}
        fixed = {"invoice.py": "def total(amount, tax):\n    return amount + tax\n"}
        public = "from invoice import total\nassert total(10,0) == 10"
        independent = "from invoice import total\nassert total(20,2) == 22"
        with tempfile.TemporaryDirectory() as working:
            root = Path(working)
            (root / "invoice.py").write_text(buggy["invoice.py"], encoding="utf-8")
            (root / "test_invoice.py").write_text(
                "from invoice import total\ndef test_total(): assert total(10,0) == 10\n",
                encoding="utf-8",
            )
            failed = subprocess.run([sys.executable, "-m", "pytest", "-q", "--color=no"],
                                    cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)

        class ScriptedProposal:
            def propose_edit(self, issue, files):
                return fixed

        result = repair_from_ci(buggy, fixed, failed.stdout, "Incorrect invoice totals",
                                public, independent, ScriptedProposal(), samples=1)
        self.assertEqual(result["status"], "verified")
        self.assertTrue(any(row["function"] == "total" for row in result["locations"]))
        self.assertEqual(result["baseline"], {
            "reference_public": True, "reference_adversarial": True,
            "buggy_public": False, "buggy_adversarial": False,
        })
        self.assertIn("+    return amount + tax", result["unified_diff"])
        print("CI_REPAIR_VERIFIED pytest_failed=true docker_verified=true proposal=scripted")

