import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

from tests.test_direct_core import FALSE, OF, TRUE, Base

INPROCESS_OPT_OUT = True  # real processes: sessions are told by the environment


class Need(Base):
    def test_a_line_with_a_source_asks_for_its_requirements(self):
        out = self.of("start", text="copy https://example.com/rooms/1 exactly\nin English\n")
        self.assertIn("next   L1 points to a source", out)
        out = self.of("need", "L1", "two bedrooms", "a red sofa in the living room", "--from", "photo 3")
        self.assertIn("[ ] L1.2 a red sofa in the living room  [from: photo 3]", out)
        self.assertIn("0/3 lines", out)
        self.of("need", "L1", "a red sofa in the living room", "a camera path", "--from", "message")
        self.of("prove", "L1.1-L1.2,L2", TRUE)
        self.assertIn("NOT CLOSED: L1.3", self.of("close", rc=1))

    def test_an_added_requirement_keeps_the_proofs_and_opens_a_closed_field(self):
        self.of("start", text="a\n")
        self.of("need", "L1", "x")
        self.of("prove", "L1.1", TRUE)
        self.of("close")
        out = self.of("need", "L1", "y")
        self.assertIn("[x] L1.1", out)
        self.assertIn("NOT CLOSED: L1.2", self.of("close", rc=1))

    def test_new_is_start_new_and_a_closed_request_says_so(self):
        self.of("start", text="a\n")
        out = self.of("new", text="b\n")
        self.assertIn("also open here, for another session: request 1", out)
        os.environ["OF_REQUEST"] = "2"  # this environment has no session id
        self.addCleanup(os.environ.pop, "OF_REQUEST")
        self.of("prove", "L1", TRUE)
        self.of("close")
        out = self.of("resume", "2")
        self.assertIn("\nCLOSED ", out)
        self.assertIn("next   nothing; this request is closed", out)

    def test_a_closed_request_with_a_stored_talk_has_no_next_step(self):
        self.of("start", text="do it\n")
        (self.d / ".orderfield/sources").mkdir()
        (self.d / ".orderfield/sources/chat.md").write_text("USER: plan\n")
        with open(self.log(), "a") as f:
            f.write('{"t": 1, "k": "chat", "messages": 1}\n')
        self.assertIn("Store what the user asked", self.of("resume"))
        self.of("prove", "L1", TRUE)
        self.of("close")
        out = self.of("resume")
        self.assertIn("next   nothing; this request is closed", out)
        self.assertNotIn("Store what", out)

    def test_the_user_can_cancel_a_request(self):
        self.of("start", text="a\nb\n")
        self.assertIn("ABANDONED by the user: stop this", self.of("close", "--abandon", "stop this"))
        self.assertIn("next   nothing", self.of("resume"))
        self.of("start", text="c\n")
        self.assertTrue((self.d / ".orderfield/done/1/ORDER.md").exists())
        self.assertIn("only the user", self.of("close", "--abandon", " ", rc=2))

    def test_a_requirement_needs_evidence_and_a_changed_file_opens_it(self):
        self.of("start", text="a\n")
        self.of("need", "L1", "the sofa is red", "--from", "photo 3")
        self.assertIn("--evidence", self.of("note", "L1.1", "it is red", rc=2))
        (self.d / "render.png").write_bytes(b"1")
        self.of("note", "L1.1", "red, as in photo 3", "--evidence", "render.png")
        self.assertIn("red, as in photo 3 (render.png)", self.of("close"))
        self.assertIn("**seen** the sofa is red", (self.d / ".orderfield/REQUIREMENTS.md").read_text(encoding="utf-8"))
        (self.d / "render.png").write_bytes(b"2")
        self.assertIn("[ ] L1.1", self.of("status"))

    def test_a_dropped_requirement_is_told_at_the_end_and_keeps_its_number(self):
        self.of("start", text="a\n")
        self.of("need", "L1", "x", "y")
        self.of("need", "--drop", "L1.1", "the photo shows another flat")
        self.of("prove", "L1.2", TRUE)
        self.assertIn("L1.1 x: the photo shows another flat", self.of("close"))
        self.of("need", "--drop", "L1", "why", rc=2)

    def test_a_proof_in_a_temporary_directory_is_refused(self):
        self.of("start", text="a\n")
        with tempfile.NamedTemporaryFile(suffix=".py") as t:
            self.assertIn("temporary directory", self.of("prove", "L1", f'"{sys.executable}" {t.name}', rc=2))
        (self.d / "t.py").touch()
        self.of("prove", "L1", f'"{sys.executable}" {self.d / "t.py"}')

    def test_decisions_are_in_resume(self):
        self.of("start", text="a\n")
        self.of("keep", "1 unit is 1 m", "--from", "plan.md")
        self.assertIn("- 1 unit is 1 m  [from: plan.md]", self.of("resume"))

    def test_each_line_of_a_plan_needs_a_requirement(self):
        (self.d / "plan.md").write_text("# Plan\nUse metric units.\n\n## Phase 1\n- Build the walls,\n  3.27 m high\n- [ ] Add 2 windows\n\n| Hall | 4.7 m |\n", encoding="utf-8")
        self.of("start", text="hello\ndo plan.md\n")
        out = self.of("plan", "plan.md")
        self.assertIn("[ ] L2.1 Build the walls, 3.27 m high  [from: plan.md:5-6]", out)
        self.assertIn("[ ] L2.2 Add 2 windows  [from: plan.md:7]", out)
        self.assertIn("no requirement has lines 2,9", out)
        self.of("need", "L2", "the hall is 4.7 m", "--from", "plan.md:9")
        self.of("prove", "L1-L2", TRUE)
        self.assertIn("plan.md lines 2", self.of("close", rc=1))
        self.of("keep", "metric units", "--from", "plan.md:2")
        self.of("close")
        (self.d / "plan.md").write_text("- Build the walls,\n  3.27 m high\n- Add 2 windows\n- Add a door\n", encoding="utf-8")
        self.assertIn("plan.md changed", self.of("status"))
        out = self.of("plan", "plan.md")
        self.assertIn("[x] L2.1", out)
        self.assertIn("[ ] L2.4 Add a door", out)


class Sessions(Base):
    def go(self, sid, *a, text="", rc=0, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OPENCODE", "GROK", "OF_"))}
        e |= {"HOME": str(self.d / "home"), "USERPROFILE": str(self.d / "home"), **env}
        if sid:
            e |= {"OPENCODE": "1", "OPENCODE_SESSION_ID": sid}
        (self.d / "w").mkdir(exist_ok=True)
        r = subprocess.run([sys.executable, OF, *a], cwd=self.d / "w", input=text, text=True, encoding="utf-8", capture_output=True, env=e)
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_two_requests_in_one_directory_do_not_mix(self):
        self.go("s1", "start", text="first\n")
        self.assertIn("of start --new", self.go("s2", "start", text="second\n", rc=3))
        self.go("s2", "start", "--new", text="second\n")
        self.go("s1", "prove", "L1", TRUE)
        self.assertIn("[ ] L1 second", self.go("s2", "status"))
        out = self.go("s1", "status")
        self.assertIn("[x] L1 first", out)
        self.assertIn("also open here, for another session: request 2: second", out)
        self.go("s2", "prove", "L1", FALSE, rc=1)
        self.go("s1", "close")
        self.assertIn("[!] L1 second", self.go("s3", "resume"))  # the only one that is open

    def test_a_new_session_must_select_and_then_stays(self):
        self.go("s1", "start", text="first\n")
        self.go("s2", "start", "--new", text="second\n")
        out = self.go("s3", "resume", rc=3)
        self.assertIn("request 1: first", out)
        self.assertIn("request 2: second", out)
        self.go("s3", "resume", "2")
        self.assertIn("L1 second", self.go("s3", "status"))
        self.assertIn("L1 first", self.go("", "status", OF_REQUEST="1"))

    def test_the_same_message_again_is_the_same_request(self):
        self.go("s1", "start", text="first\n")
        self.assertIn("nothing was replaced", self.go("s2", "start", text="first\n"))

    def test_the_talk_before_a_short_request_is_its_plan(self):
        now = int(time.time() * 1000)
        db = self.d / "home/.local/share/opencode/opencode.db"
        db.parent.mkdir(parents=True)
        c = sqlite3.connect(db)
        c.executescript("create table session_v2(id, directory, time_updated, model); create table session_message(session_id, type, time_created, data);"
                        "create table session_part(session_id, type, time_created, data);")
        c.execute("insert into session_v2 values('s1',?,?,'{}')", (str((self.d / "w").resolve()), now))
        for t, text in ((now - 9000000, "the sofa must be blue"), (now - 1000, "ok, do it")):
            c.execute("insert into session_message values('s1','user',?,?)", (t, json.dumps({"text": text})))
        c.execute("insert into session_part values('s1','text',?,?)", (now - 8000000, json.dumps({"text": "Plan: also a red door"})))
        c.commit()
        c.close()
        out = self.go("s1", "start", text="ok, do it\n")
        self.assertIn("2 messages of this session came before", out)
        self.assertIn("next   the request is short", out)
        talk = (self.d / "w/.orderfield/sources/chat.md").read_text(encoding="utf-8")
        self.assertEqual(talk, "USER: the sofa must be blue\n\nSAID: Plan: also a red door\n")
        self.assertNotIn("the request is short", self.go("s1", "need", "L1", "a blue sofa", "--from", "chat"))

    def test_resume_tells_what_an_earlier_session_found(self):
        self.go("s1", "start", text="copy the flat\n")
        root, now = str((self.d / "w").resolve()), int(time.time() * 1000) + 5
        db = self.d / "home/.local/share/opencode/opencode.db"
        db.parent.mkdir(parents=True)
        c = sqlite3.connect(db)
        c.executescript("create table session_v2(id, directory, time_updated, model); create table session_message(session_id, type, time_created, data);"
                        "create table session_part(session_id, type, time_created, data);")
        c.execute("insert into session_v2 values('s1',?,?,'{}')", (root, now))
        c.execute("insert into session_message values('s1','user',?,?)", (now, json.dumps({"text": "the sofa must be blue"})))
        for n, (kind, d) in enumerate([("reasoning", {"text": "the kitchen is 3 m wide in photo 4"}),
                                       ("tool", {"name": "write", "state": {"input": {"path": f"{root}/kitchen.py", "content": "x"}}})]):
            c.execute("insert into session_part values('s1',?,?,?)", (kind, now + n, json.dumps(d)))
        c.commit()
        c.close()
        # another harness, with its own session file in the same directory
        slug = "".join(x if x.isascii() and x.isalnum() else "-" for x in root)
        p = self.d / f"home/.claude/projects/{slug}/abc.jsonl"
        p.parent.mkdir(parents=True)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 1))
        p.write_text(json.dumps({"type": "assistant", "timestamp": stamp, "message": {"content": [{"type": "text", "text": "the hall has a mirror"}]}}) + "\n", encoding="utf-8")
        out = self.go("s2", "resume")
        self.assertIn("the kitchen is 3 m wide in photo 4", out)
        self.assertIn("the user said there, and the order does not have it: the sofa must be blue", out)
        self.assertIn("kitchen.py", out)
        self.assertIn("the hall has a mirror", out)
        self.assertIn("kitchen is 3 m", (self.d / "w/.orderfield/trail/opencode-s1.md").read_text(encoding="utf-8"))
        db.unlink()  # the copy stays after the harness deletes its own
        self.assertIn("records of older sessions: .orderfield/trail/opencode-s1.md", self.go("s2", "resume"))


if __name__ == "__main__":
    unittest.main()
