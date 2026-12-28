import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest

from tests.test_direct_core import OF, TRUE, Base



class Migrate(Base):
    def old(self, where=".orderfield", mission="ship the report", **order):
        home = self.d / where
        (home / "waves/001/spawns").mkdir(parents=True)
        (home / "ORDER.json").write_text(json.dumps({
            "id": "ord_1", "mission": mission, "spec_closed": False,
            "constraints": ["one phase at a time", "keep a.md coverage honest", "never touch prod"], **order}))
        rows = [("total in cents", "owned"), ("old rule", "superseded"), ("header ñ", "verified_contract")]
        (home / "REQUIREMENTS.json").write_text(json.dumps({"requirements": [
            {"id": f"REQ-{n}", "text": t, "status": s, **({"proof_cite": "log.json", "proof_sha": hashlib.sha256(b"{}\n").hexdigest()} if s == "verified_contract" else {})}
            for n, (t, s) in enumerate(rows, 1)]}))
        (home / "SPEC.md").write_text("the words of the user\n")
        (self.d / "log.json").write_bytes(b"{}\n")
        return home

    def test_an_open_field_continues_with_its_requirements(self):
        self.old()
        self.assertIn("of start --migrate", self.of("start", text="x\n", rc=2))
        self.assertIn("2 requirements, 1 verified in 1.x, 1 open", self.of("start", "--migrate"))
        out = self.of("resume")
        self.assertIn("[ ] L1.1 total in cents", out)
        self.assertIn("[n] L1.2 header ñ", out)
        self.assertNotIn("old rule", out)
        self.assertIn("never touch prod", out)
        self.assertNotIn("coverage honest", out)
        self.assertEqual((self.d / ".orderfield/1x/SPEC.md").read_text(), "the words of the user\n")
        self.assertIn("NOT CLOSED: L1.1.", self.of("close", rc=1))
        self.of("prove", "L1.1", TRUE)
        self.assertIn("L1.2: verified in the 1.x field: log.json (log.json)", self.of("close"))
        self.assertIn("next: of resume", self.of("start", "--migrate"))

    def test_each_open_field_becomes_a_request(self):
        self.old()
        self.old(".orderfield/fields/ord_2", "second")
        self.old(".orderfield/fields/ord_3", "closed one", spec_closed=True)
        out = self.of("start", "--migrate")
        self.assertIn("request 1:", out)
        self.assertIn("request 2:", out)
        self.assertNotIn("closed one", out)
        self.assertTrue((self.d / ".orderfield/1x/fields/ord_3/ORDER.json").is_file())

    def test_an_old_copy_at_the_top_is_not_a_field(self):
        self.old(mission="old copy")
        self.old(".orderfield/fields/ord_1", "the field")
        out = self.of("start", "--migrate")
        self.assertIn("the field", out)
        self.assertNotIn("request 2:", out)
        self.assertTrue((self.d / ".orderfield/1x/ORDER.json").is_file())
        shutil.rmtree(self.d / ".orderfield")
        self.old(mission="old copy")
        self.old(".orderfield/fields/ord_1", "the field", spec_closed=True)
        self.of("start", text="new\n")

    def test_a_second_migration_keeps_the_records_of_the_first(self):
        self.old()
        self.of("start", "--migrate")
        self.assertIn("total in cents", (self.d / ".orderfield/REQUIREMENTS.md").read_text())
        home = self.old(".orderfield/fields/ord_2", "second")
        (home / "SPEC.md").write_text("other words\n")
        self.of("start", "--migrate")
        for n, words in (("1", "the words of the user\n"), ("2", "other words\n")):
            path = re.search(r"complete text is (\S+),", self.of("resume", n))[1]
            self.assertEqual((self.d / path).read_text(), words)

    def test_a_closed_field_in_a_package_does_not_hide_the_request_of_the_project(self):
        self.of("start", text="translate the page\n")
        self.old("web/.orderfield", spec_closed=True)
        for verb, text in (("amend", "translate the footer\n"), ("resume", ""), ("hook", "{}")):
            r = subprocess.run([sys.executable, OF, verb, *(["start"] if verb == "hook" else [])], cwd=self.d / "web", input=text, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("translate the footer", r.stdout)

    def test_goals_notes_and_open_backlog_go_with_it(self):
        self.old(constraints=["keep the old API stable"], pinned_contracts=["api/schema.json"], notes=["port 4000 is taken"], done_when=["the export opens in Excel"],
                 backlog=[{"id": "B1", "text": "dark theme", "done": False}, {"id": "B2", "text": "old wish", "done": True}])
        self.of("start", "--migrate")
        out = self.of("resume")
        for text in ("keep the old API stable", "no child changes api/schema.json", "port 4000 is taken", "the export opens in Excel", "dark theme"):
            self.assertIn(text, out)
        self.assertNotIn("old wish", out)

    def test_a_refusal_changes_nothing(self):
        home = self.old()
        spawn = home / "waves/001/spawns/kid.json"
        spawn.write_text(json.dumps({"pid": os.getpid()}))
        self.assertIn("still runs: kid", self.of("start", "--migrate", rc=2))
        spawn.unlink()
        (home / "REQUIREMENTS.json").write_text("{")
        self.assertIn("Nothing was changed", self.of("start", "--migrate", rc=2))
        self.assertTrue((home / "ORDER.json").is_file())
        self.assertFalse((self.d / ".orderfield.new").exists())

    def test_only_what_1x_accepted_is_verified(self):
        home = self.old()
        tree = self.d / "kid"
        git = lambda *a: subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *a], cwd=self.d, check=True, capture_output=True)  # noqa: E731
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "base")
        git("worktree", "add", "--detach", str(tree))
        (tree / "price.py").write_text("x")
        (home / "work").mkdir()
        (home / "work/worktrees.json").write_text(json.dumps({"trees": {"kid": {"path": str(tree)}, "gone": {"path": "/nonexistent"}}}))
        rows = [dict(text="inner check of the surface", status="verified_internal", surface="contract"), dict(text="half a pair", status="verified_contract", pair=True),
                dict(text="work of the child", status="verified_contract", proof_worktree="kid"), dict(text="inner part", status="verified_internal", surface="internal"),
                dict(text="a dark theme would be nice", status="unowned", binding=False)]
        (home / "REQUIREMENTS.json").write_text(json.dumps({"requirements": rows}))
        out = self.of("start", "--migrate")
        self.assertIn("4 requirements, 1 verified in 1.x, 3 open", out)
        self.assertIn(f"the worktree {tree} of the 1.x child kid has work", out)
        self.assertNotIn("nonexistent", out)
        self.assertIn("1 advisory (not binding) requirements", self.of("resume"))
        self.assertIn("[n] L1.4 inner part", self.of("resume"))

    def test_a_proof_of_1x_is_a_file_that_did_not_change(self):
        home = self.old()
        (home / "work").mkdir()
        sha = lambda text: hashlib.sha256(text).hexdigest()  # noqa: E731
        for name, data in (("ran.txt", b"exit 0\n"), ("crlf.txt", b"a\r\nb\r\n")):
            (home / "work" / name).write_bytes(data)
        rows = [("same", ".orderfield/work/ran.txt", sha(b"exit 0\n")), ("crlf", ".orderfield/work/crlf.txt", sha(b"a\nb\n")),
                ("changed", "log.json", sha(b"other")), ("gone", "gone.txt", sha(b"x")), ("no hash", "log.json", "")]
        (home / "REQUIREMENTS.json").write_text(json.dumps({"requirements": [
            {"text": t, "status": "verified_contract", "proof_cite": p, "proof_sha": h} for t, p, h in rows]}))
        self.assertIn("5 requirements, 2 verified in 1.x, 3 open", self.of("start", "--migrate"))
        self.assertIn("NOT CLOSED: L1.3-L1.5.", self.of("close", rc=1))
        self.assertIn("[n] L1.1 same", self.of("resume"))
        (self.d / ".orderfield/1x/work/ran.txt").write_text("exit 1\n")
        self.assertIn("[ ] L1.1 same", self.of("resume"))

    def test_what_1x_refused_to_close_stays_open(self):
        home = self.old()
        proof = {"proof_cite": "log.json", "proof_sha": hashlib.sha256(b"{}\n").hexdigest()}
        rows = [("inside only", "verified_internal", {"surface": "contract"}), ("one side of a pair", "verified_contract", {"pair": True, "pair_checked": False}),
                ("both sides", "verified_contract", {"pair": True, "pair_checked": True}), ("an inner part", "verified_internal", {"surface": "internal"})]
        (home / "REQUIREMENTS.json").write_text(json.dumps({"requirements": [{"text": t, "status": x, **more, **proof} for t, x, more in rows]}))
        self.of("start", "--migrate")
        out = self.of("resume")
        for text in ("[ ] L1.1 inside only", "[ ] L1.2 one side", "[n] L1.3 both sides", "[n] L1.4 an inner part"):
            self.assertIn(text, out)

    def test_a_receipt_command_uses_the_new_place_of_its_file(self):
        home = self.old()
        (home / "work").mkdir()
        (home / "work/check.txt").write_text("x")
        (self.d / "run.json").write_text(json.dumps({"kernel_attested": True, "command": "test -f .orderfield/work/check.txt && test ! -e my.orderfield"}))
        (home / "REQUIREMENTS.json").write_text(json.dumps({"requirements": [
            {"text": "a", "status": "verified_contract", "proof_cite": "run.json", "proof_sha": hashlib.sha256((self.d / "run.json").read_bytes()).hexdigest()}]}))
        self.of("start", "--migrate")
        self.assertIn("test -f .orderfield/1x/work/check.txt && test ! -e my.orderfield", self.of("resume"))
        self.assertIn("CLOSED", self.of("close"))

    def test_a_proof_of_1x_is_also_about_the_files_of_the_product(self):
        home = self.old()
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        (self.d / "src").mkdir()
        (self.d / "src/a.py").write_bytes(b"x\n")
        subprocess.run(["git", "add", "src"], cwd=self.d, check=True)
        sha = lambda data: hashlib.sha256(data).hexdigest()  # noqa: E731
        good = sha(f"src/a.py\0{sha(b'x' + bytes([10]))}\n".encode())  # as 1.15.3 wrote it
        (self.d / "run.json").write_text(json.dumps({"kernel_attested": True, "command": "test -f src/a.py"}))
        receipt = sha((self.d / "run.json").read_bytes())
        rows = [("same", "log.json", sha(b"{}\n"), good), ("moved", "log.json", sha(b"{}\n"), "0" * 64), ("runs again", "run.json", receipt, "0" * 64)]
        (home / "REQUIREMENTS.json").write_text(json.dumps({"requirements": [{"text": t, "status": "verified_contract", "proof_cite": p, "proof_sha": h,
                                                                             "proof_product": {"paths": ["src"], "untracked": [], "sha256": x}} for t, p, h, x in rows]}))
        self.assertIn("3 requirements, 2 verified in 1.x, 1 open", self.of("start", "--migrate"))
        out = self.of("resume")
        for text in ("[n] L1.1 same", "[ ] L1.2 moved", "[x] L1.3 runs again", "test -f src/a.py"):
            self.assertIn(text, out)
        (self.d / "src/a.py").write_bytes(b"y\n")  # the proof was about the earlier code
        self.assertIn("src/a.py changed after you looked at it", self.of("resume"))

    @unittest.skipIf(os.name == "nt", "the lock of the system is different")
    def test_words_that_come_during_a_migration_are_not_lost(self):
        import fcntl
        self.of("start", text="translate the page\n")
        self.old(".orderfield/fields/ord_2", "ship the report")
        run = lambda *a: subprocess.Popen([sys.executable, OF, *a], cwd=self.d, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,  # noqa: E731
                                          env={**os.environ, "OF_REQUEST": "1"})
        with open(self.d / ".orderfield/lock", "a+") as f:  # another session writes now
            fcntl.flock(f, fcntl.LOCK_EX)
            p = run("start", "--migrate")
            time.sleep(1.5)
            self.assertIsNone(p.poll(), "the migration did not wait")
            q = run("amend")
            q.stdin.write("and the footer\n")
            q.stdin.close()
            time.sleep(1.5)
        p.communicate(timeout=60)
        out = q.stdout.read()
        q.wait(60)
        q.stdout.close()
        self.assertEqual((p.returncode, q.returncode), (0, 0), out)
        self.assertIn("and the footer", self.of("resume", "1"))

    def test_the_goal_of_a_phase_goes_with_it(self):
        self.old(done_when=["explore: the sources are read", "build: the export opens in Excel", "of contrast RESOLVED then of close"], done_when_closed_phases=["explore"])
        self.of("start", "--migrate")
        out = self.of("resume")
        self.assertIn("[ ] L1.4 build: the export opens in Excel", out)
        self.assertIn("[n] L1.3 explore: the sources are read", out)
        self.assertNotIn("RESOLVED", out)

    def test_an_open_request_of_this_engine_stays_open(self):
        self.of("start", text="translate the page\n")
        self.of("keep", "the page is in French")
        self.old(".orderfield/fields/ord_2", "ship the report")
        self.of("start", "--migrate")
        out = self.of("resume", "1")
        self.assertIn("translate the page", out)
        self.assertIn("the page is in French", out)
        self.assertIn("ship the report", self.of("resume", "2"))
        self.assertTrue((self.d / ".orderfield/1x/fields/ord_2/ORDER.json").is_file())

    @unittest.skipIf(os.name == "nt", "the system does not tell the start time")
    def test_a_new_process_with_the_number_of_an_old_child(self):
        home = self.old()
        rec = {"pid": os.getpid(), "started_at": "2026-01-01T10:00:00Z"}
        (home / "waves/001/spawns/kid.json").write_text(json.dumps(rec))
        self.of("start", "--migrate")

    @unittest.skipIf(os.name == "nt", "links need a privilege")
    def test_a_link_to_another_field_is_refused(self):
        home = self.old()
        real = self.d / "real.json"
        shutil.move(home / "ORDER.json", real)
        (home / "ORDER.json").symlink_to(real)
        self.assertIn("is a link", self.of("start", "--migrate", rc=2))

    def test_a_cut_between_the_renames_is_finished(self):
        self.old()
        self.of("start", "--migrate")
        os.rename(self.d / ".orderfield", self.d / ".orderfield.new")
        (self.d / "src").mkdir()
        self.assertIn("migration is complete", self.of("start", "--migrate", cwd=self.d / "src"))
        self.assertIn("L1.1 total in cents", self.of("resume"))
