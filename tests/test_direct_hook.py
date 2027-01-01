import json
import os
import subprocess
import sys
import time
import unittest

from tests.test_direct_core import OF, TRUE, Base



class Hook(Base):
    def hook(self, event, sid="s1", **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OF_"))}
        r = subprocess.run([sys.executable, OF, "hook", event], cwd=self.d.parent, text=True, capture_output=True,
                           env={**clean, **env}, input=json.dumps({"cwd": str(self.d), "session_id": sid}))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def as_session(self, *a, text=None):
        os.environ["CLAUDE_CODE_SESSION_ID"] = "s1"
        self.addCleanup(os.environ.pop, "CLAUDE_CODE_SESSION_ID", None)
        return self.of(*a, text=text)

    def test_silent_without_a_field_and_in_a_child(self):
        self.assertEqual(self.hook("start") + self.hook("stop"), "")
        self.as_session("start", text="a\n")
        self.assertEqual(self.hook("start", OF_CHILD="x") + self.hook("stop", OF_CHILD="x"), "")

    def test_an_old_request_number_is_no_error_in_each_turn(self):
        self.as_session("start", text="a\n")
        r = subprocess.run([sys.executable, OF, "hook", "stop"], cwd=self.d, text=True, capture_output=True, input="{}", env={**os.environ, "OF_REQUEST": "9"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertIn("no request 9", r.stderr)

    @unittest.skipUnless(os.name == "nt", "a process group does this on POSIX")
    def test_a_check_that_hangs_leaves_no_process(self):
        sys.path.insert(0, os.path.dirname(OF))
        from direct import core
        (self.d / "slow.py").write_text("import time\nopen('begin', 'w').close()\ntime.sleep(12)\nopen('late', 'w').close()\n")
        self.assertEqual(core.execute(f'"{sys.executable}" slow.py', self.d, 6)[0], core.LATE)
        time.sleep(10)
        self.assertEqual((os.path.exists(self.d / "begin"), os.path.exists(self.d / "late")), (True, False))

    def test_start_gives_the_open_lines(self):
        self.as_session("start", text="alpha\nbeta\n")
        self.as_session("prove", "L1", TRUE)
        out = self.hook("start")
        self.assertIn("L2 beta", out)
        self.assertNotIn("L1 alpha", out)

    def test_an_earlier_request_of_the_session_is_still_open(self):
        self.as_session("start", text="first work\n")
        self.as_session("new", text="second work\n")
        self.as_session("close", "--abandon", "no")
        self.assertIn("first work", self.hook("start"))
        self.assertIn("of.py resume 1`", self.hook("start"))
        self.assertIn("`of resume 1` first", self.hook("stop"))
        self.assertIn("block", self.hook("stop"))

    def test_stop_speaks_only_to_the_session_that_worked(self):
        self.as_session("start", "--no-loop", text="a\n")
        self.assertEqual(json.loads(self.hook("stop"))["decision"], "block")
        self.assertEqual(self.hook("stop", sid="other"), "")
        self.as_session("prove", "L1", TRUE)
        self.assertIn("of close", self.hook("stop"))
        self.as_session("close")
        self.assertEqual(self.hook("stop") + self.hook("start"), "")

    def test_silent_for_a_1x_field_and_for_a_repository_below_a_field(self):
        self.as_session("start", text="a\n")
        for name, mark in (("one", ".orderfield/ORDER.json"), ("two", ".git/HEAD")):
            p = self.d / name / mark
            p.parent.mkdir(parents=True)
            p.write_text("{}")
            top, self.d = self.d, self.d / name
            self.assertEqual(self.hook("start") + self.hook("stop"), "")
            self.d = top

    def test_stop_is_silent_after_a_stored_gap(self):
        self.as_session("start", text="a\nb\n")
        self.as_session("note", "--gap", "L2", "the user must give the key")
        self.assertIn("L1-L2 have no proof", self.hook("stop"))
        self.as_session("prove", "L1", TRUE)
        self.assertEqual(self.hook("stop"), "")

    def test_a_damaged_field_does_not_stop_a_session(self):
        self.as_session("start", text="a\n")
        self.log().write_text("")
        (self.d / ".orderfield/ORDER.md").unlink()
        self.assertIn("cannot be read", self.hook("start"))
        self.assertEqual(self.hook("stop"), "")

    @unittest.skipIf(os.name == "nt", "a directory in use cannot be deleted")
    def test_a_deleted_directory_does_not_stop_a_session(self):
        cmd = f'mkdir gone && cd gone && rmdir ../gone && echo "{{}}" | "{sys.executable}" "{OF}" hook stop'
        r = subprocess.run(["sh", "-c", cmd], cwd=self.d, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_silent_after_the_user_cancelled(self):
        self.as_session("start", text="a\n")
        self.as_session("close", "--abandon", "stop")
        self.assertEqual(self.hook("start") + self.hook("stop"), "")

    def test_line_that_failed_after_close_is_reported(self):
        self.as_session("start", "--no-loop", text="a\n")
        self.as_session("prove", "L1", f'"{sys.executable}" -c "import os; raise SystemExit(os.path.exists(\'bad\'))"')
        self.as_session("close")
        (self.d / "bad").touch()
        self.of("close", rc=1)
        self.assertIn("L1 a", self.hook("start"))

    def pre_hook(self, tool, path, **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OF_"))}
        payload = {"cwd": str(self.d), "session_id": "s1", "tool_name": tool, "tool_input": {"file_path": path}}
        r = subprocess.run([sys.executable, OF, "hook", "pre"], cwd=self.d.parent, text=True, capture_output=True,
                           env={**clean, **env}, input=json.dumps(payload))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def test_pre_silent_without_field_in_child_and_for_read(self):
        self.assertEqual(self.pre_hook("Edit", "src/a.py"), "")
        self.as_session("start", text="a\n")
        denied = json.loads(self.pre_hook("Edit", ".orderfield/ORDER.md", OF_CHILD="x"))["hookSpecificOutput"]
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertEqual(self.pre_hook("Read", ".orderfield/ORDER.md"), "")

    def test_pre_denies_core_files_and_allows_checks(self):
        self.as_session("start", text="a\n")
        self.as_session("new", text="b\n")
        for target in (".orderfield/ORDER.md", ".orderfield/log.jsonl", ".orderfield/requests/2/ORDER.md", ".orderfield/requests/2/log.jsonl"):
            out = json.loads(self.pre_hook("Write", target))["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], "deny", target)
            self.assertIn("of amend", out["permissionDecisionReason"])
        self.assertEqual(self.pre_hook("Write", ".orderfield/checks/c1.sh"), "")

    def test_pre_denies_leader_edits_overlapping_running_children(self):
        self.as_session("start", text="a\n")
        (self.d / "src").mkdir()
        (self.d / "src/a.py").write_text("x = 1\n")
        (self.d / "alias").symlink_to("src", target_is_directory=True)
        live = self.d / ".orderfield/live"
        live.mkdir()
        sys.path.insert(0, os.path.dirname(OF))
        from direct import core
        (live / "kid.json").write_text(json.dumps({
            "name": "kid", "state": "running", "launcher": os.getpid(), "launcher_born": core.born(os.getpid()),
            "files": ["src"], "lines": [1], "t0": time.time(), "seen": time.time(), "last": "Edit"}))
        for tool, target in (("Edit", "src/a.py"), ("Write", str(self.d / "alias/a.py")), ("MultiEdit", "src/new/b.py")):
            out = json.loads(self.pre_hook(tool, target))["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], "deny", target)
            self.assertIn("kid", out["permissionDecisionReason"])
        self.assertEqual(self.pre_hook("Edit", "other/b.py"), "")
        self.as_session("new", text="second\n")
        out = json.loads(self.pre_hook("Edit", "src/a.py"))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        (live / "kid.json").write_text(json.dumps({
            "name": "kid", "state": "reported", "launcher": os.getpid(), "launcher_born": core.born(os.getpid()),
            "files": ["src"], "lines": [1], "t0": time.time(), "seen": time.time(), "last": "done"}))
        self.assertEqual(self.pre_hook("Edit", "src/a.py"), "")

    def test_pre_allows_unrelated_paths_prefix_siblings_dead_lost_and_non_edit_tools(self):
        self.as_session("start", text="a\n")
        (self.d / "src").mkdir()
        (self.d / "src/a.py").write_text("x = 1\n")
        sys.path.insert(0, os.path.dirname(OF))
        from direct import core
        self.assertTrue(core.overlap("src\\a.py", "src"))
        self.assertTrue(core.overlap("src/a.py", "src\\"))
        self.assertTrue(core.alive(os.getpid()))
        self.assertFalse(core.alive(0))
        live = self.d / ".orderfield/live"
        live.mkdir()
        born = core.born(os.getpid())
        (live / "k1.json").write_text(json.dumps({
            "name": "k1", "state": "running", "launcher": os.getpid(), "launcher_born": born,
            "files": ["src"], "lines": [1], "t0": time.time(), "seen": time.time(), "last": "Edit"}))
        (live / "k2.json").write_text(json.dumps({
            "name": "k2", "state": "running", "launcher": os.getpid(), "launcher_born": born,
            "files": ["app.py"], "lines": [1], "t0": time.time(), "seen": time.time(), "last": "Edit"}))
        for path in ("src2/a.py", "src_backup/a.py", "app.py.bak", str(self.d.parent / "outside.txt"), ".orderfield/checks/sub/check.sh"):
            self.assertEqual(self.pre_hook("Edit", path), "", path)
        for tool in ("Bash", "Grep", "Glob", "Read"):
            self.assertEqual(self.pre_hook(tool, "src/a.py"), "", tool)
            self.assertEqual(self.pre_hook(tool, ".orderfield/ORDER.md"), "", tool)
        out = json.loads(self.pre_hook("Write", ".orderfield/order.md"))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OF_"))}
        for payload in (
            {"cwd": str(self.d / "src"), "session_id": "s1", "tool_name": "Edit", "tool_input": {"file_path": "a.py"}},
        ):
            r = subprocess.run([sys.executable, OF, "hook", "pre"], cwd=self.d.parent, text=True, capture_output=True,
                               env=clean, input=json.dumps(payload))
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            self.assertEqual(json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        for bad_input in (None, [], {"file_path": "  "}):
            r = subprocess.run([sys.executable, OF, "hook", "pre"], cwd=self.d.parent, text=True, capture_output=True,
                               env=clean, input=json.dumps({"cwd": str(self.d), "session_id": "s1", "tool_name": "Edit", "tool_input": bad_input}))
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        for state, extra in (("failed", {}), ("stopped", {}), ("lost", {"launcher": 999999, "pid": 999999, "born": "Mon Jan  1 00:00:00 2001"})):
            (live / "k1.json").write_text(json.dumps({
                "name": "k1", "state": state, "launcher": os.getpid(), "launcher_born": born,
                "files": ["src"], "lines": [1], "t0": time.time(), "seen": time.time(), "last": state, **extra}))
            self.assertEqual(self.pre_hook("Edit", "src/a.py"), "", state)

    def test_start_is_nonce_framed_and_precompact_keeps_decisions(self):
        self.assertEqual(self.hook("precompact"), "")
        self.as_session("start", "--no-loop", text="alpha\nbeta\n")
        self.as_session("keep", "scale is 1:50")
        started = self.hook("start")
        self.assertIn("<<<ORDERFIELD-DATA-", started)
        self.assertIn("<<<END-ORDERFIELD-DATA-", started)
        self.assertIn("L1 alpha", started)
        pc = self.hook("precompact")
        self.assertIn("<<<ORDERFIELD-DATA-", pc)
        self.assertIn("L1 alpha", pc)
        self.assertIn("scale is 1:50", pc)
        self.assertEqual(self.hook("precompact", OF_CHILD="x"), "")

    def test_task_hook_blocks_until_proved_or_gapped(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OF_"))}
        self.as_session("start", "--no-loop", text="alpha\n")
        r = subprocess.run([sys.executable, OF, "hook", "task"], cwd=self.d, text=True, capture_output=True,
                           env=clean, input=json.dumps({"cwd": str(self.d), "session_id": "s1"}))
        self.assertEqual(r.returncode, 2)
        self.assertIn("L1 have no proof", r.stderr)
        r_other = subprocess.run([sys.executable, OF, "hook", "task"], cwd=self.d, text=True, capture_output=True,
                                 env=clean, input=json.dumps({"cwd": str(self.d), "session_id": "other"}))
        self.assertEqual(r_other.returncode, 0)
        self.as_session("prove", "L1", TRUE)
        r_unclosed = subprocess.run([sys.executable, OF, "hook", "task"], cwd=self.d, text=True, capture_output=True,
                                    env=clean, input=json.dumps({"cwd": str(self.d), "session_id": "s1"}))
        self.assertEqual(r_unclosed.returncode, 2)
        self.assertIn("of close", r_unclosed.stderr)
        self.as_session("close")
        r_done = subprocess.run([sys.executable, OF, "hook", "task"], cwd=self.d, text=True, capture_output=True,
                                env=clean, input=json.dumps({"cwd": str(self.d), "session_id": "s1"}))
        self.assertEqual(r_done.returncode, 0)

    def test_cursor_payload_fields_work_in_start_and_pre(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OF_"))}
        self.as_session("start", "--no-loop", text="cursor task\n")
        r_start = subprocess.run([sys.executable, OF, "hook", "start"], cwd=self.d.parent, text=True, capture_output=True,
                                 env=clean, input=json.dumps({"workspace_roots": [str(self.d)], "conversation_id": "s1"}))
        self.assertEqual(r_start.returncode, 0)
        self.assertIn("cursor task", r_start.stdout)
        r_pre = subprocess.run([sys.executable, OF, "hook", "pre"], cwd=self.d.parent, text=True, capture_output=True,
                               env=clean, input=json.dumps({"workspace_roots": [str(self.d)], "file_path": ".orderfield/ORDER.md"}))
        self.assertEqual(json.loads(r_pre.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    @unittest.skipIf(os.name == "nt", "run.sh needs a POSIX shell")
    def test_run_sh_skips_python_without_field_and_invokes_with_field(self):
        run_sh = os.path.join(os.path.dirname(os.path.dirname(OF)), "hooks", "run.sh")
        fake_bin = self.d / "fakebin"
        fake_bin.mkdir()
        marker = self.d / "py-called"
        (fake_bin / "python3").write_text(f"#!/bin/sh\ntouch '{marker}'\nexec '{sys.executable}' \"$@\"\n")
        (fake_bin / "python3").chmod(0o755)
        env = {"PATH": f"{fake_bin}:/usr/bin:/bin", "HOME": str(self.d)}
        r0 = subprocess.run(["sh", run_sh, "start"], cwd=self.d, env=env, input="{}", capture_output=True, text=True)
        self.assertEqual((r0.returncode, r0.stdout), (0, ""))
        self.assertFalse(marker.exists())
        self.as_session("start", "--no-loop", text="fast hook\n")
        r1 = subprocess.run(["sh", run_sh, "start"], cwd=self.d, env=env,
                            input=json.dumps({"cwd": str(self.d), "session_id": "s1"}), capture_output=True, text=True)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertTrue(marker.exists())
        self.assertIn("fast hook", r1.stdout)
        marker.unlink()
        r2 = subprocess.run([sh_cmd := "sh", "-c", f'unset PWD; exec {sh_cmd} "$1" start', "_", run_sh], cwd=self.d, env=env,
                            input=json.dumps({"cwd": str(self.d), "session_id": "s1"}), capture_output=True, text=True)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertTrue(marker.exists())
        self.assertIn("fast hook", r2.stdout)

    def test_child_pre_blocks_protected_out_of_scope_sibling_claim_and_recursion(self):
        self.as_session("start", "--no-loop", "--protect", "migrations/", text="alpha\n")
        (self.d / "src").mkdir()
        (self.d / "src/a.py").write_text("1\n")
        (self.d / "src/b.py").write_text("2\n")
        (self.d / "migrations").mkdir()
        (self.d / "migrations/001.sql").write_text("select 1;\n")
        live = self.d / ".orderfield/live"
        live.mkdir(exist_ok=True)
        from direct import core
        born = core.born(os.getpid())
        now = time.time()
        (live / "w1.json").write_text(json.dumps({
            "name": "w1", "state": "running", "launcher": os.getpid(), "launcher_born": born,
            "files": ["src/a.py"], "lines": [1], "t0": now, "seen": now, "last": "edit"}))
        (live / "w2.json").write_text(json.dumps({
            "name": "w2", "state": "running", "launcher": os.getpid(), "launcher_born": born,
            "files": ["src/b.py"], "lines": [1], "t0": now, "seen": now, "last": "edit"}))
        self.as_session("keep", "--claim", "lock schema.sql", "--files", "schema.sql")
        self.assertEqual(self.pre_hook("Edit", "src/a.py", OF_CHILD="w1"), "")
        for bad in ("migrations/001.sql", "src/b.py", "src/other.py", "schema.sql"):
            out = json.loads(self.pre_hook("Edit", bad, OF_CHILD="w1"))["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], "deny", bad)
        if os.name != "nt":
            (self.d / "real_dir").mkdir()
            (self.d / "real_dir/secret.py").write_text("1\n")
            (self.d / "claim_alias").symlink_to("real_dir", target_is_directory=True)
            self.as_session("keep", "--claim", "lock alias", "--files", "claim_alias/secret.py")
            out_sym = json.loads(self.pre_hook("Edit", "real_dir/secret.py", OF_CHILD="w1"))["hookSpecificOutput"]
            self.assertEqual(out_sym["permissionDecision"], "deny")
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OF_"))}
        for key in ("old_path", "new_path", "previous_filename"):
            payload = {"cwd": str(self.d), "session_id": "s1", "tool_name": "Edit", "tool_input": {key: "migrations/001.sql"}}
            r = subprocess.run([sys.executable, OF, "hook", "pre"], cwd=self.d.parent, text=True, capture_output=True,
                               env={**clean, "OF_CHILD": "w1"}, input=json.dumps(payload))
            self.assertEqual(json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"], "deny", key)
        fork_dir = self.d / ".claude/skills/myfork"
        fork_dir.mkdir(parents=True)
        (fork_dir / "SKILL.md").write_text("---\nname: myfork\ncontext: fork\n---\nbody\n", encoding="utf-8")
        for tool, inp in (("Agent", {"prompt": "hi"}), ("Skill", {"skill": "orderfield"}), ("Skill", {"skill": "myfork"})):
            payload = {"cwd": str(self.d), "session_id": "s1", "tool_name": tool, "tool_input": inp}
            r = subprocess.run([sys.executable, OF, "hook", "pre"], cwd=self.d.parent, text=True, capture_output=True,
                               env={**clean, "OF_CHILD": "w1"}, input=json.dumps(payload))
            self.assertEqual(json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"], "deny", (tool, inp))

    def test_post_hook_delivers_mid_turn_notices_and_amends(self):
        self.as_session("start", "--no-loop", text="alpha\nbeta\n")
        live = self.d / ".orderfield/live"
        live.mkdir(exist_ok=True)
        (live / "w1.json").write_text(json.dumps({
            "name": "w1", "state": "running", "launcher": os.getpid(),
            "files": ["src/a.py"], "lines": [1], "t0": time.time(), "seen": time.time(), "last": "work"}))
        from direct import board, core
        f = core.Field(self.d / ".orderfield")
        board.post(f, "FAIL", "avoid yaml load", by="w2")
        board.post(f, "FACT", "own note ignored", by="w1")
        board.post(f, "SUGGESTION", "change=x | evidence=other.py:1", by="w2", files=["other.py"])
        board.post(f, "SUGGESTION", "change=y | evidence=a.py:2", by="w2", files=["src/a.py"])
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OF_"))}
        payload = json.dumps({"cwd": str(self.d), "session_id": "s1"})
        r1 = subprocess.run([sys.executable, OF, "hook", "post"], cwd=self.d.parent, text=True, capture_output=True,
                            env={**clean, "OF_CHILD": "w1"}, input=payload)
        self.assertEqual((r1.returncode, r1.stderr), (0, ""))
        ctx = json.loads(r1.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("avoid yaml load", ctx)
        self.assertIn("change=y", ctx)
        self.assertNotIn("own note ignored", ctx)
        self.assertNotIn("change=x", ctx)
        r2 = subprocess.run([sys.executable, OF, "hook", "post"], cwd=self.d.parent, text=True, capture_output=True,
                            env={**clean, "OF_CHILD": "w1"}, input=payload)
        self.assertEqual(r2.stdout, "")
        self.as_session("amend", "--changes", "L1", text="alpha v2\n")
        r3 = subprocess.run([sys.executable, OF, "hook", "post"], cwd=self.d.parent, text=True, capture_output=True,
                            env={**clean, "OF_CHILD": "w1"}, input=payload)
        self.assertIn("[AMEND]", json.loads(r3.stdout)["hookSpecificOutput"]["additionalContext"])

    @unittest.skipIf(os.name == "nt", "run.sh needs a POSIX shell")
    def test_run_sh_allows_pre_and_post_in_child_but_skips_start_and_stop(self):
        run_sh = os.path.join(os.path.dirname(os.path.dirname(OF)), "hooks", "run.sh")
        fake_bin = self.d / "fakebin2"
        fake_bin.mkdir()
        marker = self.d / "py-called2"
        (fake_bin / "python3").write_text(f"#!/bin/sh\ntouch '{marker}'\nexec '{sys.executable}' \"$@\"\n")
        (fake_bin / "python3").chmod(0o755)
        self.as_session("start", "--no-loop", text="alpha\n")
        env = {"PATH": f"{fake_bin}:/usr/bin:/bin", "HOME": str(self.d), "OF_CHILD": "kid"}
        payload = json.dumps({"cwd": str(self.d), "session_id": "s1", "tool_name": "Edit", "tool_input": {"file_path": ".orderfield/ORDER.md"}})
        for ev in ("start", "stop"):
            r = subprocess.run(["sh", run_sh, ev], cwd=self.d, env=env, input=payload, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout, marker.exists()), (0, "", False), ev)
        for ev in ("pre", "post"):
            if marker.exists():
                marker.unlink()
            r = subprocess.run(["sh", run_sh, ev], cwd=self.d, env=env, input=payload, capture_output=True, text=True)
            self.assertEqual((r.returncode, marker.exists()), (0, True), ev)


if __name__ == "__main__":
    unittest.main()
