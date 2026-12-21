#!/usr/bin/env python3
"""Kernel tests — field invariants (ORDER/state/session, lock, pulse, resume)."""
from __future__ import annotations

import contextlib
import errno
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import of  # noqa: E402  — shipped kernel, not a copy
from tests._fixtures import (
    assert_draft_2020_12_valid,
    bound_residual,
    codex_strict_schema_from,
    packet_path,
    write_bound_residual,
)


OF_PY = SCRIPTS / "of.py"
THRESHOLD = ROOT / "assets" / "fixtures" / "residual.threshold.json"
DONE = ROOT / "assets" / "fixtures" / "residual.done.json"
EVAL_FIELD = ROOT / "evals" / "expected" / "field-residual.json"
EVAL_DONE = ROOT / "evals" / "expected" / "done-not-phase.json"
EVAL_CLOSED = ROOT / "evals" / "expected" / "done-when-closed-apply.json"
EVAL_COLLECT = ROOT / "evals" / "expected" / "collect-by-packet.json"
EVAL_STALE = ROOT / "evals" / "expected" / "stale-packets.json"
RESIDUAL_SCHEMA = ROOT / "schemas" / "residual.schema.json"
CODEX_RESIDUAL_SCHEMA = ROOT / "schemas" / "residual.codex.schema.json"
ORDER_SCHEMA = ROOT / "schemas" / "order.schema.json"
PACKET_SCHEMA = ROOT / "schemas" / "packet.schema.json"
SESSION_SCHEMA = ROOT / "schemas" / "session.schema.json"
STATE_SCHEMA = ROOT / "schemas" / "state.schema.json"
WAVE_REPORT_SCHEMA = ROOT / "schemas" / "wave-report.schema.json"
DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"


def run_of(
    cwd: Path,
    *args: str,
    extra_env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    # hermetic: the suite must never hit the network for the update notice
    env = {**os.environ, "OF_NO_UPDATE_CHECK": "1"}
    env.setdefault(
        "OF_LEARNINGS",
        str(Path(tempfile.gettempdir()) / "of-hermetic-learnings.json"),
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(OF_PY), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
    )


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def committed_artifact(home: Path, rel: str) -> Path:
    """WAL-002: view commands read generation files, not live cache."""
    current = json.loads((home / "wal" / "CURRENT.json").read_text(encoding="utf-8"))
    return home / "wal" / str(current["generation"]) / rel


def _resign_manifest(home: Path, man: dict, current: dict) -> None:
    """Re-sign a fixture MANIFEST/CURRENT like the real writer. The leader HMAC
    binds the files map, so changing files without re-signing would fail verify.
    Signs with this field's own wal/.leader_key (``home`` may be a nested field)."""
    import hashlib
    import hmac as _hmac

    key_file = home / "wal" / ".leader_key"
    if not key_file.is_file() or not (man.get("hmac_sha256") or current.get("hmac_sha256")):
        return
    from of.wal import LeaderKey

    key = key_file.read_text(encoding="utf-8").strip().encode("utf-8")
    sig = _hmac.new(key, LeaderKey._manifest_chain_bytes(man), hashlib.sha256).hexdigest()
    man["hmac_sha256"] = sig
    current["hmac_sha256"] = sig


def publish_committed(home: Path, rel: str, text: str) -> None:
    """Fixture write the next mutator keeps: live + CURRENT generation +
    MANIFEST (W1 quarantines unlisted live snapshot files and refuses a
    live ORDER that disagrees with CURRENT)."""
    import hashlib

    payload = text.encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    current_path = home / "wal" / "CURRENT.json"
    current = json.loads(current_path.read_text(encoding="utf-8"))
    gen = home / "wal" / str(current["generation"])
    for dest in (gen / rel, home / rel):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(payload)
    man_path = gen / "MANIFEST.json"
    man = json.loads(man_path.read_text(encoding="utf-8"))
    man.setdefault("files", {})[rel] = digest
    _resign_manifest(home, man, current)
    man_path.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
    current.setdefault("files", {})[rel] = digest
    current["manifest_sha256"] = hashlib.sha256(man_path.read_bytes()).hexdigest()
    current_path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")













class PublicJsonContracts(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-json-contracts-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        initialized = run_of(
            self.tmp, "init", "--mission", "contract parity", "--phase", "explore"
        )
        self.assertEqual(initialized.returncode, 0, initialized.stderr)

    def test_kernel_generated_artifacts_match_public_schemas(self) -> None:
        order = load_json(self.tmp / ".orderfield" / "ORDER.json")
        assert_draft_2020_12_valid(self, load_json(ORDER_SCHEMA), order)
        state = load_json(self.tmp / ".orderfield" / "state.json")
        assert_draft_2020_12_valid(self, load_json(STATE_SCHEMA), state)

        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "check generated contracts",
            "--role",
            "explorer",
            "--child-id",
            "contracts",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        packet_schema = load_json(PACKET_SCHEMA)
        self.assertIn("packed_at", packet_schema["properties"])
        packet = load_json(
            self.tmp
            / ".orderfield"
            / "waves"
            / "001"
            / "packets"
            / "contracts.json"
        )
        assert_draft_2020_12_valid(self, packet_schema, packet)

        session_schema = load_json(SESSION_SCHEMA)
        self.assertIn("in_flight_detail", session_schema["properties"])
        session = load_json(self.tmp / ".orderfield" / "session.json")
        assert_draft_2020_12_valid(self, session_schema, session)

        residual_path = (
            self.tmp
            / ".orderfield"
            / "waves"
            / "001"
            / "residuals"
            / "contracts.json"
        )
        write_bound_residual(self.tmp, "contracts")
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        report = load_json(
            self.tmp / ".orderfield" / "waves" / "001" / "report.json"
        )
        assert_draft_2020_12_valid(self, load_json(WAVE_REPORT_SCHEMA), report)

    def test_runtime_validators_enforce_schema_contracts(self) -> None:
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "check runtime validation",
            "--role",
            "explorer",
            "--child-id",
            "runtime",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        order = load_json(self.tmp / ".orderfield" / "ORDER.json")
        packet = load_json(
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / "runtime.json"
        )
        residual = load_json(DONE)

        invalid: list[tuple[str, dict, object]] = []
        for label, source, validator in (
            ("order", order, of.validate_order),
            ("packet", packet, of.validate_packet),
            ("residual", residual, of.validate_residual),
            ("state", of.default_state(), of.validate_state),
        ):
            extra = json.loads(json.dumps(source))
            extra["unexpected"] = True
            invalid.append((f"{label} additional property", extra, validator))

        missing = json.loads(json.dumps(order))
        missing.pop("mission")
        invalid.append(("order required", missing, of.validate_order))
        wrong_type = json.loads(json.dumps(order))
        wrong_type["rev"] = True
        invalid.append(("order type", wrong_type, of.validate_order))
        out_of_range = json.loads(json.dumps(order))
        out_of_range["thresholds"]["divergence"] = 2
        invalid.append(("order range", out_of_range, of.validate_order))

        nested_extra = json.loads(json.dumps(packet))
        nested_extra["order"]["workspace"]["unexpected"] = []
        invalid.append(("packet nested additional property", nested_extra, of.validate_packet))
        bad_budget = json.loads(json.dumps(packet))
        bad_budget["budget"]["seconds"] = 0
        invalid.append(("packet range", bad_budget, of.validate_packet))

        missing_metric = json.loads(json.dumps(residual))
        missing_metric["metrics"].pop("uncertainty")
        invalid.append(("residual required", missing_metric, of.validate_residual))
        bad_status = json.loads(json.dumps(residual))
        bad_status["status"] = "maybe"
        invalid.append(("residual enum", bad_status, of.validate_residual))

        for label, instance, validator in invalid:
            with self.subTest(label=label):
                self.assertTrue(validator(instance), instance)


class SessionCutResume(unittest.TestCase):
    """Session-cut: reconstruct in-flight from disk. No auto-spawn, no log dump."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-resume-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _init(self) -> None:
        r = run_of(
            self.tmp,
            "init",
            "--mission",
            "architecture for a pricing tool",
            "--phase",
            "explore",
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def _pack(self, child_id: str = "c1", slice_text: str = "map pricing models") -> None:
        r = run_of(
            self.tmp,
            "pack",
            "--slice",
            slice_text,
            "--role",
            "explorer",
            "--child-id",
            child_id,
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def _drop_residual(self, src: Path, name: str = "c1.json") -> None:
        write_bound_residual(self.tmp, Path(name).stem, src)

    def test_default_order_forbids_session_json(self) -> None:
        order = of.default_order("m", "explore")
        forbidden = order["workspace"]["forbidden"]
        self.assertIn(".orderfield/state.json", forbidden)
        self.assertIn(".orderfield/session.json", forbidden)

    def test_missing_residual_is_in_flight(self) -> None:
        self._init()
        self._pack("c1", "map pricing models, do not choose the phase")
        r = run_of(self.tmp, "resume")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("status        packed (not spawned)", r.stdout)
        self.assertNotIn("status        in-flight", r.stdout)
        self.assertIn("field         open", r.stdout)
        self.assertIn("auto_continue yes", r.stdout)
        self.assertIn("interleaved chats", r.stdout)
        self.assertIn("in_flight     1", r.stdout)
        self.assertIn("wave          1", r.stdout)
        self.assertIn("last_cmd      pack", r.stdout)
        self.assertIn("c1", r.stdout)
        self.assertIn("explorer", r.stdout)
        self.assertIn("map pricing models", r.stdout)
        self.assertIn("scratch     missing", r.stdout)
        self.assertNotIn(of.InFlightSignal.speak_line(key_width=14), r.stdout)
        self.assertNotIn("do not claim done while running", r.stdout)
        self.assertNotIn("liveness", r.stdout.lower())
        self.assertIn("next\n  SPAWN", r.stdout)
        self.assertIn("not spawned", r.stdout)
        self.assertIn("packed children have no spawn record", r.stdout)
        self.assertNotIn("auto-spawn", r.stdout.lower())
        self.assertNotRegex(r.stdout.lower(), r"\blogs\b")
        self.assertFalse((self.tmp / ".orderfield" / "waves" / "001" / "spawns").exists())
        sess = load_json(self.tmp / ".orderfield" / "session.json")
        self.assertEqual(sess["last_cmd"], "pack")
        self.assertEqual(sess["wave"], 1)
        self.assertEqual(sess["in_flight"], ["c1"])
        self.assertIn("updated_at", sess)

    def test_all_residuals_present_is_idle(self) -> None:
        self._init()
        self._pack()
        self._drop_residual(DONE)
        r = run_of(self.tmp, "resume")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("status        idle", r.stdout)
        self.assertIn("in_flight     0", r.stdout)
        self.assertNotIn("status        in-flight", r.stdout)
        self.assertIn("next\n  COLLECT", r.stdout)
        self.assertIn("all residuals landed; run collect", r.stdout)

    def test_escalate_up_resume_says_patch_then_next_wave(self) -> None:
        self._init()
        self._pack()
        self._drop_residual(THRESHOLD)
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        report = json.loads(integrated.stdout)
        self.assertEqual(report["regime"], "escalate_up")
        r = run_of(self.tmp, "resume")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("spawn_blocked True", r.stdout)
        self.assertIn("last_regime   escalate_up", r.stdout)
        self.assertIn("PATCH THEN NEXT-WAVE", r.stdout)
        self.assertIn("of patch --constraints-add", r.stdout)
        self.assertIn("rev must exceed 1", r.stdout)
        self.assertIn("then of next-wave", r.stdout)
        self.assertNotIn("patch ORDER then next-wave", r.stdout)
        self.assertIn("status        idle", r.stdout)

    def test_checkpoint_summary_appears(self) -> None:
        self._init()
        self._pack()
        note = "wave 1: waiting on collect after spawn"
        r = run_of(self.tmp, "checkpoint", "--summary", note)
        self.assertEqual(r.returncode, 0, r.stderr)
        sess = load_json(self.tmp / ".orderfield" / "session.json")
        self.assertEqual(sess["summary"], note)
        self.assertEqual(sess["last_cmd"], "checkpoint")
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn(note, resumed.stdout)
        self.assertIn("summary", resumed.stdout)

    def test_init_force_drops_stale_summary(self) -> None:
        self._init()
        self._pack()
        note = "old mission checkpoint"
        r = run_of(self.tmp, "checkpoint", "--summary", note)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.tmp / ".orderfield" / "session.json").is_file())
        r2 = run_of(
            self.tmp,
            "init",
            "--force",
            "--mission",
            "a different field",
            "--phase",
            "explore",
        )
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertFalse((self.tmp / ".orderfield" / "session.json").is_file())
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertNotIn(note, resumed.stdout)

    def test_checkpoint_refuses_huge_dumps(self) -> None:
        self._init()
        huge = "x" * (of.CHECKPOINT_MAX_CHARS + 1)
        r = run_of(self.tmp, "checkpoint", "--summary", huge)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refuse huge dumps", r.stderr)
        lines = "\n".join(["line"] * (of.CHECKPOINT_MAX_LINES + 1))
        r2 = run_of(self.tmp, "checkpoint", "--summary", lines)
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("refuse huge dumps", r2.stderr)

    def test_no_order_empty_safe(self) -> None:
        r = run_of(self.tmp, "resume")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no ORDER", r.stdout)
        self.assertNotIn("in-flight", r.stdout)
        self.assertFalse((self.tmp / ".orderfield" / "session.json").exists())

    def test_continuation_note_in_prompt(self) -> None:
        self._init()
        self._pack()
        packed = (
            self.tmp / ".orderfield" / "waves" / "001" / "prompts" / "c1.md"
        ).read_text(encoding="utf-8")
        self.assertNotIn("Do not restart the slice", packed)
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "c1"
        (scratch / "notes.md").write_text("partial work", encoding="utf-8")
        rendered = run_of(
            self.tmp,
            "render",
            "--packet",
            ".orderfield/waves/001/packets/c1.json",
        )
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertIn("Continue from nonempty scratch", rendered.stdout)
        self.assertIn("Do not restart the slice", rendered.stdout)
        handed = run_of(
            self.tmp,
            "handoff",
            "--packet",
            ".orderfield/waves/001/packets/c1.json",
        )
        self.assertEqual(handed.returncode, 0, handed.stderr)
        prompt = (
            self.tmp / ".orderfield" / "waves" / "001" / "prompts" / "c1.md"
        ).read_text(encoding="utf-8")
        self.assertIn("Continue from nonempty scratch", prompt)
        self.assertIn("Do not restart the slice", prompt)

    def test_status_surfaces_in_flight(self) -> None:
        self._init()
        self._pack()
        r = run_of(self.tmp, "status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("in_flight   1", r.stdout)
        self.assertIn("packed      1 PACKED", r.stdout)
        self.assertIn("not spawned", r.stdout)
        self.assertNotIn(of.InFlightSignal.speak_line(key_width=12), r.stdout)
        self.assertNotIn("do not claim done while running", r.stdout)
        self.assertNotIn("liveness", r.stdout.lower())
        self._drop_residual(DONE)
        r2 = run_of(self.tmp, "status")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("in_flight   0", r2.stdout)

    def test_snapshot_on_kernel_mutations(self) -> None:
        self._init()
        self._pack("c1")
        self.assertEqual(
            load_json(self.tmp / ".orderfield" / "session.json")["last_cmd"],
            "pack",
        )
        spawn = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "claude",
            "--packet",
            ".orderfield/waves/001/packets/c1.json",
            "--dry-run",
        )
        self.assertEqual(spawn.returncode, 0, spawn.stderr)
        self.assertEqual(
            load_json(self.tmp / ".orderfield" / "session.json")["last_cmd"],
            "spawn",
        )
        self._drop_residual(DONE)
        collect = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collect.returncode, 0, collect.stderr)
        self.assertEqual(
            load_json(self.tmp / ".orderfield" / "session.json")["last_cmd"],
            "collect",
        )
        self.assertEqual(
            load_json(self.tmp / ".orderfield" / "session.json")["in_flight"],
            [],
        )
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        patch = run_of(self.tmp, "patch", "--notes", "leader note")
        self.assertEqual(patch.returncode, 0, patch.stderr)
        self.assertEqual(
            load_json(self.tmp / ".orderfield" / "session.json")["last_cmd"],
            "patch",
        )
        phase = run_of(
            self.tmp,
            "phase",
            "build",
            "--force",
            "--reason",
            "exercise session mutation snapshots",
        )
        self.assertEqual(phase.returncode, 0, phase.stderr)
        self.assertEqual(
            load_json(self.tmp / ".orderfield" / "session.json")["last_cmd"],
            "phase",
        )
        nxt = run_of(self.tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        sess = load_json(self.tmp / ".orderfield" / "session.json")
        self.assertEqual(sess["last_cmd"], "next-wave")
        self.assertEqual(sess["wave"], 2)
        self.assertEqual(sess["in_flight"], [])


class ResumeRecoveryBrief(unittest.TestCase):
    """of resume prints recovery-relevant ownership and product presence."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-resume-brief-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "quarry").mkdir()
        (self.tmp / "tests").mkdir()
        r = run_of(
            self.tmp,
            "init",
            "--mission",
            "build quarry append-only log",
            "--phase",
            "build",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        for req_id, text in (
            ("DOMAIN-001", "domain module"),
            ("STORE-001", "store module"),
            ("CLI-001", "cli module"),
        ):
            added = run_of(self.tmp, "spec", "--add", req_id, "--text", text)
            self.assertEqual(added.returncode, 0, added.stderr)

    def _pack(
        self,
        child_id: str,
        owns_path: str,
        req_id: str,
        slice_text: str,
    ) -> None:
        r = run_of(
            self.tmp,
            "pack",
            "--slice",
            slice_text,
            "--role",
            "implementer",
            "--child-id",
            child_id,
            "--owns-path",
            owns_path,
            "--owns-requirement",
            req_id,
            "--force",
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_dirty_wave_recovery_brief(self) -> None:
        self._pack(
            "domain",
            "quarry/domain.py",
            "DOMAIN-001",
            "Implement quarry/domain.py",
        )
        self._pack(
            "store",
            "quarry/store.py",
            "STORE-001",
            "Implement quarry/store.py after domain lands",
        )
        self._pack(
            "cli",
            "quarry/cli.py",
            "CLI-001",
            "Implement quarry/cli.py after store lands",
        )
        (self.tmp / "quarry" / "domain.py").write_text("# domain\n", encoding="utf-8")
        write_bound_residual(self.tmp, "domain")
        (self.tmp / "quarry" / "cli.py").write_text("# partial cli\n", encoding="utf-8")
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "store"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text("waiting on domain.py\n", encoding="utf-8")
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        out = resumed.stdout
        self.assertIn("completed", out)
        self.assertIn("  domain", out)
        self.assertIn("    residual    present", out)
        self.assertIn("    status      done", out)
        self.assertIn("      DOMAIN-001", out)
        self.assertIn("quarry/domain.py         present", out)
        self.assertIn("in_flight", out)
        self.assertIn("  store", out)
        self.assertIn("  cli", out)
        self.assertIn("    residual    MISSING", out)
        self.assertIn("    scratch     present", out)
        self.assertIn("quarry/store.py          missing", out)
        self.assertIn("quarry/cli.py            present", out)
        self.assertIn("      STORE-001", out)
        self.assertIn("      CLI-001", out)
        self.assertIn("next\n  SPAWN", out)
        self.assertIn("packed children have no spawn record", out)
        self.assertIn("running", out)
        self.assertIn("residual MISSING; harness chrome is not the field", out)
        self.assertIn("parked_reason scratch_active", out)
        self.assertIn("parked", out)
        self.assertIn("agents_note", out)
        self.assertNotIn("  domain\n    residual    MISSING", out)


class ResumeAfterIntegrate(unittest.TestCase):
    """resume must not suggest collect on a wave that was already reduced."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-resume-int-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "c1"
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_next_is_next_wave_once_report_exists(self) -> None:
        res = self.tmp / ".orderfield" / "waves" / "001" / "residuals" / "c1.json"
        write_bound_residual(self.tmp, "c1")
        before = run_of(self.tmp, "resume")
        self.assertIn("next\n  COLLECT", before.stdout)
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        after = run_of(self.tmp, "resume")
        self.assertIn("next\n  NEXT-WAVE", after.stdout)

    def test_next_is_integrate_after_successful_collect(self) -> None:
        write_bound_residual(self.tmp, "c1")
        before = run_of(self.tmp, "resume")
        self.assertEqual(before.returncode, 0, before.stderr)
        self.assertIn("next\n  COLLECT", before.stdout)
        self.assertIn("all residuals landed; run collect", before.stdout)
        collected = run_of(self.tmp, "collect")
        self.assertEqual(collected.returncode, 0, collected.stderr)
        self.assertIn("invalid=0", collected.stdout)
        self.assertIn("missing=0", collected.stdout)
        after = run_of(self.tmp, "resume")
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertIn("next\n  INTEGRATE\n", after.stdout)
        self.assertIn(of.CollectReady.DETAIL, after.stdout)
        self.assertNotIn("next\n  COLLECT", after.stdout)
        self.assertNotIn("INTEGRATE --RECOMPUTE", after.stdout)
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("INTEGRATE", status.stdout)
        self.assertIn(of.CollectReady.DETAIL, status.stdout)
        self.assertNotIn("COLLECT", status.stdout)
        self.assertNotIn("INTEGRATE --RECOMPUTE", status.stdout)
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        done = run_of(self.tmp, "resume")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("next\n  NEXT-WAVE", done.stdout)
        self.assertNotIn("next\n  INTEGRATE\n", done.stdout)
        self.assertNotIn("next\n  COLLECT", done.stdout)

    def test_next_is_repair_when_collect_is_invalid(self) -> None:
        # W3/D5: an invalid residual is not landed; COLLECT here looped forever.
        dest = write_bound_residual(self.tmp, "c1")
        dest.write_text("{}\n", encoding="utf-8")
        collected = run_of(self.tmp, "collect")
        self.assertNotEqual(collected.returncode, 0, collected.stdout)
        self.assertIn("INVALID", collected.stdout)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("next\n  REPAIR", resumed.stdout)
        self.assertNotIn("next\n  COLLECT", resumed.stdout)
        self.assertNotIn("next\n  INTEGRATE\n", resumed.stdout)

    def test_all_stale_packets_point_at_unpack_force_not_hold(self) -> None:
        r = run_of(self.tmp, "patch", "--mission", "a different field")
        self.assertEqual(r.returncode, 0, r.stderr)
        resumed = run_of(self.tmp, "resume")
        self.assertIn("next\n  UNPACK --FORCE", resumed.stdout)
        self.assertIn("do not spawn", resumed.stdout)
        self.assertNotIn("next\n  HOLD", resumed.stdout)
        self.assertNotIn("next\n  HANDOFF", resumed.stdout)
        nxt = run_of(self.tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        self.assertIn("wave=2", nxt.stdout)
        state = load_json(self.tmp / ".orderfield" / "state.json")
        self.assertEqual(state["wave"], 2)


class DriveAfterIntegrateProof(unittest.TestCase):
    """Idle + actionable next prints speak. Report is not a stop. #191."""

    SPEAK = of.DriveAfterIntegrate.SPEAK

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-drive-int-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "c1"
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_applies_only_when_idle_and_actionable(self) -> None:
        self.assertTrue(
            of.DriveAfterIntegrate.applies(
                spec_closed=False, flying=[], action="next-wave"
            )
        )
        self.assertTrue(
            of.DriveAfterIntegrate.applies(
                spec_closed=False, flying=[], action="pack"
            )
        )
        self.assertTrue(
            of.DriveAfterIntegrate.applies(
                spec_closed=False, flying=[], action="collect"
            )
        )
        self.assertTrue(
            of.DriveAfterIntegrate.applies(
                spec_closed=False, flying=[], action=of.CollectReady.ACTION
            )
        )
        self.assertFalse(
            of.DriveAfterIntegrate.applies(
                spec_closed=False, flying=[{"child_id": "c1"}], action="next-wave"
            )
        )
        self.assertFalse(
            of.DriveAfterIntegrate.applies(
                spec_closed=True, flying=[], action="next-wave"
            )
        )
        self.assertFalse(
            of.DriveAfterIntegrate.applies(
                spec_closed=False, flying=[], action="hold"
            )
        )
        self.assertFalse(
            of.DriveAfterIntegrate.applies(
                spec_closed=False, flying=[], action="closed"
            )
        )

    def test_resume_status_integrate_speak_after_report(self) -> None:
        write_bound_residual(self.tmp, "c1")
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 0, collected.stderr)
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        self.assertIn("NEXT-WAVE", integrated.stderr)
        self.assertIn(self.SPEAK, integrated.stderr)
        report = json.loads(integrated.stdout)
        self.assertEqual(report.get("wave"), 1)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("auto_continue yes", resumed.stdout)
        self.assertIn("status        idle", resumed.stdout)
        self.assertIn("in_flight     0", resumed.stdout)
        self.assertIn("next\n  NEXT-WAVE", resumed.stdout)
        self.assertIn(self.SPEAK, resumed.stdout)
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("NEXT-WAVE", status.stdout)
        self.assertIn(self.SPEAK, status.stdout)
        replay = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertIn(self.SPEAK, replay.stderr)

    def test_spawn_speak_collect_when_residual_landed(self) -> None:
        write_bound_residual(self.tmp, "c1")
        agent = self.tmp / "ok.sh"
        agent.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        agent.chmod(0o755)
        spawned = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/c1.json",
            extra_env={"OF_AGENT": str(agent)},
        )
        self.assertEqual(spawned.returncode, 0, spawned.stderr)
        self.assertIn("COLLECT", spawned.stderr)
        self.assertIn(self.SPEAK, spawned.stderr)

    def test_spawn_no_speak_while_sibling_flying(self) -> None:
        packed = run_of(
            self.tmp, "pack", "--slice", "s2", "--role", "explorer", "--child-id", "c2"
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        write_bound_residual(self.tmp, "c1")
        agent = self.tmp / "ok.sh"
        agent.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        agent.chmod(0o755)
        spawned = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/c1.json",
            extra_env={"OF_AGENT": str(agent)},
        )
        self.assertEqual(spawned.returncode, 0, spawned.stderr)
        self.assertNotIn(self.SPEAK, spawned.stderr)
        dry = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/c2.json",
            "--dry-run",
            extra_env={"OF_AGENT": str(agent)},
        )
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertNotIn(self.SPEAK, dry.stderr)

    def test_flying_keeps_pulse_speak_not_drive_speak(self) -> None:
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("next\n  SPAWN", resumed.stdout)
        self.assertIn("not spawned", resumed.stdout)
        self.assertNotIn(self.SPEAK, resumed.stdout)
        self.assertNotIn(of.InFlightSignal.SPEAK, resumed.stdout)
        dest = self.tmp / ".orderfield" / "waves" / "001" / "spawns" / "c1.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps({"child_id": "c1", "started_at": of.utc_now()}, indent=2)
            + "\n",
            encoding="utf-8",
        )
        flying = run_of(self.tmp, "resume")
        self.assertEqual(flying.returncode, 0, flying.stderr)
        self.assertIn("status        in-flight", flying.stdout)
        self.assertNotIn(self.SPEAK, flying.stdout)
        self.assertIn(of.InFlightSignal.SPEAK, flying.stdout)


class ObservationPackProof(unittest.TestCase):
    """Oversized residual speak is a handle. Disk stays full. #283."""

    SENTINEL = of.ObservationPackEval.SENTINEL
    RECEIPT = of.ObservationPackEval.RECEIPT

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-obs-pack-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        init = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "s",
            "--role",
            "explorer",
            "--child-id",
            "big",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)

    def _land(self, *, inflate: bool) -> Path:
        dest = write_bound_residual(self.tmp, "big")
        if inflate:
            dest = of.ObservationPackEval.inflate(self.tmp, "big")
        return dest

    def test_threshold_is_10kib(self) -> None:
        self.assertEqual(of.ObservationPack.THRESHOLD, 10 * 1024)
        self.assertFalse(of.ObservationPack.oversized(of.ObservationPack.THRESHOLD - 1))
        self.assertTrue(of.ObservationPack.oversized(of.ObservationPack.THRESHOLD))

    def test_small_residual_handle_without_excerpt(self) -> None:
        dest = self._land(inflate=False)
        self.assertLess(dest.stat().st_size, of.ObservationPack.THRESHOLD)
        before = dest.read_bytes()
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 0, collected.stderr)
        self.assertIn("OK", collected.stdout)
        self.assertIn("handle  ", collected.stdout)
        self.assertIn("residuals/big.json", collected.stdout)
        self.assertIn(f"{dest.stat().st_size}B", collected.stdout)
        self.assertNotIn("\nhead    ", collected.stdout)
        self.assertNotIn("\ntail    ", collected.stdout)
        self.assertEqual(dest.read_bytes(), before)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("handle      ", resumed.stdout)
        self.assertIn("residuals/big.json", resumed.stdout)
        self.assertNotIn("\n    head        ", resumed.stdout)

    def test_oversized_speak_is_handle_not_body(self) -> None:
        dest = self._land(inflate=True)
        before = dest.read_bytes()
        self.assertGreaterEqual(len(before), of.ObservationPack.THRESHOLD)
        self.assertIn(self.SENTINEL.encode("utf-8"), before)
        self.assertIn(b"OF_EVIDENCE_RECEIPT", before)
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 0, collected.stderr)
        self.assertIn("handle  ", collected.stdout)
        self.assertIn("residuals/big.json", collected.stdout)
        self.assertIn(f"{len(before)}B", collected.stdout)
        self.assertIn("\nhead    ", collected.stdout)
        self.assertIn("\ntail    ", collected.stdout)
        self.assertIn("OF_EVIDENCE_RECEIPT", collected.stdout)
        self.assertNotIn(self.SENTINEL, collected.stdout)
        self.assertEqual(dest.read_bytes(), before)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("in_flight     0", resumed.stdout)
        self.assertIn("handle      ", resumed.stdout)
        self.assertIn("residuals/big.json", resumed.stdout)
        self.assertIn("head        ", resumed.stdout)
        self.assertIn("OF_EVIDENCE_RECEIPT", resumed.stdout)
        self.assertNotIn(self.SENTINEL, resumed.stdout)
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("in_flight   0", status.stdout)
        self.assertIn("handle      ", status.stdout)
        self.assertIn("residuals/big.json", status.stdout)
        self.assertIn("OF_EVIDENCE_RECEIPT", status.stdout)
        self.assertNotIn(self.SENTINEL, status.stdout)
        self.assertEqual(dest.read_bytes(), before)

    def test_receipt_marker_survives_mid_file(self) -> None:
        dest = self._land(inflate=True)
        text = dest.read_text(encoding="utf-8")
        hits = of.ObservationPack.receipt_lines(text)
        self.assertTrue(hits)
        self.assertTrue(any("OF_EVIDENCE_RECEIPT" in row for row in hits))
        lines = of.ObservationPack.of_packet(
            self.tmp, load_json(packet_path(self.tmp, "big"))
        )
        speak = "\n".join(lines)
        self.assertIn("receipt ", speak)
        self.assertIn("OF_EVIDENCE_RECEIPT", speak)
        self.assertNotIn(self.SENTINEL, speak)


class EscalateUnblockNext(unittest.TestCase):
    """escalate_up next names the 1-action unblock. Rev gate stays. #254."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-escalate-unblock-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _escalate(self) -> None:
        init = run_of(
            self.tmp, "init", "--mission", "escalate unblock", "--phase", "explore"
        )
        self.assertEqual(init.returncode, 0, init.stderr)
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "map the field gap",
            "--role",
            "explorer",
            "--child-id",
            "c1",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        write_bound_residual(self.tmp, "c1", THRESHOLD)
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        self.assertEqual(json.loads(integrated.stdout)["regime"], "escalate_up")

    def _mark_spawned(self, child_id: str = "c1") -> None:
        dest = (
            self.tmp / ".orderfield" / "waves" / "001" / "spawns" / f"{child_id}.json"
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps(
                {
                    "child_id": child_id,
                    "started_at": of.utc_now(),
                    "pid": os.getpid(),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    def test_resume_names_patch_flag_and_expected_rev(self) -> None:
        self._escalate()
        state = load_json(self.tmp / ".orderfield" / "state.json")
        self.assertTrue(state.get("spawn_blocked"))
        self.assertEqual(state.get("blocked_at_order_rev"), 1)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("PATCH THEN NEXT-WAVE", resumed.stdout)
        self.assertIn("of patch --constraints-add", resumed.stdout)
        self.assertIn("rev must exceed 1", resumed.stdout)
        self.assertIn("then of next-wave", resumed.stdout)
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("of patch --constraints-add", status.stdout)
        self.assertIn("rev must exceed 1", status.stdout)
        refused = run_of(self.tmp, "next-wave")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("must exceed blocked_at_order_rev", refused.stderr)

    def test_legal_bump_then_next_wave(self) -> None:
        self._escalate()
        patched = run_of(
            self.tmp,
            "patch",
            "--constraints-add",
            "must cover invoicing constraints for the target country",
        )
        self.assertEqual(patched.returncode, 0, patched.stderr)
        self.assertIn("rev=2", patched.stdout)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("NEXT-WAVE", resumed.stdout)
        self.assertNotIn("PATCH THEN NEXT-WAVE", resumed.stdout)
        nxt = run_of(self.tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        self.assertIn("wave=2", nxt.stdout)
        state = load_json(self.tmp / ".orderfield" / "state.json")
        self.assertFalse(state.get("spawn_blocked"))
        self.assertIsNone(state.get("blocked_at_order_rev"))

    def test_spawned_flying_names_hold_not_midflight_patch(self) -> None:
        self._escalate()
        self._mark_spawned("c1")
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("next\n  HOLD", resumed.stdout)
        self.assertIn("do not of patch while flying", resumed.stdout)
        self.assertIn("collect then of patch --constraints-add", resumed.stdout)
        self.assertIn("rev must exceed 1", resumed.stdout)
        self.assertIn("of unpack --force", resumed.stdout)
        self.assertNotIn("PATCH THEN NEXT-WAVE", resumed.stdout)

    def test_packed_only_leftover_still_names_patch(self) -> None:
        init = run_of(
            self.tmp, "init", "--mission", "partial escalate", "--phase", "explore"
        )
        self.assertEqual(init.returncode, 0, init.stderr)
        for cid, slice_text in (
            ("c1", "land the threshold"),
            ("c2", "still flying packed-only"),
        ):
            packed = run_of(
                self.tmp,
                "pack",
                "--slice",
                slice_text,
                "--role",
                "explorer",
                "--child-id",
                cid,
            )
            self.assertEqual(packed.returncode, 0, packed.stderr)
        write_bound_residual(self.tmp, "c1", THRESHOLD)
        integrated = run_of(self.tmp, "integrate", "--wave", "1", "--partial")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        self.assertEqual(json.loads(integrated.stdout)["regime"], "escalate_up")
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("PATCH THEN NEXT-WAVE", resumed.stdout)
        self.assertIn("of patch --constraints-add", resumed.stdout)
        self.assertNotIn("do not of patch while flying", resumed.stdout)


class ConstraintsRm(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-crm-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)
        for c in ("stay on the old fixture", "no new skill names"):
            r = run_of(self.tmp, "patch", "--constraints-add", c)
            self.assertEqual(r.returncode, 0, r.stderr)

    def _constraints(self) -> list:
        return load_json(self.tmp / ".orderfield" / "ORDER.json")["constraints"]

    def test_rm_by_exact_text(self) -> None:
        r = run_of(self.tmp, "patch", "--constraints-rm", "no new skill names")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("no new skill names", self._constraints())

    def test_rm_by_index_is_one_based(self) -> None:
        first = self._constraints()[0]
        r = run_of(self.tmp, "patch", "--constraints-rm", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(first, self._constraints())

    def test_rm_by_unique_substring(self) -> None:
        r = run_of(self.tmp, "patch", "--constraints-rm", "old fixture")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("stay on the old fixture", self._constraints())

    def test_ambiguous_substring_dies(self) -> None:
        before = self._constraints()
        r = run_of(self.tmp, "patch", "--constraints-rm", "e")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self._constraints(), before)

    def test_no_match_dies(self) -> None:
        r = run_of(self.tmp, "patch", "--constraints-rm", "does not exist")
        self.assertNotEqual(r.returncode, 0)


class HarnessAndBacklogFields(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-fields-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "build")
        self.assertEqual(r.returncode, 0, r.stderr)

    def _order(self) -> dict:
        return load_json(self.tmp / ".orderfield" / "ORDER.json")

    def test_harness_is_a_field_not_a_prose_constraint(self) -> None:
        r = run_of(self.tmp, "patch", "--harness", "claude")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._order()["harness"], "claude")
        status = run_of(self.tmp, "status")
        self.assertIn("harness     claude", status.stdout)
        cleared = run_of(self.tmp, "patch", "--harness", "-")
        self.assertEqual(cleared.returncode, 0, cleared.stderr)
        self.assertNotIn("harness", self._order())

    def test_harness_rejects_unknown_adapter(self) -> None:
        r = run_of(self.tmp, "patch", "--harness", "skynet")
        self.assertNotEqual(r.returncode, 0)

    def test_pick_adapter_prefers_order_harness_over_detection(self) -> None:
        self.assertEqual(of.pick_adapter(None, "grok"), "grok")
        self.assertEqual(of.pick_adapter("codex", "grok"), "codex")

    def test_backlog_add_done_and_packet_projection(self) -> None:
        for step in ("step one", "step two", "step three"):
            r = run_of(self.tmp, "patch", "--backlog-add", step)
            self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(self.tmp, "patch", "--backlog-done", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(of.open_backlog(self._order()), ["step one", "step three"])
        status = run_of(self.tmp, "status")
        self.assertIn("[x] 2. step two", status.stdout)
        r = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "implementer",
            "--child-id", "c1",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        packet = load_json(
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / "c1.json"
        )
        self.assertEqual(packet["order"]["backlog"], ["step one", "step three"])

    def test_backlog_done_out_of_range_dies(self) -> None:
        r = run_of(self.tmp, "patch", "--backlog-done", "7")
        self.assertNotEqual(r.returncode, 0)


class InitForceArchivesWaves(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-archive-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "old field", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.old_id = load_json(self.tmp / ".orderfield" / "ORDER.json")["id"]
        r = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "c1"
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_force_archives_and_wave_counter_stays_true(self) -> None:
        r = run_of(self.tmp, "init", "--force", "--mission", "new field")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("archived old field", r.stdout)
        archive = self.tmp / ".orderfield" / f"waves-archived-{self.old_id}"
        self.assertTrue(archive.is_dir())
        self.assertTrue((archive / "001" / "packets" / "c1.json").is_file())
        waves = self.tmp / ".orderfield" / "waves"
        self.assertEqual(list(waves.iterdir()), [])
        # status wave 1 is now true, and next-wave advances 1 -> 2, not 1 -> N
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        nxt = run_of(self.tmp, "next-wave")
        self.assertIn("wave=2", nxt.stdout)

    def test_force_twice_does_not_collide(self) -> None:
        r = run_of(self.tmp, "init", "--force", "--mission", "second")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "c2"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(self.tmp, "init", "--force", "--mission", "third")
        self.assertEqual(r.returncode, 0, r.stderr)
        archives = sorted(
            p.name for p in (self.tmp / ".orderfield").glob("waves-archived-*")
        )
        self.assertEqual(len(archives), 2)


class PatchOutputShape(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-patchout-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_rev_is_the_last_line(self) -> None:
        r = run_of(self.tmp, "patch", "--constraints-add", "c1")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.strip().splitlines()
        self.assertRegex(lines[-1], r"^rev=\d+$")

    def test_quiet_prints_only_rev(self) -> None:
        r = run_of(self.tmp, "patch", "--constraints-add", "c2", "--quiet")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout.strip(), r"^rev=\d+$")


class InvalidOrderAndSession(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-badjson-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_invalid_order_json_dies(self) -> None:
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)
        home = self.tmp / ".orderfield"
        with of.field.using_field_home(home), of.field.field_generation(self.tmp):
            of.field.dump_text(home / "ORDER.json", "{not-json")
        status = run_of(self.tmp, "status")
        self.assertNotEqual(status.returncode, 0)
        self.assertIn("invalid JSON", status.stderr)

    def test_corrupt_session_warns_and_continues(self) -> None:
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)
        sess = self.tmp / ".orderfield" / "session.json"
        sess.write_text("{bad", encoding="utf-8")
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("corrupt session.json", resumed.stderr)
        self.assertIn("status", resumed.stdout)


class PulseActivity(unittest.TestCase):
    """Pulse leaves field artifacts unchanged; update caching is tested separately."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-pulse-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "pulse mission", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)

    def _pack(self, child_id: str = "c1") -> None:
        r = run_of(
            self.tmp,
            "pack",
            "--slice",
            "map the pricing tables",
            "--role",
            "explorer",
            "--child-id",
            child_id,
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def _mark_spawned(self, child_id: str = "c1", started_at: str = "2020-01-01T00:00:00Z") -> None:
        dest = (
            self.tmp / ".orderfield" / "waves" / "001" / "spawns" / f"{child_id}.json"
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps({"child_id": child_id, "started_at": started_at}, indent=2)
            + "\n",
            encoding="utf-8",
        )

    def test_verdict_thresholds(self) -> None:
        self.assertEqual(of.pulse_verdict(0), "ALIVE")
        self.assertEqual(of.pulse_verdict(of.PULSE_QUIET_SECONDS - 1), "ALIVE")
        self.assertEqual(of.pulse_verdict(of.PULSE_QUIET_SECONDS), "QUIET")
        self.assertEqual(of.pulse_verdict(29 * 60), "QUIET")
        self.assertEqual(of.pulse_verdict(31 * 60), "STALE")
        self.assertEqual(of.pulse_verdict(6 * 60, stale_minutes=5), "STALE")

    def test_pack_records_packed_at_and_session_detail(self) -> None:
        self._pack()
        pkt = load_json(self.tmp / ".orderfield" / "waves" / "001" / "packets" / "c1.json")
        self.assertIsNotNone(of.parse_utc(pkt.get("packed_at")))
        session = load_json(self.tmp / ".orderfield" / "session.json")
        detail = session.get("in_flight_detail")
        self.assertTrue(detail)
        self.assertEqual(detail[0]["child_id"], "c1")
        self.assertEqual(detail[0]["role"], "explorer")
        self.assertIn("pricing tables", detail[0]["slice"])

    def test_pulse_reports_fresh_child_alive(self) -> None:
        self._pack()
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "c1"
        (scratch / "PULSE").write_text("now working\n", encoding="utf-8")
        r = run_of(self.tmp, "pulse")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("c1", r.stdout)
        self.assertIn("ALIVE", r.stdout)
        self.assertIn("scratch: last write", r.stdout)
        self.assertIn("mtime heuristic", r.stdout)
        self.assertIn("running     1 in-flight", r.stdout)
        self.assertIn("residual MISSING", r.stdout)
        self.assertIn("harness chrome is not the field", r.stdout)

    def test_pulse_help_names_activity_heuristic_not_liveness(self) -> None:
        r = run_of(self.tmp, "pulse", "--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("activity heuristic", r.stdout)
        self.assertIn("No shared-repo mtimes scan", r.stdout)
        self.assertIn("spawn metadata and packet/scratch evidence", r.stdout)
        self.assertNotIn("liveness", r.stdout.lower())

    def test_product_repo_activity_is_not_displayed(self) -> None:
        self._pack()
        (self.tmp / "product.txt").write_text("shared write", encoding="utf-8")
        r = run_of(self.tmp, "pulse")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("product repo is shared wave context", r.stdout)
        self.assertNotIn("shared repo: last product write", r.stdout)
        self.assertNotIn("product.txt", r.stdout)
        self.assertNotIn("shared repo", r.stdout)

    def test_shared_repo_activity_cannot_refresh_a_stale_child(self) -> None:
        self._pack()
        self._mark_spawned()
        (self.tmp / "product.txt").write_text("fresh shared write", encoding="utf-8")

        r = run_of(self.tmp, "pulse")

        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("STALE", r.stdout)
        self.assertIn("freshest evidence", r.stdout)
        self.assertIn("spawned (no writes yet)", r.stdout)
        self.assertNotIn("shared repo: last product write", r.stdout)
        self.assertNotIn("product.txt", r.stdout)
        self.assertNotIn("shared repo", r.stdout)

    def test_pulse_does_not_mutate_order_state_session_or_wave(self) -> None:
        self._pack()
        field = self.tmp / ".orderfield"
        paths = [
            field / "ORDER.json",
            field / "state.json",
            field / "session.json",
            *sorted((field / "waves" / "001").rglob("*")),
        ]
        files = [path for path in paths if path.is_file()]
        before = {path: path.read_bytes() for path in files}
        r = run_of(self.tmp, "pulse")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(before, {path: path.read_bytes() for path in files})

    def test_pulse_stale_exits_2_and_names_unpack(self) -> None:
        self._pack()
        self._mark_spawned()
        r = run_of(self.tmp, "pulse")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("STALE", r.stdout)
        self.assertIn("of unpack --child-id c1", r.stdout)
        self.assertIn("signal only, not an action", r.stdout)

    def test_pulse_idle_when_nothing_in_flight(self) -> None:
        r = run_of(self.tmp, "pulse")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("idle", r.stdout)
        self.assertNotIn("harness chrome", r.stdout)

    def test_pulse_once_distinguishes_idle_from_alive(self) -> None:
        order = of.load_order(self.tmp)
        state = of.load_state(self.tmp)
        with contextlib.redirect_stdout(io.StringIO()):
            code, idle = of.pulse_once(self.tmp, order, state, 1, 30.0)
        self.assertEqual(code, 0)
        self.assertTrue(idle)
        self._pack()
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "c1"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text("now working\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code, idle = of.pulse_once(self.tmp, order, state, 1, 30.0)
        self.assertEqual(code, 0)
        self.assertFalse(idle)

    def test_watch_idle_exits_after_one_tick(self) -> None:
        """--watch + no flying children → one idle line, exit, no second tick."""
        r = run_of(self.tmp, "pulse", "--watch", "--interval", "5", timeout=3)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        idle = "in_flight   0 — idle (nothing to watch)"
        self.assertEqual(r.stdout.count(idle), 1, r.stdout)
        self.assertNotIn("--- watching", r.stdout)
        self.assertIn("next", r.stdout)
        self.assertIn(of.DriveAfterIntegrate.SPEAK, r.stdout)

    def test_live_pid_old_mtime_is_quiet_not_stale(self) -> None:
        """#245: live spawn pid + old mtime stays QUIET (exit 0), not STALE."""
        self._pack()
        self._mark_spawned()
        pkt_path = (
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / "c1.json"
        )
        pkt = load_json(pkt_path)
        spawn_path = (
            self.tmp / ".orderfield" / "waves" / "001" / "spawns" / "c1.json"
        )
        meta = load_json(spawn_path)
        of.SpawnRecord.stamp_pid(spawn_path, meta, os.getpid())
        old = 1577836800
        pkt["packed_at"] = "2020-01-01T00:00:00Z"
        pkt["packet_hash"] = of.packet_digest(pkt)
        pkt_path.write_text(json.dumps(pkt), encoding="utf-8")
        os.utime(pkt_path, (old, old))
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "c1"
        scratch.mkdir(parents=True, exist_ok=True)
        pulse = scratch / "PULSE"
        pulse.write_text("old\n", encoding="utf-8")
        os.utime(pulse, (old, old))
        now = time.time()
        verdict = of.child_pulse_verdict(self.tmp, pkt, now)
        self.assertEqual(verdict, "QUIET")
        self.assertEqual(of.pulse_verdict(31 * 60, live_pid=os.getpid()), "QUIET")
        r = run_of(self.tmp, "pulse")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("QUIET", r.stdout)
        self.assertNotIn("STALE", r.stdout)
        self.assertIn(f"pid={os.getpid()}", r.stdout)

    def test_pulse_no_writes_yet_names_cpu(self) -> None:
        """#269: no writes yet + live pid prints cpu= so hung vs starting is visible."""
        self._pack()
        self._mark_spawned()
        spawn_path = (
            self.tmp / ".orderfield" / "waves" / "001" / "spawns" / "c1.json"
        )
        meta = load_json(spawn_path)
        of.SpawnRecord.stamp_pid(spawn_path, meta, os.getpid())
        sample = of.proc_pcpu(os.getpid())
        self.assertIsNotNone(sample)
        self.assertTrue(str(sample).endswith("%"))
        r = run_of(self.tmp, "pulse")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("spawned (no writes yet)", r.stdout)
        self.assertIn(f"pid={os.getpid()}", r.stdout)
        self.assertIn("cpu=", r.stdout)
        self.assertRegex(r.stdout, r"cpu=\d+(?:\.\d+)?%")

    def test_dead_pid_old_mtime_stays_stale(self) -> None:
        """#245: dead pid + old mtime may still be STALE."""
        self._pack()
        self._mark_spawned()
        pkt_path = (
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / "c1.json"
        )
        pkt = load_json(pkt_path)
        spawn_path = (
            self.tmp / ".orderfield" / "waves" / "001" / "spawns" / "c1.json"
        )
        meta = load_json(spawn_path)
        dead = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"]
        )
        pid = int(dead.pid)
        dead.kill()
        dead.wait(timeout=5)
        of.SpawnRecord.stamp_pid(spawn_path, meta, pid)
        old = 1577836800
        pkt["packed_at"] = "2020-01-01T00:00:00Z"
        pkt["packet_hash"] = of.packet_digest(pkt)
        pkt_path.write_text(json.dumps(pkt), encoding="utf-8")
        os.utime(pkt_path, (old, old))
        now = time.time()
        verdict = of.child_pulse_verdict(self.tmp, pkt, now)
        self.assertEqual(verdict, "STALE")
        r = run_of(self.tmp, "pulse")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("STALE", r.stdout)

    def test_repo_scan_ignores_orderfield_writes(self) -> None:
        found = of.repo_newest_mtime(self.tmp)
        self.assertIsNone(found)  # only .orderfield exists, and it is excluded
        (self.tmp / "src").mkdir()
        (self.tmp / "src" / "a.ts").write_text("x", encoding="utf-8")
        found = of.repo_newest_mtime(self.tmp)
        self.assertIsNotNone(found)
        self.assertEqual(found[1], os.path.join("src", "a.ts"))


class DurableConcurrentState(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-durable-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        initialized = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(initialized.returncode, 0, initialized.stderr)

    def _pack(self, child_id: str) -> subprocess.CompletedProcess[str]:
        return run_of(
            self.tmp,
            "pack",
            "--slice",
            f"work {child_id}",
            "--role",
            "explorer",
            "--child-id",
            child_id,
        )

    def test_atomic_json_replace_preserves_old_file_and_cleans_temp_on_failure(self) -> None:
        path = self.tmp / "artifact.json"
        of.dump_json(path, {"before": True})
        before = path.read_bytes()
        with mock.patch.object(of.field.os, "replace", side_effect=OSError("boom")):
            with self.assertRaisesRegex(OSError, "boom"):
                of.dump_json(path, {"after": True})
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(path.parent.glob(".artifact.json.*.tmp")), [])

    def test_nested_field_lock_is_reentrant_without_a_second_flock(self) -> None:
        with of.field_lock(self.tmp, "outer", wait_seconds=0.1):
            with of.field_lock(self.tmp, "inner", wait_seconds=0.0):
                self.assertTrue((self.tmp / ".orderfield" / "field.lock").exists())

    def test_read_only_status_does_not_wait_for_field_lock(self) -> None:
        with of.field_lock(self.tmp, "test-holder", wait_seconds=0.1):
            status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)

    def test_collect_is_locked_while_render_stays_read_only(self) -> None:
        self.assertEqual(self._pack("c1").returncode, 0)
        write_bound_residual(self.tmp, "c1")
        field_slave = self.tmp / ".orderfield" / "SLAVE.md"
        field_slave.write_text("stale-but-readable\n", encoding="utf-8")
        env = {
            **os.environ,
            "OF_NO_UPDATE_CHECK": "1",
            "OF_FIELD_LOCK_WAIT_SECONDS": "0.1",
        }
        with of.field_lock(self.tmp, "test-holder", wait_seconds=0.1):
            collected = subprocess.run(
                [sys.executable, str(OF_PY), "collect", "--wave", "1"],
                cwd=str(self.tmp), capture_output=True, text=True, env=env,
            )
            rendered = subprocess.run(
                [
                    sys.executable,
                    str(OF_PY),
                    "render",
                    "--packet",
                    ".orderfield/waves/001/packets/c1.json",
                ],
                cwd=str(self.tmp), capture_output=True, text=True, env=env,
            )
        self.assertNotEqual(collected.returncode, 0)
        self.assertIn("field lock wait exceeded", collected.stderr)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertEqual(field_slave.read_text(encoding="utf-8"), "stale-but-readable\n")

    def test_lock_timeout_names_live_owner_and_dead_owner_recovery(self) -> None:
        with of.field_lock(self.tmp, "test-holder", wait_seconds=0.1):
            env = {
                **os.environ,
                "OF_NO_UPDATE_CHECK": "1",
                "OF_FIELD_LOCK_WAIT_SECONDS": "0.1",
            }
            blocked = subprocess.run(
                [
                    sys.executable,
                    str(OF_PY),
                    "pack",
                    "--slice",
                    "blocked",
                    "--role",
                    "explorer",
                    "--child-id",
                    "blocked",
                ],
                cwd=str(self.tmp),
                capture_output=True,
                text=True,
                env=env,
            )
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("field lock wait exceeded", blocked.stderr)
        self.assertIn("command=test-holder", blocked.stderr)
        self.assertIn("recovered automatically", blocked.stderr)
        recovered = self._pack("recovered")
        self.assertEqual(recovered.returncode, 0, recovered.stderr)

    def test_concurrent_pack_cannot_exceed_max_children(self) -> None:
        env = {**os.environ, "OF_NO_UPDATE_CHECK": "1"}
        processes = [
            subprocess.Popen(
                [
                    sys.executable,
                    str(OF_PY),
                    "pack",
                    "--slice",
                    f"parallel {index}",
                    "--role",
                    "explorer",
                    "--child-id",
                    f"c{index}",
                ],
                cwd=str(self.tmp),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
            )
            for index in range(8)
        ]
        results = [process.communicate(timeout=15) + (process.returncode,) for process in processes]
        self.assertEqual(sum(code == 0 for _out, _err, code in results), 4, results)
        packets = list((self.tmp / ".orderfield" / "waves" / "001" / "packets").glob("*.json"))
        self.assertEqual(len(packets), 4)
        self.assertNotIn("children_spawned", load_json(self.tmp / ".orderfield" / "state.json"))
        self.assertFalse(list((self.tmp / ".orderfield").rglob("*.tmp")))

    def test_integrate_is_idempotent_and_changed_inputs_require_recompute(self) -> None:
        self.assertEqual(self._pack("c1").returncode, 0)
        residual_path = write_bound_residual(self.tmp, "c1")
        first = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(first.returncode, 0, first.stderr)
        report_path = self.tmp / ".orderfield" / "waves" / "001" / "report.json"
        state_path = self.tmp / ".orderfield" / "state.json"
        session_path = self.tmp / ".orderfield" / "session.json"
        before = (report_path.read_bytes(), state_path.read_bytes(), session_path.read_bytes())

        repeated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(repeated.returncode, 0, repeated.stderr)
        self.assertEqual(
            (report_path.read_bytes(), state_path.read_bytes(), session_path.read_bytes()),
            before,
        )

        residual = load_json(residual_path)
        residual["metrics"]["uncertainty"] = 0.1
        residual_path.write_text(json.dumps(residual), encoding="utf-8")
        refused = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("--recompute", refused.stderr)
        self.assertEqual(report_path.read_bytes(), before[0])

        recomputed = run_of(self.tmp, "integrate", "--wave", "1", "--recompute")
        self.assertEqual(recomputed.returncode, 0, recomputed.stderr)
        state = load_json(state_path)
        self.assertEqual(len(state["integration_history"]), 2)
        self.assertEqual(len(list((report_path.parent / "integrations").glob("*.json"))), 2)
        report = load_json(report_path)
        self.assertTrue(report["integration"]["recompute"])
        self.assertIsNotNone(report["integration"]["previous_input_hash"])

    def test_identical_replay_repairs_report_derived_state(self) -> None:
        self.assertEqual(self._pack("c1").returncode, 0)
        write_bound_residual(self.tmp, "c1", THRESHOLD)
        state_path = self.tmp / ".orderfield/state.json"
        state_before = load_json(state_path)

        first = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(json.loads(first.stdout)["regime"], "escalate_up")
        state_path.write_text(json.dumps(state_before), encoding="utf-8")

        replay = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(replay.returncode, 0, replay.stderr)
        repaired = load_json(state_path)
        self.assertTrue(repaired["spawn_blocked"])
        self.assertEqual(repaired["blocked_at_order_rev"], 1)
        self.assertEqual(len(repaired["integration_history"]), 1)
        self.assertEqual(repaired["last_regime"], "escalate_up")
        advanced = run_of(self.tmp, "next-wave")
        self.assertNotEqual(advanced.returncode, 0)
        self.assertEqual(load_json(state_path)["wave"], 1)

    def test_identical_replay_repairs_mission_streak_state(self) -> None:
        self.assertEqual(self._pack("c1").returncode, 0)
        residual_path = write_bound_residual(self.tmp, "c1", THRESHOLD)
        residual = load_json(residual_path)
        residual["residual"]["wants_to_change"] = ["mission"]
        residual["residual"]["evidence"] = "mission evidence"
        residual_path.write_text(json.dumps(residual), encoding="utf-8")
        state_path = self.tmp / ".orderfield/state.json"
        state_before = load_json(state_path)

        first = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(first.returncode, 0, first.stderr)
        state_path.write_text(json.dumps(state_before), encoding="utf-8")
        replay = run_of(self.tmp, "integrate", "--wave", "1")

        self.assertEqual(replay.returncode, 0, replay.stderr)
        repaired = load_json(state_path)
        self.assertEqual(repaired["mission_change_streak"], 1)
        self.assertEqual(repaired["mission_streak_waves"], [1])
        self.assertTrue(repaired["spawn_blocked"])

    def test_legacy_count_only_report_cannot_authorize_advancement(self) -> None:
        self.assertEqual(self._pack("c1").returncode, 0)
        residual_path = write_bound_residual(self.tmp, "c1")
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        report_path = self.tmp / ".orderfield/waves/001/report.json"
        report = load_json(report_path)
        report.pop("integration")
        report_path.write_text(json.dumps(report), encoding="utf-8")
        residual = load_json(residual_path)
        residual["status"] = "threshold"
        residual["residual"]["wants_to_change"] = ["constraints"]
        residual["residual"]["evidence"] = "changed after legacy report"
        residual["metrics"]["divergence"] = 0.5
        residual_path.write_text(json.dumps(residual), encoding="utf-8")

        advanced = run_of(self.tmp, "next-wave")

        self.assertNotEqual(advanced.returncode, 0)
        self.assertIn("changed after its report", advanced.stderr)
        self.assertEqual(load_json(self.tmp / ".orderfield/state.json")["wave"], 1)
        self.assertIsInstance(of.load_wave_report(report_path), dict)

    def test_partial_recovery_is_auditable_and_mission_streak_ticks_once(self) -> None:
        self.assertEqual(self._pack("mission").returncode, 0)
        self.assertEqual(self._pack("later").returncode, 0)
        mission_path = write_bound_residual(self.tmp, "mission", THRESHOLD)
        mission_residual = load_json(mission_path)
        mission_residual["residual"]["wants_to_change"] = ["mission"]
        mission_residual["residual"]["evidence"] = "mission evidence"
        mission_path.write_text(json.dumps(mission_residual), encoding="utf-8")
        partial = run_of(self.tmp, "integrate", "--wave", "1", "--partial")
        self.assertEqual(partial.returncode, 0, partial.stderr)
        self.assertEqual(load_json(self.tmp / ".orderfield" / "state.json")["mission_change_streak"], 1)
        write_bound_residual(self.tmp, "later")
        refused = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertNotEqual(refused.returncode, 0)
        recovered = run_of(self.tmp, "integrate", "--wave", "1", "--recompute")
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        state = load_json(self.tmp / ".orderfield" / "state.json")
        self.assertEqual(state["mission_change_streak"], 1)
        self.assertEqual(state["mission_streak_waves"], [1])
        self.assertEqual(len(state["integration_history"]), 2)
        self.assertNotIn("skipped_in_flight", load_json(self.tmp / ".orderfield" / "waves" / "001" / "report.json"))


class StaleWaveRecovery(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-stale-rec-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "c1"
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_complete_stale_wave_integrates_after_leader_patch(self) -> None:
        write_bound_residual(self.tmp, "c1")
        patched = run_of(self.tmp, "patch", "--notes", "rev bump only")
        self.assertEqual(patched.returncode, 0, patched.stderr)
        collected = run_of(self.tmp, "collect")
        self.assertEqual(collected.returncode, 0, collected.stderr)
        integrated = run_of(self.tmp, "integrate")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        report = json.loads(integrated.stdout)
        self.assertIn("regime", report)
        nxt = run_of(self.tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        self.assertIn("wave=2", nxt.stdout)

    def test_complete_stale_wave_next_wave_without_integrate(self) -> None:
        write_bound_residual(self.tmp, "c1")
        patched = run_of(self.tmp, "patch", "--constraints-add", "append-only")
        self.assertEqual(patched.returncode, 0, patched.stderr)
        nxt = run_of(self.tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        self.assertIn("wave=2", nxt.stdout)
        state = load_json(self.tmp / ".orderfield" / "state.json")
        self.assertEqual(state["wave"], 2)

    def test_live_in_flight_still_blocks_next_wave(self) -> None:
        nxt = run_of(self.tmp, "next-wave")
        self.assertNotEqual(nxt.returncode, 0)
        self.assertIn("in flight", nxt.stderr)


class RetentionAcrossHomes(unittest.TestCase):
    def test_apply_rechecks_link_components_in_a_saved_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / ".orderfield"
            target = home / "samples"
            target.mkdir(parents=True)
            note = target / "note"
            note.write_text("keep")
            alias = home / "alias"
            alias.symlink_to(target, target_is_directory=True)
            actions = [
                {"action": "dump", "path": ".orderfield/alias", "reason": "old"},
                {"action": "dump", "path": ".orderfield/alias/note", "reason": "old"},
                {"action": "dump", "path": ".orderfield/samples/note", "reason": "old"},
                {"action": "dump", "path": ".orderfield/samples", "reason": "old"},
            ]
            of.field.set_field_home(home)
            self.addCleanup(of.field.clear_field_home)
            of.apply_field_retention(root, {}, {}, actions)
            self.assertTrue(alias.is_symlink())
            self.assertEqual(note.read_text(), "keep")

    def test_gc_preserves_links_and_commits_each_homes_deletions(self) -> None:
        import of.wal as wal

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            homes = []
            self.addCleanup(of.field.clear_field_home)
            for label in ("one", "two"):
                order = of.default_order(label, "build")
                home = root / ".orderfield" / "fields" / order["id"]
                of.field.set_field_home(home)
                state = of.default_state()
                state["phase_overrides"] = [{
                    "at": "2001-01-01T00:00:00Z", "wave": 1,
                    "from_phase": "explore", "to_phase": "build", "reason": "fixture",
                    "order_rev_before": 1, "order_rev_after": 2,
                }]
                with wal.field_generation(root):
                    of.save_order(order, root)
                    of.save_state(state, root)
                    wal.dump_text(home / "spec-log" / "old.md", "old\n")
                    wal.dump_text(home / "spec-log" / "new.md", label)
                os.utime(home / "spec-log" / "old.md", (1, 1))
                homes.append(home)
            active = homes[-1]
            link = active / "work" / "scratch" / "retired" / "notes"
            link.parent.mkdir(parents=True)
            target = homes[0] / "spec-log" / "new.md"
            os.utime(target, (1, 1))
            (homes[0] / "ORDER.json").unlink()
            link.symlink_to(target)
            os.utime(link.parent, (1, 1))
            for args in (("gc", "--dry-run"), ("gc",)):
                result = run_of(root, "--field", active.name, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("symlink", result.stdout)
                self.assertTrue(link.is_symlink())
                self.assertEqual(target.read_text(), "one")
                self.assertRegex(result.stdout, rf"keep\s+.*{homes[0].name}/spec-log/new.md\s+symlink")
                if "--dry-run" in args:
                    self.assertTrue(all((h / "spec-log" / "old.md").exists() for h in homes))
            for home in homes:
                of.field.set_field_home(home)
                self.assertIsNone(wal.committed_bytes(root, "spec-log/old.md"))
                current_state = json.loads(wal.committed_bytes(root, "state.json"))
                self.assertEqual(current_state["phase_overrides"], [])
                (home / "wal" / "MATERIALIZED.json").unlink()
                wal.recover_field_wal(root)
                self.assertFalse((home / "spec-log" / "old.md").exists())
                self.assertEqual(load_json(home / "state.json")["phase_overrides"], [])
                self.assertEqual((home / "spec-log" / "new.md").read_text(),
                                 load_json(home / "ORDER.json")["mission"])


class EpisodicRetention(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-gc-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "c1"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        write_bound_residual(self.tmp, "c1")

    def _age(self, path: Path, days: float = 31) -> None:
        old = time.time() - days * 24 * 3600
        os.utime(path, (old, old))

    def test_retain_is_read_only_and_keep_current_residual(self) -> None:
        residual = (
            self.tmp / ".orderfield" / "waves" / "001" / "residuals" / "c1.json"
        )
        before = residual.read_bytes()
        r = run_of(self.tmp, "retain")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("keep", r.stdout)
        self.assertIn("c1.json", r.stdout)
        self.assertIn("never copies transcripts", r.stdout)
        self.assertEqual(residual.read_bytes(), before)

    def test_gc_dumps_old_logs_drops_inapplicable_learning_keeps_useful(self) -> None:
        logs = self.tmp / ".orderfield" / "waves" / "001" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        old_log = logs / "c1.log"
        old_log.write_text("OPENAI_API_KEY=sk-should-not-be-copied\ntranscript\n")
        self._age(old_log)
        learnings = self.tmp / ".orderfield" / "learnings"
        learnings.mkdir(parents=True, exist_ok=True)
        live = learnings / "keep-me.json"
        live.write_text(
            json.dumps(
                {
                    "text": "still useful",
                    "order_id": load_json(self.tmp / ".orderfield" / "ORDER.json")["id"],
                }
            ),
            encoding="utf-8",
        )
        dead = learnings / "drop-me.json"
        dead.write_text(
            json.dumps({"text": "old field", "order_id": "ord_otherfield"}),
            encoding="utf-8",
        )
        foreign_residual = (
            self.tmp / ".orderfield" / "waves" / "001" / "residuals" / "foreign.json"
        )
        foreign_residual.write_text(
            json.dumps(
                {
                    "status": "done",
                    "result_ref": ".orderfield/work/scratch/c1/result.md",
                    "residual": {
                        "wants_to_change": [],
                        "evidence": "",
                        "proposed_patch": None,
                    },
                    "metrics": {
                        "uncertainty": 0.1,
                        "divergence": 0.0,
                        "tool_failures": 0,
                        "novelty": False,
                    },
                    "order_id": "ord_otherfield",
                    "wave": 1,
                }
            ),
            encoding="utf-8",
        )
        r = run_of(self.tmp, "gc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dump", r.stdout)
        self.assertIn("drop", r.stdout)
        self.assertFalse(old_log.exists())
        self.assertFalse(dead.exists())
        self.assertTrue(live.exists())
        self.assertFalse(foreign_residual.exists())
        kept = (
            self.tmp / ".orderfield" / "waves" / "001" / "residuals" / "c1.json"
        )
        self.assertTrue(kept.is_file())
        for path in (self.tmp / ".orderfield").rglob("*"):
            if path.is_file():
                body = path.read_text(encoding="utf-8", errors="replace")
                self.assertNotIn(
                    "sk-should-not-be-copied",
                    body,
                    msg=f"transcript copied into {path}",
                )

    def test_gc_dry_run_does_not_delete(self) -> None:
        logs = self.tmp / ".orderfield" / "waves" / "001" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        old_log = logs / "c1.log"
        old_log.write_text("log\n")
        self._age(old_log)
        r = run_of(self.tmp, "gc", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dry-run", r.stdout)
        self.assertIn("planned_dump=", r.stdout)
        self.assertNotIn("dumped=", r.stdout)
        self.assertTrue(old_log.is_file())

    def test_gc_audit_is_plan_only(self) -> None:
        logs = self.tmp / ".orderfield" / "waves" / "001" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        old_log = logs / "c1.log"
        old_log.write_text("log\n")
        self._age(old_log)
        r = run_of(self.tmp, "gc", "--audit")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dry-run (no deletes)", r.stdout)
        self.assertIn("planned_dump=", r.stdout)
        self.assertNotIn("dumped=", r.stdout)
        self.assertTrue(old_log.is_file())

    def test_gc_dumps_old_spec_log_keeps_current_spec(self) -> None:
        spec = self.tmp / ".orderfield" / "SPEC.md"
        spec.write_text("current contract\n", encoding="utf-8")
        snap = self.tmp / ".orderfield" / "spec-log" / "001-deadbeefabcd.md"
        publish_committed(
            self.tmp / ".orderfield", "spec-log/001-deadbeefabcd.md", "previous contract\n"
        )
        self._age(snap)
        r = run_of(self.tmp, "gc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(spec.is_file())
        self.assertFalse(snap.exists())
        self.assertIn("current-contract", r.stdout)
        self.assertIn("safe age>", r.stdout)

    def test_gc_dumps_old_wave_history(self) -> None:
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        nxt = run_of(self.tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        old_wave = self.tmp / ".orderfield" / "waves" / "001"
        for path in old_wave.rglob("*"):
            if path.is_file():
                self._age(path)
        self._age(old_wave)
        r = run_of(self.tmp, "gc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dump", r.stdout)
        self.assertFalse((old_wave / "residuals" / "c1.json").exists())

    def test_gc_and_retain_survive_field_learning_with_phase(self) -> None:
        """#205: same-order field learning stamps phase; empty-field gc missed this."""
        learned = run_of(self.tmp, "learn", "--field", "explore used a phase stamp")
        self.assertEqual(learned.returncode, 0, learned.stderr)
        items = [
            load_json(path)
            for path in (self.tmp / ".orderfield" / "learnings").glob("*.json")
        ]
        self.assertTrue(any(item.get("phase") == "explore" for item in items))
        retained = run_of(self.tmp, "retain")
        self.assertEqual(retained.returncode, 0, retained.stderr)
        self.assertNotIn("NameError", retained.stderr)
        self.assertIn("keep", retained.stdout)
        for verb in (("gc",), ("gc", "--audit")):
            ran = run_of(self.tmp, *verb)
            self.assertEqual(ran.returncode, 0, ran.stderr)
            self.assertNotIn("NameError", ran.stderr)

    def test_gc_dumps_logs_after_seven_days(self) -> None:
        logs = self.tmp / ".orderfield" / "waves" / "001" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        old_log = logs / "aged.log"
        old_log.write_text("spawn transcript\n")
        self._age(old_log, days=8)
        r = run_of(self.tmp, "gc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(old_log.exists())
        self.assertIn("safe age>", r.stdout)

    def test_gc_walks_closed_sibling_and_dumps_ephemeral_immediately(self) -> None:
        sibling = run_of(
            self.tmp, "new", "--mission", "closed sibling", "--phase", "explore"
        )
        self.assertEqual(sibling.returncode, 0, sibling.stderr)
        fields = self.tmp / ".orderfield" / "fields"
        closed_id = None
        for child in fields.iterdir():
            order_file = child / "ORDER.json"
            if not order_file.is_file():
                continue
            data = load_json(order_file)
            if data.get("mission") == "closed sibling":
                closed_id = data["id"]
                data["spec_closed"] = True
                publish_committed(child, "ORDER.json", json.dumps(data, indent=2) + "\n")
                log = child / "waves" / "001" / "logs" / "fresh.log"
                log.parent.mkdir(parents=True, exist_ok=True)
                log.write_text("closed field log\n")
                scratch = child / "work" / "scratch" / "old-child"
                scratch.mkdir(parents=True, exist_ok=True)
                (scratch / "note.md").write_text("done\n")
                break
        self.assertIsNotNone(closed_id)
        r = run_of(self.tmp, "gc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("closed-ephemeral", r.stdout)
        closed_home = fields / str(closed_id)
        self.assertFalse((closed_home / "waves" / "001" / "logs" / "fresh.log").exists())
        self.assertFalse((closed_home / "work" / "scratch" / "old-child").exists())
        self.assertTrue((closed_home / "ORDER.json").is_file())

    def test_gc_keeps_in_flight_scratch(self) -> None:
        residual = (
            self.tmp / ".orderfield" / "waves" / "001" / "residuals" / "c1.json"
        )
        if residual.is_file():
            residual.unlink()
        scratch = (
            self.tmp / ".orderfield" / "work" / "scratch" / "c1" / "WIP.md"
        )
        scratch.parent.mkdir(parents=True, exist_ok=True)
        scratch.write_text("in flight\n")
        r = run_of(self.tmp, "gc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(scratch.is_file())
        self.assertIn("current-wave-scratch", r.stdout)

    def test_audit_over_budget_does_not_drop_open_field(self) -> None:
        env_run = lambda *a: subprocess.run(
            [sys.executable, str(OF_PY), *a],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            env={**os.environ, "OF_NO_UPDATE_CHECK": "1", "OF_GC_BUDGET": "64"},
        )
        fat = self.tmp / ".orderfield" / "work" / "scratch" / "c1" / "blob.bin"
        fat.parent.mkdir(parents=True, exist_ok=True)
        fat.write_bytes(b"x" * 128)
        r = env_run("gc", "--audit")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("audit", r.stdout)
        self.assertIn("OVER", r.stdout)
        self.assertTrue(fat.is_file())
        dropped = env_run("gc", "--drop-field", load_json(self.tmp / ".orderfield" / "ORDER.json")["id"])
        self.assertNotEqual(dropped.returncode, 0)
        self.assertIn("refuses", dropped.stderr)
        self.assertTrue((self.tmp / ".orderfield" / "ORDER.json").is_file())

    def test_drop_field_unlinks_closed_sibling(self) -> None:
        sibling = run_of(
            self.tmp, "new", "--mission", "drop me", "--phase", "explore"
        )
        self.assertEqual(sibling.returncode, 0, sibling.stderr)
        closed_id = None
        home = None
        for child in (self.tmp / ".orderfield" / "fields").iterdir():
            order_file = child / "ORDER.json"
            if not order_file.is_file():
                continue
            data = load_json(order_file)
            if data.get("mission") == "drop me":
                closed_id = data["id"]
                data["spec_closed"] = True
                order_file.write_text(json.dumps(data, indent=2) + "\n")
                home = child
                break
        self.assertIsNotNone(closed_id)
        other = None
        for child in (self.tmp / ".orderfield" / "fields").iterdir():
            order_file = child / "ORDER.json"
            if not order_file.is_file() or child == home:
                continue
            other = load_json(order_file).get("id")
            break
        self.assertIsNotNone(other)
        r = run_of(self.tmp, "--field", str(other), "gc", "--drop-field", str(closed_id))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dropped", r.stdout)
        self.assertFalse(home.exists())

    def test_keep_field_silences_audit(self) -> None:
        fid = load_json(self.tmp / ".orderfield" / "ORDER.json")["id"]
        r = run_of(self.tmp, "gc", "--keep-field", fid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("keep-field", r.stdout)
        keep = load_json(self.tmp / ".orderfield" / "gc-keep.json")
        self.assertIn(fid, keep.get("fields") or {})

    def test_gc_is_mutating(self) -> None:
        self.assertIn("gc", of.MUTATING_COMMANDS)


class LearningApplicablePhase(unittest.TestCase):
    """#205: a learning with phase must resolve PHASES (empty-field gc missed this)."""

    def test_retain_imports_field_phases(self) -> None:
        self.assertEqual(of.retain.PHASES, of.field.PHASES)

    def test_current_phase_stays_applicable(self) -> None:
        ok, why = of.retain.learning_applicable(
            {"kind": "field", "order_id": "ord_ab", "phase": "explore"},
            {"id": "ord_ab", "phase": "explore"},
        )
        self.assertTrue(ok)
        self.assertEqual(why, "applicable")

    def test_closed_prior_phase_is_inapplicable(self) -> None:
        ok, why = of.retain.learning_applicable(
            {"kind": "field", "order_id": "ord_ab", "phase": "explore"},
            {
                "id": "ord_ab",
                "phase": "build",
                "done_when_closed_phases": ["explore"],
            },
        )
        self.assertFalse(ok)
        self.assertEqual(why, "inapplicable-phase")

    def test_unknown_phase_string_does_not_crash(self) -> None:
        ok, why = of.retain.learning_applicable(
            {"kind": "field", "order_id": "ord_ab", "phase": "not-a-phase"},
            {"id": "ord_ab", "phase": "explore"},
        )
        self.assertTrue(ok)
        self.assertEqual(why, "applicable")


class ArtifactMigrations(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-migrate-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "c1"
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_migrate_list_prints_catalog_and_frozen_protocol_keys(self) -> None:
        r = run_of(self.tmp, "migrate", "--list")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("pre-0.4.2-packet-identity", r.stdout)
        self.assertIn("protocol-writable-key", r.stdout)
        self.assertIn("writable_by_slaves", r.stdout)
        self.assertIn(".orderfield/SLAVE.md", r.stdout)

    def test_migrate_upgrades_identity_free_packet_and_residual(self) -> None:
        path = packet_path(self.tmp, "c1")
        packet = load_json(path)
        for key in ("packet_id", "packet_hash", "order_id"):
            packet.pop(key)
        path.write_text(json.dumps(packet), encoding="utf-8")
        residual = load_json(DONE)
        result = self.tmp / ".orderfield/work/scratch/c1/result.md"
        result.write_text("done\n", encoding="utf-8")
        residual["result_ref"] = result.relative_to(self.tmp).as_posix()
        of.CloseEvidence.stamp(
            residual,
            result,
            rollback=f"git checkout -- {residual['result_ref']}",
        )
        residual_path = self.tmp / ".orderfield/waves/001/residuals/c1.json"
        residual_path.write_text(json.dumps(residual), encoding="utf-8")

        planned = run_of(self.tmp, "migrate", "--dry-run")
        self.assertEqual(planned.returncode, 0, planned.stderr)
        self.assertIn("pre-0.4.2-packet-identity", planned.stdout)
        self.assertTrue("packet_id" not in load_json(path))

        applied = run_of(self.tmp, "migrate")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        upgraded = load_json(path)
        self.assertIn("packet_id", upgraded)
        self.assertEqual(upgraded["packet_hash"], of.packet_digest(upgraded))
        self.assertEqual(of.validate_packet(upgraded), [])
        bound = load_json(residual_path)
        self.assertEqual(bound["packet_id"], upgraded["packet_id"])
        collected = run_of(self.tmp, "collect")
        self.assertEqual(collected.returncode, 0, collected.stderr)

    def test_migrate_maps_writable_alias_and_does_not_rename_slave_md(self) -> None:
        order_file = self.tmp / ".orderfield" / "ORDER.json"
        order = load_json(order_file)
        ws = order["workspace"]
        ws["writable_by_children"] = ws.pop("writable_by_slaves")
        order_file.write_text(json.dumps(order), encoding="utf-8")
        slave = self.tmp / ".orderfield" / "SLAVE.md"
        self.assertTrue(slave.is_file())
        r = run_of(self.tmp, "migrate")
        self.assertEqual(r.returncode, 0, r.stderr)
        migrated = load_json(order_file)
        self.assertIn("writable_by_slaves", migrated["workspace"])
        self.assertNotIn("writable_by_children", migrated["workspace"])
        self.assertEqual(of.validate_order(migrated), [])
        self.assertTrue(slave.is_file())
        self.assertFalse((self.tmp / ".orderfield" / "CHILD.md").exists())
        self.assertEqual(of.PROTOCOL_SLAVE_MD, ".orderfield/SLAVE.md")
        self.assertEqual(of.PROTOCOL_WRITABLE_KEY, "writable_by_slaves")

    def test_migrate_strips_retired_runtime_keys(self) -> None:
        order_file = self.tmp / ".orderfield" / "ORDER.json"
        order = load_json(order_file)
        order["thresholds"]["local_budget_pct"] = 80
        order["caps"]["max_across_per_wave"] = 1
        order["caps"]["cooldown_waves_after_across"] = 1
        order["enabled_regimes"].append("scale_up")
        order["contest"] = {"id": "ctg_deadbeef"}
        order_file.write_text(json.dumps(order), encoding="utf-8")

        path = packet_path(self.tmp, "c1")
        packet = load_json(path)
        packet["budget"]["tokens"] = 0
        packet["packet_hash"] = of.packet_digest(packet)
        path.write_text(json.dumps(packet), encoding="utf-8")

        # Readers stay total on pre-W7b artifacts; migration is what writes.
        self.assertNotIn("local_budget_pct", of.load_order(self.tmp)["thresholds"])

        applied = run_of(self.tmp, "migrate")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        migrated = load_json(order_file)
        self.assertNotIn("local_budget_pct", migrated["thresholds"])
        self.assertNotIn("max_across_per_wave", migrated["caps"])
        self.assertNotIn("cooldown_waves_after_across", migrated["caps"])
        self.assertNotIn("scale_up", migrated["enabled_regimes"])
        self.assertNotIn("contest", migrated)
        self.assertEqual(of.validate_order(migrated), [])
        upgraded = load_json(path)
        self.assertNotIn("tokens", upgraded["budget"])
        self.assertEqual(upgraded["packet_hash"], of.packet_digest(upgraded))
        self.assertEqual(of.validate_packet(upgraded), [])

    def test_legacy_recovery_still_works_without_migrate(self) -> None:
        path = packet_path(self.tmp, "c1")
        packet = load_json(path)
        for key in ("packet_id", "packet_hash", "order_id"):
            packet.pop(key)
        path.write_text(json.dumps(packet), encoding="utf-8")
        self.assertEqual(of.validate_packet(packet), [])
        self.assertEqual(of.artifact_generation("packet", packet), "pre-0.4.2")


class Dogfood455LoopFixes(unittest.TestCase):
    """#455 F2 (lying stale note, signal exits) and F4 (harness auto-sync)."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-dogfood455-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        subprocess.run(["git", "init", "-q", str(self.tmp)], check=True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "build")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(
            self.tmp,
            "pack",
            "--slice",
            "write out",
            "--role",
            "implementer",
            "--child-id",
            "c1",
            "--owns-path",
            "out.txt",
            "--seconds",
            "30",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.packet_rel = ".orderfield/waves/001/packets/c1.json"

    def test_patch_note_counts_only_actually_staled_packets(self) -> None:
        notes = run_of(self.tmp, "patch", "--notes", "mid-flight note")
        self.assertEqual(notes.returncode, 0, notes.stderr)
        # Notes live outside order_bind_digest: nothing staled, no note.
        self.assertNotIn("stales", notes.stdout + notes.stderr)
        changed = run_of(
            self.tmp, "patch", "--done-when", "of contrast RESOLVED then of close"
        )
        self.assertEqual(changed.returncode, 0, changed.stderr)
        self.assertIn("stales 1 packet", changed.stderr)

    def test_signal_exit_is_annotated_as_external(self) -> None:
        agent = self.tmp / "kill.sh"
        agent.write_text("#!/bin/sh\nkill -TERM $$\n", encoding="utf-8")
        agent.chmod(0o755)
        spawned = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            self.packet_rel,
            extra_env={"OF_AGENT": str(agent)},
        )
        self.assertEqual(spawned.returncode, 0, spawned.stderr)
        self.assertIn("exited by signal 15", spawned.stderr)
        self.assertIn("does not signal children", spawned.stderr)
        meta = json.loads(
            (self.tmp / ".orderfield/waves/001/spawns/c1.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(meta.get("signal"), 15)
        self.assertEqual(meta.get("outcome"), "nonzero_exit")

    def test_harness_skill_sync_dirs_never_enter_scope(self) -> None:
        (self.tmp / "README").write_text("x\n", encoding="utf-8")
        subprocess.run(
            ["git", "-C", str(self.tmp), "add", "README"], check=True
        )
        subprocess.run(
            [
                "git", "-C", str(self.tmp), "-c", "user.email=a@b", "-c",
                "user.name=t", "commit", "-q", "-m", "i",
            ],
            check=True,
        )
        sync = self.tmp / ".agents" / "skills" / "documentation-manager"
        sync.mkdir(parents=True)
        (sync / "SKILL.md").write_text("synced\n", encoding="utf-8")
        (self.tmp / "real.txt").write_text("product\n", encoding="utf-8")
        from of.pack import ScopeWrite

        snap = ScopeWrite.snapshot(self.tmp)
        assert snap is not None
        self.assertNotIn(".agents/skills/documentation-manager/SKILL.md", snap["dirty"])
        self.assertIn("real.txt", snap["dirty"])


class WorktreeHelper(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-worktree-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)

    def _git_init(self) -> None:
        def git(*args: str) -> None:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(self.tmp),
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

        git("init")
        git("config", "user.email", "of@test")
        git("config", "user.name", "of")
        (self.tmp / "README").write_text("x\n", encoding="utf-8")
        git("add", "README")
        git("commit", "-m", "init")

    def test_only_mutating_worktree_commands_wait_for_the_tree_lock(self) -> None:
        self._git_init()
        with of.field_lock(self.tmp, "test", generation=False):
            for action in ("add", "land", "remove"):
                with self.subTest(action=action):
                    result = run_of(
                        self.tmp, "worktree", action, "--child-id", "one",
                        extra_env={"OF_FIELD_LOCK_WAIT_SECONDS": "0.05"},
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("field lock wait exceeded", result.stderr)
            listed = run_of(self.tmp, "worktree", "list")
            self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertFalse(of.default_worktree_path(self.tmp, "one").exists())

    @unittest.skipUnless(shutil.which("git"), "git not on PATH")
    def test_worktree_add_remove_is_opt_in_not_a_process_manager(self) -> None:
        self._git_init()
        dest = of.default_worktree_path(self.tmp, "c1")

        def _cleanup_tree() -> None:
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.tmp),
                    "worktree",
                    "remove",
                    "--force",
                    str(dest),
                ],
                capture_output=True,
            )
            shutil.rmtree(dest, True)

        self.addCleanup(_cleanup_tree)
        inside = run_of(
            self.tmp,
            "worktree",
            "add",
            "--child-id",
            "c1",
            "--path",
            ".orderfield/work/trees/c1",
        )
        self.assertNotEqual(inside.returncode, 0)
        self.assertIn("outside the project", inside.stderr)
        self.assertIn("not a process manager", inside.stderr)

        added = run_of(self.tmp, "worktree", "add", "--child-id", "c1")
        self.assertEqual(added.returncode, 0, added.stderr)
        self.assertIn("not a process manager", added.stdout)
        self.assertIn("do not symlink node_modules", added.stdout)
        line = [
            ln for ln in added.stdout.splitlines() if ln.startswith("worktree")
        ][0]
        dest = Path(line.split(None, 1)[1])
        self.assertTrue(dest.is_dir())
        self.assertFalse((dest / "node_modules").exists())
        listed = run_of(self.tmp, "worktree", "list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("c1", listed.stdout)
        removed = run_of(self.tmp, "worktree", "remove", "--child-id", "c1")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertIn("did not kill a process", removed.stdout)
        self.assertFalse(dest.exists())

    def test_externally_pruned_worktree_record_needs_prune_record(self) -> None:
        """#455 F8: a record whose path an external actor pruned is not
        WARN-forever; --prune-record is the named path out."""
        self._git_init()
        added = run_of(self.tmp, "worktree", "add", "--child-id", "c9")
        self.assertEqual(added.returncode, 0, added.stderr)
        line = [ln for ln in added.stdout.splitlines() if ln.startswith("worktree")][0]
        dest = Path(line.split(None, 1)[1])
        subprocess.run(
            ["git", "-C", str(self.tmp), "worktree", "remove", "--force", str(dest)],
            capture_output=True,
        )
        shutil.rmtree(dest, True)
        listed = run_of(self.tmp, "worktree", "list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("stale", listed.stdout)
        self.assertIn("--prune-record", listed.stdout)
        plain = run_of(self.tmp, "worktree", "remove", "--child-id", "c9")
        self.assertNotEqual(plain.returncode, 0)
        self.assertIn("--prune-record", plain.stderr)
        pruned = run_of(
            self.tmp, "worktree", "remove", "--child-id", "c9", "--prune-record"
        )
        self.assertEqual(pruned.returncode, 0, pruned.stderr)
        self.assertIn("pruned", pruned.stdout)
        gone = run_of(self.tmp, "worktree", "list")
        self.assertNotIn("c9", gone.stdout)

    def test_worktree_without_git_dies_in_english(self) -> None:
        empty = self.tmp / "empty-bin"
        empty.mkdir()
        env = {**os.environ, "OF_NO_UPDATE_CHECK": "1", "PATH": str(empty)}
        proc = subprocess.run(
            [sys.executable, str(OF_PY), "worktree", "add", "--child-id", "c1"],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not a process manager", proc.stderr)


class _FakeMsvcrt:
    """Stand-in for the Windows msvcrt module.

    Records the descriptor offset at call time, which is the only way to prove
    the shim locks the high byte instead of the owner payload.
    """

    LK_NBLCK = 2
    LK_UNLCK = 0

    def __init__(self, raises: OSError | None = None) -> None:
        self.calls: list[tuple[int, int, int]] = []
        self.raises = raises

    def locking(self, fd: int, mode: int, nbytes: int) -> None:
        self.calls.append((mode, nbytes, os.lseek(fd, 0, os.SEEK_CUR)))
        if self.raises is not None:
            raise self.raises


class WindowsFieldLockShim(unittest.TestCase):
    """The Windows lock backend, exercised on any platform.

    of.field falls back to msvcrt when fcntl is missing. These pin the parts a
    POSIX CI would otherwise never see: which byte is locked, that the caller's
    file position survives, and that only contention becomes BlockingIOError.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = self.tmp / "field.lock"
        self.path.write_text("{}", encoding="utf-8")

    @contextlib.contextmanager
    def _windows(self, fake: _FakeMsvcrt):
        with mock.patch.object(of.fs, "fcntl", None), mock.patch.object(
            of.fs, "msvcrt", fake, create=True
        ):
            yield

    def test_acquire_locks_past_the_owner_payload(self) -> None:
        # Windows byte-range locks are mandatory: a lock covering the owner
        # JSON would make Windows refuse _lock_owner_text()'s read from another
        # process, and "field lock wait exceeded" would lose the pid and
        # command it exists to report. Asserted against a literal floor rather
        # than _WINDOWS_LOCK_OFFSET, which would move with the code.
        owner = json.dumps(
            {
                "pid": 999999,
                "command": "of pack --child-id implementer",
                "acquired_at": "2026-08-31T20:00:00Z",
            }
        )
        self.path.write_text(owner, encoding="utf-8")
        fake = _FakeMsvcrt()
        with self.path.open("a+", encoding="utf-8") as handle, self._windows(fake):
            of.fs.flock_acquire(handle)
        mode, nbytes, offset = fake.calls[0]
        self.assertEqual(mode, fake.LK_NBLCK)
        self.assertEqual(nbytes, 1)
        self.assertGreater(offset, len(owner))
        self.assertGreaterEqual(offset, 1 << 16)

    def test_lock_restores_the_caller_file_position(self) -> None:
        fake = _FakeMsvcrt()
        with self.path.open("a+", encoding="utf-8") as handle, self._windows(fake):
            handle.seek(0)
            before = os.lseek(handle.fileno(), 0, os.SEEK_CUR)
            of.fs.flock_acquire(handle)
            self.assertEqual(os.lseek(handle.fileno(), 0, os.SEEK_CUR), before)
            of.fs.flock_release(handle)
            self.assertEqual(os.lseek(handle.fileno(), 0, os.SEEK_CUR), before)
        self.assertEqual([call[0] for call in fake.calls], [fake.LK_NBLCK, fake.LK_UNLCK])

    def test_contention_becomes_blockingioerror(self) -> None:
        fake = _FakeMsvcrt(OSError(errno.EACCES, "lock violation"))
        with self.path.open("a+", encoding="utf-8") as handle, self._windows(fake):
            with self.assertRaises(BlockingIOError):
                of.fs.flock_acquire(handle)

    def test_wait_with_zero_timeout_raises_without_sleeping(self) -> None:
        fake = _FakeMsvcrt(OSError(errno.EACCES, "lock violation"))
        with self.path.open("a+", encoding="utf-8") as handle, self._windows(fake):
            with mock.patch.object(of.fs.time, "sleep") as sleep:
                with self.assertRaises(BlockingIOError):
                    of.fs.flock_wait(handle, 0.0, 0.05)
        sleep.assert_not_called()

    def test_wait_on_a_free_lock_returns_without_sleeping(self) -> None:
        fake = _FakeMsvcrt()
        with self.path.open("a+", encoding="utf-8") as handle, self._windows(fake):
            with mock.patch.object(of.fs.time, "sleep") as sleep:
                of.fs.flock_wait(handle, 1.0, 0.05)
        sleep.assert_not_called()
        self.assertEqual([call[0] for call in fake.calls], [fake.LK_NBLCK])

    def test_real_errors_are_not_disguised_as_contention(self) -> None:
        # field_lock() catches BlockingIOError and retries until the wait
        # timeout, so mapping EBADF here would report a held lock that is not.
        for code in (errno.EBADF, errno.EINVAL):
            fake = _FakeMsvcrt(OSError(code, "boom"))
            with self.subTest(errno=code):
                with self.path.open("a+", encoding="utf-8") as handle, self._windows(fake):
                    with self.assertRaises(OSError) as caught:
                        of.fs.flock_acquire(handle)
                self.assertNotIsInstance(caught.exception, BlockingIOError)
                self.assertEqual(caught.exception.errno, code)

    def test_posix_path_still_uses_flock(self) -> None:
        if of.fs.fcntl is None:  # pragma: no cover - Windows runner
            self.skipTest("no fcntl on this platform")
        calls: list[int] = []
        with self.path.open("a+", encoding="utf-8") as handle:
            with mock.patch.object(of.fs.fcntl, "flock", lambda fd, op: calls.append(op)):
                of.fs.flock_acquire(handle)
                of.fs.flock_release(handle)
        self.assertEqual(
            calls,
            [of.fs.fcntl.LOCK_EX | of.fs.fcntl.LOCK_NB, of.fs.fcntl.LOCK_UN],
        )


class ProtocolLearnings(unittest.TestCase):
    """Protocol lessons outlive ORDER; field lessons do not; prompts stay capped."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-learn-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cache = self.tmp / "protocol-learnings.json"
        os.environ["OF_LEARNINGS"] = str(self.cache)
        self.addCleanup(os.environ.pop, "OF_LEARNINGS", None)
        r = run_of(
            self.tmp, "init", "--mission", "learn mission", "--phase", "explore"
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_protocol_survives_new_order_gc_drops_field(self) -> None:
        proto = run_of(
            self.tmp,
            "learn",
            "--protocol",
            "of init --force must unlink session.json",
        )
        self.assertEqual(proto.returncode, 0, proto.stderr)
        self.assertIn("protocol", proto.stdout)
        self.assertTrue(self.cache.is_file())
        field = run_of(
            self.tmp,
            "learn",
            "--field",
            "this mission used explore before cut",
        )
        self.assertEqual(field.returncode, 0, field.stderr)
        self.assertIn("field", field.stdout)
        listed = run_of(self.tmp, "learn", "--list")
        self.assertIn("of init --force must unlink session.json", listed.stdout)
        self.assertIn("this mission used explore before cut", listed.stdout)
        forced = run_of(
            self.tmp,
            "init",
            "--force",
            "--mission",
            "new mission",
            "--phase",
            "explore",
        )
        self.assertEqual(forced.returncode, 0, forced.stderr)
        gc = run_of(self.tmp, "gc")
        self.assertEqual(gc.returncode, 0, gc.stderr)
        self.assertIn("inapplicable-order", gc.stdout)
        listed = run_of(self.tmp, "learn", "--list")
        self.assertIn("of init --force must unlink session.json", listed.stdout)
        self.assertNotIn("this mission used explore before cut", listed.stdout)

    def test_resume_and_render_show_protocol_not_field_product(self) -> None:
        run_of(
            self.tmp, "learn", "--protocol", "Windows flock uses a high-offset byte"
        )
        run_of(self.tmp, "learn", "--field", "the pricing tool uses Postgres")
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("Windows flock uses a high-offset byte", resumed.stdout)
        self.assertIn("the pricing tool uses Postgres", resumed.stdout)
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "map models",
            "--role",
            "explorer",
            "--child-id",
            "e1",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        rendered = run_of(
            self.tmp,
            "render",
            "--packet",
            ".orderfield/waves/001/packets/e1.json",
        )
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertNotIn("Orderfield protocol learnings", rendered.stdout)
        self.assertNotIn("Windows flock uses a high-offset byte", rendered.stdout)
        self.assertNotIn("the pricing tool uses Postgres", rendered.stdout)
        self.assertNotIn("Postgres", rendered.stdout)

    def test_forget_and_refuse_dump(self) -> None:
        saved = run_of(self.tmp, "learn", "skill beats child")
        self.assertEqual(saved.returncode, 0, saved.stderr)
        lid = [
            tok
            for tok in saved.stdout.split()
            if tok.startswith("lrn_")
        ][0]
        gone = run_of(self.tmp, "learn", "--forget", lid)
        self.assertEqual(gone.returncode, 0, gone.stderr)
        listed = run_of(self.tmp, "learn", "--list")
        self.assertIn("learnings    none", listed.stdout)
        huge = "x" * (of.LEARNING_MAX_CHARS + 1)
        stored = run_of(self.tmp, "learn", huge)
        self.assertEqual(stored.returncode, 0, stored.stderr)
        self.assertIn("of: note —", stored.stderr)
        self.assertIn("advisory", stored.stderr)
        self.assertIn("work/scratch/leader", stored.stderr)
        self.assertIn("still stored", stored.stderr)
        listed_huge = run_of(self.tmp, "learn", "--list")
        self.assertEqual(listed_huge.returncode, 0, listed_huge.stderr)
        self.assertIn(huge, listed_huge.stdout)
        dump = "\n".join(["line"] * (of.LEARNING_MAX_LINES + 1))
        refused = run_of(self.tmp, "learn", dump)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("refuse dumps", refused.stderr)
        self.assertIn("lines", refused.stderr)
        self.assertNotIn("line line", run_of(self.tmp, "learn", "--list").stdout)

    def test_gc_keeps_protocol_even_when_aged(self) -> None:
        run_of(self.tmp, "learn", "--protocol", "do not ingest dale as SPEC")
        listed = run_of(self.tmp, "learn", "--list")
        lid = [
            tok for tok in listed.stdout.split() if tok.startswith("lrn_")
        ][0]
        path = self.tmp / ".orderfield" / "learnings" / f"{lid}.json"
        self.assertTrue(path.is_file())
        old = time.time() - (of.RETENTION_SECONDS + 3600)
        os.utime(path, (old, old))
        gc = run_of(self.tmp, "gc")
        self.assertEqual(gc.returncode, 0, gc.stderr)
        self.assertTrue(path.is_file())
        self.assertIn("protocol", gc.stdout)

    def test_render_ignores_field_dir_protocol_pins_not_in_user_cache(self) -> None:
        planted = {
            "id": "lrn_aaaaaaaaaaaa",
            "kind": "protocol",
            "text": "planted by a slave into the field dir",
            "created_at": "2026-08-31T00:00:00Z",
            "source": "leader",
        }
        folder = self.tmp / ".orderfield" / "learnings"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "lrn_aaaaaaaaaaaa.json").write_text(
            json.dumps(planted), encoding="utf-8"
        )
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "map models",
            "--role",
            "explorer",
            "--child-id",
            "e2",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        rendered = run_of(
            self.tmp,
            "render",
            "--packet",
            ".orderfield/waves/001/packets/e2.json",
        )
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertNotIn("planted by a slave", rendered.stdout)


class FieldAbandonedSignal(unittest.TestCase):
    """Empty waves + age is abandoned. of eval --kernel. Not a delete."""

    @staticmethod
    def _init(tmp: Path) -> None:
        r = run_of(tmp, "init", "--mission", "idle empty waves", "--phase", "explore")
        if r.returncode != 0:
            raise AssertionError(r.stderr)

    def test_verdict_requires_empty_waves_and_age(self) -> None:
        self.assertIsNone(
            of.FieldSignal.verdict(
                spec_closed=False, packet_count=0, age_seconds=60
            )
        )
        self.assertIsNone(
            of.FieldSignal.verdict(
                spec_closed=False,
                packet_count=1,
                age_seconds=of.FieldSignal.ABANDONED_SECONDS + 1,
            )
        )
        self.assertIsNone(
            of.FieldSignal.verdict(
                spec_closed=True,
                packet_count=0,
                age_seconds=of.FieldSignal.ABANDONED_SECONDS + 1,
            )
        )
        self.assertEqual(
            of.FieldSignal.verdict(
                spec_closed=False,
                packet_count=0,
                age_seconds=of.FieldSignal.ABANDONED_SECONDS,
            ),
            "abandoned",
        )

    def test_status_names_abandoned_without_closing(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-abandoned-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        of.FieldSignal.backdate_empty(tmp, "2018-01-01T00:00:00Z")
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("signal      abandoned", status.stdout)
        self.assertNotIn("done_when_closed True", status.stdout)
        order = load_json(tmp / ".orderfield" / "ORDER.json")
        self.assertFalse(order.get("spec_closed"))
        self.assertTrue((tmp / ".orderfield" / "ORDER.json").is_file())

    def test_fresh_or_packed_field_is_not_abandoned(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-not-abandoned-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        fresh = run_of(tmp, "status")
        self.assertEqual(fresh.returncode, 0, fresh.stderr)
        self.assertNotIn("signal      abandoned", fresh.stdout)
        packed = run_of(
            tmp,
            "pack",
            "--slice",
            "map the empty field",
            "--role",
            "explorer",
            "--child-id",
            "e1",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        of.FieldSignal.backdate_empty(tmp, "2018-01-01T00:00:00Z")
        aged = run_of(tmp, "status")
        self.assertEqual(aged.returncode, 0, aged.stderr)
        self.assertNotIn("signal      abandoned", aged.stdout)


class PackedAgeWatchdog(unittest.TestCase):
    """In-flight packed_at older than 7d SLA. of eval --kernel. Not a daemon."""

    @staticmethod
    def _init(tmp: Path) -> None:
        r = run_of(
            tmp, "init", "--mission", "aged packed child", "--phase", "build"
        )
        if r.returncode != 0:
            raise AssertionError(r.stderr)

    @staticmethod
    def _pack(tmp: Path, child_id: str = "worker") -> None:
        packed = run_of(
            tmp,
            "pack",
            "--slice",
            "forgotten implementer slice",
            "--role",
            "implementer",
            "--child-id",
            child_id,
        )
        if packed.returncode != 0:
            raise AssertionError(packed.stderr)

    def test_overdue_is_packed_at_wall_clock(self) -> None:
        now = of.parse_utc("2018-01-08T00:00:00Z")
        assert now is not None
        pkt = {"child_id": "worker", "packed_at": "2018-01-01T00:00:00Z"}
        self.assertEqual(
            of.PackedAge.overdue([pkt], now=now),
            [("worker", of.PackedAge.SLA_SECONDS)],
        )
        short = of.parse_utc("2018-01-07T23:59:59Z")
        assert short is not None
        self.assertEqual(of.PackedAge.overdue([pkt], now=short), [])
        self.assertEqual(of.PackedAge.overdue([{"child_id": "x"}], now=now), [])
        line = of.PackedAge.format_line([("worker", of.PackedAge.SLA_SECONDS)])
        self.assertIsNotNone(line)
        assert line is not None
        self.assertIn("packed_age  worker", line)
        self.assertIn("past 7d SLA", line)
        self.assertIsNone(of.PackedAge.format_line([]))

    def test_status_names_overdue_without_unpacking(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-packed-age-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        of.PackedAge.backdate_packet(tmp, "worker", "2018-01-01T00:00:00Z")
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("in_flight   1", status.stdout)
        self.assertIn("packed_age  worker", status.stdout)
        self.assertIn("past 7d SLA", status.stdout)
        self.assertNotIn("signal      abandoned", status.stdout)
        self.assertNotIn("done_when_closed True", status.stdout)
        order = load_json(tmp / ".orderfield" / "ORDER.json")
        self.assertFalse(order.get("spec_closed"))
        self.assertTrue(
            (tmp / ".orderfield" / "waves" / "001" / "packets" / "worker.json").is_file()
        )
        resumed = run_of(tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("packed_age", resumed.stdout)
        self.assertIn("past 7d SLA", resumed.stdout)
        self.assertIn("field         open", resumed.stdout)

    def test_fresh_pack_is_not_overdue(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-packed-fresh-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("in_flight   1", status.stdout)
        self.assertNotIn("packed_age", status.stdout)
        self.assertNotIn("past 7d SLA", status.stdout)


class OrphanPackedCleanup(unittest.TestCase):
    """Orphan packed-child cleanup leaves proof. of eval --kernel."""

    @staticmethod
    def _init(tmp: Path) -> None:
        r = run_of(
            tmp, "init", "--mission", "closed field leftover pack", "--phase", "build"
        )
        if r.returncode != 0:
            raise AssertionError(r.stderr)

    @staticmethod
    def _pack(tmp: Path, child_id: str = "ghost") -> None:
        packed = run_of(
            tmp,
            "pack",
            "--slice",
            "ghost implementer that never reported",
            "--role",
            "implementer",
            "--child-id",
            child_id,
        )
        if packed.returncode != 0:
            raise AssertionError(packed.stderr)

    @staticmethod
    def _close(tmp: Path) -> None:
        of.OrphanPacked.mark_closed(tmp)

    @staticmethod
    def _packet(tmp: Path, child_id: str = "ghost") -> Path:
        return tmp / ".orderfield" / "waves" / "001" / "packets" / f"{child_id}.json"

    def test_closed_missing_residual_is_orphan_open_is_not(self) -> None:
        pkt = {"child_id": "ghost", "order_id": "ord_live", "order_rev": 1}
        order = {"id": "ord_live", "rev": 1}
        self.assertEqual(
            of.OrphanPacked.reason(
                pkt,
                order,
                wave=1,
                current_wave=1,
                closed=True,
                leftover=False,
                residual_missing=True,
            ),
            of.OrphanPacked.REASON_CLOSED,
        )
        self.assertIsNone(
            of.OrphanPacked.reason(
                pkt,
                order,
                wave=1,
                current_wave=1,
                closed=False,
                leftover=False,
                residual_missing=True,
            )
        )
        self.assertIsNone(
            of.OrphanPacked.reason(
                pkt,
                order,
                wave=1,
                current_wave=1,
                closed=True,
                leftover=False,
                residual_missing=False,
            )
        )
        stale = {"child_id": "old", "order_id": "ord_live", "order_rev": 1}
        bumped = {"id": "ord_live", "rev": 2}
        self.assertEqual(
            of.OrphanPacked.reason(
                stale,
                bumped,
                wave=1,
                current_wave=2,
                closed=False,
                leftover=False,
                residual_missing=True,
            ),
            of.OrphanPacked.REASON_STALE_WAVE,
        )
        self.assertIsNone(
            of.OrphanPacked.reason(
                stale,
                bumped,
                wave=1,
                current_wave=1,
                closed=False,
                leftover=False,
                residual_missing=True,
            )
        )

    def test_gc_dumps_closed_orphan_with_stamp_proof(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-orphan-gc-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        self._close(tmp)
        packet = self._packet(tmp)
        self.assertTrue(packet.is_file())
        planned = run_of(tmp, "retain")
        self.assertEqual(planned.returncode, 0, planned.stderr)
        self.assertIn("orphan-packed closed-field", planned.stdout)
        self.assertIn("orphan packed  ghost  wave=1  closed-field", planned.stdout)
        self.assertTrue(packet.is_file(), "retain is read-only")
        cleaned = run_of(tmp, "gc")
        self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
        self.assertIn("orphan packed  ghost  wave=1  closed-field", cleaned.stdout)
        self.assertFalse(packet.exists(), "explicit gc unlinks the orphan packet")
        stamp = load_json(tmp / ".orderfield" / "gc-stamp.json")
        orphans = stamp.get("orphans") or []
        self.assertTrue(orphans, "gc-stamp must record the orphan")
        self.assertEqual(orphans[0].get("child_id"), "ghost")
        self.assertEqual(orphans[0].get("reason"), "closed-field")
        self.assertIn("ghost", json.dumps(stamp))

    def test_open_in_flight_is_not_dumped(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-orphan-live-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        packet = self._packet(tmp)
        cleaned = run_of(tmp, "gc")
        self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
        self.assertTrue(packet.is_file())
        self.assertNotIn("orphan packed  ghost", cleaned.stdout)

    def test_resume_auto_gc_does_not_silently_delete(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-orphan-auto-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        self._close(tmp)
        stamp = tmp / ".orderfield" / "gc-stamp.json"
        stamp.write_text(
            json.dumps({"at": "2018-01-01T00:00:00Z", "dumped": 0}) + "\n",
            encoding="utf-8",
        )
        packet = self._packet(tmp)
        resumed = run_of(tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertTrue(packet.is_file(), "resume auto-gc must not unlink packets")
        self.assertNotIn("orphan packed  ghost", resumed.stdout)

    def test_stale_prior_wave_cleans_with_proof(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-orphan-stale-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        patched = run_of(
            tmp, "patch", "--constraints-add", "steer after the leftover pack"
        )
        self.assertEqual(patched.returncode, 0, patched.stderr)
        nxt = run_of(tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        packet = self._packet(tmp)
        self.assertTrue(packet.is_file(), "skipped stale wave keeps the packet")
        cleaned = run_of(tmp, "gc")
        self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
        self.assertIn("orphan packed  ghost  wave=1  stale-prior-wave", cleaned.stdout)
        self.assertFalse(packet.exists())
        stamp = load_json(tmp / ".orderfield" / "gc-stamp.json")
        reasons = [row.get("reason") for row in (stamp.get("orphans") or [])]
        self.assertIn("stale-prior-wave", reasons)


class ClosedFieldArchiveTrail(unittest.TestCase):
    """Closed-field archive keeps CLOSE.json. of eval --kernel."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-closed-arch-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _keep_and_closeable(self) -> str:
        init = run_of(
            self.tmp, "init", "--mission", "keep live epic", "--phase", "explore"
        )
        self.assertEqual(init.returncode, 0, init.stderr)
        created = run_of(
            self.tmp,
            "new",
            "--mission",
            "archive me",
            "--phase",
            "build",
            "--source",
            "archive me: internal index ALG-001",
        )
        self.assertEqual(created.returncode, 0, created.stderr + created.stdout)
        # W3/D9: two open fields: writers name the field (ACTIVE is a read default).
        self.fid = (self.tmp / ".orderfield" / "ACTIVE").read_text(encoding="utf-8").strip()
        added = run_of(
            self.tmp,
            "--field",
            self.fid,
            "spec",
            "--add",
            "ALG-001",
            "--text",
            "use an in-memory index for lookups",
            "--surface",
            "internal",
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        return self.fid

    def _close_bound(self) -> None:
        verified = run_of(self.tmp, "--field", self.fid, "spec", "--verified-internal", "ALG-001")
        self.assertEqual(verified.returncode, 0, verified.stderr)
        closed = run_of(self.tmp, "--field", self.fid, "close")
        self.assertEqual(closed.returncode, 0, closed.stdout + closed.stderr)
        self.assertIn("CLOSE.json", closed.stdout)

    def test_archive_keeps_contrast_trail(self) -> None:
        fid = self._keep_and_closeable()
        self._close_bound()
        live = self.tmp / ".orderfield" / "fields" / fid
        proof = live / "CLOSE.json"
        spec = (live / "SPEC.md").read_text(encoding="utf-8")
        self.assertTrue(proof.is_file())
        archived = run_of(self.tmp, "gc", "--archive-field", fid)
        self.assertEqual(archived.returncode, 0, archived.stderr + archived.stdout)
        self.assertIn("archived", archived.stdout)
        self.assertIn("proof=CLOSE.json", archived.stdout)
        dest = self.tmp / ".orderfield" / "archive" / fid
        self.assertFalse(live.exists())
        self.assertTrue((dest / "CLOSE.json").is_file())
        trail = load_json(dest / "CLOSE.json")
        self.assertEqual(trail.get("verdict"), "RESOLVED")
        self.assertEqual(trail.get("order_id"), fid)
        self.assertTrue((dest / "SPEC.md").is_file())
        self.assertEqual((dest / "SPEC.md").read_text(encoding="utf-8"), spec)
        self.assertTrue((dest / "REQUIREMENTS.json").is_file())
        listed = run_of(self.tmp, "fields")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("archived      1", listed.stdout)
        self.assertIn("keep live epic", listed.stdout)
        self.assertNotIn("archive me", listed.stdout)

    def test_drop_refuses_close_json_without_force(self) -> None:
        fid = self._keep_and_closeable()
        self._close_bound()
        proof = self.tmp / ".orderfield" / "fields" / fid / "CLOSE.json"
        before = proof.read_bytes()
        dropped = run_of(self.tmp, "gc", "--drop-field", fid)
        self.assertNotEqual(dropped.returncode, 0, dropped.stdout)
        self.assertIn("contrast trail", dropped.stderr)
        self.assertIn("--archive-field", dropped.stderr)
        self.assertTrue(proof.is_file())
        self.assertEqual(proof.read_bytes(), before)

    def test_gc_does_not_wipe_archived_trail(self) -> None:
        fid = self._keep_and_closeable()
        self._close_bound()
        archived = run_of(self.tmp, "gc", "--archive-field", fid)
        self.assertEqual(archived.returncode, 0, archived.stderr)
        dest = self.tmp / ".orderfield" / "archive" / fid / "CLOSE.json"
        self.assertTrue(dest.is_file())
        planned = run_of(self.tmp, "retain")
        self.assertEqual(planned.returncode, 0, planned.stderr)
        self.assertIn("closed-field-archive", planned.stdout)
        cleaned = run_of(self.tmp, "gc")
        self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
        self.assertTrue(dest.is_file(), "explicit gc must not unlink archived CLOSE.json")
        trail = load_json(dest)
        self.assertEqual(trail.get("verdict"), "RESOLVED")
        of.apply_field_retention(
            self.tmp,
            {},
            {},
            [
                {
                    "action": "dump",
                    "path": f".orderfield/archive/{fid}/CLOSE.json",
                    "reason": "adversary-wipe",
                }
            ],
        )
        self.assertTrue(dest.is_file(), "apply must not unlink archive contrast trail")

    def test_archive_refuses_open_and_field_bind_names_archive(self) -> None:
        fid = self._keep_and_closeable()
        opened = run_of(self.tmp, "gc", "--archive-field", fid)
        self.assertNotEqual(opened.returncode, 0, opened.stdout)
        self.assertIn("refuses open field", opened.stderr)
        self._close_bound()
        run_of(self.tmp, "gc", "--archive-field", fid)
        bound = run_of(self.tmp, "--field", fid, "status")
        self.assertNotEqual(bound.returncode, 0, bound.stdout)
        self.assertIn("archived", bound.stderr)
        self.assertIn(".orderfield/archive/", bound.stderr)

    def test_abandoned_close_then_archive(self) -> None:
        fid = self._keep_and_closeable()
        missing = run_of(self.tmp, "--field", fid, "close", "--abandoned")
        self.assertNotEqual(missing.returncode, 0, missing.stdout)
        self.assertIn("--reason", missing.stderr)
        closed = run_of(
            self.tmp,
            "--field",
            fid,
            "close",
            "--abandoned",
            "--reason",
            "mission already shipped",
        )
        self.assertEqual(closed.returncode, 0, closed.stdout + closed.stderr)
        self.assertIn("ABANDONED", closed.stdout)
        proof = json.loads(
            (self.tmp / ".orderfield" / "fields" / fid / "CLOSE.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(proof["verdict"], "ABANDONED")
        self.assertEqual(proof["reason"], "mission already shipped")
        archived = run_of(self.tmp, "gc", "--archive-field", fid)
        self.assertEqual(archived.returncode, 0, archived.stdout + archived.stderr)
        self.assertIn("archived", archived.stdout)


class WaveRosterListShow(unittest.TestCase):
    """of wave list/show marks the live wave. of eval --kernel."""

    def test_empty_init_lists_live_wave_one(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-wave-empty-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        init = run_of(tmp, "init", "--mission", "empty live wave")
        self.assertEqual(init.returncode, 0, init.stderr)
        listed = run_of(tmp, "wave", "list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("waves         1  live 1", listed.stdout)
        self.assertIn("* empty", listed.stdout)
        self.assertIn("live          1", listed.stdout)
        shown = run_of(tmp, "wave", "show")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("wave          1", shown.stdout)
        self.assertIn("live          yes", shown.stdout)
        self.assertIn("status        empty", shown.stdout)
        missing = run_of(tmp, "wave", "show", "9")
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("no wave 9", missing.stderr)
        self.assertNotIn("wave", of.MUTATING_COMMANDS)
        from of.field import FIELD_BIND_COMMANDS

        self.assertIn("wave", FIELD_BIND_COMMANDS)

    def test_multi_wave_marks_live_and_shows_prior(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-wave-multi-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        init = run_of(
            tmp, "init", "--mission", "multi-wave roster", "--phase", "build"
        )
        self.assertEqual(init.returncode, 0, init.stderr)
        for req_id, text in (
            ("W1-001", "wave-1 implementer"),
            ("W2-001", "wave-2 implementer"),
        ):
            added = run_of(tmp, "spec", "--add", req_id, "--text", text)
            self.assertEqual(added.returncode, 0, added.stderr)
        packed = run_of(
            tmp,
            "pack",
            "--slice",
            "Implement app/w1.py",
            "--role",
            "implementer",
            "--child-id",
            "w1",
            "--owns-path",
            "app/w1.py",
            "--owns-requirement",
            "W1-001",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        (tmp / "app").mkdir(exist_ok=True)
        (tmp / "app" / "w1.py").write_text("# w1\n", encoding="utf-8")
        write_bound_residual(tmp, "w1")
        integrated = run_of(tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        nxt = run_of(tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        packed2 = run_of(
            tmp,
            "pack",
            "--slice",
            "Implement app/w2.py",
            "--role",
            "implementer",
            "--child-id",
            "w2",
            "--owns-path",
            "app/w2.py",
            "--owns-requirement",
            "W2-001",
        )
        self.assertEqual(packed2.returncode, 0, packed2.stderr)
        listed = run_of(tmp, "wave", "list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("waves         2  live 2", listed.stdout)
        self.assertIn("integrated", listed.stdout)
        self.assertIn("* in-flight", listed.stdout)
        self.assertIn("live          2", listed.stdout)
        self.assertNotIn("live          1", listed.stdout)
        prior = run_of(tmp, "wave", "show", "1")
        self.assertEqual(prior.returncode, 0, prior.stderr)
        self.assertIn("wave          1", prior.stdout)
        self.assertIn("live          no", prior.stdout)
        self.assertIn("integrated    yes", prior.stdout)
        self.assertIn("w1", prior.stdout)
        live = run_of(tmp, "wave", "show")
        self.assertEqual(live.returncode, 0, live.stderr)
        self.assertIn("wave          2", live.stdout)
        self.assertIn("live          yes", live.stdout)
        self.assertIn("w2", live.stdout)
        self.assertIn("in-flight", live.stdout)
        # status/resume stay one-screen: they name the live wave, not the roster
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("wave        2", status.stdout)
        self.assertNotIn("waves         2", status.stdout)


class StatusReportJson(unittest.TestCase):
    """of status --json is one live-wave document. of eval --kernel."""

    @staticmethod
    def _init(tmp: Path) -> None:
        r = run_of(
            tmp,
            "init",
            "--mission",
            "status json dashboard",
            "--phase",
            "build",
            "--origin",
            "cursor",
            "--session-id",
            "dash-1",
        )
        if r.returncode != 0:
            raise AssertionError(r.stderr)

    @staticmethod
    def _pack(tmp: Path, child_id: str = "worker") -> None:
        packed = run_of(
            tmp,
            "pack",
            "--slice",
            "dashboard implementer slice",
            "--role",
            "implementer",
            "--child-id",
            child_id,
        )
        if packed.returncode != 0:
            raise AssertionError(packed.stderr)

    @staticmethod
    def _load(stdout: str) -> dict:
        lines = [ln for ln in stdout.splitlines() if ln.strip()]
        if len(lines) != 1:
            raise AssertionError(f"expected one JSON object, got {lines!r}")
        return json.loads(lines[0])

    def test_no_order_is_parseable(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-status-json-empty-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = run_of(tmp, "status", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = self._load(proc.stdout)
        self.assertEqual(doc["kind"], "no_order")
        self.assertFalse(doc["ok"])
        self.assertNotIn("runtime", doc)
        self.assertNotIn("tokens", doc)

    def test_live_wave_document_matches_helpers(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-status-json-live-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        human = run_of(tmp, "status")
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertIn("in_flight   1", human.stdout)
        self.assertIn("packed      1 PACKED", human.stdout)
        self.assertIn("not spawned", human.stdout)
        self.assertIn("next SPAWN", human.stdout)
        self.assertNotIn("running     1 PACKED", human.stdout)
        self.assertNotIn("harness chrome is not the field", human.stdout)
        self.assertIn("pulse=PACKED", human.stdout)
        self.assertIn("SPAWN", human.stdout)
        self.assertNotIn("{", human.stdout)
        proc = run_of(tmp, "status", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cli = self._load(proc.stdout)
        self.assertEqual(cli["kind"], "status")
        self.assertTrue(cli["ok"])
        self.assertEqual(cli["wave"], 1)
        self.assertEqual(cli["field"], "open")
        self.assertEqual(cli["in_flight"], 1)
        self.assertEqual(cli["in_flight_ids"], ["worker"])
        self.assertEqual(len(cli["in_flight_detail"]), 1)
        self.assertEqual(cli["in_flight_detail"][0]["child_id"], "worker")
        self.assertEqual(cli["in_flight_detail"][0]["residual"], "MISSING")
        self.assertEqual(cli["in_flight_detail"][0]["pulse"], "PACKED")
        self.assertEqual(cli["next"], "spawn")
        self.assertEqual(cli["next_label"], "SPAWN")
        self.assertFalse(cli["spawn_blocked"])
        self.assertEqual(cli["packed_age"], [])
        self.assertIsNone(cli["signal"])
        self.assertEqual(cli["origin"], {"harness": "cursor", "session_id": "dash-1"})
        self.assertEqual(cli["reported_usage"], [])
        self.assertNotIn("runtime", cli)
        self.assertNotIn("tokens", cli)
        self.assertNotIn("waves", cli)
        live = of.StatusReport.live(tmp)
        self.assertEqual(of.StatusReport.machine(live), cli)
        self.assertIn("in_flight   1", human.stdout)
        self.assertIn(cli["id"], human.stdout)

    def test_packed_age_uses_same_helper(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-status-json-age-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        of.PackedAge.backdate_packet(tmp, "worker", "2018-01-01T00:00:00Z")
        proc = run_of(tmp, "status", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cli = self._load(proc.stdout)
        self.assertEqual(cli["field"], "open")
        self.assertEqual(len(cli["packed_age"]), 1)
        self.assertEqual(cli["packed_age"][0]["child_id"], "worker")
        self.assertGreaterEqual(cli["packed_age"][0]["age_s"], of.PackedAge.SLA_SECONDS)
        human = run_of(tmp, "status")
        self.assertIn("packed_age  worker", human.stdout)

    def test_reported_usage_is_provenance_only(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-status-json-usage-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        packed = run_of(
            tmp,
            "pack",
            "--slice",
            "map usage",
            "--role",
            "explorer",
            "--child-id",
            "u1",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        residual = write_bound_residual(tmp, "u1")
        data = load_json(residual)
        data["usage"] = {"tokens": 1234, "model": "cheap-x"}
        residual.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        proc = run_of(tmp, "status", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cli = self._load(proc.stdout)
        self.assertEqual(
            cli["reported_usage"],
            [{"child_id": "u1", "tokens": 1234, "model": "cheap-x"}],
        )
        self.assertEqual(
            of.StatusReport.machine(of.StatusReport.live(tmp))["reported_usage"],
            cli["reported_usage"],
        )
        human = run_of(tmp, "status")
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertNotIn("1234", human.stdout)

    def test_global_json_event_matches_document(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-status-json-event-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        proc = run_of(tmp, "--json", "status")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("in_flight   1", proc.stdout)
        events = [json.loads(ln) for ln in proc.stderr.splitlines() if ln.strip()]
        status = next(e for e in events if e.get("event") == "status")
        live = of.StatusReport.event_fields(of.StatusReport.live(tmp))
        for key in ("id", "wave", "field", "in_flight", "ok", "kind"):
            self.assertEqual(status.get(key), live.get(key), key)
        both = run_of(tmp, "--json", "status", "--json")
        self.assertEqual(both.returncode, 0, both.stderr)
        cli = self._load(both.stdout)
        ev = next(
            json.loads(ln)
            for ln in both.stderr.splitlines()
            if ln.strip() and json.loads(ln).get("event") == "status"
        )
        self.assertEqual(ev.get("wave"), cli["wave"])
        self.assertEqual(ev.get("in_flight_ids"), cli["in_flight_ids"])
        self.assertEqual(ev.get("in_flight_detail"), cli["in_flight_detail"])


class ActivityReportHonesty(unittest.TestCase):
    """status/resume contract fraction, evidence age, budget. No bar."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-activity-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(
            self.tmp,
            "init",
            "--mission",
            "activity report",
            "--phase",
            "build",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        for rid, text in (
            ("OBS-001", "contract checklist verified slice"),
            ("OBS-002", "in flight implementer slice"),
            ("OBS-003", "unowned remaining slice"),
        ):
            added = run_of(self.tmp, "spec", "--add", rid, "--text", text)
            self.assertEqual(added.returncode, 0, added.stderr)
        (self.tmp / "proof.log").write_text("ok\n", encoding="utf-8")

    def _verify_contract(self, rid: str) -> None:
        r = run_of(
            self.tmp, "spec", "--verified-contract", rid, "--cite", "proof.log"
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def _pack(
        self,
        child_id: str,
        req_id: str | None = None,
        seconds: int = 600,
        role: str = "implementer",
    ) -> None:
        args = [
            "pack",
            "--slice",
            f"implement {child_id}",
            "--role",
            role,
            "--child-id",
            child_id,
            "--seconds",
            str(seconds),
        ]
        if req_id:
            args += ["--owns-requirement", req_id]
        r = run_of(self.tmp, *args)
        self.assertEqual(r.returncode, 0, r.stderr)

    @staticmethod
    def _iso(ts: float) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))

    def _spawn(self, child_id: str, started_at: str, **extra: object) -> None:
        dest = (
            self.tmp
            / ".orderfield"
            / "waves"
            / "001"
            / "spawns"
            / f"{child_id}.json"
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        data = {"child_id": child_id, "started_at": started_at}
        data.update(extra)
        dest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def _plant_worker(self) -> None:
        self._verify_contract("OBS-001")
        self._pack("worker", "OBS-002", seconds=600)
        now = time.time()
        self._spawn("worker", self._iso(now - 120))
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "worker"
        scratch.mkdir(parents=True, exist_ok=True)
        pulse = scratch / "PULSE"
        pulse.write_text("still writing\n", encoding="utf-8")
        stamp = now - 30
        os.utime(pulse, (stamp, stamp))

    def test_status_and_resume_show_contract_evidence_budget(self) -> None:
        self._plant_worker()
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn(
            "contract    1/3 verified · 1 in flight · 1 unowned", status.stdout
        )
        self.assertRegex(
            status.stdout, r"evidence    last evidence 3\ds ago · silent past 5m00s"
        )
        self.assertRegex(
            status.stdout,
            r"budget      2m0\ds used of 10m00s · (7m5\ds|8m00s) left",
        )
        for line in status.stdout.splitlines():
            if line.startswith(("contract", "evidence", "budget")):
                self.assertNotIn("%", line)
                self.assertNotIn("█", line)
        proc = run_of(self.tmp, "status", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(
            doc["contract"],
            {
                "total": 3,
                "verified": 1,
                "in_flight": 1,
                "unowned": 1,
                "failed": 0,
                "remaining": 2,
            },
        )
        self.assertEqual(doc["requirements"]["verified_contract"], 1)
        self.assertEqual(doc["requirements"]["in_flight"], 1)
        ev = doc["evidence"]
        self.assertEqual(ev["silence_after_s"], 300)
        self.assertFalse(ev["silent"])
        self.assertTrue(25 <= ev["last_evidence_age_s"] <= 45, ev)
        b = doc["budget"]
        self.assertEqual(b["child_id"], "worker")
        self.assertEqual(b["budget_s"], 600)
        self.assertEqual(b["in_flight"], 1)
        self.assertTrue(115 <= b["used_s"] <= 130, b)
        self.assertTrue(465 <= b["left_s"] <= 485, b)
        self.assertFalse(b["over"])
        resume = run_of(self.tmp, "resume")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        self.assertIn(
            "contract      1/3 verified · 1 in flight · 1 unowned", resume.stdout
        )
        self.assertIn("last evidence", resume.stdout)
        self.assertIn("used of 10m00s", resume.stdout)
        rj = run_of(self.tmp, "resume", "--json")
        self.assertEqual(rj.returncode, 0, rj.stderr)
        rdoc = json.loads(rj.stdout)
        self.assertEqual(rdoc["contract"], doc["contract"])
        self.assertEqual(rdoc["evidence"]["silence_after_s"], 300)
        self.assertEqual(rdoc["budget"]["child_id"], "worker")

    def test_silent_evidence_warns_and_silence_after_overrides(self) -> None:
        self._plant_worker()
        human = run_of(self.tmp, "status", "--silence-after", "5")
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertIn("SILENT past 5s", human.stdout)
        self.assertIn("quote the last PULSE line", human.stdout)
        proc = run_of(
            self.tmp, "status", "--json", "--silence-after", "5"
        )
        silent = json.loads(proc.stdout)
        self.assertEqual(silent["evidence"]["silence_after_s"], 5)
        self.assertTrue(silent["evidence"]["silent"])
        wide = json.loads(
            run_of(
                self.tmp, "status", "--json", "--silence-after", "600"
            ).stdout
        )
        self.assertFalse(wide["evidence"]["silent"])
        both = run_of(self.tmp, "--json", "status", "--silence-after", "5")
        events = [
            json.loads(line)
            for line in both.stderr.splitlines()
            if line.strip()
        ]
        ev = next(e for e in events if e.get("event") == "status")
        self.assertEqual(ev["evidence"]["silence_after_s"], 5)
        self.assertTrue(ev["evidence"]["silent"])
        self.assertEqual(ev["contract"], silent["contract"])
        resume = run_of(self.tmp, "resume", "--silence-after", "5")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        self.assertIn("SILENT past 5s", resume.stdout)
        rdoc = json.loads(
            run_of(
                self.tmp, "resume", "--json", "--silence-after", "5"
            ).stdout
        )
        self.assertTrue(rdoc["evidence"]["silent"])
        self.assertEqual(rdoc["evidence"]["silence_after_s"], 5)

    def test_silence_after_refuses_non_positive(self) -> None:
        for bad in ("0", "-5", "abc"):
            r = run_of(self.tmp, "status", "--silence-after", bad)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(
                "--silence-after needs positive seconds", r.stderr
            )

    def test_idle_field_does_not_invent_activity(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-activity-idle-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        r = run_of(tmp, "init", "--mission", "idle", "--phase", "build")
        self.assertEqual(r.returncode, 0, r.stderr)
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn(
            "contract    0/0 verified — no binding requirements", status.stdout
        )
        self.assertNotIn("last evidence", status.stdout)
        self.assertNotIn("budget      ", status.stdout)
        doc = json.loads(run_of(tmp, "status", "--json").stdout)
        self.assertEqual(doc["contract"]["total"], 0)
        self.assertIsNone(doc["evidence"]["last_evidence_age_s"])
        self.assertFalse(doc["evidence"]["silent"])
        self.assertIsNone(doc["budget"])
        resume = run_of(tmp, "resume")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        self.assertIn(
            "contract      0/0 verified — no binding requirements",
            resume.stdout,
        )
        self.assertNotIn("last evidence", resume.stdout)
        rdoc = json.loads(run_of(tmp, "resume", "--json").stdout)
        self.assertIsNone(rdoc["evidence"]["last_evidence_age_s"])
        self.assertIsNone(rdoc["budget"])

    def test_over_budget_failed_and_soonest_are_named(self) -> None:
        self._pack("early", "OBS-002", seconds=60)
        self._pack("late", "OBS-003", seconds=300, role="explorer")
        now = time.time()
        self._spawn("early", self._iso(now - 120))
        self._spawn("late", self._iso(now - 10))
        added = run_of(
            self.tmp, "spec", "--add", "OBS-004", "--text", "broken slice"
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        failed = run_of(self.tmp, "spec", "--failed", "OBS-004")
        self.assertEqual(failed.returncode, 0, failed.stderr)
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn(
            "contract    0/4 verified · 2 in flight · 1 unowned · 1 failed",
            status.stdout,
        )
        self.assertRegex(
            status.stdout,
            r"budget      soonest early: 2m0\ds used of 1m00s · over budget",
        )
        doc = json.loads(run_of(self.tmp, "status", "--json").stdout)
        self.assertTrue(doc["budget"]["over"])
        self.assertEqual(doc["budget"]["left_s"], 0)
        self.assertEqual(doc["budget"]["child_id"], "early")
        self.assertEqual(doc["budget"]["in_flight"], 2)


class InFlightVisibility(unittest.TestCase):
    """status / resume / pulse scream residual MISSING. of eval --kernel."""

    @staticmethod
    def _init(tmp: Path) -> None:
        r = run_of(
            tmp,
            "init",
            "--mission",
            "in-flight visibility",
            "--phase",
            "build",
        )
        if r.returncode != 0:
            raise AssertionError(r.stderr)

    @staticmethod
    def _pack(tmp: Path, child_id: str = "worker") -> None:
        packed = run_of(
            tmp,
            "pack",
            "--slice",
            "keep this child flying",
            "--role",
            "implementer",
            "--child-id",
            child_id,
        )
        if packed.returncode != 0:
            raise AssertionError(packed.stderr)

    def test_live_commands_name_missing_residual(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-inflight-vis-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        scratch = tmp / ".orderfield" / "work" / "scratch" / "worker"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text("still writing\n", encoding="utf-8")
        chrome = of.InFlightSignal.CHROME
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("running     1 ALIVE", status.stdout)
        self.assertIn(chrome, status.stdout)
        self.assertIn("pulse=ALIVE  residual=MISSING", status.stdout)
        self.assertIn("still writing", status.stdout)
        self.assertIn("HOLD", status.stdout)
        self.assertNotIn("idle", status.stdout)
        machine = run_of(tmp, "status", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(doc["in_flight_detail"][0]["residual"], "MISSING")
        self.assertEqual(doc["in_flight_detail"][0]["pulse"], "ALIVE")
        self.assertEqual(doc["in_flight_detail"][0]["progress"], ["still writing"])
        self.assertEqual(doc["next"], "hold")
        resume = run_of(tmp, "resume")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        self.assertIn("status        in-flight", resume.stdout)
        self.assertIn(chrome, resume.stdout)
        self.assertIn("    residual    MISSING", resume.stdout)
        self.assertIn("    progress    still writing", resume.stdout)
        pulse = run_of(tmp, "pulse")
        self.assertEqual(pulse.returncode, 0, pulse.stderr)
        self.assertIn(of.InFlightSignal.count_banner(1), pulse.stdout)
        self.assertIn("ALIVE", pulse.stdout)
        self.assertIn("progress: still writing", pulse.stdout)
        self.assertNotIn("idle (nothing to watch)", pulse.stdout)

    def test_status_and_resume_tell_leader_to_quote_pulse(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-inflight-speak-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        scratch = tmp / ".orderfield" / "work" / "scratch" / "worker"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text("still scanning pricing\n", encoding="utf-8")
        for cmd, width in (("status", 12), ("resume", 14)):
            r = run_of(tmp, cmd)
            self.assertEqual(r.returncode, 0, r.stderr)
            # PULSE is already quoted on screen: the human never runs pulse by hand.
            self.assertIn("still scanning pricing", r.stdout)
            self.assertIn(
                of.InFlightSignal.speak_line(key_width=width), r.stdout
            )
            self.assertIn("do not claim done while running", r.stdout)
            self.assertNotIn(
                "activity    of pulse (child scratch verdict", r.stdout
            )

    def test_missing_pulse_keeps_running(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-inflight-silence-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        pkt = {
            "scratch_dir": ".orderfield/work/scratch/worker",
            "child_id": "worker",
        }
        self.assertEqual(of.PulseProgress.lines(tmp, pkt), [])
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("packed      1 PACKED", status.stdout)
        self.assertIn(of.InFlightSignal.PACKED_CHROME, status.stdout)
        self.assertNotIn(of.InFlightSignal.CHROME, status.stdout)
        self.assertNotIn("progress", status.stdout)
        machine = run_of(tmp, "status", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(doc["in_flight_detail"][0]["progress"], [])
        self.assertEqual(doc["in_flight_detail"][0]["residual"], "MISSING")
        self.assertEqual(doc["in_flight_detail"][0]["parked_reason"], "not_spawned")
        resume = run_of(tmp, "resume")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        self.assertIn("status        packed (not spawned)", resume.stdout)
        self.assertNotIn("status        in-flight", resume.stdout)
        self.assertIn(of.InFlightSignal.PACKED_CHROME, resume.stdout)
        self.assertNotIn(of.InFlightSignal.CHROME, resume.stdout)
        pulse = run_of(tmp, "pulse")
        self.assertEqual(pulse.returncode, 0, pulse.stderr)
        self.assertIn(of.InFlightSignal.count_banner(1, packed_only=True), pulse.stdout)
        self.assertNotIn(of.InFlightSignal.count_banner(1), pulse.stdout)
        self.assertNotIn("progress:", pulse.stdout)

    def test_pulse_progress_tails_last_three(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-inflight-tail-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        scratch = tmp / ".orderfield" / "work" / "scratch" / "worker"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text(
            "\n".join(
                [
                    "2026-09-06T01:00:00Z first",
                    "",
                    "2026-09-06T02:00:00Z second",
                    "2026-09-06T03:00:00Z third",
                    "2026-09-06T04:00:00Z fourth",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        pkt = {"scratch_dir": ".orderfield/work/scratch/worker"}
        self.assertEqual(
            of.PulseProgress.lines(tmp, pkt),
            [
                "2026-09-06T02:00:00Z second",
                "2026-09-06T03:00:00Z third",
                "2026-09-06T04:00:00Z fourth",
            ],
        )
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertNotIn("first", status.stdout)
        self.assertIn("2026-09-06T02:00:00Z second", status.stdout)
        self.assertIn("2026-09-06T04:00:00Z fourth", status.stdout)
        (scratch / "PULSE").write_text(("x" * 200) + "\n", encoding="utf-8")
        capped = of.PulseProgress.lines(tmp, pkt)
        self.assertEqual(len(capped), 1)
        self.assertTrue(capped[0].endswith("..."))
        self.assertEqual(len(capped[0]), of.PulseProgress.MAX_CHARS)

    def test_idle_after_residual_lands(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-inflight-idle-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        write_bound_residual(tmp, "worker")
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("in_flight   0", status.stdout)
        self.assertNotIn("harness chrome", status.stdout)
        machine = run_of(tmp, "status", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(doc["in_flight"], 0)
        self.assertEqual(doc["in_flight_detail"], [])
        # W3/D5: present is not landed. This implementer `done` wrote no
        # owned file, so collect rejects it (CloseEvidence/OwnedWrite): REPAIR.
        self.assertEqual(doc["next"], "repair")
        self.assertEqual(doc["next_plan"]["targets"][0]["child_id"], "worker")
        pulse = run_of(tmp, "pulse")
        self.assertIn("idle (nothing to watch)", pulse.stdout)
        self.assertNotIn("harness chrome", pulse.stdout)

    def test_started_only_respawn_dominates_prior_residual(self) -> None:
        """#163: leftover residual must not hide a live continuation spawn."""
        tmp = Path(tempfile.mkdtemp(prefix="of-inflight-respawn-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        write_bound_residual(tmp, "worker")
        idle = run_of(tmp, "status")
        self.assertEqual(idle.returncode, 0, idle.stderr)
        self.assertIn("in_flight   0", idle.stdout)

        pkt = load_json(tmp / ".orderfield" / "waves" / "001" / "packets" / "worker.json")
        self.assertFalse(of.SpawnRecord.unsettled(tmp, pkt))
        self.assertFalse(of.SpawnRecord.flying(tmp, pkt))

        spawns = tmp / ".orderfield" / "waves" / "001" / "spawns"
        spawns.mkdir(parents=True, exist_ok=True)
        meta_path = spawns / "worker.json"
        meta_path.write_text(
            json.dumps(
                {
                    "child_id": "worker",
                    "adapter": "codex",
                    "started_at": of.utc_now(),
                }
            )
            + "\n",
            encoding="utf-8",
        )
        scratch = tmp / ".orderfield" / "work" / "scratch" / "worker"
        scratch.mkdir(parents=True, exist_ok=True)
        pulse_line = "rewriting residual after collect refuse"
        (scratch / "PULSE").write_text(pulse_line + "\n", encoding="utf-8")

        self.assertTrue(of.SpawnRecord.unsettled(tmp, pkt))
        self.assertTrue(of.SpawnRecord.unsettled_at(meta_path))
        self.assertTrue(of.SpawnRecord.flying(tmp, pkt))
        flying = of.in_flight_children(tmp, 1)
        self.assertEqual([p.get("child_id") for p in flying], ["worker"])
        completed = of.completed_children(tmp, 1)
        self.assertEqual(completed, [])

        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("in_flight   1", status.stdout)
        self.assertIn("running", status.stdout)
        self.assertIn(pulse_line, status.stdout)
        self.assertIn(of.InFlightSignal.speak_line(key_width=12), status.stdout)
        self.assertIn("do not claim done while running", status.stdout)
        self.assertNotIn("in_flight   0", status.stdout)

        machine = run_of(tmp, "status", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(doc["in_flight"], 1)
        self.assertEqual(doc["in_flight_ids"], ["worker"])
        self.assertEqual(doc["in_flight_detail"][0]["residual"], "MISSING")
        self.assertEqual(doc["next"], "hold")

        resume = run_of(tmp, "resume")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        self.assertIn("status        in-flight", resume.stdout)
        self.assertIn("in_flight     1", resume.stdout)
        self.assertIn("running", resume.stdout)
        self.assertIn(pulse_line, resume.stdout)
        self.assertIn(of.InFlightSignal.speak_line(key_width=14), resume.stdout)
        self.assertIn("HOLD", resume.stdout)

        pulse = run_of(tmp, "pulse")
        self.assertEqual(pulse.returncode, 0, pulse.stderr)
        self.assertIn(of.InFlightSignal.count_banner(1), pulse.stdout)
        self.assertIn(pulse_line, pulse.stdout)
        self.assertNotIn("idle (nothing to watch)", pulse.stdout)

        settled = json.loads(meta_path.read_text(encoding="utf-8"))
        settled["outcome"] = "ok"
        settled["ended_at"] = of.utc_now()
        meta_path.write_text(json.dumps(settled) + "\n", encoding="utf-8")
        self.assertFalse(of.SpawnRecord.unsettled(tmp, pkt))
        self.assertFalse(of.SpawnRecord.flying(tmp, pkt))
        landed = run_of(tmp, "status")
        self.assertEqual(landed.returncode, 0, landed.stderr)
        self.assertIn("in_flight   0", landed.stdout)
        self.assertNotIn("harness chrome", landed.stdout)

    def test_dry_run_spawn_does_not_dominate_residual(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-inflight-dry-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        write_bound_residual(tmp, "worker")
        spawns = tmp / ".orderfield" / "waves" / "001" / "spawns"
        spawns.mkdir(parents=True, exist_ok=True)
        (spawns / "worker.json").write_text(
            json.dumps(
                {
                    "child_id": "worker",
                    "started_at": of.utc_now(),
                    "dry_run": True,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        pkt = load_json(tmp / ".orderfield" / "waves" / "001" / "packets" / "worker.json")
        self.assertFalse(of.SpawnRecord.unsettled(tmp, pkt))
        status = run_of(tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("in_flight   0", status.stdout)


class MidEpicHandoffPacket(unittest.TestCase):
    """of handoff without --packet is the mid-epic field packet. of eval --kernel."""

    @staticmethod
    def _init(tmp: Path) -> None:
        r = run_of(
            tmp,
            "init",
            "--mission",
            "mid-epic handoff",
            "--phase",
            "build",
            "--origin",
            "cursor",
            "--session-id",
            "epic-1",
        )
        if r.returncode != 0:
            raise AssertionError(r.stderr)

    @staticmethod
    def _pack(tmp: Path, child_id: str = "worker") -> None:
        packed = run_of(
            tmp,
            "pack",
            "--slice",
            "mid-epic implementer slice",
            "--role",
            "implementer",
            "--child-id",
            child_id,
        )
        if packed.returncode != 0:
            raise AssertionError(packed.stderr)

    @staticmethod
    def _load(stdout: str) -> dict:
        lines = [ln for ln in stdout.splitlines() if ln.strip()]
        if len(lines) != 1:
            raise AssertionError(f"expected one JSON object, got {lines!r}")
        return json.loads(lines[0])

    def test_no_order_is_parseable(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-handoff-empty-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = run_of(tmp, "handoff", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = self._load(proc.stdout)
        self.assertEqual(doc["kind"], "no_order")
        self.assertFalse(doc["ok"])
        self.assertNotIn("runtime", doc)
        self.assertNotIn("tokens", doc)

    def test_field_packet_names_in_flight_and_does_not_unpack(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-handoff-field-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        state_before = load_json(tmp / ".orderfield" / "state.json")
        pkt_before = tmp / ".orderfield" / "waves" / "001" / "packets" / "worker.json"
        self.assertTrue(pkt_before.is_file())
        human = run_of(tmp, "handoff")
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertIn("kind          field", human.stdout)
        self.assertIn("SPAWN", human.stdout)
        self.assertIn("do not unpack", human.stdout.lower())
        self.assertIn(".orderfield/waves/001/packets/worker.json", human.stdout)
        self.assertIn("worker", human.stdout)
        self.assertNotIn("{", human.stdout)
        proc = run_of(tmp, "handoff", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cli = self._load(proc.stdout)
        self.assertEqual(cli["kind"], "field")
        self.assertTrue(cli["ok"])
        self.assertEqual(cli["wave"], 1)
        self.assertEqual(cli["field"], "open")
        self.assertEqual(cli["next"], "spawn")
        self.assertEqual(cli["next_label"], "SPAWN")
        self.assertEqual(len(cli["in_flight"]), 1)
        self.assertEqual(cli["in_flight"][0]["child_id"], "worker")
        self.assertEqual(
            cli["in_flight"][0]["packet"],
            ".orderfield/waves/001/packets/worker.json",
        )
        self.assertEqual(cli["in_flight"][0]["residual"], "MISSING")
        self.assertEqual(
            cli["in_flight"][0]["residual_path"],
            ".orderfield/waves/001/residuals/worker.json",
        )
        self.assertIn("    residual    MISSING", human.stdout)
        self.assertIn("do not unpack", cli["do_not"])
        self.assertNotIn("runtime", cli)
        self.assertNotIn("tokens", cli)
        live = of.HandoffReport.live(tmp)
        self.assertEqual(of.HandoffReport.machine(live), cli)
        state_after = load_json(tmp / ".orderfield" / "state.json")
        self.assertNotIn("children_spawned", state_after)
        self.assertNotIn("children_spawned", state_before)
        self.assertTrue(pkt_before.is_file())
        self.assertFalse(
            (tmp / ".orderfield" / "waves" / "001" / "spawns").exists()
        )

    def test_stale_in_flight_says_handoff(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-handoff-stale-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        of.PackedAge.backdate_packet(tmp, "worker", "2018-01-01T00:00:00Z")
        # W3/D13: stale is an expired claim lease with no fresh PULSE
        # heartbeat, never a scratch mtime (nor packed_at alone).
        claim = tmp / ".orderfield" / "waves" / "001" / "claims" / "worker.json"
        claim.parent.mkdir(parents=True, exist_ok=True)
        claim.write_text(
            json.dumps({"mode": "handoff", "harness": "x", "session": "s",
                        "lease_expires": "2018-01-01T00:10:00Z"}),
            encoding="utf-8",
        )
        scratch = tmp / ".orderfield" / "work" / "scratch" / "worker"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text("2018-01-01T00:00:00Z started\n", encoding="utf-8")
        proc = run_of(tmp, "handoff", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cli = self._load(proc.stdout)
        self.assertEqual(cli["next"], "handoff")
        self.assertEqual(cli["next_label"], "HANDOFF")
        self.assertEqual(cli["next_plan"]["reason_code"], "lease_expired")
        self.assertEqual(
            cli["next_plan"]["targets"][0]["argv"],
            ["of", "handoff", "--packet", ".orderfield/waves/001/packets/worker.json"],
        )
        self.assertTrue(packet_path(tmp, "worker").is_file())
        human = run_of(tmp, "handoff")
        self.assertIn("HANDOFF", human.stdout)
        self.assertIn("do not unpack", human.stdout.lower())

    def test_json_refuses_child_packet_flag(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-handoff-both-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        proc = run_of(
            tmp,
            "handoff",
            "--json",
            "--packet",
            ".orderfield/waves/001/packets/worker.json",
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        blob = (proc.stdout + proc.stderr).lower()
        self.assertIn("omit --packet", blob)
        self.assertTrue(packet_path(tmp, "worker").is_file())

    def test_global_json_event_matches_document(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-handoff-event-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self._init(tmp)
        self._pack(tmp)
        proc = run_of(tmp, "--json", "handoff")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("kind          field", proc.stdout)
        events = [json.loads(ln) for ln in proc.stderr.splitlines() if ln.strip()]
        handoff = next(e for e in events if e.get("event") == "handoff")
        live = of.HandoffReport.event_fields(of.HandoffReport.live(tmp))
        for key in ("id", "wave", "field", "next", "ok", "kind"):
            self.assertEqual(handoff.get(key), live.get(key), key)
        both = run_of(tmp, "--json", "handoff", "--json")
        self.assertEqual(both.returncode, 0, both.stderr)
        cli = self._load(both.stdout)
        ev = next(
            json.loads(ln)
            for ln in both.stderr.splitlines()
            if ln.strip() and json.loads(ln).get("event") == "handoff"
        )
        self.assertEqual(ev.get("wave"), cli["wave"])
        self.assertEqual(ev.get("next"), cli["next"])
        self.assertEqual(
            [row["child_id"] for row in ev.get("in_flight") or []],
            [row["child_id"] for row in cli["in_flight"]],
        )


class DurableMultiDayResume(unittest.TestCase):
    """Later session + stale session.json reconstruct wave 2. of eval --kernel."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-multiday-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(
            self.tmp,
            "init",
            "--mission",
            "multi-day live wave",
            "--phase",
            "build",
            "--origin",
            "cursor",
            "--session-id",
            "day1-owner",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        for req_id, text in (
            ("DOMAIN-001", "wave-1 domain"),
            ("STORE-001", "wave-1 store"),
            ("W2-001", "wave-2 implementer"),
        ):
            added = run_of(self.tmp, "spec", "--add", req_id, "--text", text)
            self.assertEqual(added.returncode, 0, added.stderr)
        for child_id, path, req_id in (
            ("domain", "app/domain.py", "DOMAIN-001"),
            ("store", "app/store.py", "STORE-001"),
        ):
            packed = run_of(
                self.tmp,
                "pack",
                "--slice",
                f"Implement {path}",
                "--role",
                "implementer",
                "--child-id",
                child_id,
                "--owns-path",
                path,
                "--owns-requirement",
                req_id,
                "--force",
            )
            self.assertEqual(packed.returncode, 0, packed.stderr)
        (self.tmp / "app").mkdir(exist_ok=True)
        (self.tmp / "app" / "domain.py").write_text("# domain\n", encoding="utf-8")
        (self.tmp / "app" / "store.py").write_text("# store\n", encoding="utf-8")
        write_bound_residual(self.tmp, "domain")
        write_bound_residual(self.tmp, "store")
        integrated = run_of(self.tmp, "integrate", "--wave", "1")
        self.assertEqual(integrated.returncode, 0, integrated.stderr)
        nxt = run_of(self.tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "Implement app/w2.py on wave 2",
            "--role",
            "implementer",
            "--child-id",
            "w2",
            "--owns-path",
            "app/w2.py",
            "--owns-requirement",
            "W2-001",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "w2"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text("still the same slice\n", encoding="utf-8")
        of.FieldSignal.backdate_empty(self.tmp, "2018-01-01T00:00:00Z")
        stale = {
            "wave": 1,
            "last_cmd": "pack",
            "in_flight": ["domain", "store"],
            "updated_at": "2018-01-01T00:00:00Z",
        }
        of.require_public_schema(stale, "session.schema.json", "session")
        with of.field.field_generation(self.tmp):
            of.dump_json(of.session_path(self.tmp), stale)

    def test_resume_reconstructs_wave_two_and_refuses_reinit(self) -> None:
        resumed = run_of(
            self.tmp, "resume", extra_env={"OF_SESSION_ID": "day3-return"}
        )
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        out = resumed.stdout
        self.assertIn("wave          2", out)
        self.assertIn("auto_continue yes", out)
        self.assertIn("  w2", out)
        self.assertIn("    residual    MISSING", out)
        self.assertIn("next\n  HOLD", out)
        self.assertNotIn("signal        abandoned", out)
        self.assertNotIn("foreign field", out)
        self.assertNotIn("  domain", out)
        refused = run_of(self.tmp, "init", "--mission", "re-init theater")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("field(s) exist", refused.stderr)
        order = load_json(self.tmp / ".orderfield" / "ORDER.json")
        self.assertEqual(order["mission"], "multi-day live wave")
        self.assertFalse(order.get("spec_closed"))
        self.assertTrue(
            (self.tmp / ".orderfield" / "waves" / "002" / "packets" / "w2.json").is_file()
        )


class CheckpointHandoffStayOnRun(unittest.TestCase):
    """Stay-on-run: STALE children get HANDOFF not HOLD. of eval --kernel."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-handoff-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _init_with_stale_child(self) -> None:
        r = run_of(
            self.tmp,
            "init",
            "--mission",
            "long-running build",
            "--phase",
            "build",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        added = run_of(self.tmp, "spec", "--add", "LONG-001", "--text", "long slice")
        self.assertEqual(added.returncode, 0, added.stderr)
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "multi-hour implementer",
            "--role",
            "implementer",
            "--child-id",
            "worker",
            "--owns-path",
            "app/worker.py",
            "--owns-requirement",
            "LONG-001",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "worker"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text("started\n", encoding="utf-8")
        old_ts = time.time() - (of.PULSE_STALE_MINUTES * 60 + 600)
        os.utime(scratch / "PULSE", (old_ts, old_ts))
        pkt_path = (
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / "worker.json"
        )
        pkt = load_json(pkt_path)
        pkt["packed_at"] = "2018-01-01T00:00:00Z"
        pkt["packet_hash"] = of.packet_digest(pkt)
        with of.field.field_generation(self.tmp):
            of.dump_json(pkt_path, pkt)
        # W3/D6: HANDOFF needs an expired claim lease; unclaimed scratch
        # (old mtime or old packed_at) is HOLD, never a second writer.
        claim = pkt_path.parent.parent / "claims" / "worker.json"
        claim.parent.mkdir(parents=True, exist_ok=True)
        claim.write_text(
            json.dumps({"mode": "handoff", "harness": "x", "session": "s",
                        "lease_expires": "2018-01-01T00:10:00Z"}),
            encoding="utf-8",
        )

    def test_resume_says_handoff_when_children_stale(self) -> None:
        self._init_with_stale_child()
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        out = resumed.stdout
        self.assertIn("next\n  HANDOFF", out)
        self.assertIn("do not unpack by default", out)
        self.assertNotIn("next\n  HOLD", out)
        self.assertIn("pulse       STALE", out)

    def test_resume_says_spawn_when_packed_only(self) -> None:
        r = run_of(
            self.tmp,
            "init",
            "--mission",
            "fresh build",
            "--phase",
            "build",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "quick implementer",
            "--role",
            "explorer",
            "--child-id",
            "fresh",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        out = resumed.stdout
        self.assertIn("next\n  SPAWN", out)
        self.assertNotIn("HANDOFF", out)
        self.assertNotIn("next\n  HOLD", out)

    def test_checkpoint_captures_pulse_verdicts(self) -> None:
        self._init_with_stale_child()
        cp = run_of(
            self.tmp, "checkpoint", "--summary", "multi-hour wave checkpoint"
        )
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("checkpoint saved", cp.stdout)
        self.assertIn("worker pulse=STALE", cp.stdout)
        sess = load_json(self.tmp / ".orderfield" / "session.json")
        self.assertIn("pulse_verdicts", sess)
        self.assertEqual(sess["pulse_verdicts"]["worker"], "STALE")

    def test_next_legal_action_handoff(self) -> None:
        state = {"wave": 1, "spawn_blocked": False}
        flying = [{"child_id": "c1"}]
        packets = [{"child_id": "c1"}]
        self.assertEqual(
            of.next_legal_action(state, flying, packets, children_stale=True),
            "handoff",
        )
        self.assertEqual(
            of.next_legal_action(state, flying, packets, children_stale=False),
            "hold",
        )
        self.assertEqual(
            of.next_legal_action(
                state, flying, packets, children_packed=True, children_stale=True
            ),
            "spawn",
        )
        idle = {"wave": 1, "spawn_blocked": False}
        landed = [{"child_id": "c1"}]
        self.assertEqual(
            of.next_legal_action(idle, [], landed, integrated=True),
            "next-wave",
        )
        self.assertEqual(
            of.next_legal_action(idle, [], landed),
            "collect",
        )
        self.assertEqual(
            of.next_legal_action(idle, [], landed, collected=True),
            of.CollectReady.ACTION,
        )
        self.assertEqual(
            of.next_legal_action(
                idle, [], landed, integrated=True, covering=False
            ),
            "integrate --recompute",
        )
        self.assertEqual(
            of.next_legal_action(
                state, flying, packets, stale=True, children_stale=True
            ),
            of.PacketRevStale.ACTION,
        )
        self.assertEqual(
            of.next_legal_action(idle, [], landed, stale=True),
            "next-wave",
        )
        blocked = {
            "wave": 1,
            "spawn_blocked": True,
            "blocked_at_order_rev": 1,
        }
        self.assertEqual(
            of.next_legal_action(blocked, flying, packets, spec_closed=True),
            "closed",
        )
        self.assertEqual(
            of.next_legal_action(blocked, [], packets, order_rev=1),
            of.EscalateUnblock.ACTION,
        )
        self.assertEqual(
            of.next_legal_action(blocked, [], packets, order_rev=2),
            "next-wave",
        )
        self.assertEqual(
            of.next_legal_action(
                blocked, flying, packets, order_rev=1, spawned_flying=True
            ),
            "hold",
        )

    def test_child_pulse_verdict_stale(self) -> None:
        self._init_with_stale_child()
        pkt_path = (
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / "worker.json"
        )
        pkt = load_json(pkt_path)
        verdict = of.child_pulse_verdict(self.tmp, pkt, time.time())
        self.assertEqual(verdict, "STALE")

    def test_child_pulse_verdict_packed_for_fresh_child(self) -> None:
        r = run_of(
            self.tmp, "init", "--mission", "m", "--phase", "build"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        packed = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "explorer",
            "--child-id", "fresh",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        pkt_path = (
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / "fresh.json"
        )
        pkt = load_json(pkt_path)
        verdict = of.child_pulse_verdict(self.tmp, pkt, time.time())
        self.assertEqual(verdict, "PACKED")


class RevStaleDeadChild(unittest.TestCase):
    """#178: rev bump + dead child (no residual) must not name of spawn."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-rev-stale-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _init_packed_dead(self) -> None:
        r = run_of(
            self.tmp, "init", "--mission", "rev stale dead", "--phase", "build"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        added = run_of(
            self.tmp, "spec", "--add", "REV-001", "--text", "first slice"
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "implement first",
            "--role",
            "implementer",
            "--child-id",
            "mint-fix",
            "--owns-requirement",
            "REV-001",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "mint-fix"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text("work on disk\n", encoding="utf-8")
        old_ts = time.time() - (of.PULSE_STALE_MINUTES * 60 + 600)
        os.utime(scratch / "PULSE", (old_ts, old_ts))

    def test_spec_add_warns_then_status_names_unpack_force_not_spawn(self) -> None:
        self._init_packed_dead()
        added = run_of(
            self.tmp, "spec", "--add", "REV-002", "--text", "new requirement"
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        note = added.stderr
        self.assertIn("of: note —", note)
        self.assertIn("stales 1 packet(s) in wave 1", note)
        self.assertIn("can no longer be re-spawned", note)
        self.assertNotIn("of: note —", run_of(self.tmp, "status").stderr)

        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("UNPACK --FORCE", status.stdout)
        self.assertIn("do not spawn", status.stdout)
        self.assertNotIn("of spawn", status.stdout)
        self.assertNotIn("HANDOFF", status.stdout)
        machine = run_of(self.tmp, "status", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout)
        self.assertEqual(doc["next"], of.PacketRevStale.ACTION)
        self.assertEqual(doc["next_label"], of.PacketRevStale.LABEL)
        self.assertIn("do not spawn", doc["next_detail"])

        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("next\n  UNPACK --FORCE", resumed.stdout)
        self.assertIn("do not spawn", resumed.stdout)
        self.assertNotIn("next\n  HANDOFF", resumed.stdout)

        pkt = ".orderfield/waves/001/packets/mint-fix.json"
        spawn = run_of(
            self.tmp, "spawn", "--packet", pkt, "--adapter", "generic", "--dry-run"
        )
        self.assertNotEqual(spawn.returncode, 0)
        self.assertIn("stale packet", (spawn.stdout + spawn.stderr).lower())
        forced = run_of(self.tmp, "unpack", "--child-id", "mint-fix", "--force")
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertIn("unpacked mint-fix", forced.stdout)

    def test_spec_amend_warns_when_live_wave_has_packets(self) -> None:
        self._init_packed_dead()
        amended = run_of(self.tmp, "spec", "--amend", "dated extra ask")
        self.assertEqual(amended.returncode, 0, amended.stderr)
        self.assertIn("stales 1 packet(s) in wave 1", amended.stderr)
        self.assertIn("can no longer be re-spawned", amended.stderr)

    def test_spec_add_without_packets_is_quiet(self) -> None:
        r = run_of(self.tmp, "init", "--mission", "empty", "--phase", "build")
        self.assertEqual(r.returncode, 0, r.stderr)
        added = run_of(
            self.tmp, "spec", "--add", "REV-001", "--text", "no packets yet"
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        self.assertNotIn("stales", added.stderr)
        self.assertNotIn("can no longer be re-spawned", added.stderr)


class PatchRevStaleFlying(unittest.TestCase):
    """#253: of patch while a spawned child flies refuses; named next HOLD."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-patch-rev-stale-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _init_pack(self, *, spawn: bool) -> None:
        r = run_of(
            self.tmp, "init", "--mission", "patch while flying", "--phase", "build"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        added = run_of(
            self.tmp, "spec", "--add", "PCH-001", "--text", "first slice"
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "implement first",
            "--role",
            "implementer",
            "--child-id",
            "flyer",
            "--owns-requirement",
            "PCH-001",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        if spawn:
            dest = (
                self.tmp
                / ".orderfield"
                / "waves"
                / "001"
                / "spawns"
                / "flyer.json"
            )
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(
                json.dumps(
                    {"child_id": "flyer", "started_at": of.utc_now()},
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

    def test_patch_while_spawned_flying_refuses_and_names_hold(self) -> None:
        self._init_pack(spawn=True)
        before = load_json(self.tmp / ".orderfield" / "ORDER.json")["rev"]
        patched = run_of(
            self.tmp, "patch", "--constraints-add", "late constraint"
        )
        self.assertNotEqual(patched.returncode, 0, patched.stdout)
        err = patched.stderr
        self.assertIn(of.PacketRevStale.PATCH_REFUSE_KIND, err)
        self.assertIn("next: HOLD", err)
        self.assertIn("UNPACK --FORCE", err)
        self.assertIn("constraints before first pack", err.casefold())
        after = load_json(self.tmp / ".orderfield" / "ORDER.json")
        self.assertEqual(after["rev"], before)
        self.assertNotIn("late constraint", after.get("constraints") or [])
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("next\n  HOLD", resumed.stdout)
        self.assertNotIn("next\n  UNPACK --FORCE", resumed.stdout)

    def test_packed_only_patch_warns_and_lands(self) -> None:
        self._init_pack(spawn=False)
        patched = run_of(
            self.tmp, "patch", "--constraints-add", "packed leftover ok"
        )
        self.assertEqual(patched.returncode, 0, patched.stderr)
        self.assertIn("stales 1 packet(s) in wave 1", patched.stderr)
        order = load_json(self.tmp / ".orderfield" / "ORDER.json")
        self.assertIn("packed leftover ok", order.get("constraints") or [])

    def test_patch_notes_while_flying_does_not_refuse(self) -> None:
        self._init_pack(spawn=True)
        before = load_json(self.tmp / ".orderfield" / "ORDER.json")["rev"]
        packet = load_json(
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / "flyer.json"
        )
        self.assertTrue(packet.get("order_bind"))
        patched = run_of(self.tmp, "patch", "--notes", "leader note only")
        self.assertEqual(patched.returncode, 0, patched.stderr)
        after = load_json(self.tmp / ".orderfield" / "ORDER.json")
        self.assertEqual(after["rev"], before + 1)
        self.assertIn("leader note only", after.get("notes") or "")
        self.assertFalse(of.packet_is_stale(packet, after))
        self.assertEqual(packet["order_bind"], of.order_bind_digest(after))


class OrderLiveTamperRefuse(unittest.TestCase):
    """Live ORDER rewrite that disagrees with WAL CURRENT refuses loudly."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-order-tamper-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_silent_order_rewrite_refuses_patch(self) -> None:
        started = run_of(
            self.tmp, "init", "--mission", "original mission", "--phase", "build"
        )
        self.assertEqual(started.returncode, 0, started.stderr)
        live = self.tmp / ".orderfield" / "ORDER.json"
        data = json.loads(live.read_text(encoding="utf-8"))
        data["mission"] = "REWRITTEN BY CHILD"
        live.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        # Newer than WAL CURRENT so rematerialize would hide the rewrite.
        import os
        import time

        now = time.time() + 5
        os.utime(live, (now, now))
        patched = run_of(self.tmp, "patch", "--notes", "hello")
        self.assertNotEqual(patched.returncode, 0, patched.stdout)
        self.assertIn("ORDER.json disagrees with WAL CURRENT", patched.stderr)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("original mission", resumed.stdout)


class ResumeAfterProcessDeath(unittest.TestCase):
    """Spawn-host death leftovers: resume reconstructs wave 1. of eval --kernel."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-procdeath-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        of.ProcessDeathResume.setup(self.tmp)

    def test_resume_reconstructs_live_wave_and_refuses_reinit(self) -> None:
        death = of.ProcessDeathResume
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        out = resumed.stdout
        self.assertIn("wave          1", out)
        self.assertIn("auto_continue yes", out)
        self.assertIn("last_cmd      spawn", out)
        self.assertIn(f"  {death.CHILD}", out)
        self.assertIn("    residual    MISSING", out)
        self.assertIn("next\n  HOLD", out)
        self.assertIn(of.DeadStartedOnly.DETAIL, out)
        self.assertIn("--force-spawn", out)
        self.assertNotIn("signal        abandoned", out)
        self.assertNotIn("foreign field", out)
        self.assertNotIn("no ORDER", out)
        self.assertNotIn("next\n  PACK", out)
        refused = run_of(self.tmp, "init", "--mission", "re-init theater")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("field(s) exist", refused.stderr)
        order = load_json(self.tmp / ".orderfield" / "ORDER.json")
        self.assertEqual(order["mission"], death.MISSION)
        self.assertFalse(order.get("spec_closed"))
        self.assertTrue((self.tmp / death.packet_rel()).is_file())

    def test_crash_leftovers_do_not_win_or_vanish_on_resume(self) -> None:
        death = of.ProcessDeathResume
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertTrue(death.junk_wal_path(self.tmp).is_dir())
        meta = load_json(death.spawn_meta_path(self.tmp))
        self.assertEqual(meta.get("child_id"), death.CHILD)
        self.assertNotIn("outcome", meta)
        registry = load_json(death.registry_path(self.tmp))
        self.assertEqual(registry["items"][0]["pid"], death.DEAD_PID)
        session = load_json(committed_artifact(self.tmp / ".orderfield", "session.json"))
        self.assertEqual(session.get("last_cmd"), "spawn")
        self.assertEqual(session.get("in_flight"), [death.CHILD])


class PackedOnlyNotAlive(unittest.TestCase):
    """#132 / #274: pack without spawn is PACKED / not spawned, not flying."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-packed-only-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(
            self.tmp,
            "init",
            "--mission",
            "packed only is not alive",
            "--phase",
            "build",
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_inflight_signal_distinguishes_packed_from_spawned(self) -> None:
        packed = {"a": of.SpawnRecord.LABEL, "b": of.SpawnRecord.LABEL}
        self.assertTrue(of.InFlightSignal.packed_only(packed))
        self.assertFalse(of.InFlightSignal.speak_applies(packed))
        banner = of.InFlightSignal.banner(packed)
        self.assertIn("packed", banner)
        self.assertIn("not spawned", banner)
        self.assertIn(of.InFlightSignal.PACKED_CHROME, banner)
        self.assertNotIn(of.InFlightSignal.CHROME, banner)
        self.assertIn(
            of.InFlightSignal.count_banner(2, packed_only=True),
            banner,
        )
        spawned = {"a": "ALIVE"}
        self.assertFalse(of.InFlightSignal.packed_only(spawned))
        self.assertTrue(of.InFlightSignal.speak_applies(spawned))
        running = of.InFlightSignal.banner(spawned)
        self.assertIn("running", running)
        self.assertIn(of.InFlightSignal.CHROME, running)
        self.assertNotIn(of.InFlightSignal.PACKED_CHROME, running)
        mixed = {"a": of.SpawnRecord.LABEL, "b": "ALIVE"}
        self.assertFalse(of.InFlightSignal.packed_only(mixed))
        self.assertTrue(of.InFlightSignal.speak_applies(mixed))
        self.assertIn(of.InFlightSignal.CHROME, of.InFlightSignal.banner(mixed))

    def _pack(self, child_id: str, role: str = "implementer") -> None:
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            f"{child_id} slice never spawned",
            "--role",
            role,
            "--child-id",
            child_id,
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)

    def test_pack_without_spawn_is_not_spawned_or_alive(self) -> None:
        self._pack("explorer_a", "explorer")
        self._pack("implementer_b", "implementer")
        spawns = self.tmp / ".orderfield" / "waves" / "001" / "spawns"
        self.assertFalse(spawns.exists())
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("spawned     0 /", status.stdout)
        self.assertNotIn("spawned     2 /", status.stdout)
        self.assertIn("in_flight   2", status.stdout)
        self.assertIn("PACKED", status.stdout)
        self.assertIn("not spawned", status.stdout)
        self.assertIn(of.InFlightSignal.PACKED_CHROME, status.stdout)
        self.assertNotIn(of.InFlightSignal.CHROME, status.stdout)
        self.assertNotIn("ALIVE", status.stdout)
        self.assertIn("SPAWN", status.stdout)
        self.assertNotIn("HOLD — continue existing packets; do not repack", status.stdout)
        self.assertNotIn(of.InFlightSignal.SPEAK, status.stdout)
        machine = run_of(self.tmp, "status", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(doc["spawned"], 0)
        self.assertEqual(doc["in_flight"], 2)
        self.assertEqual(doc["next"], "spawn")
        self.assertIn("not spawned", doc["next_detail"])
        pulses = {row["child_id"]: row["pulse"] for row in doc["in_flight_detail"]}
        self.assertEqual(pulses["explorer_a"], "PACKED")
        self.assertEqual(pulses["implementer_b"], "PACKED")
        reasons = {
            row["child_id"]: row["parked_reason"] for row in doc["in_flight_detail"]
        }
        self.assertEqual(reasons["explorer_a"], "not_spawned")
        self.assertEqual(reasons["implementer_b"], "not_spawned")
        resume = run_of(self.tmp, "resume")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        self.assertIn("status        packed (not spawned)", resume.stdout)
        self.assertNotIn("status        in-flight", resume.stdout)
        self.assertIn("next\n  SPAWN", resume.stdout)
        self.assertIn("not spawned", resume.stdout)
        self.assertNotIn("next\n  HOLD", resume.stdout)
        self.assertNotIn(of.InFlightSignal.SPEAK, resume.stdout)
        pulse = run_of(self.tmp, "pulse")
        self.assertEqual(pulse.returncode, 0, pulse.stderr)
        self.assertIn("PACKED", pulse.stdout)
        self.assertIn("not spawned", pulse.stdout)
        self.assertIn(of.InFlightSignal.count_banner(2, packed_only=True), pulse.stdout)
        self.assertNotIn(of.InFlightSignal.count_banner(2), pulse.stdout)
        self.assertNotIn("-> ALIVE", pulse.stdout)
        self.assertIn("packed (no writes yet)", pulse.stdout)
        self.assertNotIn(of.InFlightSignal.CHROME, pulse.stdout)

    def test_spawn_record_restores_alive_and_hold(self) -> None:
        self._pack("worker")
        pkt_path = (
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / "worker.json"
        )
        pkt = load_json(pkt_path)
        self.assertEqual(of.child_pulse_verdict(self.tmp, pkt, time.time()), "PACKED")
        dest = (
            self.tmp / ".orderfield" / "waves" / "001" / "spawns" / "worker.json"
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps(
                {"child_id": "worker", "started_at": of.utc_now()},
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        self.assertEqual(of.child_pulse_verdict(self.tmp, pkt, time.time()), "ALIVE")
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("spawned     1 /", status.stdout)
        self.assertIn("ALIVE", status.stdout)
        self.assertNotIn("PACKED", status.stdout)
        self.assertIn("HOLD", status.stdout)
        self.assertIn(of.InFlightSignal.CHROME, status.stdout)
        self.assertNotIn(of.InFlightSignal.PACKED_CHROME, status.stdout)
        self.assertIn(of.InFlightSignal.SPEAK, status.stdout)
        machine = run_of(self.tmp, "status", "--json")
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(doc["spawned"], 1)
        self.assertEqual(doc["in_flight_detail"][0]["pulse"], "ALIVE")
        self.assertEqual(doc["in_flight_detail"][0]["parked_reason"], "awaiting_residual")
        self.assertEqual(doc["next"], "hold")
        resume = run_of(self.tmp, "resume")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        self.assertIn("status        in-flight", resume.stdout)
        self.assertNotIn("status        packed (not spawned)", resume.stdout)
        self.assertIn(of.InFlightSignal.CHROME, resume.stdout)
        self.assertNotIn("not spawned", resume.stdout)
        pulse = run_of(self.tmp, "pulse")
        self.assertEqual(pulse.returncode, 0, pulse.stderr)
        self.assertIn(of.InFlightSignal.count_banner(1), pulse.stdout)
        self.assertIn("-> ALIVE", pulse.stdout)
        self.assertIn("spawned (no writes yet)", pulse.stdout)
        self.assertNotIn("not spawned", pulse.stdout)
        self.assertNotIn(of.InFlightSignal.PACKED_CHROME, pulse.stdout)


class SpawnEndedWithoutResidual(unittest.TestCase):
    """#200: ended spawn without a valid residual is not ok / ALIVE."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-ended-residual-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(
            self.tmp,
            "init",
            "--mission",
            "ended spawn without residual",
            "--phase",
            "build",
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def _pack(self, child_id: str = "worker") -> dict:
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "write the residual the host hook blocked",
            "--role",
            "explorer",
            "--child-id",
            child_id,
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        return load_json(
            self.tmp / ".orderfield" / "waves" / "001" / "packets" / f"{child_id}.json"
        )

    def _plant_settled(
        self,
        child_id: str = "worker",
        *,
        outcome: str = "done_without_residual",
        pulse: str = "host Write denied residual",
    ) -> dict:
        pkt = self._pack(child_id)
        dest = (
            self.tmp / ".orderfield" / "waves" / "001" / "spawns" / f"{child_id}.json"
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps(
                {
                    "child_id": child_id,
                    "adapter": "cursor",
                    "started_at": of.utc_now(),
                    "ended_at": of.utc_now(),
                    "outcome": outcome,
                    "ok": False,
                    "exit": 0,
                    "residual_present": False,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / child_id
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text(pulse + "\n", encoding="utf-8")
        return pkt

    def test_outcome_for_classifies_exit_zero(self) -> None:
        self.assertEqual(of.SpawnRecord.outcome_for(0, True), ("ok", True))
        self.assertEqual(
            of.SpawnRecord.outcome_for(0, False),
            (of.SpawnRecord.ENDED_WITHOUT_RESIDUAL, False),
        )
        self.assertEqual(of.SpawnRecord.outcome_for(2, False), ("nonzero_exit", False))

    def test_host_write_name_matcher(self) -> None:
        self.assertTrue(of.HostWriteDenial.is_write("Write"))
        self.assertTrue(
            of.HostWriteDenial.is_write("Write(.orderfield/work/residuals/w.json)")
        )
        self.assertFalse(of.HostWriteDenial.is_write("rewrite"))
        self.assertFalse(of.HostWriteDenial.is_write("Bash"))

    def test_settled_missing_residual_is_not_alive(self) -> None:
        pkt = self._plant_settled()
        now = time.time()
        self.assertEqual(
            of.child_pulse_verdict(self.tmp, pkt, now),
            of.SpawnRecord.ENDED_WITHOUT_RESIDUAL,
        )
        self.assertFalse(of.SpawnRecord.unsettled(self.tmp, pkt))
        self.assertTrue(of.SpawnRecord.flying(self.tmp, pkt))
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn(of.SpawnRecord.ENDED_WITHOUT_RESIDUAL, status.stdout)
        self.assertNotIn("ALIVE", status.stdout)
        self.assertIn("in_flight   1", status.stdout)
        machine = run_of(self.tmp, "status", "--json")
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(
            doc["in_flight_detail"][0]["pulse"],
            of.SpawnRecord.ENDED_WITHOUT_RESIDUAL,
        )
        pulse = run_of(self.tmp, "pulse")
        self.assertEqual(pulse.returncode, 0, pulse.stderr)
        self.assertIn(of.SpawnRecord.ENDED_WITHOUT_RESIDUAL, pulse.stdout)
        self.assertNotIn("-> ALIVE", pulse.stdout)
        resume = run_of(self.tmp, "resume")
        self.assertIn(of.SpawnRecord.ENDED_WITHOUT_RESIDUAL, resume.stdout)
        self.assertNotIn("pulse=ALIVE", resume.stdout)

    def test_legacy_ok_without_residual_is_not_alive(self) -> None:
        pkt = self._plant_settled(outcome="ok")
        self.assertEqual(
            of.child_pulse_verdict(self.tmp, pkt, time.time()),
            of.SpawnRecord.ENDED_WITHOUT_RESIDUAL,
        )

    def test_open_spawn_may_still_be_alive(self) -> None:
        pkt = self._pack("live")
        dest = self.tmp / ".orderfield" / "waves" / "001" / "spawns" / "live.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps({"child_id": "live", "started_at": of.utc_now()}, indent=2)
            + "\n",
            encoding="utf-8",
        )
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "live"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text("still running\n", encoding="utf-8")
        self.assertEqual(of.child_pulse_verdict(self.tmp, pkt, time.time()), "ALIVE")

    def test_salvage_then_collect_clears_flight(self) -> None:
        self._plant_settled()
        write_bound_residual(self.tmp, "worker")
        collected = run_of(self.tmp, "collect")
        self.assertEqual(collected.returncode, 0, collected.stderr)
        status = run_of(self.tmp, "status")
        self.assertIn("in_flight   0", status.stdout)
        self.assertNotIn("ALIVE", status.stdout)


class SpawnPidLiveness(unittest.TestCase):
    """#213: spawn record stores pid; force-spawn refuses a live process."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-spawn-pid-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(
            self.tmp,
            "init",
            "--mission",
            "spawn pid liveness",
            "--phase",
            "build",
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def _pack(self, child_id: str = "worker", seconds: int = 600) -> dict:
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "record pid then refuse a live force-spawn",
            "--role",
            "explorer",
            "--child-id",
            child_id,
            "--seconds",
            str(seconds),
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        return load_json(
            self.tmp
            / ".orderfield"
            / "waves"
            / "001"
            / "packets"
            / f"{child_id}.json"
        )

    def _agent(self) -> Path:
        agent = self.tmp / "ok.sh"
        agent.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        agent.chmod(0o755)
        return agent

    def _spawn_meta(self, child_id: str, **extra: object) -> Path:
        dest = (
            self.tmp
            / ".orderfield"
            / "waves"
            / "001"
            / "spawns"
            / f"{child_id}.json"
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        data = {"child_id": child_id, "started_at": of.utc_now()}
        data.update(extra)
        dest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return dest

    def test_proc_alive_self_and_dead(self) -> None:
        self.assertTrue(of.SpawnRecord.proc_alive(os.getpid()))
        dead = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"]
        )
        pid = int(dead.pid)
        dead.kill()
        dead.wait(timeout=5)
        self.assertFalse(of.SpawnRecord.proc_alive(pid))
        self.assertFalse(of.SpawnRecord.proc_alive(1))

    def test_spawn_record_stores_pid(self) -> None:
        pkt = self._pack("pidchild")
        agent = self._agent()
        r = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/pidchild.json",
            extra_env={"OF_AGENT": str(agent)},
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        meta = of.SpawnRecord.load(self.tmp, pkt)
        self.assertIsNotNone(meta)
        assert meta is not None
        pid = of.SpawnRecord.pid_of(meta)
        self.assertIsNotNone(pid)
        assert pid is not None
        self.assertGreater(pid, 1)
        self.assertIn("started_at", meta)

    def test_force_spawn_refuses_live_pid(self) -> None:
        self._pack("live")
        path = self._spawn_meta("live", pid=os.getpid())
        r = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/live.json",
            "--force-spawn",
            extra_env={"OF_AGENT": str(self._agent())},
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"still has a live spawn pid={os.getpid()}", r.stderr)
        self.assertIn(str(path), r.stderr)
        self.assertIn("refuses while that process is running", r.stderr)
        self.assertNotIn("override a dead one", r.stderr)

    def test_force_spawn_allows_dead_pid(self) -> None:
        self._pack("gone")
        dead = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"]
        )
        pid = int(dead.pid)
        dead.kill()
        dead.wait(timeout=5)
        self._spawn_meta("gone", pid=pid)
        r = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/gone.json",
            "--force-spawn",
            extra_env={"OF_AGENT": str(self._agent())},
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        meta = load_json(
            self.tmp / ".orderfield" / "waves" / "001" / "spawns" / "gone.json"
        )
        self.assertIn(meta.get("outcome"), ("ok", "done_without_residual"))

    def test_resume_names_force_spawn_when_started_only_pid_gone(self) -> None:
        self._pack("gone")
        dead = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"]
        )
        pid = int(dead.pid)
        dead.kill()
        dead.wait(timeout=5)
        self._spawn_meta("gone", pid=pid)
        pkt = {
            "child_id": "gone",
            "wave": 1,
        }
        self.assertTrue(of.SpawnRecord.unsettled(self.tmp, pkt))
        self.assertIsNone(
            of.SpawnRecord.live_pid(of.SpawnRecord.load(self.tmp, pkt))
        )
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("next\n  HOLD", resumed.stdout)
        self.assertIn(of.DeadStartedOnly.DETAIL, resumed.stdout)
        self.assertIn("--force-spawn", resumed.stdout)
        self.assertNotIn("next\n  PACK", resumed.stdout)
        meta = load_json(
            self.tmp / ".orderfield" / "waves" / "001" / "spawns" / "gone.json"
        )
        self.assertNotIn("outcome", meta)
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn(of.DeadStartedOnly.DETAIL, status.stdout)
        self.assertIn("--force-spawn", status.stdout)
        machine = run_of(self.tmp, "status", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(doc["next"], "hold")
        self.assertEqual(doc["next_label"], of.DeadStartedOnly.LABEL)
        self.assertEqual(doc["next_detail"], of.DeadStartedOnly.DETAIL)

    def test_live_pid_hold_does_not_name_force_spawn(self) -> None:
        self._pack("live")
        self._spawn_meta("live", pid=os.getpid())
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("next\n  HOLD", resumed.stdout)
        self.assertIn("continue existing packets; do not repack", resumed.stdout)
        self.assertNotIn("--force-spawn", resumed.stdout)
        self.assertNotIn("SPAWN --FORCE", resumed.stdout)
        self.assertNotIn(of.LiveQuietStuck.DETAIL, resumed.stdout)
        forced = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/live.json",
            "--force-spawn",
            extra_env={"OF_AGENT": str(self._agent())},
        )
        self.assertNotEqual(forced.returncode, 0)
        self.assertIn("refuses while that process is running", forced.stderr)

    def test_force_spawn_allows_missing_pid_when_gone(self) -> None:
        self._pack("orphan")
        self._spawn_meta("orphan")
        blocked = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/orphan.json",
            extra_env={"OF_AGENT": str(self._agent())},
        )
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("already has a spawn in flight", blocked.stderr)
        self.assertIn("Wait for it.", blocked.stderr)
        self.assertNotIn("override a dead one", blocked.stderr)
        r = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/orphan.json",
            "--force-spawn",
            extra_env={"OF_AGENT": str(self._agent())},
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_over_budget_names_dead_vs_unbounded(self) -> None:
        packet = {"child_id": "worker", "budget": {"seconds": 60}}
        dead = {
            "child_id": "worker",
            "started_at": "2018-01-01T00:00:00Z",
        }
        row = of.SpawnRecord.over_budget(dead, packet)
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["kind"], of.SpawnRecord.DEAD_WITHOUT_METADATA)
        live = dict(dead)
        live["pid"] = os.getpid()
        row = of.SpawnRecord.over_budget(live, packet)
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["kind"], of.SpawnRecord.UNBOUNDED)
        settled = dict(dead)
        settled["outcome"] = "ok"
        settled["ended_at"] = of.utc_now()
        self.assertIsNone(of.SpawnRecord.over_budget(settled, packet))
        fresh = {
            "child_id": "worker",
            "started_at": of.utc_now(),
        }
        self.assertIsNone(of.SpawnRecord.over_budget(fresh, packet))

    def test_over_budget_idle_forever_within_budget(self) -> None:
        """#256: live + pulse-stale age is unbounded even inside budget."""
        packet = {"child_id": "hung", "budget": {"seconds": 7200}}
        live = {
            "child_id": "hung",
            "started_at": of.utc_now(),
            "pid": os.getpid(),
        }
        self.assertIsNone(of.SpawnRecord.over_budget(live, packet))
        row = of.SpawnRecord.over_budget(live, packet, age_s=31 * 60)
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["kind"], of.SpawnRecord.UNBOUNDED)
        dead = {"child_id": "hung", "started_at": of.utc_now()}
        self.assertIsNone(of.SpawnRecord.over_budget(dead, packet, age_s=31 * 60))

    def test_status_names_over_budget(self) -> None:
        self._pack("late", seconds=60)
        self._spawn_meta("late", started_at="2018-01-01T00:00:00Z")
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("over_budget=dead-without-metadata", status.stdout)
        machine = run_of(self.tmp, "status", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(
            doc["in_flight_detail"][0]["over_budget"],
            of.SpawnRecord.DEAD_WITHOUT_METADATA,
        )

    def test_resume_names_live_quiet_stuck(self) -> None:
        """#256: live pid + old activity + no residual names HITL HOLD."""
        self._pack("hung", seconds=7200)
        self._spawn_meta(
            "hung",
            pid=os.getpid(),
            started_at="2018-01-01T00:00:00Z",
        )
        pkt = {"child_id": "hung", "wave": 1}
        self.assertTrue(of.SpawnRecord.unsettled(self.tmp, pkt))
        self.assertIsNotNone(
            of.SpawnRecord.live_pid(of.SpawnRecord.load(self.tmp, pkt))
        )
        self.assertTrue(
            of.LiveQuietStuck.of(self.tmp, [load_json(
                self.tmp / ".orderfield" / "waves" / "001" / "packets" / "hung.json"
            )])
        )
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("next\n  HOLD", resumed.stdout)
        self.assertIn(of.LiveQuietStuck.DETAIL, resumed.stdout)
        self.assertNotIn("continue existing packets; do not repack", resumed.stdout)
        self.assertNotIn("next\n  PACK", resumed.stdout)
        self.assertNotIn("next\n  HANDOFF", resumed.stdout)
        pulse = run_of(self.tmp, "pulse")
        self.assertEqual(pulse.returncode, 0, pulse.stdout + pulse.stderr)
        self.assertIn("QUIET", pulse.stdout)
        self.assertNotIn("STALE", pulse.stdout)
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn(of.LiveQuietStuck.DETAIL, status.stdout)
        self.assertIn("over_budget=unbounded", status.stdout)
        machine = run_of(self.tmp, "status", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout.strip().splitlines()[0])
        self.assertEqual(doc["next"], "hold")
        self.assertEqual(doc["next_label"], of.LiveQuietStuck.LABEL)
        self.assertEqual(doc["next_detail"], of.LiveQuietStuck.DETAIL)
        self.assertEqual(
            doc["in_flight_detail"][0]["over_budget"],
            of.SpawnRecord.UNBOUNDED,
        )
        forced = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/hung.json",
            "--force-spawn",
            extra_env={"OF_AGENT": str(self._agent())},
        )
        self.assertNotEqual(forced.returncode, 0)
        self.assertIn("refuses while that process is running", forced.stderr)

    def test_live_quiet_stuck_does_not_kill(self) -> None:
        import inspect

        body = inspect.getsource(of.LiveQuietStuck)
        body += inspect.getsource(of.SpawnRecord.over_budget)
        self.assertNotIn("SIGKILL", body)
        self.assertNotIn("os.killpg", body)
        self.assertNotIn("terminate", body)
        self.assertIn("do not claim done", of.LiveQuietStuck.DETAIL)


SCOPE_RO_AGENT = r"""#!{python}
import hashlib, json, os, pathlib
root = pathlib.Path.cwd()
kid = os.environ["OF_CHILD"]
pkt = json.loads((root / ".orderfield/waves/001/packets" / (kid + ".json")).read_text())
touch = os.environ.get("FAKE_TOUCH", "")
if touch == "dirty":
    (root / "README.md").write_text("churned while explorer ran\n", encoding="utf-8")
elif touch == "new":
    (root / "new-product.txt").write_text("hijack\n", encoding="utf-8")
elif touch == "churn-untracked":
    (root / "wip.txt").write_text("churned untracked\n", encoding="utf-8")
elif touch == "churn-ignored":
    (root / "generated" / "out.txt").write_text("churned ignored\n", encoding="utf-8")
result = root / pkt["scratch_dir"] / "notes.md"
result.parent.mkdir(parents=True, exist_ok=True)
result.write_text("mapped " + kid + "\n", encoding="utf-8")
sha = hashlib.sha256(result.read_bytes()).hexdigest()
ev = "mapped scratch " + kid + "\nartifact_sha: " + sha
res = {k: pkt[k] for k in (
    "packet_id", "packet_hash", "order_id", "order_rev", "wave", "child_id", "role"
)}
res.update({
    "status": "done",
    "result_ref": str(result.relative_to(root)),
    "residual": {"wants_to_change": [], "evidence": ev, "proposed_patch": None},
    "metrics": {"uncertainty": 0.1, "divergence": 0.0, "tool_failures": 0, "novelty": False},
})
out = root / pkt["residual_path"]
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(res), encoding="utf-8")
"""


class ReadOnlyExplorerDirtyBaseline(unittest.TestCase):
    """SCL-007 #464: a pre-dirty worktree does not INVALID a read-only explorer."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-ro-dirty-"))
        self.aux = Path(tempfile.mkdtemp(prefix="of-ro-dirty-aux-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(shutil.rmtree, self.aux, True)
        (self.tmp / "README.md").write_text("base\n", encoding="utf-8")
        (self.tmp / ".gitignore").write_text("generated/\n*.log\n", encoding="utf-8")
        git = ["git", "-c", "user.email=a@b.invalid", "-c", "user.name=t",
               "-c", "commit.gpgsign=false"]
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
            subprocess.run(git + args, cwd=self.tmp, check=True, capture_output=True)
        self.git = git
        self.agent = self.aux / "agent.py"
        self.agent.write_text(
            SCOPE_RO_AGENT.replace("{python}", sys.executable), encoding="utf-8"
        )
        self.agent.chmod(0o755)
        init = run_of(self.tmp, "init", "--mission", "ro", "--phase", "build")
        self.assertEqual(init.returncode, 0, init.stderr)

    def _pack_and_spawn(
        self, touch: str, baseline: str = "tracked"
    ) -> subprocess.CompletedProcess[str]:
        if baseline == "tracked":
            (self.tmp / "README.md").write_text(
                "dirty before baseline\n", encoding="utf-8"
            )
        elif baseline == "untracked":
            (self.tmp / "wip.txt").write_text("untracked baseline\n", encoding="utf-8")
        elif baseline == "ignored":
            generated = self.tmp / "generated"
            generated.mkdir(exist_ok=True)
            (generated / "out.txt").write_text("ignored baseline\n", encoding="utf-8")
        packed = run_of(
            self.tmp, "pack", "--slice", "probe", "--role", "explorer",
            "--child-id", "e1",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        return run_of(
            self.tmp, "spawn", "--adapter", "generic",
            "--packet", ".orderfield/waves/001/packets/e1.json",
            extra_env={
                "OF_AGENT": str(self.agent),
                "OF_SPAWN_ENV": "FAKE_TOUCH",
                "FAKE_TOUCH": touch,
                "OF_SPAWN_REGISTRY": str(self.aux / "registry.json"),
            },
        )

    def test_unchanged_dirty_baseline_collects(self) -> None:
        spawned = self._pack_and_spawn("")
        self.assertEqual(spawned.returncode, 0, spawned.stdout + spawned.stderr)
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 0, collected.stdout + collected.stderr)
        self.assertIn("ok=1 invalid=0", collected.stdout)

    def test_dirty_baseline_path_churn_is_violation_even_read_only(self) -> None:
        spawned = self._pack_and_spawn("dirty")
        self.assertEqual(spawned.returncode, 0, spawned.stdout + spawned.stderr)
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 2, collected.stdout + collected.stderr)
        self.assertIn("rule=ScopeWrite", collected.stdout)
        self.assertIn("README.md", collected.stdout)

    def test_new_product_path_from_read_only_still_invalid(self) -> None:
        spawned = self._pack_and_spawn("new")
        self.assertEqual(spawned.returncode, 0, spawned.stdout + spawned.stderr)
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 2, collected.stdout + collected.stderr)
        self.assertIn("rule=ScopeWrite", collected.stdout)
        self.assertIn("new-product.txt", collected.stdout)

    def test_unchanged_untracked_baseline_collects(self) -> None:
        spawned = self._pack_and_spawn("", baseline="untracked")
        self.assertEqual(spawned.returncode, 0, spawned.stdout + spawned.stderr)
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 0, collected.stdout + collected.stderr)
        self.assertIn("ok=1 invalid=0", collected.stdout)

    def test_unchanged_ignored_generated_baseline_collects(self) -> None:
        spawned = self._pack_and_spawn("", baseline="ignored")
        self.assertEqual(spawned.returncode, 0, spawned.stdout + spawned.stderr)
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 0, collected.stdout + collected.stderr)
        self.assertIn("ok=1 invalid=0", collected.stdout)

    def test_untracked_baseline_churn_is_violation_even_read_only(self) -> None:
        spawned = self._pack_and_spawn("churn-untracked", baseline="untracked")
        self.assertEqual(spawned.returncode, 0, spawned.stdout + spawned.stderr)
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 2, collected.stdout + collected.stderr)
        self.assertIn("rule=ScopeWrite", collected.stdout)
        self.assertIn("wip.txt", collected.stdout)

    def test_ignored_generated_baseline_churn_is_violation_even_read_only(self) -> None:
        spawned = self._pack_and_spawn("churn-ignored", baseline="ignored")
        self.assertEqual(spawned.returncode, 0, spawned.stdout + spawned.stderr)
        collected = run_of(self.tmp, "collect", "--wave", "1")
        self.assertEqual(collected.returncode, 2, collected.stdout + collected.stderr)
        self.assertIn("rule=ScopeWrite", collected.stdout)
        self.assertIn("generated/out.txt", collected.stdout)


class SpawnDryRunPreservesRealRecord(unittest.TestCase):
    """Dogfood: spawn --dry-run never overwrites a real record or drops session_id."""

    def test_dry_run_keeps_settled_record_bytes(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-dry-record-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        init = run_of(tmp, "init", "--mission", "dry", "--phase", "build")
        self.assertEqual(init.returncode, 0, init.stderr)
        packed = run_of(
            tmp, "pack", "--slice", "probe", "--role", "explorer", "--child-id", "e1"
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        meta_path = tmp / ".orderfield/waves/001/spawns/e1.json"
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "child_id": "e1",
            "adapter": "claude",
            "started_at": "2026-01-01T00:00:00Z",
            "ended_at": "2026-01-01T00:01:00Z",
            "outcome": "ok",
            "ok": True,
            "exit": 0,
            "session_id": "ses_keep_me",
        }
        meta_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        before = meta_path.read_bytes()
        for dry in ("--dry-run",):
            preview = run_of(
                tmp, "spawn", "--adapter", "claude", "--packet",
                ".orderfield/waves/001/packets/e1.json", dry,
            )
            self.assertEqual(preview.returncode, 0, preview.stdout + preview.stderr)
            self.assertIn("dry-run argv:", preview.stdout)
        self.assertEqual(meta_path.read_bytes(), before)
        landed = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(landed.get("outcome"), "ok")
        self.assertEqual(landed.get("session_id"), "ses_keep_me")


if __name__ == "__main__":
    unittest.main()
