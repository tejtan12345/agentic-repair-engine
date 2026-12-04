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
