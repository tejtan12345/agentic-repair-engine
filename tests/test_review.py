import subprocess
import tempfile
import unittest
from pathlib import Path
from prepare_review import prepare

class ReviewTest(unittest.TestCase):
    def test_clean_branch_and_no_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def git(*args): return subprocess.check_output(["git","-C",tmp,*args],text=True).strip()
            git("init","-b","main")
            (root/"source.py").write_text("x=1\n")
            git("add","source.py")
            git("-c","user.name=Test","-c","user.email=test@example.invalid","commit","-m","initial")
            base=git("rev-parse","HEAD")
            with self.assertRaises(ValueError):
                prepare(root,{"status":"abstain"},"repair/test",base)
            prepare(root,{"status":"verified","patch":{"source.py":"x=2\n"}},"repair/test",base)
            self.assertEqual(git("branch","--show-current"),"repair/test")
            self.assertEqual(git("rev-parse","HEAD"),base)
            self.assertEqual((root/"source.py").read_text(),"x=2\n")
