"""The choice of harness, model and number of children."""
import json
import os
import sqlite3
import subprocess
import sys
import time
import unittest

from tests.test_direct_core import OF, TRUE, Base
from tests.test_direct_run import FAKE



@unittest.skipIf(os.name == "nt", "uses a POSIX script as a fake harness")
class Team(Base):
    def setUp(self):
        super().setUp()
        self.bin = self.d / "bin"
        self.bin.mkdir()
        fake = self.bin / "claude"
        fake.write_text(FAKE.format(py=sys.executable))
        fake.chmod(0o755)
        self.of("start", text="general rule\nbuild a\nbuild b\n")
        self.env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.d), "OF_HARNESS": "claude", "OF_MAX_CHILDREN": "8"}

    def quota(self, **used):
        week = (time.time() + 9999) * 1000
        limits = {k: {"session": None, "weekly": {"usedPercent": v, "resetsAt": week}} for k, v in used.items()}
        limits["claude"] = {**limits["claude"], "session": {"usedPercent": 100, "resetsAt": 1000}}  # this window is over
        exe = self.bin / "orca"
        exe.write_text(f"#!{sys.executable}\nprint({json.dumps(json.dumps({'result': {'rateLimits': limits}}))})\n")
        exe.chmod(0o755)

    def call(self, *a, **env):
        r = subprocess.run([sys.executable, OF, *a], cwd=self.d, env={**self.env, **env}, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def go(self, *a, **env):
        return self.call("run", "a", "L2", "do it", "--files", "a.py", "--check", TRUE, *a, **env)

    def test_good_quota_asks_nothing(self):
        self.quota(claude=20)
        rc, out = self.call("team")
        self.assertIn("80% left", out)
        self.assertIn("do not ask the user", out)
        self.assertEqual(self.go()[0], 0)

    def test_low_quota_stops_until_the_user_selects(self):
        self.quota(claude=90, opencodeGo=10)
        other = self.bin / "opencode"
        other.write_text("#!/bin/sh\n")
        other.chmod(0o755)
        state = self.d / ".local/state/opencode"
        state.mkdir(parents=True)
        (state / "model.json").write_text(json.dumps({"recent": [{"providerID": "p", "modelID": "m"}]}))
        rc, out = self.go()
        self.assertEqual(rc, 2)
        self.assertIn("low quota", out)
        out = self.call("team")[1]
        self.assertIn("ASK THE USER", out)
        self.assertIn("--with opencode --model p/m", out)
        self.assertEqual(self.go("--with", "claude")[0], 0)

    def test_no_quota_stops_also_a_selected_harness(self):
        self.quota(claude=100)
        rc, out = self.go("--with", "claude")
        self.assertEqual(rc, 2)
        self.assertIn("has no quota", out)
        self.assertNotIn("--with claude", self.call("team")[1])

    def test_a_harness_that_gives_no_models_does_not_stop_the_list(self):
        (self.d / "bin/codex").write_text("#!/bin/sh\nexit 1\n")
        (self.d / "bin/codex").chmod(0o755)
        self.assertIn("--with codex --model (its default)", self.call("team", "--all")[1])

    def test_the_list_has_this_harness_and_an_unknown_one_asks(self):
        self.assertIn("--with claude --model sonnet", self.call("team", "--all")[1])
        out = self.call("team", OF_HARNESS="")[1]
        self.assertIn("ASK THE USER", out)
        self.assertNotIn("do not ask", out)

    def test_a_broken_orca_blocks_nothing(self):
        exe = self.bin / "orca"
        for text in ("#!/bin/sh\necho no json\n", "#!/bin/sh\necho '[]'\n", "#!/bin/sh\nexit 3\n",
                     *("#!/bin/sh\necho '" + json.dumps({"result": {"rateLimits": {"claude": {"session": w}}}}) + "'\n" for w in (
                         {"usedPercent": 10, "resetsAt": "2099-01-01T00:00:00Z"}, {"usedPercent": [10]}))):
            exe.write_text(text)
            exe.chmod(0o755)
            self.assertIn("quota unknown", self.call("team")[1])
        self.assertEqual(self.go()[0], 0)

    def test_children_wait_for_a_free_place(self):
        cmd = [sys.executable, OF, "run"]
        ps = [subprocess.Popen([*cmd, n, line, "do it", "--files", f"{n}.py", "--check", TRUE], cwd=self.d, text=True,
                               env={**self.env, "OF_MAX_CHILDREN": "1"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
              for n, line in (("a", "L1"), ("b", "L2"), ("c", "L3"))]
        outs = [p.communicate(timeout=60)[0] for p in ps]
        self.assertEqual([p.returncode for p in ps], [0, 0, 0], outs)
        self.assertIn("waits for a free place", "".join(outs))
        kids = [json.loads(p.read_text()) for p in (self.d / ".orderfield/live").glob("*.json")]
        spans = sorted((k["t0"], k["t1"]) for k in kids)
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), spans)

    def model(self, name, **env):
        return self.call("team", OF_HARNESS=name, **env)[1].split("here", 1)[1].split(":")[0].split()

    def test_the_child_uses_the_model_of_the_session(self):
        p = self.d / ".claude/projects/x"
        p.mkdir(parents=True)
        (p / "s1.jsonl").write_text('{"model":"claude-old"}\n{"model":"claude-new"}\n{"model":"<synthetic>"}\n')
        env = {"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_EFFORT": "high"}
        self.assertEqual(self.model("claude", **env), ["claude", "claude-new", "high"])
        self.assertIn("claude claude-new high started", self.go(**env)[1])
        self.assertIn("claude m1 started", self.go("--model", "m1", CLAUDE_CODE_SESSION_ID="s1")[1])

        p = self.d / ".codex/sessions/2026/01/02"
        p.mkdir(parents=True)
        row = {"type": "turn_context", "payload": {"model": "gpt-x", "effort": "low"}}
        (p / "rollout-1-t1.jsonl").write_text(json.dumps(row, separators=(",", ":")) + "\n")
        self.assertEqual(self.model("codex", CODEX_THREAD_ID="t1"), ["codex", "gpt-x", "low"])

        p = self.d / ".local/share/opencode"
        p.mkdir(parents=True)
        db = sqlite3.connect(p / "opencode.db")
        db.execute("create table session_v2 (id text, model text)")
        db.execute("insert into session_v2 values ('o1', ?)", (json.dumps({"id": "m", "providerID": "p", "variant": "default"}),))
        db.commit()
        db.close()
        self.assertEqual(self.model("opencode", OPENCODE_SESSION_ID="o1"), ["opencode", "p/m"])

    def test_an_unknown_session_uses_the_default(self):
        for name, key in (("claude", "CLAUDE_CODE_SESSION_ID"), ("codex", "CODEX_THREAD_ID"), ("opencode", "OPENCODE_SESSION_ID")):
            self.assertEqual(self.model(name, **{key: "none"}), [name, "default", "model"])

    def test_the_harness_is_the_one_that_runs_the_command(self):
        for name, key in (("grok", "GROK_AGENT"), ("agy", "ANTIGRAVITY_AGENT"), ("opencode", "OPENCODE"), ("claude", "CLAUDECODE")):
            self.assertIn(f"here      {name} ", self.call("team", OF_HARNESS="", **{key: "1"})[1])
        self.assertIn("here      fx ", self.call("team", OF_HARNESS="", AI_AGENT="fx")[1])

    def test_team_all_mentions_cross_model_review_when_another_harness_exists(self):
        rc, out = self.call("team", "--all")
        self.assertEqual(rc, 0)
        self.assertNotIn("of loop --with HARNESS", out)
        other = self.bin / "codex"
        other.write_text("#!/bin/sh\nexit 1\n")
        other.chmod(0o755)
        rc, out = self.call("team", "--all")
        self.assertEqual(rc, 0)
        self.assertIn("of loop --with HARNESS", out)
        self.assertIn("of loop --plan --with HARNESS", out)
        self.quota(claude=20, codex=20)
        self.assertIn("do not ask the user", self.call("team")[1])

    def test_orca_bin_skips_gnome_reader_and_honors_override(self):
        from unittest import mock
        from direct import team
        gnome = self.bin / "orca"
        gnome.write_text("#!/usr/bin/python3\n# GNOME screen reader\nimport orca\n")
        gnome.chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": str(self.bin), "ORCA_CLI_COMMAND": "", "ORCA_WORKTREE_ID": ""}, clear=False), \
                mock.patch.object(team.sys, "platform", "linux"):
            self.assertEqual(team.orca_bin(), "")
        ide = self.bin / "orca-ide"
        ide.write_text("#!/bin/sh\n")
        ide.chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": str(self.bin), "ORCA_CLI_COMMAND": "", "ORCA_WORKTREE_ID": ""}, clear=False), \
                mock.patch.object(team.sys, "platform", "linux"):
            self.assertEqual(team.orca_bin(), str(ide))
        custom = self.bin / "my-orca"
        custom.write_text("#!/bin/sh\n")
        custom.chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": str(self.bin), "ORCA_CLI_COMMAND": str(custom)}, clear=False):
            self.assertEqual(team.orca_bin(), str(custom))

    def test_native_agy_usage_fallback_and_cooldown(self):
        from direct import team
        agy = self.bin / "agy"
        agy.write_text('#!/bin/sh\necho "5h window: 70% used, weekly: 20% left"\n')
        agy.chmod(0o755)
        out = self.call("team", OF_HARNESS="agy")[1]
        self.assertIn("20% left", out)
        agy.write_text(f"#!{sys.executable}\nimport json, time\nprint(json.dumps({{'usedPercent': 35, 'resetsAt': (time.time()+3600)*1000}}))\n")
        agy.chmod(0o755)
        self.assertIn("65% left", self.call("team", OF_HARNESS="agy")[1])
        live = self.d / ".orderfield/live"
        team.note_limit(live, "claude", time.time() + 120, "429")
        rc, err = self.go("--with", "claude")
        self.assertEqual(rc, 2)
        self.assertIn("rate limit", err)


if __name__ == "__main__":
    unittest.main()
