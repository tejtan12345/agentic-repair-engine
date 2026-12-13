import json
import unittest
from engine import apply_edits, apply_numbered_edits, repair, retrieve, validate
class Fake:
    def ask(self, role, prompt):
        return {"cause":"wrong constants"} if role=="diagnosis" else {"a.py":"x=2","b.py":"y=3"}
class Tests(unittest.TestCase):
    def test_retrieval(self):
        self.assertEqual(retrieve({"a":"tax rate","b":"weather"},"tax")[0],"a")
    def test_multifile(self):
        result=repair({"a.py":"x=1","b.py":"y=1"},"wrong constants",lambda f:(f["a.py"]=="x=2",f["b.py"]=="y=3"),Fake())
        self.assertEqual(result["status"],"verified")
        self.assertEqual(len(result["patch"]),2)
    def test_abstain(self):
        self.assertEqual(repair({"a.py":"x=1","b.py":"y=1"},"bug",lambda f:(True,False),Fake())["status"],"abstain")
    def test_scope(self):
        for patch in ({"../x.py":"x=2"},{"test_x.py":"x=2"},{"a.py":"! syntax"}):
            with self.assertRaises((ValueError,SyntaxError)): validate({"a.py":"x=1","test_x.py":"x=1"},patch)
    def test_compact_exact_edits_preserve_surrounding_source(self):
        files = {"a.py": "x=1\ny=2\n", "b.py": "z=3\n"}
        patch = apply_edits(files, {"edits": [
            {"path": "a.py", "old": "x=1", "new": "x=200"},
            {"path": "a.py", "old": "y=2", "new": "y=5"},
            {"path": "b.py", "old": "z=3", "new": "z=6"},
        ]})
        self.assertEqual(patch, {"a.py": "x=200\ny=5\n", "b.py": "z=6\n"})

    def test_compact_rejects_ambiguous_and_overlapping_spans(self):
        for old_spans in (["x"], ["x=1", "=1"]):
            source = "x=1\nx=2\n" if len(old_spans) == 1 else "x=1\n"
            with self.assertRaises(ValueError):
                apply_edits({"a.py": source}, {"edits": [
                    {"path": "a.py", "old": old, "new": "changed"} for old in old_spans
                ]})

    def test_compact_success_uses_one_model_call(self):
        class Router:
            calls = []
            def propose_edit(self, issue, files):
                self.calls.append("compact")
                return {"a.py": "x=2"}
            def ask(self, role, prompt):
                self.calls.append(role)
                raise AssertionError("fallback used")
        router = Router()
        result = repair({"a.py": "x=1"}, "fix x", lambda f: (True, f["a.py"] == "x=2"), router)
        self.assertEqual(router.calls, ["compact"])
        self.assertEqual(result["status"], "verified")

    def test_fallback_continues_without_diagnosis_and_skips_duplicate(self):
        class Router:
            def propose_edit(self, issue, files):
                return {"a.py": "x=2"}
            def ask(self, role, prompt):
                if role == "diagnosis":
                    raise ValueError("malformed diagnosis")
                return {"a.py": "x=2" if json.loads(prompt)["sample"] == 0 else "x=3"}
        verified = []
        def verify(files):
            verified.append(files["a.py"])
            return True, files["a.py"] == "x=3"
        result = repair({"a.py": "x=1"}, "fix x", verify, Router())
        self.assertEqual(verified, ["x=2", "x=3"])
        self.assertEqual(result["unique_verifications"], 2)
        self.assertEqual(result["patch"], {"a.py": "x=3"})

    def test_numbered_edits_preserve_line_endings_and_reject_overlap(self):
        source = {"a.py": "x = 1\r\ny = 2\r\n"}
        first = {"path": "a.py", "start": 1, "end": 1, "text": "x = 3"}
        self.assertEqual(apply_numbered_edits(source, {"edits": [first]}),
                         {"a.py": "x = 3\r\ny = 2\r\n"})
        for edits in ([first, first], [{**first, "end": 3}], [{**first, "start": True}]):
            with self.assertRaises(ValueError):
                apply_numbered_edits(source, {"edits": edits})

    def test_guided_retry_receives_public_failure_and_stops_on_success(self):
        class Guided:
            def __init__(self):
                self.feedback = []
            def propose_numbered(self, issue, files, feedback, attempt):
                self.feedback.append(feedback)
                return {"a.py": "x=2" if attempt == 0 else "x=3"}
        model = Guided()
        result = repair({"a.py": "x=1"}, "fix x", lambda f: (f["a.py"] == "x=3", True), model)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(len(model.feedback), 2)
        self.assertEqual(model.feedback[1]["reason"], "candidate failed the public regression examples")
        self.assertIn("+x=2", model.feedback[1]["previous_edit"])

    def test_comparison_fallback_uses_verifier_and_preserves_budget(self):
        class Guided:
            comparison_fallback = True
            def propose_numbered(self, issue, files, feedback, attempt):
                raise ValueError("no valid edit")
        files = {"a.py": "def f(x):\n    return x < 0\n"}
        result = repair(files, "include zero", lambda f: ("<=" in f["a.py"], True), Guided(), samples=1)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["trace"][-1]["stage"], "comparison_fallback")

    def test_comparison_fallback_precedes_expensive_retry(self):
        class Guided:
            comparison_fallback = True
            escalation = object()
            def __init__(self):
                self.calls = 0
            def propose_edit(self, issue, files):
                self.calls += 1
                raise ValueError("invalid first proposal")
            def propose_numbered(self, issue, files, feedback, attempt):
                raise AssertionError("fallback should precede the second model call")

        model = Guided()
        files = {"a.py": "def f(x):\n    return x < 0\n"}
        result = repair(files, "include zero", lambda f: ("<=" in f["a.py"], True), model)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(model.calls, 1)
        self.assertEqual(result["trace"][-1]["stage"], "comparison_fallback")

if __name__=="__main__": unittest.main()
