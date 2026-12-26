#!/usr/bin/env python3
"""Discovery replay: one red check is the order parameter."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import of  # noqa: E402
import of.replay  # noqa: E402
from tests._fixtures import (
    packet_path,
)


OF_PY = SCRIPTS / "of.py"
DONE = ROOT / "assets" / "fixtures" / "residual.done.json"


def run_of(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "OF_NO_UPDATE_CHECK": "1"}
    env.setdefault(
        "OF_LEARNINGS",
        str(Path(tempfile.gettempdir()) / "of-hermetic-learnings.json"),
    )
    return subprocess.run(
        [sys.executable, str(OF_PY), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=env,
    )




def land(
    root: Path,
    child_id: str,
    wave: int,
    *,
    status: str,
    evidence: str,
    external: bool = True,
    proposed_patch: dict | None = None,
    wants_to_change: list[str] | None = None,
) -> None:
    packet = json.loads(packet_path(root, child_id, wave).read_text(encoding="utf-8"))
    residual = json.loads(DONE.read_text(encoding="utf-8"))
    residual["status"] = status
    residual["role"] = packet.get("role") or "explorer"
    body = residual["residual"]
    body["wants_to_change"] = list(wants_to_change or [])
    body["proposed_patch"] = proposed_patch
    body["evidence"] = evidence
    for key in of.PACKET_IDENTITY_FIELDS:
        residual[key] = packet[key]
    if status == "done":
        result = root / ".orderfield" / "work" / "scratch" / child_id / "result.md"
        result.parent.mkdir(parents=True, exist_ok=True)
        result.write_text(
            f"done {' '.join(packet.get('owns_requirements') or [])}\n",
            encoding="utf-8",
        )
        residual["result_ref"] = result.relative_to(root).as_posix()
        of.CloseEvidence.stamp(
            residual,
            result,
            rollback=f"git checkout -- {residual['result_ref']}",
        )
        if external:
            # Green is leader-committed through the WAL, citing its proof.
            for rid in packet.get("owns_requirements") or []:
                green = run_of(
                    root, "spec", "--verified-contract", rid,
                    "--cite", residual["result_ref"], "--both-sides",
                )
                assert green.returncode == 0, green.stderr
    dest = root / str(packet["residual_path"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(residual, indent=2) + "\n", encoding="utf-8")


class ReplayChecks(unittest.TestCase):
    def test_check_file_follows_requirement_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            item = {"id": "APP-001", "status": "verified_contract",
                    "proof_cite": "proof.txt", "proof_sha": "a" * 64}
            with mock.patch("of.field.field_home", return_value=home):
                of.replay.DiscoveryReplay.sync_checks(home, [item])
                check = home / "checks" / "APP-001.json"
                self.assertEqual(json.loads(check.read_bytes()), {
                    "v": 1, "id": "APP-001", "pass": True,
                    "cite": "proof.txt", "sha256": "a" * 64,
                })
                item["status"] = "owned"
                of.replay.DiscoveryReplay.sync_checks(home, [item])
                self.assertFalse(check.exists())

    def test_escalate_regime_counts_even_when_reason_names_another_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wave = of.wave_dir(1, root)
            wave.mkdir(parents=True)
            (wave / "report.json").write_text(json.dumps({
                "regime": "escalate_up",
                "reason": "field residual: ['constraints', 'workspace']",
            }), encoding="utf-8")
            for rid in ("APP-001", "SCOPE-001", "APP-004"):
                self.assertTrue(
                    of.replay.DiscoveryReplay._escalated(root, rid, 1), rid
                )
            self.assertFalse(
                of.replay.DiscoveryReplay._escalated(root, "SCOPE-001", 2)
            )
            (wave / "report.json").write_text(json.dumps({
                "regime": "hold",
                "reason": "APP-004 stays red",
            }), encoding="utf-8")
            self.assertFalse(
                of.replay.DiscoveryReplay._escalated(root, "APP-004", 1)
            )


class ReplayPolicy(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-replay-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        init = run_of(
            self.tmp,
            "init",
            "--mission",
            "payments ledger",
            "--phase",
            "build",
        )
        self.assertEqual(init.returncode, 0, init.stderr)
        # Replay, not the review pack. Stored no skips the Large HOLD.
        skipped = run_of(self.tmp, "patch", "--evaluator-consent", "no")
        self.assertEqual(skipped.returncode, 0, skipped.stderr)

    def _pack(
        self,
        child_id: str,
        slice_text: str,
        *owns: str,
    ) -> None:
        args = [
            "pack",
            "--slice",
            slice_text,
            "--role",
            "explorer",
            "--child-id",
            child_id,
        ]
        for rid in owns:
            args.extend(["--owns-requirement", rid])
        packed = run_of(self.tmp, *args)
        self.assertEqual(packed.returncode, 0, packed.stderr)

    def _close_wave(
        self,
        child_id: str,
        wave: int,
        *,
        status: str,
        evidence: str,
        external: bool = True,
    ) -> None:
        land(
            self.tmp,
            child_id,
            wave,
            status=status,
            evidence=evidence,
            external=external,
        )
        collected = run_of(self.tmp, "collect", "--wave", str(wave))
        self.assertEqual(collected.returncode, 0, collected.stdout + collected.stderr)
        integrated = run_of(self.tmp, "integrate", "--wave", str(wave))
        self.assertEqual(integrated.returncode, 0, integrated.stdout + integrated.stderr)

    def test_one_wave_keeps_next_wave(self) -> None:
        self._pack("e1", "map the charge command")
        self._close_wave(
            "e1",
            1,
            status="done",
            evidence="scripts/cli.py 1 file changed",
        )
        self.assertIsNone(of.replay.DiscoveryReplay.decide(self.tmp))
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("NEXT-WAVE", resumed.stdout)
        self.assertNotIn("\n  OPEN\n", resumed.stdout)

    def test_red_requirement_stays_with_the_same_child(self) -> None:
        for rid, text in (
            ("CLI-001", "charge command prints the price table"),
            ("HEALTH-001", "GET /health returns 200"),
            ("IDEMP-001", "same idempotency key is not charged twice"),
        ):
            added = run_of(self.tmp, "spec", "--add", rid, "--text", text)
            self.assertEqual(added.returncode, 0, added.stderr)
        self._pack("e1", "map the charge command", "CLI-001")
        self._close_wave(
            "e1",
            1,
            status="done",
            evidence="scripts/cli.py 1 file changed",
        )
        advanced = run_of(self.tmp, "next-wave")
        self.assertEqual(advanced.returncode, 0, advanced.stderr)
        self._pack("e2", "probe the health route", "HEALTH-001")
        self._close_wave(
            "e2",
            2,
            status="blocked",
            evidence="scripts/health.py still missing the handler",
        )
        decision = of.replay.DiscoveryReplay.decide(self.tmp)
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision["label"], "CONTINUE")
        self.assertIn("--child-id e2", decision["detail"])
        self.assertIn("--owns-requirement HEALTH-001", decision["detail"])
        self.assertIn("do not open another", decision["detail"])
        self.assertNotIn("IDEMP-001", decision["detail"])
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("CONTINUE", resumed.stdout)
        self.assertNotIn("NEXT-WAVE", resumed.stdout)

    def test_second_red_escalates_without_opening(self) -> None:
        for rid, text in (
            ("HEALTH-001", "GET /health returns 200"),
            ("IDEMP-001", "same idempotency key is not charged twice"),
        ):
            added = run_of(self.tmp, "spec", "--add", rid, "--text", text)
            self.assertEqual(added.returncode, 0, added.stderr)
        self._pack("health", "probe /health", "HEALTH-001")
        self._close_wave(
            "health",
            1,
            status="blocked",
            evidence="scripts/health.py missing the handler",
        )
        advanced = run_of(self.tmp, "next-wave")
        self.assertEqual(advanced.returncode, 0, advanced.stderr)
        self._pack("health", "probe /health again", "HEALTH-001")
        self._close_wave(
            "health",
            2,
            status="blocked",
            evidence="scripts/health.py still missing the handler",
        )
        report = json.loads(
            (self.tmp / ".orderfield" / "waves" / "002" / "report.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(report["regime"], "escalate_up")
        self.assertIn("HEALTH-001", report["reason"])
        self.assertNotIn("IDEMP-001", report["reason"])
        decision = of.replay.DiscoveryReplay.decide(self.tmp)
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision["label"], "CONTINUE")
        self.assertIn("--owns-requirement HEALTH-001", decision["detail"])
        self.assertNotIn("IDEMP-001", decision["detail"])
        state = json.loads(
            (self.tmp / ".orderfield" / "state.json").read_text(encoding="utf-8")
        )
        self.assertTrue(state.get("spawn_blocked"))
        self.assertEqual(state.get("last_regime"), "escalate_up")
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("PATCH THEN NEXT-WAVE", resumed.stdout)
        self.assertNotIn("IDEMP-001", resumed.stdout)
        patched = run_of(
            self.tmp,
            "patch",
            "--constraints-add",
            "retry HEALTH-001 only; do not open another requirement",
        )
        self.assertEqual(patched.returncode, 0, patched.stderr)
        advanced = run_of(self.tmp, "next-wave")
        self.assertEqual(advanced.returncode, 0, advanced.stderr)
        retry = of.replay.DiscoveryReplay.decide(self.tmp)
        self.assertIsNotNone(retry)
        assert retry is not None
        self.assertEqual(retry["label"], "CONTINUE")
        self.assertIn("--child-id health", retry["detail"])
        self.assertIn("--owns-requirement HEALTH-001", retry["detail"])
        self.assertNotIn("IDEMP-001", retry["detail"])

    def test_field_residual_escalation_unblocks_after_patch_and_empty_wave(self) -> None:
        added = run_of(
            self.tmp,
            "spec",
            "--add",
            "SCOPE-001",
            "--text",
            "scope check stays red until fixed",
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        self._pack("scope", "cover the scope requirement", "SCOPE-001")
        self._close_wave(
            "scope",
            1,
            status="blocked",
            evidence="scope still red after wave 1",
        )
        advanced = run_of(self.tmp, "next-wave")
        self.assertEqual(advanced.returncode, 0, advanced.stderr)
        self._pack("scope", "cover the scope requirement again", "SCOPE-001")
        land(
            self.tmp,
            "scope",
            2,
            status="threshold",
            evidence="scope needs a field constraint",
            wants_to_change=["constraints"],
            proposed_patch={"constraints+": ["scope constraint for leader"]},
        )
        collected = run_of(self.tmp, "collect", "--wave", "2")
        self.assertEqual(collected.returncode, 0, collected.stdout + collected.stderr)
        integrated = run_of(self.tmp, "integrate", "--wave", "2")
        self.assertEqual(integrated.returncode, 0, integrated.stdout + integrated.stderr)
        report = json.loads(
            (
                self.tmp / ".orderfield" / "waves" / "002" / "report.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(report["regime"], "escalate_up")
        self.assertNotIn("SCOPE-001", report["reason"])
        decision = of.replay.DiscoveryReplay.decide(self.tmp)
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision["label"], "CONTINUE")
        self.assertIn("--owns-requirement SCOPE-001", decision["detail"])
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("PATCH THEN NEXT-WAVE", resumed.stdout)
        patched = run_of(
            self.tmp,
            "patch",
            "--constraints-add",
            "scope constraint for leader",
        )
        self.assertEqual(patched.returncode, 0, patched.stderr)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("next\n  NEXT-WAVE", resumed.stdout)
        advanced = run_of(self.tmp, "next-wave")
        self.assertEqual(advanced.returncode, 0, advanced.stderr)
        state = json.loads(
            (self.tmp / ".orderfield" / "state.json").read_text(encoding="utf-8")
        )
        self.assertEqual(state["wave"], 3)
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("CONTINUE", resumed.stdout)
        self.assertNotIn("ESCALATE", resumed.stdout)
        self.assertIn("--child-id scope", resumed.stdout)
        self.assertIn("--owns-requirement SCOPE-001", resumed.stdout)
        plan = json.loads(run_of(self.tmp, "resume", "--json").stdout)
        self.assertEqual(plan["label"], "CONTINUE")
        self.assertEqual(plan["action"], "pack")
        self.assertIn("SCOPE-001", plan["detail"])
        empty = run_of(self.tmp, "next-wave")
        self.assertEqual(empty.returncode, 0, empty.stderr)
        self.assertIn("wave=4", empty.stdout)

    def test_no_requirements_keeps_next_wave_after_a_drop(self) -> None:
        self._pack("e1", "map the charge command")
        self._close_wave(
            "e1",
            1,
            status="done",
            evidence="scripts/cli.py 1 file changed",
        )
        advanced = run_of(self.tmp, "next-wave")
        self.assertEqual(advanced.returncode, 0, advanced.stderr)
        self._pack("e2", "retry the same charge command")
        self._close_wave(
            "e2",
            2,
            status="blocked",
            evidence="scripts/cli.py still missing the timeout path",
        )
        self.assertIsNone(of.replay.DiscoveryReplay.decide(self.tmp))
        resumed = run_of(self.tmp, "resume")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("NEXT-WAVE", resumed.stdout)
        self.assertNotIn("STOP", resumed.stdout)

    def test_green_walk_names_every_requirement_then_stops(self) -> None:
        import shlex

        specs = (
            ("CLI-001", "pay charge prints a price line and a charge id"),
            ("IDEMP-001", "the same idempotency key is not charged twice"),
            ("HEALTH-001", "GET /health returns 200"),
            ("TIMEOUT-001", "a charge past 2s records nothing"),
            ("VERSION-001", "GET /version returns the build version"),
            ("WEBHOOK-001", "webhook POST verifies HMAC and rejects a replayed nonce"),
        )
        for rid, text in specs:
            added = run_of(self.tmp, "spec", "--add", rid, "--text", text)
            self.assertEqual(added.returncode, 0, added.stderr)
        opened: list[str] = []
        for _ in range(len(specs) + 1):
            decision = of.replay.DiscoveryReplay.decide(self.tmp)
            self.assertIsNotNone(decision)
            assert decision is not None
            if decision["label"] == "STOP":
                self.assertIn("of contrast", decision["detail"])
                self.assertIn("do not pack", decision["detail"])
                break
            self.assertEqual(decision["label"], "OPEN")
            if "of next-wave" in decision["detail"]:
                advanced = run_of(self.tmp, "next-wave")
                self.assertEqual(advanced.returncode, 0, advanced.stderr)
            args = shlex.split(decision["detail"].split("of pack", 1)[1])
            packed = run_of(self.tmp, "pack", *args)
            self.assertEqual(packed.returncode, 0, packed.stderr + decision["detail"])
            child = args[args.index("--child-id") + 1]
            rid = args[args.index("--owns-requirement") + 1]
            wave = json.loads(
                (self.tmp / ".orderfield" / "state.json").read_text(encoding="utf-8")
            )["wave"]
            self._close_wave(
                child,
                int(wave),
                status="done",
                evidence=f"src/{rid}.py 1 file changed",
            )
            opened.append(rid)
        self.assertEqual(
            opened,
            [
                "CLI-001",
                "IDEMP-001",
                "HEALTH-001",
                "TIMEOUT-001",
                "VERSION-001",
                "WEBHOOK-001",
            ],
        )
        done = of.replay.DiscoveryReplay.decide(self.tmp)
        self.assertIsNotNone(done)
        assert done is not None
        self.assertEqual(done["label"], "STOP")

    def test_cited_residual_does_not_clear_the_red(self) -> None:
        for rid, text in (
            ("CLI-001", "charge command prints the price table"),
            ("HEALTH-001", "GET /health returns 200"),
        ):
            added = run_of(self.tmp, "spec", "--add", rid, "--text", text)
            self.assertEqual(added.returncode, 0, added.stderr)
        self._pack("e1", "map the charge command", "CLI-001")
        self._close_wave(
            "e1",
            1,
            status="done",
            evidence="scripts/cli.py 1 file changed",
            external=False,
        )
        decision = of.replay.DiscoveryReplay.decide(self.tmp)
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision["label"], "CONTINUE")
        self.assertIn("--owns-requirement CLI-001", decision["detail"])
        self.assertNotIn("HEALTH-001", decision["detail"])

    def test_owned_prompt_omits_the_other_requirement(self) -> None:
        from of.pack import render_prompt

        added = run_of(
            self.tmp,
            "spec",
            "--add",
            "STORE-001",
            "--text",
            "append only store unique phrase zebra-store",
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        added = run_of(
            self.tmp,
            "spec",
            "--add",
            "CHARGE-001",
            "--text",
            "charge id unique phrase quartz-charge",
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        self._pack("store", "build the store", "STORE-001")
        packet = json.loads(
            packet_path(self.tmp, "store", 1).read_text(encoding="utf-8")
        )
        text = render_prompt(packet, root=self.tmp)
        self.assertIn("zebra-store", text)
        self.assertNotIn("quartz-charge", text)
        self.assertNotIn("Read this file in full", text)


    def test_superseded_requirement_does_not_stay_red(self) -> None:
        for rid, text in (
            ("CLI-001", "charge command prints the price table"),
            ("HEALTH-001", "GET /health returns 200"),
        ):
            added = run_of(self.tmp, "spec", "--add", rid, "--text", text)
            self.assertEqual(added.returncode, 0, added.stderr)
        self._pack("e1", "probe health", "HEALTH-001")
        self._close_wave(
            "e1", 1, status="blocked", evidence="scripts/health.py missing route",
        )
        before = of.replay.DiscoveryReplay.decide(self.tmp)
        self.assertIsNotNone(before)
        assert before is not None
        self.assertEqual(before["label"], "CONTINUE")
        self.assertIn("HEALTH-001", before["detail"])
        superseded = run_of(self.tmp, "spec", "--supersede", "HEALTH-001")
        self.assertEqual(superseded.returncode, 0, superseded.stderr)
        after = of.replay.DiscoveryReplay.decide(self.tmp)
        self.assertIsNotNone(after)
        assert after is not None
        self.assertEqual(after["label"], "OPEN")
        self.assertIn("CLI-001", after["detail"])
        self.assertNotIn("HEALTH-001", after["detail"])
        self.assertIsNone(of.replay.DiscoveryReplay.unstable(self.tmp))

    def test_non_binding_requirement_does_not_stay_red(self) -> None:
        added = run_of(
            self.tmp, "spec", "--add", "ADVIS-001", "--text",
            "advisory check returns a note", "--non-binding",
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        added = run_of(
            self.tmp, "spec", "--add", "CLI-001", "--text",
            "charge command prints the price table",
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        self._pack("e1", "advisory probe", "ADVIS-001")
        self._close_wave(
            "e1", 1, status="blocked", evidence="advisory probe needs follow-up",
        )
        decision = of.replay.DiscoveryReplay.decide(self.tmp)
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision["label"], "OPEN")
        self.assertIn("CLI-001", decision["detail"])
        self.assertNotIn("ADVIS-001", decision["detail"])
        self.assertIsNone(of.replay.DiscoveryReplay.unstable(self.tmp))


if __name__ == "__main__":
    unittest.main()
