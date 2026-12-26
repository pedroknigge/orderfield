import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OF = str(Path(__file__).resolve().parents[1] / "scripts/of.py")
TRUE, FALSE = f'"{sys.executable}" -c "pass"', f'"{sys.executable}" -c "raise SystemExit(1)"'

SESSION = {k: os.environ.get(k) for k in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "OPENCODE_SESSION_ID")}

INPROCESS_OPT_OUT = True  # real processes: locks, signals, and the engine choice


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name).resolve()

    def of(self, *a, text=None, rc=0, cwd=None):
        env = {k: v for k, v in os.environ.items() if v != SESSION.get(k)}  # not the session that runs the tests
        r = subprocess.run([sys.executable, OF, *a], cwd=cwd or self.d, input=text or "", text=True, encoding="utf-8", capture_output=True, env=env)
        if rc is not None:
            self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def log(self):
        return self.d / ".orderfield/log.jsonl"


class Core(Base):
    def test_every_nonblank_line_is_kept_verbatim(self):
        text = "Prosa con regla.\n\n- ítem ñ\n\tcódigo  x\n"
        out = self.of("start", text=text)
        self.assertEqual((self.d / ".orderfield/ORDER.md").read_text(encoding="utf-8"), text)
        self.assertIn("0/3 lines", out)

    def test_close_needs_every_line_and_runs_the_proof_again(self):
        self.of("start", text="a\nb\n")
        self.assertIn("NOT CLOSED: L1-L2", self.of("close", rc=1))
        flag = self.d / "flag"
        flag.touch()
        self.of("prove", "L1", f'"{sys.executable}" -c "open(\'flag\')"')
        self.of("note", "L2", "context")
        self.assertIn("L2: context", self.of("close"))
        flag.unlink()
        self.assertIn("NOT CLOSED: L1", self.of("close", rc=1))

    def test_failed_proof_and_gap_block_close(self):
        self.of("start", text="a\nb\n")
        self.of("prove", "L1", FALSE, rc=1)
        self.of("note", "L2", "not needed", "--gap")
        self.assertIn("NOT CLOSED: L1-L2", self.of("close", rc=1))

    def test_amend_opens_the_changed_line(self):
        self.of("start", text="a\nb\n")
        self.of("prove", "L1-L2", TRUE)
        out = self.of("amend", "--changes", "L2", text="b is now c\n")
        self.assertIn("[ ] L2 b   <- changed by L4", out)
        self.assertIn("[x] L1", out)
        self.assertIn("already holds", self.of("amend", text="b is now c\n"))

    def test_direct_edit_of_the_order_is_restored(self):
        self.of("start", text="a\nb\n")
        p = self.d / ".orderfield/ORDER.md"
        os.chmod(p, 0o644)
        p.write_text("a\n")
        out = self.of("resume")
        self.assertIn("restored", out)
        self.assertEqual(p.read_text(), "a\nb\n")

    def test_cut_between_log_and_order_is_finished(self):
        self.of("start", text="a\n")
        self.of("amend", text="b\n")
        p = self.d / ".orderfield/ORDER.md"
        os.chmod(p, 0o644)
        p.write_text("a\n")
        self.assertIn("L3 b", self.of("resume"))

    def test_half_written_log_line_does_not_lose_the_next_event(self):
        self.of("start", text="a\n")
        with open(self.log(), "a") as f:
            f.write('{"k":"pro')
        self.of("prove", "L1", TRUE)
        self.assertIn("1/1 lines", self.of("resume"))

    def test_two_sessions_start_together(self):
        with ThreadPoolExecutor(6) as x:
            list(x.map(lambda _: self.of("start", text="a\n"), range(6)))
        self.assertEqual(sum('"start"' in s for s in self.log().read_text().splitlines()), 1)

    def test_parallel_proofs_are_all_recorded(self):
        self.of("start", text="\n".join("abcdefgh") + "\n")
        with ThreadPoolExecutor(8) as x:
            list(x.map(lambda i: self.of("prove", f"L{i}", TRUE), range(1, 9)))
        self.assertIn("8/8 lines", self.of("resume"))

    def test_works_from_a_subdirectory(self):
        self.of("start", text="a\n")
        (self.d / "x").mkdir()
        self.assertIn("L1 a", self.of("resume", cwd=self.d / "x"))

    def test_bad_input(self):
        self.of("resume", rc=3)
        self.of("start", text=" \n", rc=2)
        self.of("start", text="a\n")
        for bad in ("L9", "x", "L1-"):
            self.of("prove", bad, TRUE, rc=2)

    def test_a_v1_field_is_not_touched(self):
        (self.d / ".orderfield").mkdir()
        (self.d / ".orderfield/ORDER.json").write_text("{}")
        self.assertIn("1.x field", self.of("start", text="a\n", rc=2))
        self.assertIn("ORDER.id is required", self.of("resume", rc=1))  # the 1.x kernel answers

    def test_field_is_ignored_by_git(self):
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        self.of("start", text="a\n")
        r = subprocess.run(["git", "status", "--short"], cwd=self.d, capture_output=True, text=True)
        self.assertEqual(r.stdout, "")

    def test_log_is_json_lines(self):
        self.of("start", text="a\n")
        self.of("prove", "L1", TRUE)
        self.assertEqual([json.loads(s)["k"] for s in self.log().read_text().splitlines()], ["start", "proof"])

    def test_line_separators_in_the_message_do_not_cut_the_log(self):
        text = "a\u2028b\u2029c\x85d\n"
        self.of("start", text=text)
        self.of("amend", text="pay in EUR\u2028never USD\n")
        self.assertNotIn("restored", self.of("resume"))
        self.assertIn("never USD", (self.d / ".orderfield/ORDER.md").read_text(encoding="utf-8"))
        self.of("start", text="other\n")
        self.assertIn("pay in EUR", self.of("resume"))

    def test_amend_that_is_part_of_an_old_line_is_kept(self):
        self.of("start", text="Do not use tabs.\n")
        self.of("prove", "L1", TRUE)
        self.assertIn("[ ] L1", self.of("amend", "--changes", "L1", text="use tabs\n"))
        self.of("amend", text="new\n")
        self.assertIn("nothing was added", self.of("amend", text="new\n"))

    def put_1x(self, rel, closed=False):
        p = self.d / ".orderfield" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"spec_closed": closed}))
        return p

    def test_start_does_not_hide_an_open_1x_field(self):
        p = self.put_1x("fields/ord_1/ORDER.json")
        self.assertIn("open 1.x field", self.of("start", text="a\n", rc=2))
        sub = self.d / "sub"
        sub.mkdir()
        self.assertIn("open 1.x field", self.of("start", text="a\n", rc=2, cwd=sub))
        p.write_text(json.dumps({"spec_closed": True}))
        self.of("start", text="a\n")
        self.assertIn("0/1 lines", self.of("resume"))

    def slow(self, *a):
        p = subprocess.Popen([sys.executable, OF, *a], cwd=self.d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(p.stdout.close)
        for _ in range(200):
            if (self.d / "go").exists():
                return p
            time.sleep(.02)
        self.fail("the command did not start")

    WAIT = f'"{sys.executable}" -c "import time; open(\'go\', \'w\'); time.sleep(1)"'

    def test_line_changed_during_its_proof_stays_open(self):
        self.of("start", text="a\nb\n")
        p = self.slow("prove", "L1-L2", self.WAIT)
        self.of("amend", "--changes", "L1", text="a is different\n")
        out = p.communicate(timeout=20)[0]
        self.assertEqual(p.returncode, 1, out)
        out = self.of("resume")
        self.assertIn("[ ] L1", out)
        self.assertIn("[x] L2", out)

    def test_line_added_during_close_blocks_it(self):
        self.of("start", text="a\n")
        self.of("prove", "L1", self.WAIT)
        (self.d / "go").unlink()
        p = self.slow("close")
        self.of("amend", text="also b\n")
        out = p.communicate(timeout=20)[0]
        self.assertEqual(p.returncode, 1, out)
        self.assertNotIn("CLOSED.", out.replace("NOT CLOSED", ""))

    def test_deleted_order_is_restored(self):
        self.of("start", text="a\n")
        (self.d / ".orderfield/ORDER.md").unlink()
        self.assertIn("[ ] L1 a", self.of("resume"))

    def test_repository_below_a_field_does_not_use_it(self):
        self.of("start", text="a\n")
        (self.d / "sub/.git").mkdir(parents=True)
        self.assertIn("no field here", self.of("resume", rc=3, cwd=self.d / "sub"))

    def test_resume_json(self):
        self.of("start", text="a\nb\n")
        self.of("prove", "L1", TRUE)
        self.assertEqual(json.loads(self.of("resume", "--json"))["open"], [2])

    def test_each_part_of_a_split_line_needs_proof(self):
        self.of("start", text="update all and if all is good push\nb\n")
        self.assertIn("[ ] L1.2 push", self.of("split", "L1", "update", "push"))
        self.of("prove", "L1.1,L2", TRUE)
        self.assertIn("NOT CLOSED: L1.2.", self.of("close", rc=1))
        self.of("prove", "L1", TRUE)  # the line names all its parts
        self.assertIn("CLOSED", self.of("close"))
        self.assertEqual((self.d / ".orderfield/ORDER.md").read_text(), "update all and if all is good push\nb\n")

    def test_split_removes_the_old_proof_and_new_words_remove_the_split(self):
        self.of("start", text="a\nb\n")
        self.of("prove", "L1-L2", TRUE)
        self.assertIn("1/3 lines", self.of("split", "L1", "x", "y"))
        self.of("prove", "L1.1-L1.2", TRUE)
        out = self.of("amend", "--changes", "L1.2", text="a is c\n")
        self.assertIn("[ ] L1 a   <- changed by L4", out)
        self.assertNotIn("L1.1", out)

    def test_split_needs_one_line_and_two_parts(self):
        self.of("start", text="a\nb\n")
        self.of("split", "L1", "x", rc=2)
        self.of("split", "L1-L2", "x", "y", rc=2)
        self.of("split", "L1", "x", " ", rc=2)

    def test_part_split_again_during_its_proof_stays_open(self):
        self.of("start", text="a\n")
        self.of("split", "L1", "x", "y")
        out = self.of("prove", "L1.1", f'"{sys.executable}" "{OF}" split L1 p q', rc=1)
        self.assertIn("L1.1 changed while the command ran", out)
        self.assertIn("0/2 lines", self.of("resume"))

    def test_exception_keeps_the_proof_and_close_prints_it(self):
        self.of("start", text="update all\n")
        self.of("note", "--except", "L1", "ts 7: peer")
        out = self.of("close", rc=1)  # an exception is no proof
        self.assertIn("NOT CLOSED", out)
        self.assertIn("L1: the exception is stored. The rest of the line still needs a proof: of prove L1", out)
        self.of("prove", "L1", TRUE)
        self.of("note", "--except", "L1", "node: runtime 22")
        out = self.of("close")
        self.assertIn("L1: ts 7: peer", out)
        self.assertIn("  - stays out: ts 7: peer", (self.d / ".orderfield/REQUIREMENTS.md").read_text(encoding="utf-8"))
        self.assertIn("L1: node: runtime 22", out)
        self.of("note", "--except", "L1", "")
        self.assertNotIn("stays out", self.of("close"))
        self.of("start", text="b\n")
        self.of("note", "--except", "L1", "x")
        self.of("note", "--except", "L1", "")
        self.assertNotIn("the exception is stored", self.of("close", rc=1))

    def test_a_confirmation_closes_with_a_note_but_a_requirement_does_not(self):
        self.of("start", text="update all\n")
        self.of("prove", "L1", TRUE)
        self.of("amend", text="yes, do it\n")
        self.of("note", "L3", "confirmation")
        self.assertIn("L3: confirmation", self.of("close"))
        self.of("need", "L1", "--from", "chat", "report the count")
        self.assertIn("--evidence FILE", self.of("note", "L1.1", "reported", rc=2))

    def test_a_long_list_shows_the_first_open_requirements(self):
        self.of("start", text="a\n")
        self.of("need", "L1", *[f"rule {n} " + "x" * 300 for n in range(1, 81)])
        self.of("prove", "L1.1-L1.3", TRUE)
        out = self.of("resume")
        self.assertNotIn("L1.3 rule", out)
        self.assertIn("[ ] L1.4 rule 4 ", out)
        self.assertIn("[ ] L1.43 rule 43 ", out)
        self.assertNotIn("L1.44 rule", out)
        self.assertIn("not shown: 37 open, 3 with proof", out)
        self.assertLess(len(out), 15000)
        self.assertIn("rule 80 " + "x" * 300, (self.d / ".orderfield/REQUIREMENTS.md").read_text())

    def test_a_new_request_after_close_starts_clean(self):
        self.of("start", text="a\n")
        self.of("prove", "L1", FALSE, rc=1)
        self.assertIn("nothing was replaced", self.of("start", text="b\n"))  # still open
        self.of("prove", "L1", TRUE)
        self.assertIn("of start", self.of("close") + self.of("resume"))
        self.assertIn("[ ] L1 b", self.of("start", text="b\n"))
        self.assertEqual((self.d / ".orderfield/done/1/ORDER.md").read_text(), "a\n")
        self.of("prove", "L1", TRUE)
        self.of("close")
        self.of("start", text="c\n")
        self.assertEqual((self.d / ".orderfield/done/2/ORDER.md").read_text(), "b\n")

    def test_a_correction_after_close_keeps_the_request(self):
        self.of("start", text="a\n")
        self.of("prove", "L1", TRUE)
        self.of("close")
        self.assertIn("[x] L1", self.of("amend", text="b\n"))
        self.assertIn("nothing was replaced", self.of("start", text="c\n"))

    def test_status_help_and_version_are_from_this_engine(self):
        version = (Path(OF).parents[1] / "VERSION").read_text().strip()
        self.assertEqual(self.of("--version").strip(), version)
        self.assertIn("of start", self.of("status"))
        self.of("resume", rc=3)
        self.of("start", text="a\n")
        self.assertIn("[ ] L1 a", self.of("status"))
        self.assertIn("verbatim", self.of("--help"))
        self.assertIn("invalid choice", self.of("init", "--mission", "x", rc=2))
        self.assertFalse((self.d / ".orderfield/ORDER.json").exists())

    def test_status_and_help_in_a_1x_field_are_from_the_1x_kernel(self):
        self.of("init", "--mission", "x")
        self.assertIn("lifecycle", self.of("--help"))
        self.assertNotIn("of start", self.of("status"))


if __name__ == "__main__":
    unittest.main()
