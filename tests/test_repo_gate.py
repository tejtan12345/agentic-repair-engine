import unittest
from repo_repair import run
class FakeRouter:
    def __init__(self):self.calls=0
    def ask(self,role,prompt):
        self.calls+=1
        return {"cause":"bad value"} if role=="diagnosis" else {"a.py":"x=2"}
class RepoGate(unittest.TestCase):
    def test_reference_gate(self):
        r=FakeRouter()
        result=run({"a.py":"x=1"},{"a.py":"x=3"},"bug","public","independent",r,runner=lambda f,t:False)
        self.assertEqual(result["status"],"abstain")
        self.assertEqual(r.calls,0)
    def test_independent_gate_and_candidate(self):
        r=FakeRouter()
        result=run({"a.py":"x=1"},{"a.py":"x=2"},"bug","public","independent",r,runner=lambda f,t:f["a.py"]=="x=2")
        self.assertEqual(result["status"],"verified")
        self.assertEqual(r.calls,4)
