import unittest

from repo_context import source_context


class SourceContextTests(unittest.TestCase):
    def test_traceback_and_definition_prioritize_actual_code(self):
        files = {
            "pkg/core.py": "import math\ndef compute_score(x):\n    return x + 1\n",
            "pkg/other.py": '"""compute_score compute_score compute_score."""\n',
        }
        issue = 'File "/runner/pkg/core.py", line 3\ncompute_score(10) is incorrect'
        context = source_context(files, issue)
        self.assertEqual(next(iter(context)), "pkg/core.py")
        self.assertIn("\n    return x + 1", context["pkg/core.py"])
