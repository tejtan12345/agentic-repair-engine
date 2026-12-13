import unittest

from protocol_repair import missing_length_candidate
from engine import repair, validate


class LengthProtocolTests(unittest.TestCase):
    def test_unique_field_used_by_getitem(self):
        files = {"things.py": "class Things:\n    def __getitem__(self, index):\n        return self.items[index]\n"}
        patch = missing_length_candidate(files, "Things should implement __len__")
        self.assertIn("return len(self.items)", patch["things.py"])
        self.assertEqual(validate(files, patch), patch)

    def test_ambiguous_backing_field_abstains(self):
        files = {"things.py": "class Things:\n    def __getitem__(self, i):\n        return self.items[i] or self.backup[i]\n"}
        self.assertIsNone(missing_length_candidate(files, "Things should implement __len__"))

    def test_engine_checks_protocol_candidate_before_model(self):
        class Offline:
            protocol_fallback = True
        files = {"things.py": "class Things:\n    def __getitem__(self, index):\n        return self.items[index]\n"}
        def verify(candidate):
            return "return len(self.items)" in candidate["things.py"], True
        result = repair(files, "Things should implement __len__", verify, Offline())
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["trace"][-1]["stage"], "length_protocol_fallback")

    def test_small_change_in_large_module_is_validated(self):
        large_source = ("# existing source\n" * 4000) + "value = 1\n"
        candidate = large_source.replace("value = 1", "value = 2")
        updated = validate({"module.py": large_source}, {"module.py": candidate})
        self.assertEqual(updated["module.py"], candidate)
        with self.assertRaises(ValueError):
            validate({"module.py": large_source}, {"module.py": candidate + ("# padding\n" * 1000)})
