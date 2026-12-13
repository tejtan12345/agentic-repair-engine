import unittest

from patch_checks import public_examples, related_files, suspicious_branches
from engine import validate


class PatchCheckTests(unittest.TestCase):
    def test_caller_and_callee_enter_context(self):
        files = {
            "p/core.py": "from .helper import f",
            "p/helper.py": "def f(): pass",
            "p/caller.py": "from p.core import run",
            **{f"noise{i}.py": "" for i in range(7)},
        }
        ranked = ["p/core.py", *[f"noise{i}.py" for i in range(7)], "p/helper.py", "p/caller.py"]
        result = related_files(files, ranked, limit=5)
        self.assertIn("p/helper.py", result)
        self.assertIn("p/caller.py", result)

    def test_public_literal_hardcoding_and_unchanged_branch(self):
        original = "def f(x):\n    return x-1"
        candidate = "def f(x):\n    if x == 10:\n        return 11\n    return x-1"
        known = public_examples("assert f(10) == 11")
        self.assertTrue(suspicious_branches(original, candidate, known))
        self.assertFalse(suspicious_branches(candidate, candidate + "\n", known))

    def test_compile_rejects_top_level_return(self):
        with self.assertRaises(SyntaxError):
            validate({"a.py": "x=1"}, {"a.py": "return 2"})
