import unittest

from protocol_repair import missing_length_candidate
from engine import validate


class LengthProtocolTests(unittest.TestCase):
    def test_unique_field_used_by_getitem(self):
        files = {"things.py": "class Things:\n    def __getitem__(self, index):\n        return self.items[index]\n"}
        patch = missing_length_candidate(files, "Things should implement __len__")
        self.assertIn("return len(self.items)", patch["things.py"])
        self.assertEqual(validate(files, patch), patch)

    def test_ambiguous_backing_field_abstains(self):
        files = {"things.py": "class Things:\n    def __getitem__(self, i):\n        return self.items[i] or self.backup[i]\n"}
        self.assertIsNone(missing_length_candidate(files, "Things should implement __len__"))
