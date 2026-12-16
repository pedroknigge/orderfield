#!/usr/bin/env python3
"""CUT-004 spawn progress events + CUT-005 OF_NOTIFY_CMD opt-in hook."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "scripts"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(SCRIPTS))

from _harness import hermetic_env, run_of  # noqa: E402
import of  # noqa: E402
from of.notify import notify as notify_hook  # noqa: E402
from of.receipt import EvidenceReceipt  # noqa: E402

DONE = TESTS.parent / "assets" / "fixtures" / "residual.done.json"
RID = "WID-001"
SECRET = "sk-proj-" + "A" * 30
EMAIL = "user@example.com"


def parse_json_stderr(case: unittest.TestCase, stderr: str) -> list[dict]:
    events: list[dict] = []
    for i, raw in enumerate(stderr.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            case.fail(f"stderr line {i} is not JSON: {line!r} ({exc})")
        case.assertIsInstance(payload, dict, line)
        case.assertIn("event", payload, line)
        events.append(payload)
    return events


def write_receipt(root: Path, scratch: Path, command_id: str) -> str:
    data = b"tests/test_notify_cuts.py::test_ok PASSED\n" * 200
    written = EvidenceReceipt.write_archive(
        scratch, command_id, data, exit_code=0, command="pytest -q", root=root
    )
    receipt = EvidenceReceipt.make(
        data,
        command_id=command_id,
        exit_code=0,
        source_path=written["source"].relative_to(root).as_posix(),
        command="pytest -q",
    )
    written["receipt"].write_bytes(EvidenceReceipt.dump(receipt))
    return written["receipt"].relative_to(root).as_posix()


def write_hook(
    directory: Path,
    out: Path,
    *,
    exit_code: int = 0,
    sleep: float = 0.0,
    hook_stderr: str = "",
) -> str:
    """A stub OF_NOTIFY_CMD script. Records stdin plus env facts to `out`."""
    script = directory / f"hook_{exit_code}_{int(sleep * 1000)}.py"
    script.write_text(
        "import json, os, sys, time\n"
        f"time.sleep({sleep!r})\n"
        "raw = sys.stdin.read()\n"
        "record = {\n"
        "    'payload': json.loads(raw),\n"
        "    'raw': raw,\n"
        "    'env_child': os.environ.get('OF_CHILD'),\n"
        "    'env_handoff_child': os.environ.get('OF_HANDOFF_CHILD'),\n"
        "    'env_notify': 'OF_NOTIFY_CMD' in os.environ,\n"
        "}\n"
        f"with open({str(out)!r}, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps(record) + '\\n')\n"
        f"sys.stderr.write({hook_stderr!r})\n"
        "sys.stdout.write('hook stdout\\n')\n"
        f"sys.exit({exit_code})\n",
        encoding="utf-8",
    )
    return f"{shlex.quote(sys.executable)} {shlex.quote(str(script))}"


def hook_records(out: Path) -> list[dict]:
    if not out.is_file():
        return []
    return [json.loads(line) for line in out.read_text("utf-8").splitlines() if line]


class NotifyDirect(unittest.TestCase):
    def setUp(self) -> None:
        self.aux = Path(tempfile.mkdtemp(prefix="of-notify-aux-"))
        self.addCleanup(shutil.rmtree, self.aux, True)
        self.out = self.aux / "events.jsonl"
        self.clean = {
            "OF_NOTIFY_CMD": "",
            "OF_CHILD": "",
            "OF_HANDOFF_CHILD": "",
            "OF_JSON": "",
        }

    def _env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in self.clean}
        env.update(extra)
        return env

    def test_unset_blank_and_child_do_nothing(self) -> None:
        cmd = write_hook(self.aux, self.out)
        for env in (
            self._env(),
            self._env(OF_NOTIFY_CMD="   "),
            self._env(OF_NOTIFY_CMD=cmd, OF_CHILD="kid1"),
            self._env(OF_NOTIFY_CMD=cmd, OF_HANDOFF_CHILD="kid1"),
        ):
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertFalse(notify_hook("spawn", kind="spawn_settle", ok=True))
        self.assertEqual(hook_records(self.out), [])

    def test_success_payload_is_bounded_and_redacted(self) -> None:
        cmd = write_hook(self.aux, self.out)
        home = str(Path.home())
        with mock.patch.dict(os.environ, self._env(OF_NOTIFY_CMD=cmd), clear=True):
            ok = notify_hook(
                "spawn",
                kind="spawn_settle",
                child_id="c1",
                ok=True,
                evidence=f"Authorization: Bearer {SECRET} {EMAIL} {home}/notes "
                + "x" * 1000,
                nested={"password": SECRET, "items": ["y" * 900]},
            )
        self.assertTrue(ok)
        records = hook_records(self.out)
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertIsNone(record["env_child"])
        self.assertIsNone(record["env_handoff_child"])
        self.assertFalse(record["env_notify"])
        payload = record["payload"]
        self.assertEqual(payload["event"], "spawn")
        self.assertEqual(payload["kind"], "spawn_settle")
        self.assertEqual(payload["child_id"], "c1")
        self.assertIs(payload["ok"], True)
        text = json.dumps(payload)
        self.assertNotIn(SECRET, text)
        self.assertNotIn(EMAIL, text)
        self.assertNotIn(home, text)
        self.assertIn("~", payload["evidence"])
        self.assertLessEqual(len(payload["evidence"]), 400)
        self.assertLessEqual(len(payload["nested"]["items"][0]), 400)
        self.assertNotIn(SECRET, payload["nested"]["password"])

    def test_failure_exit_7_is_best_effort_and_quiet_about_secrets(self) -> None:
        cmd = write_hook(
            self.aux, self.out, exit_code=7, hook_stderr=f"hook secret {SECRET}\n"
        )
        env = self._env(
            OF_NOTIFY_CMD=f"{cmd} --token {SECRET}", OF_JSON="1"
        )
        err = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True):
            with contextlib.redirect_stderr(err):
                self.assertFalse(notify_hook("collect", ok=True))
        self.assertEqual(len(hook_records(self.out)), 1)
        text = err.getvalue()
        self.assertNotIn(SECRET, text)
        self.assertNotIn("hook stdout", text)
        events = parse_json_stderr(self, text)
        self.assertEqual(events[-1]["event"], "warning")
        self.assertEqual(events[-1]["kind"], "notify_failed")
        self.assertIn("exited 7", events[-1]["message"])

    def test_timeout_is_bounded(self) -> None:
        cmd = write_hook(self.aux, self.out, sleep=2.0)
        err = io.StringIO()
        started = time.monotonic()
        with mock.patch.dict(os.environ, self._env(OF_NOTIFY_CMD=cmd), clear=True):
            import of.notify as notify_mod

            with mock.patch.object(notify_mod, "TIMEOUT_S", 0.2):
                with contextlib.redirect_stderr(err):
                    self.assertFalse(notify_hook("close", ok=True))
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertIn("timed out", err.getvalue())

    def test_missing_binary_does_not_crash(self) -> None:
        err = io.StringIO()
        env = self._env(OF_NOTIFY_CMD="/nonexistent/of-hook-binary-xyz --flag")
        with mock.patch.dict(os.environ, env, clear=True):
            with contextlib.redirect_stderr(err):
                self.assertFalse(notify_hook("close", ok=True))
        self.assertIn("notify hook failed", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())


class FieldCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-notify-cuts-"))
        self.aux = Path(tempfile.mkdtemp(prefix="of-notify-field-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(shutil.rmtree, self.aux, True)
        init = run_of(
            self.tmp, "init", "--mission", "notify cuts", "--phase", "build"
        )
        self.assertEqual(init.returncode, 0, init.stderr)

    def pack(self, cid: str, *extra: str) -> str:
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            f"slice {cid}",
            "--role",
            "explorer",
            "--child-id",
            cid,
            *extra,
        )
        self.assertEqual(packed.returncode, 0, packed.stderr + packed.stdout)
        return packed.stdout.splitlines()[0].strip()

    def packet(self, cid: str) -> dict:
        return json.loads(
            (self.tmp / f".orderfield/waves/001/packets/{cid}.json").read_text(
                "utf-8"
            )
        )

    def write_blocked_residual(self, cid: str) -> Path:
        packet = self.packet(cid)
        residual = json.loads(DONE.read_text("utf-8"))
        for key in of.PACKET_IDENTITY_FIELDS:
            residual[key] = packet[key]
        residual["status"] = "blocked"
        dest = self.tmp / str(packet["residual_path"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(residual, indent=2) + "\n", encoding="utf-8")
        return dest

    def fake_agent(self, name: str, body: str) -> str:
        agent = self.aux / name
        agent.write_text(body, encoding="utf-8")
        agent.chmod(0o755)
        return f"{shlex.quote(sys.executable)} {shlex.quote(str(agent))}"

    def collectable(self, cid: str, command_id: str) -> dict:
        self.assertEqual(
            run_of(
                self.tmp, "spec", "--add", RID, "--text", "widget prints ok"
            ).returncode,
            0,
        )
        pkt_rel = self.pack(cid, "--owns-requirement", RID)
        packet = self.packet(cid)
        scratch = self.tmp / ".orderfield/work/scratch" / cid
        result = scratch / "result.md"
        result.parent.mkdir(parents=True, exist_ok=True)
        result.write_text("done\n", encoding="utf-8")
        residual = json.loads(DONE.read_text("utf-8"))
        for key in of.PACKET_IDENTITY_FIELDS:
            residual[key] = packet[key]
        residual["result_ref"] = result.relative_to(self.tmp).as_posix()
        of.CloseEvidence.stamp(
            residual, result, rollback=f"git checkout -- {residual['result_ref']}"
        )
        receipt = write_receipt(self.tmp, scratch, command_id)
        residual["residual"]["evidence"] += f"\nevidence_receipt: {receipt}"
        dest = self.tmp / str(packet["residual_path"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(residual, indent=2) + "\n", encoding="utf-8")
        return {"packet_rel": pkt_rel, "packet": packet, "receipt": receipt}


class SpawnProgressJson(FieldCase):
    def _progress_agent(self) -> str:
        home = hermetic_env()["HOME"]
        events = [
            {
                "type": "assistant",
                "message": {"content": [{"type": "tool_use", "name": "Read"}]},
            },
            {
                "type": "item.started",
                "item": {
                    "type": "command_execution",
                    "command": f"curl -H Authorization: Bearer {SECRET} {home}/key",
                },
            },
            {
                "type": "item.started",
                "item": {"type": "command_execution", "command": "pytest -q"},
            },
        ]
        body = (
            "#!/usr/bin/env python3\n"
            "import json\n"
            f"for ev in {events!r}:\n"
            "    print(json.dumps(ev))\n"
        )
        return self.fake_agent("stream_agent.py", body)

    def test_json_flag_emits_live_progress_and_keeps_final_events(self) -> None:
        pkt = self.pack("j1")
        dest = self.write_blocked_residual("j1")
        before = dest.read_text("utf-8")
        r = run_of(
            self.tmp,
            "--json",
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            pkt,
            env={"OF_AGENT": self._progress_agent()},
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        events = parse_json_stderr(self, r.stderr)
        progress = [e for e in events if e.get("event") == "spawn_progress"]
        self.assertTrue(progress, r.stderr)
        messages = [e["message"] for e in progress]
        self.assertEqual(len(messages), 3, messages)
        self.assertEqual(messages[0], "tool Read")
        self.assertTrue(messages[1].startswith("cmd curl -H "), messages[1])
        self.assertIn("<redacted>", messages[1])
        self.assertIn("~/key", messages[1])
        self.assertEqual(messages[2], "cmd pytest -q")
        home = hermetic_env()["HOME"]
        for event in progress:
            self.assertEqual(event["child_id"], "j1")
            self.assertEqual(event["wave"], 1)
            self.assertIs(event["ok"], True)
            self.assertNotIn(SECRET, r.stderr)
            self.assertNotIn(home, r.stderr)
            self.assertLessEqual(len(event["message"]), 400)
        final = [e for e in events if e.get("event") == "spawn"]
        self.assertTrue(final, r.stderr)
        self.assertEqual(final[-1]["outcome"], "ok")
        self.assertTrue(final[-1]["ok"])
        self.assertLess(
            max(events.index(e) for e in progress), events.index(final[-1])
        )
        self.assertIn("exit=0 outcome=ok", r.stdout)
        self.assertEqual(dest.read_text("utf-8"), before)
        pulse = (
            self.tmp / ".orderfield/work/scratch/j1/PULSE"
        ).read_text("utf-8")
        self.assertIn("tool Read", pulse)
        self.assertIn("cmd pytest -q", pulse)

    def test_of_json_env_emits_progress(self) -> None:
        pkt = self.pack("j2")
        self.write_blocked_residual("j2")
        r = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            pkt,
            env={
                "OF_AGENT": self._progress_agent(),
                "OF_JSON": "1",
            },
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        events = parse_json_stderr(self, r.stderr)
        self.assertTrue(
            any(e.get("event") == "spawn_progress" for e in events), r.stderr
        )
        self.assertTrue(any(e.get("event") == "spawn" for e in events), r.stderr)

    def test_non_json_mode_has_no_progress_json(self) -> None:
        pkt = self.pack("j3")
        self.write_blocked_residual("j3")
        r = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            pkt,
            env={"OF_AGENT": self._progress_agent()},
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("spawn_progress", r.stderr)
        self.assertNotIn('"event"', r.stderr)
        self.assertIn("exit=0 outcome=ok", r.stdout)

    def test_absent_progress_is_graceful(self) -> None:
        pkt = self.pack("j4")
        self.write_blocked_residual("j4")
        quiet = self.fake_agent("quiet_agent.py", "#!/usr/bin/env python3\n")
        r = run_of(
            self.tmp,
            "--json",
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            pkt,
            env={"OF_AGENT": quiet},
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        events = parse_json_stderr(self, r.stderr)
        self.assertFalse(
            any(e.get("event") == "spawn_progress" for e in events), r.stderr
        )
        self.assertTrue(any(e.get("event") == "spawn" for e in events), r.stderr)


class NotifyIntegration(FieldCase):
    def test_spawn_settle_notifies_and_failure_is_best_effort(self) -> None:
        out = self.aux / "spawn.jsonl"
        cmd = write_hook(self.aux, out)
        pkt = self.pack("h1")
        self.write_blocked_residual("h1")
        quiet = self.fake_agent("quiet.py", "#!/usr/bin/env python3\n")
        r = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            pkt,
            env={"OF_AGENT": quiet, "OF_NOTIFY_CMD": cmd},
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        records = hook_records(out)
        self.assertEqual(len(records), 1, r.stderr)
        payload = records[0]["payload"]
        self.assertEqual(payload["event"], "spawn")
        self.assertEqual(payload["kind"], "spawn_settle")
        self.assertEqual(payload["child_id"], "h1")
        self.assertEqual(payload["wave"], 1)
        self.assertEqual(payload["outcome"], "ok")
        self.assertIs(payload["ok"], True)
        self.assertTrue(payload["field"])
        self.assertEqual(payload["field"], payload["order_id"])

        pkt2 = self.pack("h2")
        self.write_blocked_residual("h2")
        out2 = self.aux / "spawn_fail.jsonl"
        bad = write_hook(
            self.aux, out2, exit_code=7, hook_stderr=f"stub {SECRET}\n"
        )
        r2 = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            pkt2,
            env={"OF_AGENT": quiet, "OF_NOTIFY_CMD": bad},
        )
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("exit=0 outcome=ok", r2.stdout)
        self.assertNotIn(SECRET, r2.stdout + r2.stderr)
        self.assertIn("notify hook exited 7", r2.stderr)
        self.assertNotIn("Traceback", r2.stderr)

    def test_collect_success_notifies_but_failure_does_not(self) -> None:
        info = self.collectable("c1", "cmd-collect-1")
        out = self.aux / "collect.jsonl"
        cmd = write_hook(self.aux, out)
        r = run_of(
            self.tmp,
            "collect",
            "--wave",
            "1",
            env={"OF_NOTIFY_CMD": cmd},
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        records = hook_records(out)
        self.assertEqual(len(records), 1, r.stdout + r.stderr)
        payload = records[0]["payload"]
        self.assertEqual(payload["event"], "collect")
        self.assertEqual(payload["kind"], "collect_ok")
        self.assertEqual(payload["wave"], 1)
        self.assertIs(payload["ok"], True)
        self.assertEqual(payload["child_id"], "c1")
        self.assertEqual(payload["child_ids"], ["c1"])
        self.assertEqual(payload["collected"], 1)
        self.assertEqual(payload["invalid"], 0)
        self.assertEqual(payload["missing"], 0)
        self.assertTrue(payload["field"])
        self.assertEqual(payload["field"], info["packet"]["order_id"])
        self.assertEqual(payload["order_id"], info["packet"]["order_id"])

    def test_collect_failure_does_not_notify(self) -> None:
        self.pack("c2")
        dest = self.tmp / ".orderfield/waves/001/residuals/c2.json"
        dest.write_text('{"status": "done"}\n', encoding="utf-8")
        out = self.aux / "collect_fail.jsonl"
        cmd = write_hook(self.aux, out)
        r = run_of(
            self.tmp,
            "collect",
            "--wave",
            "1",
            env={"OF_NOTIFY_CMD": cmd},
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(hook_records(out), [])

    def test_close_success_notifies_after_stamp(self) -> None:
        info = self.collectable("c3", "cmd-close-1")
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 0, collected.stdout + collected.stderr)
        out = self.aux / "close.jsonl"
        cmd = write_hook(
            self.aux, out, exit_code=9, hook_stderr=f"bad {SECRET}\n"
        )
        # Refused close (contrast still OPEN) never triggers the hook.
        refused = run_of(
            self.tmp, "close", env={"OF_NOTIFY_CMD": cmd}
        )
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual(hook_records(out), [])

        out_ok = self.aux / "close_ok.jsonl"
        cmd_ok = write_hook(self.aux, out_ok)
        verified = run_of(
            self.tmp,
            "spec",
            "--verified-contract",
            RID,
            "--cite",
            info["receipt"],
        )
        self.assertEqual(verified.returncode, 0, verified.stderr)
        closed = run_of(
            self.tmp, "close", env={"OF_NOTIFY_CMD": cmd_ok}
        )
        self.assertEqual(closed.returncode, 0, closed.stdout + closed.stderr)
        self.assertIn("CLOSED", closed.stdout)
        records = hook_records(out_ok)
        self.assertEqual(len(records), 1, closed.stdout + closed.stderr)
        payload = records[0]["payload"]
        self.assertEqual(payload["event"], "close")
        self.assertEqual(payload["kind"], "close_ok")
        self.assertIs(payload["ok"], True)
        self.assertIs(payload["written"], True)
        self.assertIs(payload["done_when_closed"], True)
        self.assertEqual(payload["checklist"], False)
        self.assertIsInstance(payload["rev"], int)
        self.assertTrue(payload["field"])
        self.assertEqual(payload["field"], info["packet"]["order_id"])
        self.assertEqual(payload["order_id"], info["packet"]["order_id"])

    def test_close_hook_failure_does_not_change_exit(self) -> None:
        info = self.collectable("c4", "cmd-close-2")
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 0, collected.stdout + collected.stderr)
        verified = run_of(
            self.tmp,
            "spec",
            "--verified-contract",
            RID,
            "--cite",
            info["receipt"],
        )
        self.assertEqual(verified.returncode, 0, verified.stderr)
        out = self.aux / "close_fail.jsonl"
        bad = write_hook(
            self.aux, out, exit_code=7, hook_stderr=f"leak {SECRET}\n"
        )
        closed = run_of(self.tmp, "close", env={"OF_NOTIFY_CMD": bad})
        self.assertEqual(closed.returncode, 0, closed.stdout + closed.stderr)
        self.assertIn("CLOSED", closed.stdout)
        self.assertNotIn(SECRET, closed.stdout + closed.stderr)
        self.assertIn("notify hook exited 7", closed.stderr)


if __name__ == "__main__":
    unittest.main()
