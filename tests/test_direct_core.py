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

INPROCESS_OPT_OUT = True  # real processes: locks, signals, and the engine choice


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name).resolve()

    def of(self, *a, text=None, rc=0, cwd=None):
        r = subprocess.run([sys.executable, OF, *a], cwd=cwd or self.d, input=text or "", text=True, encoding="utf-8", capture_output=True)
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


if __name__ == "__main__":
    unittest.main()
