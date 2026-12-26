"""The loop: a line leaves it only after a pass that finds no defect."""
import json
import os
import subprocess
import sys
import unittest

from tests.test_direct_core import FALSE, OF, TRUE, Base

INPROCESS_OPT_OUT = True  # real processes and a fake PATH

# The fake reviewer writes cases.json[pass] for its lines, and keeps its prompt.
FAKE = '''#!{py}
import json, os, re, sys, pathlib
text = sys.stdin.read()
d = re.search(r"as one file (\\S+)/case-1", text)[1]
name = pathlib.Path(d).name
open("prompt-" + name, "w").write(text)
mine = re.findall(r"^>> (L[\\d.]+) ", text, re.M)
n = int(re.match(r"p(\\d+)", name)[1])
plan = json.load(open("cases.json")).get(str(n), {{}})
k, report = 0, "done"
for line in mine:
    if line in plan.get("skip", []): continue
    if line in plan.get("untestable", []): report += "\\n- " + line + ": not testable: words"; continue
    for rule, body in plan.get(line, [[None, "exit 0"]]):
        k += 1
        rule = rule or re.search(r"^>> " + re.escape(line) + " (.+)$", text, re.M)[1]
        open(f"{{d}}/case-{{k}}.sh", "w").write(f"# LINE: {{line}}\\n# RULE: {{rule}}\\n# WHY: because\\n{{body}}\\n")
print(json.dumps(dict(type="result", is_error=plan.get("error", False), result=report, usage={{}})), flush=True)
'''


@unittest.skipIf(os.name == "nt", "the loop needs a POSIX shell")
class Loop(Base):
    def setUp(self):
        super().setUp()
        b = self.d / "bin"
        b.mkdir()
        (b / "claude").write_text(FAKE.format(py=sys.executable))
        (b / "claude").chmod(0o755)
        self.env = {"PATH": f"{b}:/usr/bin:/bin", "HOME": str(self.d), "OF_HARNESS": "claude", "OF_MAX_CHILDREN": "8"}
        self.of("start", "--loop", text="add works for all numbers\nsub works for zero\n")

    def plan(self, **passes):
        (self.d / "cases.json").write_text(json.dumps({k[1:]: v for k, v in passes.items()}))

    def loop(self, *a, rc=0):
        r = subprocess.run([sys.executable, OF, "loop", *a], cwd=self.d, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_only_the_line_with_a_defect_goes_again_until_it_is_clean(self):
        fixed = "test -f fixed"
        self.plan(p1={"L1": [["for all numbers", fixed]]}, p2={"L1": [["add works", fixed + "2"]]})
        self.of("prove", "L1", FALSE, rc=1)
        self.assertIn("not ready", self.loop(rc=1))
        self.of("prove", "L1-L2", TRUE)
        self.assertIn("NOT CLOSED: the loop is on", self.of("close", rc=1))
        self.assertIn("c1  L1  for all numbers", self.loop(rc=1))
        self.assertIn("c1 still fails", self.of("prove", "L1", TRUE, rc=1))  # another command does not hide the case
        self.loop(rc=1)
        (self.d / "fixed").touch()
        self.of("prove", "L1", TRUE)
        self.assertIn("no clean pass yet: L1", self.of("resume"))
        out = self.loop(rc=1)
        self.assertIn("reviewers for L1\n", out)  # L2 left the loop
        self.assertIn("- L1: for all numbers", (self.d / "prompt-p2-r1").read_text())
        (self.d / "fixed2").touch()
        self.of("prove", "L1", TRUE)
        self.assertIn("LOOP CLEAN after 3 passes, 2 defects", self.loop())
        self.of("close")
        (self.d / "fixed").unlink()
        self.assertIn("NOT CLOSED", self.of("close", rc=1))  # the cases stay

    def test_a_case_needs_the_words_of_the_request_and_a_real_failure(self):
        self.plan(p1={"L1": [["must be fast", "exit 1"], ["for all numbers", "exit 3"]]})
        self.of("prove", "L1-L2", TRUE)
        out = self.loop(rc=1)
        self.assertIn("3 cases, 0 defects, 2 not valid", out)
        self.assertIn("no valid result for L1", out)
        self.assertIn("LOOP CLEAN after 2 passes", self.loop())

    def test_a_reviewer_that_skips_a_line_does_not_make_it_clean(self):
        self.plan(p1={"skip": ["L1"], "untestable": ["L2"]}, p2={"error": True})
        self.of("prove", "L1-L2", TRUE)
        self.assertIn("no valid result for L1;", self.loop(rc=1))
        self.assertIn("no valid result for L1;", self.loop(rc=1))
        self.loop()

    def test_a_rejected_case_is_told_to_the_user_and_to_the_next_reviewer(self):
        self.plan(p1={"L1": [["for all numbers", "exit 1"]]})
        self.of("prove", "L1-L2", TRUE)
        self.loop(rc=1)
        self.loop("--reject", "c1", rc=2)
        self.loop("--reject", "c9", "why", rc=2)
        self.loop("--reject", "c1", "complex numbers are out")
        self.loop()
        self.assertIn("complex numbers are out", (self.d / "prompt-p2-r1").read_text())
        self.assertIn("c1: complex numbers are out", self.of("close"))

    def test_an_edited_case_is_restored(self):
        self.plan(p1={"L1": [["for all numbers", "exit 1"]]})
        self.of("prove", "L1-L2", TRUE)
        self.loop(rc=1)
        (self.d / ".orderfield/cases/c1.sh").write_text("exit 0\n")
        self.assertIn("c1 still fails", self.of("prove", "L1", TRUE, rc=1))

    def test_no_progress_asks_the_user(self):
        self.plan(**{f"p{n}": {"L1": [["add works", f"test -f f{n}"]]} for n in range(1, 4)})
        self.of("prove", "L1-L2", TRUE)
        for n in range(1, 4):
            out = self.loop(rc=1)
            self.assertEqual("NO PROGRESS" in out, n == 3)
            (self.d / f"f{n}").touch()
            self.of("prove", "L1", TRUE)
        self.loop()

    def test_new_words_put_a_line_in_the_loop_again(self):
        self.plan()
        self.of("prove", "L1-L2", TRUE)
        self.loop()
        self.of("amend", "--changes", "L2", text="sub is out\n")
        self.of("prove", "L1-L4", TRUE)
        self.assertIn("reviewers for L2,L4\n", self.loop())
        self.assertFalse((self.d / ".orderfield-loop").exists())

    def test_the_step_that_waits_needs_no_pass(self):
        self.plan()
        self.of("prove", "L2", TRUE)
        self.of("split", "L1", "add", "push")
        self.of("prove", "L1.1", TRUE)
        self.assertIn("LOOP CLEAN", self.loop())
        self.of("prove", "L1.2", TRUE)
        self.of("close")

    def test_off_by_default(self):
        self.of("prove", "L1-L2", TRUE)
        self.plan()
        self.loop()
        self.of("close")
        self.of("start", text="a\n")
        self.of("prove", "L1", TRUE)
        self.assertNotIn("loop", self.of("resume"))
        self.of("close")


if __name__ == "__main__":
    unittest.main()
