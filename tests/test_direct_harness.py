"""The stream readers against lines recorded from the real harnesses, December 2026."""
import json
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

    def test_no_child_gets_a_bypass_flag(self):
        o = SimpleNamespace(files=["a.py"], command="true", model="m", effort="low")
        for name, h in HARNESS.items():
            text = " ".join(h.argv("x", o, Path("."), "t")).lower()
            for bad in ("bypass", "yolo", "dangerously", "always-approve", "--auto "):
                self.assertNotIn(bad, text + " ", name)

    def test_fixture_corpus_replays_without_crash(self):
        root = Path(__file__).parent / "fixtures/harness"
        self.assertEqual({p.stem for p in root.glob("*.ndjson")}, set(HARNESS))
        expected = {
            "claude": {"steps": ["Bash pytest -q", "api_error: rate limit hit"], "denied": 2, "idle": 2, "reports": [("done ?", False)], "tok_in": 15},
            "codex": {"steps": ["Shell pytest -q", "Edit app.py", "Edit "], "wrote": ["src/app.py"], "denied": 1, "reports": [("codex ok", False), ("usage limit reached", True)], "tok_in": 11},
            "grok": {"steps": ["write a.py"], "wrote": ["/repo/src/a.py"], "denied": 1, "reports": [("grok ok", False)], "tok_in": 10},
            "agy": {"steps": ["write_file a.py"], "wrote": ["src/a.py"], "denied": 1, "reports": [("agy ok", False), ("The run ended with no report.", True)], "tok_in": 8},
            "opencode": {"steps": ["shell pytest"], "denied": 1, "reports": [("opencode ok", False), ("provider unavailable", True)], "tok_in": 12},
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


if __name__ == "__main__":
    unittest.main()
