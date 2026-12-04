import unittest
from engine import repair, retrieve, validate, container_test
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
if __name__=="__main__": unittest.main()
