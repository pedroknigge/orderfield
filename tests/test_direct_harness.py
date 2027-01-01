"""The stream readers against lines recorded from the real harnesses, December 2026."""
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from direct.harness import HARNESS

REFUSED = "No one can approve this action in a non-interactive session, so it was not run. Do not retry it."
LINES = {
    "claude": [
        ({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "ls  -l"}}]}}, "step", "Bash ls -l"),
        ({"type": "system", "subtype": "permission_denied", "tool_name": "Bash"}, "denied", "Bash"),
        ({"type": "result", "is_error": False, "result": "ok", "usage": {}}, "report", "ok")],
    "codex": [
        ({"type": "item.started", "item": {"type": "command_execution", "command": "/bin/zsh -lc 'ls -l'"}}, "step", "Shell ls -l"),
        ({"type": "item.completed", "item": {"type": "command_execution", "command": "git push", "status": "declined"}}, "denied", "Shell git push"),
        ({"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}}, None, None),
        ({"type": "turn.completed", "usage": {"input_tokens": 1}}, "report", "ok")],
    "grok": [
        ({"type": "tool_call", "subtype": "started", "tool_call": {"function": {"name": "write", "arguments": '{"file_path":"/x/a.py"}'}}}, "step", "write a.py"),
        ({"type": "tool_call", "subtype": "completed", "tool_call": {"shellToolCall": {"args": {"command": "ls"}, "result": {"spawnError": {"error": REFUSED}}}}}, "denied", "shell ls"),
        ({"type": "result", "is_error": False, "result": "ok", "usage": {"inputTokens": 1}}, "report", "ok")],
    "agy": [
        ({"event": "step_update", "step_update": {"state": "ACTIVE", "step_type": "tool", "tool_name": "run_command", "tool_info": {"parameters": {"CommandLine": "ls"}}}}, "step", "run_command ls"),
        ({"event": "step_update", "step_update": {"state": "ERROR", "step_type": "tool", "tool_name": "run_command", "tool_info": {"parameters": {"CommandLine": "ls"}, "error": {"message": "permission check failed"}}}}, "denied", "run_command ls"),
        ({"event": "result", "result": {"status": "SUCCESS", "response": "ok"}}, "report", "ok")],
    "opencode": [
        ({"type": "tool_use", "part": {"tool": "shell", "state": {"status": "completed", "input": {"command": "ls"}}}}, "step", "shell ls"),
        ({"type": "tool_use", "part": {"tool": "shell", "state": {"status": "error", "input": {"command": "ls"}, "error": "Permission denied: shell"}}}, "denied", "shell ls"),
        ({"type": "text", "part": {"text": "ok"}}, None, None),
        ({"type": "step_finish", "part": {"reason": "stop", "tokens": {}}}, "report", "ok")],
    "fx": [
        ({"type": "tool_start", "call_id": "c1", "name": "shell", "target": "ls -l", "arguments": {"command": "ls -l"}}, "step", "shell ls -l"),
        ({"type": "tool_end", "call_id": "c1", "name": "write_file", "status": "denied"}, "denied", "write_file"),
        ({"type": "result", "final_output": "ok", "exit_code": 0, "usage": {}}, "report", "ok")],
}


class Readers(unittest.TestCase):
    def test_recorded_lines(self):
        self.assertEqual(set(LINES), set(HARNESS))
        for name, rows in LINES.items():
            h = type(HARNESS[name])()
            for data, key, value in rows:
                with self.subTest(harness=name, line=data):
                    out = h.read(json.dumps(data))
                    self.assertEqual(out.get(key) if key else out, value if key else {})
            for noise in ("", "not json", "[]", '"x"', "{}"):
                self.assertEqual(h.read(noise), {}, name)

    def test_half_of_a_character_can_go_to_a_file(self):
        out = HARNESS["claude"].read('{"type": "result", "is_error": false, "result": "done \\ud83d", "usage": {}}')
        self.assertEqual(out["report"], "done ?")
        self.assertEqual(HARNESS["claude"].read('{"type": "result", "result": "\\ud83d\\ude00", "usage": {}}')["report"], "\U0001f600")

    def test_success_with_no_report_is_an_error(self):
        out = HARNESS["agy"].read('{"event":"result","result":{"status":"SUCCESS","response":""}}')
        self.assertTrue(out["error"])

    def test_a_file_name_is_not_a_pattern(self):
        a = HARNESS["claude"].argv("x", SimpleNamespace(files=["app/[id]/page.tsx"], command="true", model="m", effort="low"), Path("."), "t")
        self.assertIn("Edit(./app/\\[id\\]/page.tsx)", json.loads(a[a.index("--settings") + 1])["permissions"]["allow"])

    def test_a_new_name_with_no_suffix_can_be_a_file(self):
        a = HARNESS["claude"].argv("x", SimpleNamespace(files=["Dockerfile", "tests"], command="true", model="m", effort="low"), Path(__file__).parents[1], "t")
        allow = json.loads(a[a.index("--settings") + 1])["permissions"]["allow"]
        self.assertEqual([x for x in allow if x.startswith("Edit")], ["Edit(./Dockerfile)", "Edit(./Dockerfile/**)", "Edit(./tests/**)"])

    def test_codex_uses_the_documented_effort_flag(self):
        for effort in ("low", "medium", "high", "xhigh"):
            o = SimpleNamespace(files=["a.py"], command="true", model="gpt", effort=effort)
            a = HARNESS["codex"].argv("x", o, Path("."), "t")
            self.assertEqual(a[a.index("--effort") + 1], effort)
            self.assertFalse(any("model_reasoning_effort" in x for x in a))
            self.assertIn('approval_policy="never"', a)
        none = HARNESS["codex"].argv("x", SimpleNamespace(files=["a.py"], command="true", model="gpt", effort=""), Path("."), "t")
        self.assertNotIn("--effort", none)
        self.assertFalse(any("model_reasoning_effort" in x for x in none))

    def test_an_old_harness_stops_and_version_text_parses(self):
        import tempfile
        from direct.harness import installed_version

        def fake(path: Path, line: str) -> Path:
            script = path.with_suffix(".py")
            script.write_text(f"print({line!r})\n", encoding="utf-8")
            if os.name == "nt":
                exe = path.with_suffix(".cmd")
                exe.write_text(f'@echo off\r\n"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
                return exe
            path.write_text(f"#!/bin/sh\nexec '{sys.executable}' '{script}'\n", encoding="utf-8")
            path.chmod(0o755)
            return path

        self.assertEqual({n: h.min_version for n, h in HARNESS.items()},
                         {"claude": "2.1.333", "codex": "0.180.0", "grok": "2.0.6", "agy": "1.5.22", "opencode": "2.4.4", "fx": "0.0.21"})
        with tempfile.TemporaryDirectory() as raw:
            d = Path(raw)
            cases = (
                ("claude", "2.1.332 (Claude Code)", "2.1.333 (Claude Code)", "claude 2.1.332 is older than 2.1.333. Update Claude."),
                ("codex", "codex-cli 0.179.0", "codex-cli 0.180.0", "codex 0.179.0 is older than 0.180.0. Update Codex."),
                ("grok", "grok 2.0.5 (deadbeef, public 1.0.122) [unified]", "grok 2.0.31 (deadbeef, public 1.0.122) [unified]",
                 "grok 2.0.5 is older than 2.0.6. Update Grok."),
                ("agy", "1.5.21", "1.6.6", "agy 1.5.21 is older than 1.5.22. Update Agy."),
                ("opencode", "opencode v2.4.3", "opencode v2.7.0", "opencode 2.4.3 is older than 2.4.4. Update Opencode."),
                ("fx", "fx 0.0.20", "fx 0.0.21", "fx 0.0.20 is older than 0.0.21. Update Fx."),
            )
            for name, old_text, new_text, message in cases:
                old, new, blank = fake(d / f"{name}-old", old_text), fake(d / f"{name}-new", new_text), fake(d / f"{name}-blank", "not a version")
                h = HARNESS[name]
                self.assertEqual(h.too_old(str(old)), message, name)
                self.assertEqual(h.too_old(str(new)), "", name)
                self.assertEqual(h.too_old(str(blank)), "", name)  # unread is not proof that the CLI is old
            grok = fake(d / "grok-public", "grok 2.0.31 (deadbeef, public 1.0.122) [unified]")
            self.assertEqual(installed_version(str(grok)), "2.0.31")
            self.assertEqual(installed_version(str(fake(d / "oc", "opencode v2.7.0"))), "2.7.0")
            slow = d / "slow"
            script = slow.with_suffix(".py")
            script.write_text("import time\ntime.sleep(2)\nprint('2.1.400')\n", encoding="utf-8")
            if os.name == "nt":
                exe = slow.with_suffix(".cmd")
                exe.write_text(f'@echo off\r\n"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
            else:
                slow.write_text(f"#!/bin/sh\nexec '{sys.executable}' '{script}'\n", encoding="utf-8")
                slow.chmod(0o755)
                exe = slow
            import direct.harness as harness
            old_wait = harness.VERSION_WAIT_S
            harness.VERSION_WAIT_S = 0.2
            try:
                self.assertEqual(HARNESS["claude"].too_old(str(exe)), "claude did not give a version. Update Claude.")
            finally:
                harness.VERSION_WAIT_S = old_wait

    def test_no_child_gets_a_bypass_flag(self):
        o = SimpleNamespace(files=["a.py"], command="true", model="m", effort="low")
        for name, h in HARNESS.items():
            text = " ".join(h.argv("x", o, Path("."), "t")).lower()
            for bad in ("bypass", "yolo", "dangerously", "always-approve", "full-access", "--auto "):
                if name == "fx" and bad == "--auto ":
                    continue  # fx --auto is the default mode, not a skip of all approvals
                self.assertNotIn(bad, text + " ", name)
        a = HARNESS["fx"].argv("fx", o, Path("."), "t")
        self.assertEqual(a[:4], ["fx", "ask", "--stream-events", "--auto"])
        self.assertEqual(a[a.index("--model") + 1], "m")
        self.assertEqual(a[a.index("--effort") + 1], "low")
        self.assertNotIn("--full-access", a)
        none = HARNESS["fx"].argv("fx", SimpleNamespace(files=["a.py"], command="true", model="", effort=""), Path("."), "t")
        self.assertNotIn("--model", none)
        self.assertNotIn("--effort", none)

    def test_fixture_corpus_replays_without_crash(self):
        root = Path(__file__).parent / "fixtures/harness"
        self.assertEqual({p.stem for p in root.glob("*.ndjson")}, set(HARNESS))
        expected = {
            "claude": {"steps": ["Bash pytest -q", "api_error: rate limit hit"], "denied": 2, "idle": 2, "reports": [("done ?", False)], "tok_in": 15},
            "codex": {"steps": ["Shell pytest -q", "Edit app.py", "Edit "], "wrote": ["src/app.py"], "denied": 1, "reports": [("codex ok", False), ("usage limit reached", True)], "tok_in": 11},
            "grok": {"steps": ["write a.py"], "wrote": ["/repo/src/a.py"], "denied": 1, "reports": [("grok ok", False)], "tok_in": 10},
            "agy": {"steps": ["write_file a.py"], "wrote": ["src/a.py"], "denied": 1, "reports": [("agy ok", False), ("The run ended with no report.", True)], "tok_in": 8},
            "opencode": {"steps": ["shell pytest"], "denied": 1, "reports": [("opencode ok", False), ("provider unavailable", True)], "tok_in": 12},
            "fx": {"steps": ["shell pytest -q", "write_file a.py"], "wrote": ["src/a.py"], "denied": 1, "reports": [("fx ok", False), ("MissingCredentials", True)], "tok_in": 9},
        }
        for name, want in expected.items():
            h = type(HARNESS[name])()
            steps, wrote, denied, idle, reports, last_cost = [], [], 0, 0, [], {}
            for line in (root / f"{name}.ndjson").read_text(encoding="utf-8").splitlines():
                ev = h.read(line)
                if ev.get("step") is not None:
                    steps.append(ev["step"])
                wrote.extend(ev.get("wrote") or ())
                denied += bool(ev.get("denied"))
                idle += bool(ev.get("idle"))
                if "report" in ev:
                    reports.append((ev["report"], bool(ev.get("error"))))
                if (ev.get("cost") or {}).get("tok_in") is not None:
                    last_cost = ev["cost"]
            with self.subTest(harness=name):
                self.assertEqual(steps, want["steps"])
                self.assertEqual(wrote, want.get("wrote", []))
                self.assertEqual(denied, want["denied"])
                self.assertEqual(idle, want.get("idle", 0))
                self.assertEqual(reports, want["reports"])
                self.assertEqual(last_cost.get("tok_in"), want["tok_in"])

    def test_claude_read_handles_string_content_api_error_and_rate_limit(self):
        h = type(HARNESS["claude"])()
        self.assertEqual(h.read(json.dumps({"type": "assistant", "message": {"content": "hello"}})), {})
        self.assertEqual(h.read(json.dumps({"type": "assistant", "message": None})), {})
        self.assertEqual(h.read(json.dumps({"type": "system", "subtype": "api_error", "error": {"message": "503"}})), {"step": "api_error: 503"})
        self.assertEqual(h.read(json.dumps({"type": "rate_limit_event"})), {"idle": True})
        ev = h.read(json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1767000000000}}))
        self.assertEqual(ev, {"idle": True, "limit": {"status": "rejected", "resets_at": 1767000000.0}})
        ev_retry = h.read(json.dumps({"type": "rate_limit_event", "status": "rejected", "retry_after": 30}))
        self.assertEqual(ev_retry["limit"]["status"], "rejected")
        self.assertGreater(ev_retry["limit"]["resets_at"], 0)

    def test_cache_read_extracted_across_harnesses(self):
        cl = type(HARNESS["claude"])().read(json.dumps({
            "type": "result", "is_error": False, "result": "ok", "total_cost_usd": 0.2,
            "usage": {"input_tokens": 10, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 80, "output_tokens": 4}}))
        self.assertEqual((cl["cost"]["tok_in"], cl["cost"]["cache_read"]), (95, 80))
        cx = type(HARNESS["codex"])().read(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 50, "cached_input_tokens": 40, "output_tokens": 3}}))
        self.assertEqual((cx["cost"]["tok_in"], cx["cost"]["cache_read"]), (50, 40))
        gk = type(HARNESS["grok"])().read(json.dumps({"type": "result", "is_error": False, "result": "ok", "usage": {"inputTokens": 12, "cacheReadTokens": 30, "outputTokens": 2}}))
        self.assertEqual((gk["cost"]["tok_in"], gk["cost"]["cache_read"]), (42, 30))
        oc = type(HARNESS["opencode"])().read(json.dumps({"type": "step_finish", "part": {"reason": "stop", "cost": 0.1, "tokens": {"input": 10, "output": 5, "cache": {"read": 25}}}}))
        self.assertEqual((oc["cost"]["tok_in"], oc["cost"]["cache_read"]), (35, 25))

    def test_codex_trust_live_handshake_and_extra_cost_fields(self):
        root = Path("/tmp/demo-proj").resolve()
        o = SimpleNamespace(files=["a.py"], command="true", model="gpt-5", effort="low")
        argv = HARNESS["codex"].argv("codex", o, root, "go")
        live = HARNESS["codex"].live_argv("codex", o, root)
        self.assertTrue(any('trust_level = "trusted"' in x for x in argv), argv)
        self.assertEqual(live[:4], ["codex", "app-server", "--listen", "stdio://"])
        self.assertTrue(any('trust_level = "trusted"' in x for x in live), live)
        cx = type(HARNESS["codex"])()
        first = cx.live_first("initial task", root).strip().splitlines()
        self.assertEqual([json.loads(x)["method"] for x in first], ["initialize", "initialized", "thread/start"])
        ev = cx.read(json.dumps({"id": 2, "result": {"thread": {"id": "thr-1"}}}))
        reply = json.loads(ev["reply"])
        self.assertEqual((reply["method"], reply["params"]["threadId"]), ("turn/start", "thr-1"))
        self.assertEqual(reply["params"]["input"], [{"type": "text", "text": "initial task"}])
        self.assertEqual(json.loads(cx.live_cancel())["method"], "turn/interrupt")
        self.assertEqual(cx.read(json.dumps({"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "ok"}}})), {})
        done = cx.read(json.dumps({"method": "turn/completed", "params": {"usage": {"input_tokens": 10, "output_tokens": 4, "cached_input_tokens": 6, "reasoning_tokens": 2}}}))
        self.assertEqual((done["report"], done["cost"]["reasoning_tokens"], done["cost"]["cache_read"]), ("ok", 2, 6))
        self.assertEqual({n: h.live_capable for n, h in HARNESS.items()},
                         {"claude": True, "codex": True, "grok": False, "agy": True, "opencode": False, "fx": False})
        cl_live = HARNESS["claude"].live_argv("claude", o, root)
        self.assertEqual(cl_live[-2:], ["--input-format", "stream-json"])
        self.assertEqual(json.loads(HARNESS["claude"].live_turn("fix"))["type"], "user")
        cl = type(HARNESS["claude"])().read(json.dumps({"type": "result", "is_error": False, "result": "ok", "usage": {"input_tokens": 1, "cache_creation_input_tokens": 7, "output_tokens": 2}}))
        self.assertEqual(cl["cost"]["cache_creation"], 7)
        cx_exec = type(HARNESS["codex"])().read(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 3, "output_tokens_details": {"reasoning_tokens": 9}}}))
        self.assertEqual(cx_exec["cost"]["reasoning_tokens"], 9)
        gk = type(HARNESS["grok"])().read(json.dumps({"type": "result", "is_error": False, "result": "ok", "usage": {"inputTokens": 2, "cacheWriteTokens": 4, "thoughtTokens": 5, "outputTokens": 1}}))
        self.assertEqual((gk["cost"]["cache_creation"], gk["cost"]["reasoning_tokens"]), (4, 5))
        oc = type(HARNESS["opencode"])().read(json.dumps({"type": "step_finish", "part": {"reason": "stop", "tokens": {"input": 1, "output": 1, "cache": {"write": 8}}}}))
        self.assertEqual(oc["cost"]["cache_creation"], 8)
        ag = type(HARNESS["agy"])().read(json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "ok", "usage": {"input_tokens": 2, "output_tokens": 1, "cache_creation_input_tokens": 3, "thought_tokens": 6}}}))
        self.assertEqual((ag["cost"]["cache_creation"], ag["cost"]["reasoning_tokens"]), (3, 6))
        fx = type(HARNESS["fx"])().read(json.dumps({"type": "result", "final_output": "ok", "exit_code": 0, "usage": {"input_tokens": 2, "output_tokens": 1, "cache_creation_input_tokens": 11, "reasoning_tokens": 12}}))
        self.assertEqual((fx["cost"]["cache_creation"], fx["cost"]["reasoning_tokens"]), (11, 12))


if __name__ == "__main__":
    unittest.main()
