import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OF = str(Path(__file__).resolve().parents[1] / "scripts/of.py")
sys.path.insert(0, str(Path(OF).parent))
from direct.core import Field, blind  # noqa: E402
TRUE, FALSE = f'"{sys.executable}" -c "pass"', f'"{sys.executable}" -c "raise SystemExit(1)"'

for k in [k for k in os.environ if k.startswith("OF_")]:  # the suite can be the check of a child
    del os.environ[k]
SESSION = {k: os.environ.get(k) for k in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "OPENCODE_SESSION_ID")}



class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name).resolve()

    def of(self, *a, text=None, rc=0, cwd=None):
        env = {k: v for k, v in os.environ.items() if v != SESSION.get(k) and not k.startswith("OF_CHILD")}  # not the session that runs the tests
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
        self.of("start", "--no-loop", text="a\nb\n")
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

    def test_the_same_amend_with_its_lines_is_stored_one_time(self):
        self.of("start", text="a\nb\n")
        for _ in range(2):
            out = self.of("amend", "--changes", "L2", text="b is now c\n")
        self.assertIn("already holds", out)
        self.assertEqual(out.count("b is now c"), 1)
        self.assertEqual(self.of("amend", "--changes", "L1", text="b is now c\n").count("b is now c"), 2)  # it is for another line

    def test_a_requirement_has_no_number_zero(self):
        self.of("start", text="a\n")
        self.of("need", "L1", "one", "two")
        for args in (("need", "--drop", "L1.0", "wrong"), ("prove", "L1.0", TRUE), ("prove", "L1.0-L1.2", TRUE)):
            self.assertIn("bad line list", self.of(*args, rc=2))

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
        self.assertIn("next: of start --migrate", self.of("start", text="a\n", rc=2))
        self.assertIn("next: of start --migrate", self.of("resume", rc=2))
        (self.d / ".orderfield/ORDER.json").write_text('{"spec_closed": true}')
        self.assertIn("is closed (version 1). next: of start", self.of("resume", rc=3))
        self.of("start", text="a\n")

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
        self.assertIn("open field of version 1", self.of("start", text="a\n", rc=2))
        sub = self.d / "sub"
        sub.mkdir()
        self.assertIn("open field of version 1", self.of("start", text="a\n", rc=2, cwd=sub))
        p.write_text(json.dumps({"spec_closed": True}))
        self.of("start", text="a\n")
        self.assertIn("0/1 lines", self.of("resume"))

    def slow(self, *a):
        p = subprocess.Popen([sys.executable, OF, *a], cwd=self.d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(p.stdout.close)
        for _ in range(3000):  # a machine with load needs more than 4 s
            if (self.d / "go").exists():
                return p
            time.sleep(.02)
        self.fail("the command did not start")

    # it ends when the test wrote the file "end"
    WAIT = f'"{sys.executable}" -c "import os, time; open(\'go\', \'w\'); [time.sleep(.02) for _ in range(3000) if not os.path.exists(\'end\')]"'

    def test_line_changed_during_its_proof_stays_open(self):
        self.of("start", text="a\nb\n")
        p = self.slow("prove", "L1-L2", self.WAIT)
        self.of("amend", "--changes", "L1", text="a is different\n")
        (self.d / "end").touch()
        out = p.communicate(timeout=60)[0]
        self.assertEqual(p.returncode, 1, out)
        out = self.of("resume")
        self.assertIn("[ ] L1", out)
        self.assertIn("[x] L2", out)

    def test_a_proof_does_not_go_to_the_next_request(self):
        self.of("start", text="a\n")
        p = self.slow("prove", "L1", self.WAIT)
        self.of("close", "--abandon", "cancelled")
        self.of("start", text="other work\n")
        (self.d / "end").touch()
        self.assertIn("the request ended", p.communicate(timeout=60)[0])
        self.assertIn("[ ] L1 other work", self.of("resume"))

    def test_a_red_proof_does_not_open_a_cancelled_request(self):
        self.of("start", text="a\n")
        p = self.slow("prove", "L1", self.WAIT + " && test -d nope")
        self.of("close", "--abandon", "cancelled")
        (self.d / "end").touch()
        p.communicate(timeout=60)
        self.assertIn("ABANDONED", self.of("resume"))

    def test_line_added_during_close_blocks_it(self):
        self.of("start", "--no-loop", text="a\n")
        (self.d / "end").touch()
        self.of("prove", "L1", self.WAIT)
        (self.d / "go").unlink()
        (self.d / "end").unlink()
        p = self.slow("close")
        self.of("amend", text="also b\n")
        (self.d / "end").touch()
        out = p.communicate(timeout=60)[0]
        self.assertEqual(p.returncode, 1, out)
        self.assertNotIn("CLOSED.", out.replace("NOT CLOSED", ""))

    def test_a_check_can_use_of_in_another_project(self):
        self.of("start", text="a\n")
        self.of("new", text="b\n")
        (self.d / "other/.git").mkdir(parents=True)
        self.of("start", text="c\n", cwd=self.d / "other")
        os.environ["OF_REQUEST"] = "2"
        self.addCleanup(os.environ.pop, "OF_REQUEST", None)
        self.assertIn("proved L1", self.of("prove", "L1", f'cd other && "{sys.executable}" "{OF}" status'))
        self.assertIn("[x] L1 b", self.of("status"))

    def test_only_request_2_is_here_after_a_cut(self):
        self.of("start", text="a\n")
        self.of("new", text="b\n")
        for name in ("log.jsonl", "ORDER.md"):  # `of start` ended between the end of request 1 and its next text
            (self.d / ".orderfield" / name).unlink()
        self.assertIn("L1 b", self.of("resume"))
        self.of("start", "--no-loop", text="b\n")  # the same words: no second request
        self.assertFalse(self.log().exists())
        self.of("new", text="c\n")
        self.assertTrue(self.log().exists())

    def test_a_directory_with_another_name_in_done(self):
        self.of("start", text="a\n")
        self.of("close", "--abandon", "no")
        self.of("start", "--no-loop", text="b\n")
        os.rename(self.d / ".orderfield/done/1", self.d / ".orderfield/done/old")
        self.of("close", "--abandon", "no")
        self.assertIn("L1 c", self.of("start", text="c\n"))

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
        self.of("start", "--no-loop", text="update all and if all is good push\nb\n")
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
        self.of("start", "--no-loop", text="update all\n")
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
        self.of("start", "--no-loop", text="b\n")
        self.of("note", "--except", "L1", "x")
        self.of("note", "--except", "L1", "")
        self.assertNotIn("the exception is stored", self.of("close", rc=1))

    def test_a_confirmation_closes_with_a_note_but_a_requirement_does_not(self):
        self.of("start", "--no-loop", text="update all\n")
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
        self.of("start", "--no-loop", text="a\n")
        self.of("prove", "L1", FALSE, rc=1)
        self.assertIn("nothing was replaced", self.of("start", text="b\n"))  # still open
        self.of("prove", "L1", TRUE)
        self.assertIn("of start", self.of("close") + self.of("resume"))
        self.assertIn("[ ] L1 b", self.of("start", "--no-loop", text="b\n"))
        self.assertEqual((self.d / ".orderfield/done/1/ORDER.md").read_text(), "a\n")
        self.of("prove", "L1", TRUE)
        self.of("close")
        self.of("start", "--no-loop", text="c\n")
        self.assertEqual((self.d / ".orderfield/done/2/ORDER.md").read_text(), "b\n")

    def test_resume_prints_the_proofs_and_the_files_and_ends_with_the_next_step(self):
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        (self.d / ".github").mkdir()
        for p in (".github/ci.yml", ".gitignore", "logo.txt"):
            (self.d / p).write_text("x\n")
        self.of("start", text="a\nb\nc\nd\n")
        self.of("prove", "L1-L2", "test -f logo.txt")
        self.of("note", "L3", "round", "--evidence", "logo.txt")
        out = self.of("resume")
        for row in ("  L1-L2: test -f logo.txt", "  L3: logo.txt", "?? .github/ci.yml", "?? .gitignore"):
            self.assertIn(row, out.splitlines())
        self.assertTrue(out.splitlines()[-1].startswith("next "), out)

    def test_a_correction_after_close_keeps_the_request(self):
        self.of("start", "--no-loop", text="a\n")
        self.of("prove", "L1", TRUE)
        self.of("close")
        self.assertIn("[x] L1", self.of("amend", text="b\n"))
        self.assertIn("nothing was replaced", self.of("start", text="c\n"))

    def test_a_range_of_requirements_stays_in_its_line(self):
        self.of("start", text="a\nb\nc\nd\n")
        self.of("need", "L1", "r1", "r2", "r3", "r4", "r5")
        self.assertIn("proved L1.2-L1.4 ", self.of("prove", "L1.2-4", TRUE))
        self.assertIn("proved L1.5,L2 ", self.of("prove", "L1.5-L2", TRUE))

    def test_a_cut_inside_a_letter_does_not_lose_the_field(self):
        self.of("start", text="añade\n")
        with open(self.log(), "ab") as f:
            f.write('{"k": "note", "why": "ñ'.encode()[:-1])
        self.of("prove", "L1", TRUE)
        self.assertIn("[x] L1 añade", self.of("resume"))

    def test_a_field_above_is_the_field_of_a_subdirectory(self):
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        self.of("start", text="first\n")
        (self.d / "src").mkdir()
        self.assertIn("a field exists here", self.of("start", text="second\n", cwd=self.d / "src"))
        self.assertFalse((self.d / "src/.orderfield").exists())

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_a_background_process_does_not_hold_the_proof(self):
        self.of("start", text="a\n")
        t = time.time()
        self.of("prove", "L1", "sleep 20 & test -d .")
        self.assertLess(time.time() - t, 10)

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_a_test_with_a_pipe_or_an_exit_inside_can_fail(self):
        self.of("start", text="a\n")
        (self.d / "v").write_text("1.0\n")
        for good in ('test "$(cat v | head -1)" = 1.0', "[ $(cat v | wc -l) = 1 ]", 'bash -c "diff v <(cat v | head -1)"', "cat v | head -1\ngrep -q 1.0 v",
                     "echo start; grep -q 1.0 v", "grep -q TODO v && exit 1; exit 0", "if grep -q TODO v; then exit 1; fi; true", "set -e; grep -q 1.0 v; echo ok", "set -o errexit; grep -q 1.0 v; echo ok", "set -u -e; grep -q 1.0 v || true; test -f v; echo ok", "set -euo pipefail; grep 1 v | tail -1; echo ok",
                     "test -f v && echo ok", "echo a | grep a", "echo a | awk '{exit $1 != \"a\"}'", "if test -f v; then echo ok; else exit 1; fi",
                     "for f in v; do test -f $f || exit 1; done", "grep -q TODO v && exit 1 || true", "grep -q TODO v && { echo found; exit 1; } || echo clean",
                     "grep -q 1.0 v || exit 1", "grep -q 1.0 v; exit $?", "grep -q 1.0 v & p=$!; wait $p", "cat v | sort -c", "cat v | tail -1 > out.txt; grep -q 1 out.txt",
                     "grep -q 1.0 v &&\n echo ok", "grep -q 1.0 v \\\n && echo ok", "cat v |\n grep -q 1.0", "cd . || exit 1; grep -q 1.0 v || exit 1; echo ok",
                     "cd . && grep -q 1.0 v || exit 1; echo ok", "grep -q 1.0 v || { rm -f log; exit 1; }; echo ok", "test -f v || exit 1; echo ok",
                     "test -f v || exit 1; test -d . || exit 1; echo ok", "if ! grep -q 1.0 v; then echo no; exit 1; fi; echo ok",
                     "for f in v; do grep -q 1.0 $f || exit 1; done; echo ok", "grep -q 1.0 v & p=$!; wait $p || exit 1; echo ok", "grep -q 1.0 v; [ $? = 0 ] || exit 1; echo ok",
                     "grep -q 1 <<'E'\n1 | tail\nE", "echo start # it's slow\ngrep -q '1.0' v", "cat <<E | grep -q 1; exit $?\n1\nE", "grep -q '#' <<< '#'" if Path("/bin/sh").resolve().name == "bash" else "true && test -d .",
                     "grep -q 1.0 v; r=$?; rm -f log; [ $r -eq 0 ] || exit $r; echo ok"):
            self.of("prove", "L1", good)

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_the_shell_tells_if_a_command_can_fail(self):
        good = r"""python gen.py; test -f out.txt
npm run build && test -s dist/index.js && echo ok
diff <(sort a) <(sort b)
K=5; make test
bash -c "pytest | tail"; exit $?
out=$(make test) && echo "$out" | grep -q OK
out=$(make test); echo "$out" | grep -q "0 failed"
test "$(cat v | wc -l)" -eq 3
fail=0; for f in a b; do sh $f || fail=1; done; exit $fail
r=0; for f in a b; do sh $f || r=$((r+1)); done; [ $r -eq 0 ]
fail=0; for f in a b; do sh $f || ((fail++)); done; [ "$fail" -eq 0 ]
export r=0; make test || r=1; rm -f log; exit $r
for i in 1 2 3; do curl -sf x && exit 0; sleep 1; done; exit 1
node server.js & p=$!; curl -sf localhost; r=$?; kill $p; exit $r
make test > log 2>&1 || { tail -50 log; exit 1; }
! grep -rn TODO src
check() { sh $1 || exit 1; }; check a; check b; echo ok
case $x in a) make test;; *) exit 1;; esac
python3 - <<'E'\nassert x\nE
[[ -f a && -f b ]] && echo ok
awk '/x/{f=1} END{exit !f}' log
set -e\nmake a\nmake test\necho done
trap 'rm -rf x' EXIT; make test
cp build/out here
fail=0; for t in a b; do ./run $t || fail=$((fail+1)); done; exit $fail
fail=0; ./run || fail=$(expr $fail + 1); exit $fail
fail=0; ./run || let fail+=1; exit $fail
pids=""; for x in a b; do ./run $x & pids="$pids $!"; done; for p in $pids; do wait "$p" || r=1; done; exit $r
n=$(grep -c bad log); echo "$n bad"; exit $n
main() { check a; echo ok; }; check() { sh $1 || exit 1; }; main
trap 'exit 1' ERR; sh a.sh; echo ok
sh a.sh || exit $((1+1)); echo ok
make test || { docker logs x; exit 1; }
make test; r=$?; docker compose down; exit $r
make test || exit 1; if grep -q WARN log; then echo w; fi
set -e\nmake test\ngit diff --stat | tail -1
command -v make || make() { gmake "$@"; }; make test
retry() { ./x && return 0; retry; }; retry
sh a.sh; r=$?; ((r == 0))
n=$(grep -c ok log); ((n))
grep -c TODO src.txt || [ $? -eq 1 ]
diff a b > d.out; [ $? -lt 2 ]
sh a.sh; r=$?; test $r -ne 124 || exit 1; echo ok
sh a.sh && (grep -q one log || grep -q two log)
set -e; sh a.sh; grep -q one log || grep -q two log
sh a.sh; test -f out.txt; r=$?; sh clean.sh; exit $r
f=0; [ -f out.txt ] || f=1; sh clean.sh; exit $f
sh a.sh; git diff --no-index want.txt got.txt
git show-ref --verify refs/tags/v1
sh server.sh & sleep 1; kill -0 $!
cat log | awk -f check.awk
cat names | sort -cu
sort --check=quiet names; exit $?
while read -r f; do test -f "$f" || exit 1; done < list
while ! curl -sf x; do n=$((n+1)); [ $n -gt 9 ] && exit 1; sleep 1; done
if [ ! -d app ]; then exit 1; fi; make test"""
        bad = r"""make test; rc=$?
for t in a b; do test -f no-$t; echo "$t ok"; done
for t in a b; do sh $t; done
until curl -sf x; do sleep 1; done
cd app; make test; cd ..
make test && echo ok || echo no
fail=0; make test || fail=1; echo $fail
rc=0; ./run || echo bad; [ $rc = 0 ]
sh build.sh && sh t.sh | tail -3
sh build.sh && (sh t.sh | tail -3)
sh build.sh && { sh t.sh || true; }
set -e; sh build.sh; sh t.sh | tail -3
export OUT=$(sh t.sh)
f() { local out=$(sh t.sh) || exit 1; echo ok; }; f
r=$(make test); echo $r
f() { make test; echo ok; }; f
make test; test $? -eq 1 || true
for a in 1; do for b in 2; do make test; echo ok; done; done"""
        for text, hides in ((good, False), (bad, True)):
            for cmd in text.split("\n"):
                self.assertEqual(blind(cmd.replace(r"\n", "\n")), hides, cmd)
        (self.d / "a").write_text("x")
        t = time.time()
        self.assertFalse(blind("X=" + ",".join(f"feature{i}=true" for i in range(40)) + " sh a.sh"))
        old, os.environ["PATH"] = os.environ["PATH"], f"{self.d}:{os.environ['PATH']}"
        try:
            (self.d / "tool").write_text(f"#!/bin/sh\ntouch {self.d}/b\n")
            (self.d / "tool").chmod(0o755)
            blind("command -v x || tool() { y; }; tool; PATH=/bin; tool")
        finally:
            os.environ["PATH"] = old
        self.assertLess(time.time() - t, 15)
        blind("touch b; x=$(touch b); `touch b`; echo > b; [ $(touch b) ]; exit $(touch b)")
        self.assertFalse((self.d / "b").exists())  # it runs no program of the command

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_a_path_in_the_project_is_not_a_temporary_file(self):
        self.of("start", text="a\n")
        with tempfile.NamedTemporaryFile(dir="/tmp") as t:
            t.write(b".\n")
            t.flush()
            (self.d / "build/tmp").mkdir(parents=True)
            (self.d / "build" / t.name[1:]).write_text("x")
            self.of("prove", "L1", f"test -s build{t.name} && test -s ./build{t.name}")
            for cmd in (f"grep -c '' {t.name}; test -f {t.name}", f"grep -f{t.name} .orderfield/ORDER.md", f"X={t.name} test -e {t.name}"):
                self.assertIn("temporary directory", self.of("prove", "L1", cmd, rc=None), cmd)

    def test_a_proof_does_not_go_to_a_line_that_got_requirements(self):
        self.of("start", text="a\nb\n")
        f = Field(self.d / ".orderfield")
        before = f.mark()
        self.of("need", "L1", "one")
        self.assertEqual(f.record(before, [1, 2], cmd=TRUE, ok=True), [1])
        self.of("need", "--drop", "L1.1", "wrong")
        out = self.of("status")
        self.assertIn("[ ] L1 a", out)
        self.assertIn("[x] L2 b", out)

    def test_no_work_on_a_request_that_the_user_cancelled(self):
        self.of("start", "--no-loop", text="a\n")
        self.of("prove", "L1", TRUE)
        self.of("close", "--abandon", "the user said stop")
        for args in (("prove", "L1", TRUE), ("close",), ("need", "L1", "x"), ("need", "--drop", "L1", "x"), ("plan", OF), ("split", "L1", "x", "y"), ("note", "L1", "later", "--gap"), ("keep", "x"), ("run", "z", "L1", "x", "--files", "a.py", "--check", TRUE), *([("loop",)] * (os.name != "nt"))):
            self.assertIn("the user cancelled this request: the user said stop", self.of(*args, rc=2))
        self.assertIn("ABANDONED", self.of("status"))
        self.of("amend", text="go on\n")
        self.of("prove", "L1-L3", TRUE)
        self.assertIn("CLOSED", self.of("close"))

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_a_check_can_write_its_own_temporary_file(self):
        self.of("start", text="a\n")
        with tempfile.TemporaryDirectory() as t:
            for _ in range(2):
                self.of("prove", "L1", f"echo hi > {t}/out && grep -q hi {t}/out")

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_a_failed_first_run_leaves_its_temporary_files(self):
        self.of("start", text="a\n")
        with tempfile.TemporaryDirectory() as t:
            cmd = f"test -d {t}/v || (mkdir {t}/v && echo hi > {t}/v/tool); grep -q hi {t}/v/tool && test -f ok.txt"
            late = f"sh {t}/late.sh"
            self.of("prove", "L1", cmd, rc=1)
            self.of("prove", "L1", late, rc=1)
            (self.d / "ok.txt").touch()
            Path(t, "late.sh").write_text("exit 0\n")  # the agent made this one, not the command
            self.of("prove", "L1", cmd)
            self.assertIn("temporary directory", self.of("prove", "L1", late, rc=2))

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_a_check_in_a_temporary_directory_is_refused(self):
        self.of("start", text="a\n")
        with tempfile.TemporaryDirectory() as t:
            Path(t, "check.sh").write_text("exit 0\n")
            Path(t, "Makefile").write_text("test:\n\t@true\n")
            subprocess.run(["tar", "-cf", f"{t}/a.tar", "-C", t, "check.sh"], check=True)
            for cmd in (f"sh {t}/check.sh", f"cd {t} && sh check.sh", f"cd '{t}'; sh ./check.sh", f"make -C {t} test",
                        f"cp {t}/check.sh . && sh check.sh", f"ln -sf {t}/check.sh x; sh x", f"tar -xf {t}/a.tar && sh check.sh"):
                self.assertIn("temporary directory", self.of("prove", "L1", cmd, rc=2), cmd)
            self.of("prove", "L1", f"mkdir -p {t}/new && cd {t}/new && test -d .")
            for text, rc in (("wrong", 1), ("right", 0)):
                (self.d / "app").write_text(text)
                for make in (f"cp app {t}/copy && grep -q right {t}/copy", f"tar -cf {t}/a.tar app && tar -xOf {t}/a.tar app | grep -q right"):
                    self.of("prove", "L1", make, rc=rc)
            for last, rc in (("test -f nope", 1), ("test -d .git", 0)):  # after a red run the directory is there
                self.of("prove", "L1", f"rm -rf {t}/w && git init -q {t}/w && cd {t}/w && {last}", rc=rc)
            self.of("prove", "L1", "cd /tmp && test -d .")

    @unittest.skipIf(os.name == "nt", "POSIX processes")
    def test_no_process_of_a_check_stays(self):
        self.of("start", text="a\n")

        def gone():
            for _ in range(100):  # the system needs time to remove it
                if subprocess.run(["ps", "-p", (self.d / "kid").read_text().strip()], capture_output=True).returncode:
                    return True
                time.sleep(.1)
        self.of("prove", "L1", "sleep 40 & echo $! > kid; test -s kid")
        self.assertTrue(gone())
        (self.d / "kid").unlink()
        p = subprocess.Popen([sys.executable, OF, "prove", "L1", "echo $$ > kid; sleep 40; test -s kid"], cwd=self.d)
        while not (self.d / "kid").exists() or not (self.d / "kid").read_text().strip():
            time.sleep(.05)
        p.terminate()
        self.assertEqual(p.wait(timeout=25), 130)
        self.assertTrue(gone())

    @unittest.skipIf(os.name == "nt", "POSIX processes")
    def test_a_signal_while_a_check_starts_ends_it(self):
        code = """
import os, signal, subprocess, sys
from pathlib import Path
from direct import core
signal.signal(signal.SIGTERM, core.interrupt)
real, pids = subprocess.Popen, []
def popen(*a, **k):
    p = real(*a, **k)
    pids.append(p.pid)
    if sys.argv[1] == "start":
        os.kill(os.getpid(), signal.SIGTERM)
    p._waitpid_lock = Lock(p._waitpid_lock)
    return p
class Lock:  # the signal comes when Popen has its lock, and before it can release it
    def __init__(self, real): self.real, self.sent = real, sys.argv[1] == "start"
    def acquire(self, *a):
        got = self.real.acquire(*a)
        if not self.sent:
            self.sent = True
            os.kill(os.getpid(), signal.SIGTERM)
        return got
    def release(self): self.real.release()
    def __enter__(self): return self.real.__enter__()
    def __exit__(self, *a): return self.real.__exit__(*a)
subprocess.Popen = popen
try:
    core.execute("sleep 40", Path("."))
except KeyboardInterrupt:
    sys.exit(core.alive(pids[0]))
sys.exit("no interrupt")
"""
        for when in ("start", "wait"):
            r = subprocess.run([sys.executable, "-c", code, when], env={**os.environ, "PYTHONPATH": os.path.dirname(OF)}, capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)

    @unittest.skipIf(os.name == "nt", "POSIX signals")
    def test_a_check_that_a_signal_ends_is_not_late(self):
        self.of("start", text="a\n")
        self.assertNotIn("no result after", self.of("prove", "L1", "kill -HUP $$", rc=1))

    def test_an_empty_line_list_is_refused(self):
        self.of("start", text="a\n")
        for spec in ("", " ", ","):
            self.of("prove", spec, TRUE, rc=2)
            self.of("note", spec, "context", rc=2)

    @unittest.skipIf(os.name == "nt", "POSIX modes")
    def test_an_old_field_gets_a_private_mode(self):
        self.of("start", text="a\n")
        for verb in (("resume",), ("prove", "L1", TRUE)):
            (self.d / ".orderfield").chmod(0o755)
            self.of(*verb)
            self.assertEqual((self.d / ".orderfield").stat().st_mode & 0o777, 0o700)

    def test_commands_at_the_same_time_see_one_state(self):
        self.of("start", text="a\n")
        with ThreadPoolExecutor(8) as x:
            jobs = [x.submit(self.of, *(("amend",) if i % 2 else ("prove", "L1", TRUE)), text=f"more {i}\n") for i in range(16)]
        self.assertNotIn("changed outside", "".join(j.result() for j in jobs))
        self.assertEqual(self.of("status").count("more "), 8)

    def test_a_command_that_cannot_fail_is_no_proof(self):
        self.of("start", text="a\n")
        for bad in ("true", ":", "echo ok", "exit 0", "make test 2>&1 | tail -3", "make test | tee log", "make test || true", "make test; true",
                    "make test | tail -5 2>&1", "make test || true;", 'make test; echo "exit $?"', "make test || echo FAILED", "make test || exit 0",
                    "make test | sort", "(make test | tail -5)", "make test\necho done", "make test | sed -n '$p'", "make test | awk '{print}'",
                    "make test | LC_ALL=C sort", "make test | /usr/bin/tail", "make test || /bin/true", "make test & wait", "if ! make test; then echo FAILED; fi",
                    "for f in *; do echo $f; done", "test a = b &", "make test | tail && echo ok",
                    "make test | tail -5 || exit 1", "make test | tail -5; exit $?", 'make test | tail -5; exit "$?"', "make test || true; exit", "set -e; make test || true", "set -e; make test | tail -3; echo ok", "set -e; make test || true; echo ok", "make test & exit $?", "make test & exit", "if ! make test; then cat log; fi", "if make test; then echo ok; else tail -3 log; fi",
                    "make test > log; tail -3 log", "make test || cat log", "make test; rm -f log",
                    "make test | \\\n tail -5", "make test; \\\n echo ok", "make test || \\\n true", "make test |\n tail -5",
                    "cd app || exit 1; make test; echo ok", "cd app || { echo no; exit 1; }; make test; echo ok", "test -d app || exit 1\nmake test\necho ok",
                    "if [ ! -d app ]; then exit 1; fi; make test; echo ok", "command -v make || exit 1; make test; echo ok", "make test; cd .. || exit 1; echo ok",
                    "make test | tail -3 || exit 1; echo ok", "sh - <<'E' | tail -3\nmake test\nE", "sh <<-E || true\nmake test\n\tE", "sh <<E; echo done\nE",
                    "sh <<A 3<<B | tail\nx\nA\ny\nB", "# don't use the cache\nmake test\necho 'done'", "make test # it's the build\necho 'done'"):
            self.assertTrue(blind(bad), bad)
        self.assertIn("cannot fail", self.of("prove", "L1", "make test | tail -3", rc=2))
        for bad in ("", "  ", "# make test"):
            self.assertIn("empty", self.of("prove", "L1", bad, rc=2), bad)
        for good in ("echo a | grep a", "set -o pipefail; cat a | tail -1", "test -d . && true", "cat .orderfield/ORDER.md", "test -d . && rm -f log", "test -d .; r=$?; rm -f log; exit $r"):
            self.of("prove", "L1", good, rc=None)
        self.assertNotIn("cannot fail", self.of("prove", "L1", "echo a | grep a"))

    def test_a_proof_that_writes_the_evidence_of_a_note_can_close(self):
        self.of("start", "--no-loop", text="render\nlook at it\n")
        self.of("prove", "L1", f'"{sys.executable}" -c "import time; open(\'out.png\', \'w\').write(str(time.time_ns()))"')
        self.of("note", "L2", "it is grey", "--evidence", "out.png")
        self.assertIn("CLOSED", self.of("close"))
        self.of("amend", text="one more\n")
        self.assertIn("out.png changed after you looked at it", self.of("status"))
        self.assertIn("NOT CLOSED: L2,L4", self.of("close", rc=1))

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_a_pipe_is_no_evidence(self):
        self.of("start", text="a\n")
        os.mkfifo(self.d / "pipe")
        r = subprocess.run([sys.executable, OF, "note", "L1", "checked", "--evidence", "pipe"], cwd=self.d, capture_output=True, text=True, timeout=30)
        self.assertIn("cannot read it", r.stderr)

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_the_loop_that_comes_while_the_proofs_run_stops_the_close(self):
        self.of("start", "--no-loop", text="do it\n")
        self.of("prove", "L1", f'[ -f go ] || exit 0; echo "do it" | "{sys.executable}" "{OF}" start --loop; test -d .')
        (self.d / "go").touch()
        self.assertIn("NOT CLOSED: the loop is on", self.of("close", rc=1))

    @unittest.skipIf(os.name == "nt", "the lock of the system is different")
    def test_a_command_that_waits_does_not_open_a_cancelled_request(self):
        import fcntl
        self.of("start", text="a\n")
        with open(self.d / ".orderfield/lock", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            waits = [subprocess.Popen([sys.executable, OF, *a], cwd=self.d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                     for a in (("need", "L1", "x"), ("note", "L1", "x", "--gap"), ("keep", "x"))]
            time.sleep(3)
            with open(self.log(), "a") as log:
                log.write(json.dumps({"t": time.time(), "k": "closed", "why": "no"}) + "\n")
        for p in waits:
            self.assertIn("the user cancelled this request", p.communicate(timeout=60)[0])
        self.assertIn("ABANDONED", self.of("status"))

    def main(self, *a):
        """One command in this process, for a test that must act in the middle of it."""
        from direct import core
        here = os.getcwd()
        os.chdir(self.d)
        self.addCleanup(os.chdir, here)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as e:
            core.main(list(a))
        return str(e.exception)

    @unittest.skipIf(os.name == "nt", "the loop is for POSIX")
    def test_a_cancel_wins_over_a_close_and_a_loop_that_start_at_the_same_time(self):
        from unittest import mock
        from direct import core
        for command in ("close", "loop"):
            self.of("start", "--no-loop", text=f"a {command}\n")
            self.of("prove", "L1", "test -d .")
            real = core.busy

            def busy(f):  # the first look of the command: its other checks came before
                if not f.end():
                    f.add("closed", why="no")
                return real(f)

            old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
            try:
                with mock.patch.object(core, "busy", busy):
                    self.main(command)
            finally:
                for s, what in old.items():
                    signal.signal(s, what)
            self.assertIn("ABANDONED", self.of("status"))
            self.assertNotIn('"loop": true', self.log().read_text())

    def test_a_signal_at_the_start_gives_no_traceback(self):
        from unittest import mock
        from direct import core
        with mock.patch.object(core.signal, "signal", side_effect=KeyboardInterrupt):
            self.assertEqual(self.main("status"), "130")

    def test_a_check_that_prints_without_end_is_stopped(self):
        from unittest import mock
        from direct import core
        with mock.patch.object(core, "FULL", 2**21):
            code, out = core.execute(f'"{sys.executable}" -c "while 1: print(9 * \'spam\')"', self.d, 60)
        self.assertEqual(code, core.LATE)
        self.assertIn("printed more than 2 MB", out)

    def test_a_damaged_log_line_is_ignored(self):
        self.of("start", text="a\n")
        with open(self.log(), "ab") as f:
            f.write(b'12\n[1]\n{"no": "kind"}\n')
        self.assertIn("[ ] L1 a", self.of("resume"))

    def test_the_engine_needs_only_its_own_files(self):
        root = Path(OF).parents[1]
        (self.d / "copy/scripts").mkdir(parents=True)
        shutil.copytree(root / "scripts/direct", self.d / "copy/scripts/direct", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(OF, self.d / "copy/scripts/of.py")
        shutil.copy(root / "VERSION", self.d / "copy/VERSION")
        (self.d / "plan.md").write_text("- one item here\n")
        for args in (["start"], ["plan", "plan.md"], ["resume"], ["team"], ["hook", "start"], ["--help"]):
            r = subprocess.run([sys.executable, self.d / "copy/scripts/of.py", *args], cwd=self.d, input="do plan.md\n", capture_output=True, text=True)
            self.assertEqual((r.returncode, "Traceback" in r.stderr), (0, False), r.stderr)

    @unittest.skipIf(os.name == "nt", "modes are of POSIX")
    def test_only_the_user_can_read_the_field(self):
        self.of("start", text="a\n")
        self.assertEqual((self.d / ".orderfield").stat().st_mode & 0o777, 0o700)

    def test_a_child_changes_nothing(self):
        self.of("start", text="a\nb\n")
        os.environ["OF_CHILD"] = "kid"
        self.addCleanup(os.environ.pop, "OF_CHILD", None)
        env = {**os.environ}
        for a in (("note", "L1", "x"), ("close",), ("amend",), ("issue", "x"), ("loop",)):
            r = subprocess.run([sys.executable, OF, *a], cwd=self.d, input="x", text=True, capture_output=True, env=env)
            self.assertEqual(r.returncode, 2, r.stdout)
            self.assertIn("kid is a child", r.stderr)
        r = subprocess.run([sys.executable, OF, "resume"], cwd=self.d, text=True, capture_output=True, env=env)
        self.assertIn("0/2 lines", r.stdout)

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

    def test_the_rules_that_the_skill_does_not_have_are_in_the_help(self):
        skill = (Path(OF).parents[1] / "SKILL.md").read_text(encoding="utf-8")
        for verb, words in (("run", ("--files must not overlap", "Then do not poll", "Only the user can select another harness")),
                            ("loop", ("until it prints LOOP CLEAN", "--reject c3")),
                            ("issue", ("Only after the user says yes", "The repository is public"))):
            self.assertIn(f"`of {verb} --help`", skill)
            text = self.of(verb, "--help")
            for w in words:
                self.assertIn(w, text)

    def test_windows_alive_uses_open_process_and_checks_exit_code(self):
        import ctypes
        from unittest import mock
        from direct import core

        closed = []
        state = {"handle": 42, "last_err": 0, "ok": 1, "code": 259}

        class FakeK32:
            def __init__(self):
                self.GetExitCodeProcess = mock.Mock(side_effect=self._exit_code)
                self.CloseHandle = mock.Mock(side_effect=lambda h: (closed.append(h), 1)[1])
                self.OpenProcess = mock.Mock(side_effect=lambda access, inherit, pid: state["handle"])

            def _exit_code(self, h, ptr):
                ptr._obj.value = state["code"]
                return state["ok"]

        k32 = FakeK32()
        with mock.patch.object(ctypes, "WinDLL", return_value=k32, create=True), \
             mock.patch.object(ctypes, "get_last_error", side_effect=lambda: state["last_err"], create=True):
            self.assertFalse(core._win_alive(0))
            self.assertFalse(core._win_alive(-5))
            self.assertTrue(core._win_alive(123))
            self.assertEqual(closed, [42])
            state["code"] = 0
            self.assertFalse(core._win_alive(123))
            state["handle"], state["last_err"] = 0, 5
            self.assertTrue(core._win_alive(123))
            state["last_err"] = 87
            self.assertFalse(core._win_alive(123))
            with mock.patch.object(core.os, "name", "nt"), mock.patch.object(core.subprocess, "run") as run_mock:
                state["handle"], state["code"] = 42, 259
                self.assertTrue(core.alive(12))
                run_mock.assert_not_called()

    def test_windows_lock_uses_blocking_lock_file_ex(self):
        import ctypes
        import types
        from unittest import mock
        from direct import core

        k32 = mock.Mock()
        k32.LockFileEx = mock.Mock(return_value=1)
        k32.UnlockFileEx = mock.Mock(return_value=1)
        fake_msvcrt = types.SimpleNamespace(get_osfhandle=lambda fd: 99)
        with mock.patch.dict(sys.modules, {"msvcrt": fake_msvcrt}), \
             mock.patch.object(ctypes, "WinDLL", return_value=k32, create=True), \
             mock.patch.object(ctypes, "get_last_error", return_value=33, create=True), \
             mock.patch.object(ctypes, "WinError", side_effect=lambda e: OSError(e, "lock failed"), create=True):
            core._win_lock(7)
            self.assertEqual(k32.LockFileEx.call_args.args[:5], (99, 0x2, 0, 1, 0))
            core._win_lock(7, unlock=True)
            self.assertEqual(k32.UnlockFileEx.call_args.args[:4], (99, 0, 1, 0))
            k32.LockFileEx.return_value = 0
            with self.assertRaises(OSError):
                core._win_lock(7)

    def test_policy_flags_base_sha_watch_json_and_archive_notes(self):
        from direct import core
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.d, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=self.d, check=True)
        (self.d / "a.txt").write_text("hi\n")
        subprocess.run(["git", "add", "."], cwd=self.d, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=self.d, check=True)
        self.of("start", "--no-loop", "--budget-usd", "1.5", "--budget-tokens", "5000", "--protect", "migrations/", text="alpha\n")
        f = core.Field(self.d / ".orderfield")
        pol = f.policy()
        self.assertEqual((pol["budget_usd"], pol["budget_tokens"], pol["protect"]), (1.5, 5000, ["migrations/"]))
        self.assertTrue(pol["base_sha"])
        self.of("amend", "--budget-usd", "3.0", "--protect", "config/*.yml", text="")
        pol2 = f.policy()
        self.assertEqual((pol2["budget_usd"], pol2["protect"]), (3.0, ["config/*.yml"]))
        detail = self.d / "d.txt"
        detail.write_text("note detail\n", encoding="utf-8")
        self.of("keep", "--fact", "api is json", "--detail", str(detail))
        snap = json.loads(self.of("watch", "--json"))
        self.assertEqual(set(snap), {"root", "status", "counts", "usage", "budget", "children", "board"})
        self.assertEqual(snap["counts"]["total"], 1)
        self.assertEqual(snap["board"][0]["kind"], "FACT")
        self.assertTrue((self.d / ".orderfield/notes/G1.md").is_file())
        self.of("prove", "L1", TRUE)
        self.of("close")
        self.of("start", "--no-loop", text="beta\n")
        self.assertTrue((self.d / ".orderfield/done/1/notes/G1.md").is_file())
        self.assertFalse((self.d / ".orderfield/notes/G1.md").exists())


if __name__ == "__main__":
    unittest.main()
