import unittest

from ci_repair import locate, repair_from_ci


class CIRepairTests(unittest.TestCase):
    def test_traceback_to_review_evidence(self):
        buggy = {"src/calc.py": "def total(a, b):\n    return a-b\n"}
        reference = {"src/calc.py": "def total(a, b):\n    return a+b\n"}
        log = 'Traceback\n  File "/runner/work/demo/src/calc.py", line 2, in total\nAssertionError\nSECRET_LOG_VALUE'
        class ScriptedRouter:
            def ask(self, role, prompt):
                if "total" not in prompt or "SECRET_LOG_VALUE" in prompt:
                    raise AssertionError("traceback evidence was not sanitized")
                return {"cause": "wrong operator"} if role == "diagnosis" else reference

        result = repair_from_ci(buggy, reference, log, "Incorrect total",
                                "public", "independent", ScriptedRouter(),
                                runner=lambda files, suite: files == reference, samples=1)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["locations"], [{"path": "src/calc.py", "line": 2, "function": "total"}])
        self.assertIn("+    return a+b", result["unified_diff"])

    def test_unmatched_log_abstains_without_model_or_runner(self):
        result = repair_from_ci({"calc.py": "x=1"}, {}, "FAILED elsewhere.py:2:",
                                "bug", "public", "independent", None)
        self.assertEqual(result["reason"], "no_tracked_traceback_location")

    def test_pytest_location(self):
        source = {"pkg/core.py": "def main():\n    raise ValueError()\n"}
        self.assertEqual(locate("pkg/core.py:2: ValueError", source)[0]["function"], "main")
