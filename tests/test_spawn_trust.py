#!/usr/bin/env python3
"""Spawn trust, environment allowlist, spawn finalization, sibling-field pack.

Covers SEC-001 (OF_TRUST authoritative per adapter), SEC-002 (env allowlist),
ERR-002 (spawns/<child>.json finalized on every outcome), FLD-001 (pack writes
the packet at the physical field home so handoff/spawn/collect round-trip).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import of  # noqa: E402
import of_adapters  # noqa: E402
sys.path.insert(0, str(ROOT / "tests"))
from _harness import write_stub  # noqa: E402

OF_PY = SCRIPTS / "of.py"
DONE = ROOT / "assets" / "fixtures" / "residual.done.json"

ESCALATION_TOKENS = (
    "--dangerously-skip-permissions",
    "--dangerously-bypass-approvals-and-sandbox",
    "--always-approve",
    "--force",
    "--auto",
    "--yolo",
    "-y",
    "--full-auto",
)
NON_YOLO = ("conservative", "plan", "auto-edit", "auto")
NATIVE_ADAPTERS = [a for a in of_adapters.ADAPTER_ORDER if a != "generic"]
SPAWN_ENV_KEYS = (
    "OF_TRUST",
    "OF_ADAPTER",
    "OF_AGENT",
    "OF_SPAWN_ENV",
    "OF_SPAWN_MCP",
    "OF_FIELD",
    "OF_JSON",
    "OPENCODE_CONFIG_CONTENT",
)


def run_of(
    cwd: Path,
    *args: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    # hermetic: no update check, temp learnings, no inherited trust/adapter state
    env = {**os.environ, "OF_NO_UPDATE_CHECK": "1"}
    env.setdefault(
        "OF_LEARNINGS",
        str(Path(tempfile.gettempdir()) / "of-hermetic-learnings.json"),
    )
    for key in SPAWN_ENV_KEYS:
        env.pop(key, None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(OF_PY), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=env,
    )


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def opencode_effect(rules: list[dict], action: str, resource: str) -> str:
    """Mirror opencode v2 last-match-wins wildcard permission resolution."""
    for rule in reversed(rules):
        if rule.get("action") != action:
            continue
        pat = str(rule.get("resource") or "").replace("\\", "/")
        pat = re.sub(r"([.+^${}()|\[\]\\])", r"\\\1", pat)
        pat = pat.replace("*", ".*").replace("?", ".")
        if pat.endswith(" .*"):
            pat = pat[:-3] + "( .*)?"
        if re.fullmatch(pat, resource.replace("\\", "/"), re.S):
            return str(rule.get("effect"))
    return "ask"


def dry_run_preview(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout.split("dry-run argv:", 1)[1].strip().splitlines()[0]


def write_script(path: Path, body: str) -> None:
    path.write_text(textwrap.dedent(body), encoding="utf-8")


class TrustMatrixInProcess(unittest.TestCase):
    """build_spawn_argv: adapter x OF_TRUST profile (SEC-001)."""

    def setUp(self) -> None:
        self._trust = os.environ.pop("OF_TRUST", None)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        if self._trust is None:
            os.environ.pop("OF_TRUST", None)
        else:
            os.environ["OF_TRUST"] = self._trust

    def argv(self, adapter: str) -> list[str]:
        return of_adapters.build_spawn_argv(
            adapter, "PROMPT", {"child_id": "c1"}, Path("/tmp/of-r.json"), dry_run=True
        )

    def test_write_floor_is_default_and_emits_no_escalation(self) -> None:
        os.environ.pop("OF_TRUST", None)
        self.assertEqual(of_adapters.DEFAULT_TRUST_PROFILE, "auto-edit")
        for adapter in NATIVE_ADAPTERS:
            with self.subTest(adapter=adapter):
                argv = self.argv(adapter)
                for tok in ESCALATION_TOKENS:
                    self.assertNotIn(tok, argv, (adapter, argv))
                self.assertIn("PROMPT", argv)
        claude = self.argv("claude")
        self.assertEqual(claude[claude.index("--permission-mode") + 1], "acceptEdits")
        codex = self.argv("codex")
        self.assertIn("--approve-for-me", codex)
        agy = self.argv("agy")
        self.assertEqual(agy[agy.index("--mode") + 1], "accept-edits")
        qwen = self.argv("qwen")
        self.assertEqual(qwen[qwen.index("--approval-mode") + 1], "auto-edit")

    def test_non_yolo_profiles_never_bypass(self) -> None:
        for profile in NON_YOLO:
            os.environ["OF_TRUST"] = profile
            for adapter in NATIVE_ADAPTERS:
                with self.subTest(adapter=adapter, profile=profile):
                    argv = self.argv(adapter)
                    for tok in ESCALATION_TOKENS:
                        self.assertNotIn(tok, argv, (adapter, profile, argv))
                    if "--approval-mode" in argv:
                        self.assertNotEqual(argv[argv.index("--approval-mode") + 1], "yolo")

    def test_yolo_emits_the_escalated_flags(self) -> None:
        os.environ["OF_TRUST"] = "yolo"
        for adapter in NATIVE_ADAPTERS:
            with self.subTest(adapter=adapter):
                argv = self.argv(adapter)
                for flag in of_adapters.YOLO_FLAGS[adapter]:
                    self.assertIn(flag, argv, (adapter, argv))
        self.assertIn("--dangerously-skip-permissions", self.argv("claude"))
        self.assertIn("--dangerously-bypass-approvals-and-sandbox", self.argv("codex"))
        self.assertIn("--force", self.argv("cursor"))
        self.assertIn("--auto", self.argv("opencode"))
        self.assertIn("--always-approve", self.argv("grok"))
        agy = self.argv("agy")
        self.assertIn("--dangerously-skip-permissions", agy)
        self.assertLess(agy.index("--dangerously-skip-permissions"), agy.index("-p"))
        qwen = self.argv("qwen")
        self.assertEqual(qwen[qwen.index("--approval-mode") + 1], "yolo")

    def test_orca_has_no_trust_surface(self) -> None:
        for profile in ("conservative", "yolo"):
            os.environ["OF_TRUST"] = profile
            argv = self.argv("orca")
            self.assertEqual(argv[1:3], ["orchestration", "task-create"])
            for tok in ESCALATION_TOKENS:
                self.assertNotIn(tok, argv)

    def test_auto_edit_maps_to_closest_non_bypass_mode(self) -> None:
        os.environ["OF_TRUST"] = "auto-edit"
        claude = self.argv("claude")
        self.assertEqual(claude[claude.index("--permission-mode") + 1], "acceptEdits")
        codex = self.argv("codex")
        self.assertIn("--approve-for-me", codex)
        agy = self.argv("agy")
        self.assertEqual(agy[agy.index("--mode") + 1], "accept-edits")
        qwen = self.argv("qwen")
        self.assertEqual(qwen[qwen.index("--approval-mode") + 1], "auto-edit")
        # no non-bypass mode known: behave as conservative
        for adapter in ("cursor", "opencode"):
            self.assertEqual(self.argv(adapter), self._conservative(adapter))
        grok = self.argv("grok")
        self.assertEqual(grok[grok.index("--permission-mode") + 1], "acceptEdits")

    def test_codex_write_floor_routes_approvals_automatically(self) -> None:
        os.environ["OF_TRUST"] = "auto"
        codex = self.argv("codex")
        # codex 0.180 exits 2 when --sandbox stands beside --approve-for-me.
        self.assertNotIn("--sandbox", codex)
        self.assertIn("--approve-for-me", codex)
        self.assertEqual(
            of_adapters.trust_flags("codex", "auto-edit"),
            ["--approve-for-me"],
        )
        self.assertEqual(
            of_adapters.trust_flags("codex", "plan"), ["--sandbox", "read-only"]
        )

    def test_agy_conservative_omits_unrecognized_mode_and_isolates_server(self) -> None:
        os.environ["OF_TRUST"] = "conservative"
        self.assertEqual(of_adapters.trust_flags("agy", "conservative"), [])
        agy = self.argv("agy")
        self.assertNotIn("--mode", agy)
        self.assertNotIn("--mode default", " ".join(agy))
        self.assertIn("--no-server", agy)
        self.assertLess(agy.index("--no-server"), agy.index("-p"))
        os.environ["OF_TRUST"] = "auto-edit"
        agy = self.argv("agy")
        self.assertEqual(agy[agy.index("--mode") + 1], "accept-edits")
        self.assertIn("--no-server", agy)

    def _conservative(self, adapter: str) -> list[str]:
        saved = os.environ.get("OF_TRUST")
        os.environ["OF_TRUST"] = "conservative"
        try:
            return self.argv(adapter)
        finally:
            os.environ["OF_TRUST"] = saved or ""

    def test_plan_maps_to_plan_modes(self) -> None:
        os.environ["OF_TRUST"] = "plan"
        claude = self.argv("claude")
        self.assertEqual(claude[claude.index("--permission-mode") + 1], "plan")
        codex = self.argv("codex")
        self.assertEqual(codex[codex.index("--sandbox") + 1], "read-only")
        qwen = self.argv("qwen")
        self.assertEqual(qwen[qwen.index("--approval-mode") + 1], "plan")
        cursor = self.argv("cursor")
        self.assertEqual(cursor[cursor.index("--mode") + 1], "plan")
        agy = self.argv("agy")
        self.assertEqual(agy[agy.index("--mode") + 1], "plan")
        grok = self.argv("grok")
        self.assertEqual(grok[grok.index("--sandbox") + 1], "read-only")
        self.assertEqual(grok[grok.index("--permission-mode") + 1], "plan")

    def test_aliases(self) -> None:
        os.environ["OF_TRUST"] = "escalated"
        self.assertIn("--always-approve", self.argv("grok"))
        for alias in ("", "default"):
            os.environ["OF_TRUST"] = alias
            self.assertNotIn("--always-approve", self.argv("grok"))
            self.assertTrue(of_adapters.WriteFloor.wants())
        os.environ["OF_TRUST"] = "  Conservative "
        self.assertEqual(of_adapters.resolve_trust_profile(), "conservative")
        self.assertFalse(of_adapters.WriteFloor.wants())

    def test_unknown_profile_dies_for_every_adapter(self) -> None:
        os.environ["OF_TRUST"] = "skynet"
        for adapter in NATIVE_ADAPTERS:
            with self.subTest(adapter=adapter), contextlib.redirect_stderr(
                io.StringIO()
            ) as err, self.assertRaises(SystemExit):
                self.argv(adapter)
            self.assertIn("OF_TRUST", err.getvalue())

    def test_yolo_flag_table_is_the_trust_decision(self) -> None:
        # every escalated flag emitted anywhere must be declared in YOLO_FLAGS
        os.environ["OF_TRUST"] = "yolo"
        for adapter in NATIVE_ADAPTERS:
            argv = self.argv(adapter)
            found = [t for t in argv if t in ESCALATION_TOKENS]
            self.assertTrue(
                set(found) <= set(of_adapters.YOLO_FLAGS[adapter]), (adapter, found)
            )


class TrustNativeFlags(unittest.TestCase):
    """OF_TRUST plan maps documented native flags; honesty fallthrough stays."""

    def setUp(self) -> None:
        self._trust = os.environ.pop("OF_TRUST", None)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        if self._trust is None:
            os.environ.pop("OF_TRUST", None)
        else:
            os.environ["OF_TRUST"] = self._trust

    def test_plan_emits_documented_native_flags_only(self) -> None:
        os.environ["OF_TRUST"] = "plan"
        self.assertEqual(
            of_adapters.trust_flags("cursor", "plan"), ["--mode", "plan"]
        )
        self.assertEqual(of_adapters.trust_flags("agy", "plan"), ["--mode", "plan"])
        self.assertEqual(
            of_adapters.trust_flags("grok", "plan"),
            ["--sandbox", "read-only", "--permission-mode", "plan"],
        )
        for tok in ESCALATION_TOKENS:
            self.assertNotIn(tok, of_adapters.trust_flags("cursor", "plan"))
            self.assertNotIn(tok, of_adapters.trust_flags("agy", "plan"))
            self.assertNotIn(tok, of_adapters.trust_flags("grok", "plan"))

    def test_honest_fallthrough_stays_conservative(self) -> None:
        self.assertEqual(
            of_adapters.trust_flags("claude", "auto"),
            ["--permission-mode", "acceptEdits"],
        )
        self.assertNotEqual(
            of_adapters.trust_flags("claude", "auto"),
            ["--permission-mode", "auto"],
        )
        for adapter in ("cursor", "opencode"):
            self.assertEqual(
                of_adapters.trust_flags(adapter, "auto-edit"),
                of_adapters.trust_flags(adapter, "conservative"),
            )
            self.assertEqual(
                of_adapters.trust_flags(adapter, "auto"),
                of_adapters.trust_flags(adapter, "conservative"),
            )
        self.assertEqual(
            of_adapters.trust_flags("grok", "conservative"),
            ["--permission-mode", "default"],
        )
        self.assertEqual(
            of_adapters.trust_flags("grok", "auto-edit"),
            ["--permission-mode", "acceptEdits"],
        )
        self.assertEqual(
            of_adapters.trust_flags("grok", "auto"),
            ["--permission-mode", "auto"],
        )
        self.assertEqual(
            of_adapters.trust_flags("qwen", "auto"),
            ["--approval-mode", "auto-edit"],
        )
        self.assertEqual(of_adapters.trust_flags("orca", "plan"), [])
        self.assertEqual(of_adapters.trust_flags("generic", "plan"), [])

    def test_skill_and_table_name_the_new_plan_flags(self) -> None:
        skill = (ROOT / "references" / "kernel-1x.md").read_text(encoding="utf-8")
        table = (ROOT / "references" / "adapters.md").read_text(encoding="utf-8")
        for text in (skill, table):
            self.assertIn("--mode plan", text)
            self.assertIn("--sandbox read-only", text)
        self.assertIn("`--mode plan`", table)
        self.assertIn("| `plan` |", table)
        self.assertIn("account/model", table)
        self.assertNotIn("Cursor has no intermediate mode", table)


class WriteFloorMatrix(unittest.TestCase):
    """#294: every adapter gets write-floor argv or an honest WARN/refuse."""

    def setUp(self) -> None:
        self._trust = os.environ.pop("OF_TRUST", None)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        if self._trust is None:
            os.environ.pop("OF_TRUST", None)
        else:
            os.environ["OF_TRUST"] = self._trust

    def argv(self, adapter: str) -> list[str]:
        return of_adapters.build_spawn_argv(
            adapter, "PROMPT", {"child_id": "c1"}, Path("/tmp/of-r.json"), dry_run=True
        )

    def test_capable_rows_apply_write_floor_by_default(self) -> None:
        os.environ.pop("OF_TRUST", None)
        for adapter, flag, value in (
            ("claude", "--permission-mode", "acceptEdits"),
            ("codex", "exec", "--approve-for-me"),
            ("agy", "--mode", "accept-edits"),
            ("grok", "--permission-mode", "acceptEdits"),
            ("qwen", "--approval-mode", "auto-edit"),
        ):
            with self.subTest(adapter=adapter):
                self.assertTrue(of_adapters.WriteFloor.capable(adapter))
                self.assertTrue(of_adapters.WriteFloor.applied(adapter))
                argv = self.argv(adapter)
                self.assertEqual(argv[argv.index(flag) + 1], value)
                for tok in ESCALATION_TOKENS:
                    self.assertNotIn(tok, argv)
                self.assertIsNone(of_adapters.WriteFloor.speak_line(adapter))

    def test_conservative_opt_out_drops_write_floor(self) -> None:
        os.environ["OF_TRUST"] = "conservative"
        for adapter in ("claude", "codex", "agy", "grok"):
            with self.subTest(adapter=adapter):
                self.assertFalse(of_adapters.WriteFloor.applied(adapter))
                argv = self.argv(adapter)
                self.assertNotIn("acceptEdits", argv)
                self.assertNotIn("workspace-write", argv)
                self.assertNotIn("accept-edits", argv)
                for tok in ESCALATION_TOKENS:
                    self.assertNotIn(tok, argv)
        self.assertEqual(
            of_adapters.trust_flags("grok", "conservative"),
            ["--permission-mode", "default"],
        )
        qwen = self.argv("qwen")
        self.assertEqual(qwen[qwen.index("--approval-mode") + 1], "default")

    def test_unsupported_rows_warn_and_invent_no_flags(self) -> None:
        os.environ.pop("OF_TRUST", None)
        for adapter in ("cursor", "opencode", "orca", "generic"):
            with self.subTest(adapter=adapter):
                self.assertFalse(of_adapters.WriteFloor.capable(adapter))
                self.assertFalse(of_adapters.WriteFloor.applied(adapter))
                line = of_adapters.WriteFloor.speak_line(adapter)
                self.assertIsNotNone(line)
                assert line is not None
                self.assertIn("write-floor unsupported", line)
                self.assertIn(adapter, line)
                nxt = of_adapters.WriteFloor.next_action(adapter)
                self.assertIsNotNone(nxt)
                argv = self.argv(adapter)
                for tok in ESCALATION_TOKENS:
                    self.assertNotIn(tok, argv)
        orca = self.argv("orca")
        self.assertEqual(orca[1:3], ["orchestration", "task-create"])
        self.assertNotIn("--permission", orca)
        self.assertIn("task-create", str(of_adapters.WriteFloor.next_action("orca")))
        self.assertIn("Host", str(of_adapters.WriteFloor.next_action("orca")))
        self.assertNotIn("--permission", self.argv("orca"))
        self.assertIn("OF_AGENT", str(of_adapters.WriteFloor.next_action("generic")))
        self.assertIn("host Write", str(of_adapters.WriteFloor.next_action("cursor")))

    def test_yolo_stays_operator_action_not_write_floor(self) -> None:
        os.environ["OF_TRUST"] = "yolo"
        self.assertFalse(of_adapters.WriteFloor.wants())
        for adapter in NATIVE_ADAPTERS:
            self.assertFalse(of_adapters.WriteFloor.applied(adapter))
            self.assertIsNone(of_adapters.WriteFloor.speak_line(adapter))
        self.assertEqual(of_adapters.OperatorAction.actions("yolo", "allowlist"), ["yolo"])

    def test_plan_is_not_write_floor(self) -> None:
        os.environ["OF_TRUST"] = "plan"
        self.assertFalse(of_adapters.WriteFloor.wants())
        self.assertIsNone(of_adapters.WriteFloor.speak_line("cursor"))
        self.assertEqual(of_adapters.trust_flags("codex"), ["--sandbox", "read-only"])

    def test_host_advisory_is_read_only(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-host-allow-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertIsNone(of_adapters.WriteFloor.host_advisory("claude", tmp))
        self.assertIsNone(of_adapters.WriteFloor.host_advisory("codex", tmp))
        settings = tmp / ".claude" / "settings.local.json"
        settings.parent.mkdir()
        settings.write_text(
            json.dumps(
                {
                    "permissions": {
                        "deny": ["Write(.orderfield/**)", "Bash(*)"],
                    }
                }
            ),
            encoding="utf-8",
        )
        before = settings.read_text(encoding="utf-8")
        line = of_adapters.WriteFloor.host_advisory("claude", tmp)
        self.assertIsNotNone(line)
        assert line is not None
        self.assertIn("settings.local.json", line)
        self.assertIn(".orderfield", line)
        self.assertIn("advisory only", line)
        self.assertEqual(settings.read_text(encoding="utf-8"), before)
        self.assertIsNone(of_adapters.WriteFloor.host_advisory("agy", tmp))
        quiet = tmp / "quiet"
        quiet.mkdir()
        (quiet / ".claude").mkdir()
        (quiet / ".claude" / "settings.local.json").write_text(
            json.dumps({"permissions": {"deny": ["Read(.env)"]}}),
            encoding="utf-8",
        )
        self.assertIsNone(of_adapters.WriteFloor.host_advisory("claude", quiet))

    def test_doctor_lines_name_the_matrix(self) -> None:
        lines = of_adapters.WriteFloor.doctor_lines()
        blob = "\n".join(lines)
        self.assertIn("auto-edit default", blob)
        self.assertIn("claude", blob)
        self.assertIn("codex", blob)
        self.assertIn("agy", blob)
        self.assertIn("qwen", blob)
        self.assertIn("OF_TRUST=conservative", blob)
        self.assertIn("cursor", blob)
        self.assertIn("settings.local.json", blob)
        self.assertIn("never edit", blob)

    def test_apply_meta_records_effective_trust(self) -> None:
        os.environ.pop("OF_TRUST", None)
        meta: dict = {"trust": "auto-edit"}
        self.assertTrue(of_adapters.WriteFloor.apply_meta(meta, "claude"))
        self.assertTrue(meta["write_floor"])
        self.assertNotIn("write_floor_next", meta)
        grok: dict = {"trust": "auto-edit"}
        self.assertTrue(of_adapters.WriteFloor.apply_meta(grok, "grok"))
        self.assertTrue(grok["write_floor"])
        self.assertNotIn("write_floor_next", grok)
        cursor: dict = {"trust": "auto-edit"}
        self.assertFalse(of_adapters.WriteFloor.apply_meta(cursor, "cursor"))
        self.assertFalse(cursor["write_floor"])
        self.assertIn("write_floor_next", cursor)
        opt: dict = {"trust": "conservative"}
        self.assertFalse(of_adapters.WriteFloor.apply_meta(opt, "claude"))
        self.assertFalse(opt["write_floor"])


class TrustMatrixCli(unittest.TestCase):
    """of spawn --dry-run argv preview is the observable contract (SEC-001)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="of-trust-cli-"))
        init = run_of(cls.tmp, "init", "--mission", "m", "--phase", "explore")
        assert init.returncode == 0, init.stderr
        # one packet, every adapter: dry-run re-spawns of a packed child do not
        # consume max_children.
        pack = run_of(
            cls.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "t1"
        )
        assert pack.returncode == 0, pack.stderr
        cls.packet = pack.stdout.splitlines()[0].strip()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def spawn(self, adapter: str, profile: str | None) -> subprocess.CompletedProcess[str]:
        extra = {"OF_TRUST": profile} if profile is not None else None
        return run_of(
            self.tmp,
            "spawn",
            "--adapter",
            adapter,
            "--packet",
            self.packet,
            "--dry-run",
            extra_env=extra,
        )

    def test_default_and_conservative_previews_have_no_escalation(self) -> None:
        for adapter in NATIVE_ADAPTERS:
            for profile in (None, "conservative"):
                with self.subTest(adapter=adapter, profile=profile):
                    proc = self.spawn(adapter, profile)
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    preview = dry_run_preview(proc)
                    # qwen write-floor `--approval-mode auto-edit` redacts as
                    # <approval>; conservative `--approval-mode default` does not.
                    if adapter == "qwen" and profile is None:
                        self.assertIn("<approval>", preview)
                    else:
                        self.assertNotIn("<approval>", preview)
                    for tok in ESCALATION_TOKENS:
                        self.assertNotIn(f" {tok} ", f" {preview} ")

    def test_yolo_preview_shows_redacted_escalation(self) -> None:
        for adapter in NATIVE_ADAPTERS:
            if not of_adapters.YOLO_FLAGS[adapter]:
                continue
            with self.subTest(adapter=adapter):
                proc = self.spawn(adapter, "yolo")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                preview = dry_run_preview(proc)
                # redact_argv shows <approval> for known approval flags; the
                # rest of the yolo table must at least be visible verbatim.
                visible = "<approval>" in preview or any(
                    f" {flag} " in f" {preview} " for flag in of_adapters.YOLO_FLAGS[adapter]
                )
                self.assertTrue(visible, (adapter, preview))

    def test_unknown_profile_exits_nonzero(self) -> None:
        proc = self.spawn("claude", "skynet")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("OF_TRUST", proc.stderr)

    def test_spawn_meta_records_trust_and_env_mode(self) -> None:
        proc = self.spawn("grok", "conservative")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        meta = load_json(self.tmp / ".orderfield/waves/001/spawns/t1.json")
        self.assertEqual(meta["trust"], "conservative")
        self.assertEqual(meta["env_mode"], "allowlist")
        self.assertEqual(meta["mcp_mode"], "isolate")
        self.assertEqual(meta["outcome"], "dry_run")
        self.assertIn("ended_at", meta)
        self.assertNotIn("operator_actions", meta)
        self.assertNotIn("operator action", proc.stderr)


class WriteFloorCli(unittest.TestCase):
    """Dry-run argv snapshots + honesty for every adapter row (#294)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="of-write-floor-cli-"))
        init = run_of(cls.tmp, "init", "--mission", "m", "--phase", "explore")
        assert init.returncode == 0, init.stderr
        pack = run_of(
            cls.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "wf1"
        )
        assert pack.returncode == 0, pack.stderr
        cls.packet = pack.stdout.splitlines()[0].strip()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def spawn(self, adapter: str, profile: str | None = None) -> subprocess.CompletedProcess[str]:
        extra = {"OF_TRUST": profile} if profile is not None else None
        return run_of(
            self.tmp,
            "spawn",
            "--adapter",
            adapter,
            "--packet",
            self.packet,
            "--dry-run",
            extra_env=extra,
        )

    def test_capable_default_dry_run_snapshots(self) -> None:
        expect = {
            # explorer packet: claude/grok get the read-only sensor allowlist.
            "claude": "--permission-mode dontAsk",
            "grok": "--permission-mode dontAsk",
            "codex": "--approve-for-me",
            "agy": "--mode accept-edits",
            "qwen": "--approval-mode '<approval>'",
        }
        for adapter, needle in expect.items():
            with self.subTest(adapter=adapter):
                proc = self.spawn(adapter)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                preview = dry_run_preview(proc)
                self.assertIn(needle, preview)
                for tok in ESCALATION_TOKENS:
                    self.assertNotIn(f" {tok} ", f" {preview} ")
                meta = load_json(self.tmp / ".orderfield/waves/001/spawns/wf1.json")
                self.assertEqual(meta["trust"], "auto-edit")
                self.assertTrue(meta["write_floor"])
                self.assertNotIn("write_floor_next", meta)

    def test_unsupported_default_speaks_named_next(self) -> None:
        for adapter in ("cursor", "opencode", "orca", "generic"):
            with self.subTest(adapter=adapter):
                extra = {"OF_AGENT": f"{sys.executable} -c 'print(1)'"} if adapter == "generic" else None
                proc = run_of(
                    self.tmp,
                    "spawn",
                    "--adapter",
                    adapter,
                    "--packet",
                    self.packet,
                    "--dry-run",
                    extra_env=extra,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("write-floor unsupported", proc.stderr)
                self.assertIn(adapter, proc.stderr)
                if adapter != "generic":
                    preview = dry_run_preview(proc)
                    for tok in ESCALATION_TOKENS:
                        self.assertNotIn(f" {tok} ", f" {preview} ")
                meta = load_json(self.tmp / ".orderfield/waves/001/spawns/wf1.json")
                if adapter == "generic":
                    continue
                self.assertEqual(meta["trust"], "auto-edit")
                self.assertFalse(meta["write_floor"])
                self.assertIn("write_floor_next", meta)
        orca = self.spawn("orca")
        self.assertIn("task-create has no trust argv", orca.stderr)
        self.assertIn("Host", orca.stderr)
        self.assertIn("task-create", dry_run_preview(orca))
        self.assertNotIn("--permission", dry_run_preview(orca))

    def test_conservative_opt_out_records_false_floor(self) -> None:
        proc = self.spawn("claude", "conservative")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        preview = dry_run_preview(proc)
        self.assertNotIn("acceptEdits", preview)
        meta = load_json(self.tmp / ".orderfield/waves/001/spawns/wf1.json")
        self.assertEqual(meta["trust"], "conservative")
        self.assertFalse(meta["write_floor"])
        self.assertNotIn("write-floor unsupported", proc.stderr)

    def test_yolo_ask_first_is_not_write_floor(self) -> None:
        proc = self.spawn("claude", "yolo")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("operator action: yolo", proc.stderr)
        self.assertNotIn("write-floor unsupported", proc.stderr)
        meta = load_json(self.tmp / ".orderfield/waves/001/spawns/wf1.json")
        self.assertEqual(meta["trust"], "yolo")
        self.assertFalse(meta["write_floor"])
        self.assertEqual(meta["operator_actions"], ["yolo"])

    def test_doctor_prints_write_floor(self) -> None:
        proc = run_of(self.tmp, "doctor")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("write-floor", proc.stdout)
        self.assertIn("auto-edit default", proc.stdout)
        self.assertIn("OF_TRUST=conservative", proc.stdout)
        self.assertIn("settings.local.json", proc.stdout)

    def test_host_advisory_speaks_without_writing_settings(self) -> None:
        settings = self.tmp / ".claude" / "settings.local.json"
        settings.parent.mkdir(exist_ok=True)
        body = json.dumps({"permissions": {"deny": ["Write(.orderfield/**)"]}})
        settings.write_text(body, encoding="utf-8")
        proc = self.spawn("claude")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("settings.local.json", proc.stderr)
        self.assertIn("advisory only", proc.stderr)
        self.assertEqual(settings.read_text(encoding="utf-8"), body)
        quiet = self.spawn("codex")
        self.assertNotIn("settings.local.json", quiet.stderr)


class OperatorActionAudit(unittest.TestCase):
    """yolo + inherit are explicit audited operator actions. Not silent defaults."""

    def test_unit_classifies_and_speaks_only_when_set(self) -> None:
        self.assertEqual(of_adapters.OperatorAction.actions("conservative", "allowlist"), [])
        self.assertIsNone(of_adapters.OperatorAction.speak_line([]))
        self.assertEqual(of_adapters.OperatorAction.event_fields([]), {})
        self.assertEqual(
            of_adapters.OperatorAction.actions("yolo", "allowlist"),
            ["yolo"],
        )
        self.assertEqual(
            of_adapters.OperatorAction.actions("conservative", "inherit"),
            ["inherit"],
        )
        self.assertEqual(
            of_adapters.OperatorAction.actions("yolo", "inherit"),
            ["yolo", "inherit"],
        )
        self.assertEqual(
            of_adapters.OperatorAction.actions("escalated", "allowlist"),
            [],
        )
        line = of_adapters.OperatorAction.speak_line(["yolo"])
        self.assertIsNotNone(line)
        assert line is not None
        self.assertIn("operator action: yolo", line)
        self.assertIn("not a silent default", line)
        self.assertIn("ask the human", line)
        both = of_adapters.OperatorAction.speak_line(["yolo", "inherit"])
        self.assertIsNotNone(both)
        assert both is not None
        self.assertIn("yolo,inherit", both)
        meta: dict = {"trust": "yolo", "env_mode": "inherit"}
        self.assertEqual(
            of_adapters.OperatorAction.apply_meta(meta),
            ["yolo", "inherit"],
        )
        self.assertEqual(meta["operator_actions"], ["yolo", "inherit"])
        quiet: dict = {"trust": "conservative", "env_mode": "allowlist"}
        self.assertEqual(of_adapters.OperatorAction.apply_meta(quiet), [])
        self.assertNotIn("operator_actions", quiet)
        docs = of_adapters.OperatorAction.doctor_lines("conservative", "allowlist")
        self.assertTrue(any("audited operator actions" in row for row in docs))
        self.assertFalse(any(row.startswith("active") for row in docs))
        active = of_adapters.OperatorAction.doctor_lines("yolo", "inherit")
        self.assertTrue(any("active        yolo,inherit" in row for row in active))

    def test_yolo_spawn_speaks_and_records(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-op-yolo-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        init = run_of(tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)
        pack = run_of(
            tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "y1"
        )
        self.assertEqual(pack.returncode, 0, pack.stderr)
        proc = run_of(
            tmp,
            "--json",
            "spawn",
            "--adapter",
            "grok",
            "--packet",
            pack.stdout.splitlines()[0].strip(),
            "--dry-run",
            extra_env={"OF_TRUST": "yolo", "OF_JSON": "1"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        events = [
            json.loads(line)
            for line in proc.stderr.splitlines()
            if line.strip().startswith("{")
        ]
        warns = [e for e in events if e.get("event") == "warning" and e.get("kind") == "operator_action"]
        self.assertTrue(warns, proc.stderr)
        self.assertIn("operator action: yolo", warns[0]["message"])
        spawns = [e for e in events if e.get("event") == "spawn"]
        self.assertTrue(spawns, proc.stderr)
        self.assertEqual(spawns[-1].get("operator_actions"), ["yolo"])
        meta = load_json(tmp / ".orderfield/waves/001/spawns/y1.json")
        self.assertEqual(meta["trust"], "yolo")
        self.assertEqual(meta["env_mode"], "allowlist")
        self.assertEqual(meta["operator_actions"], ["yolo"])

    def test_inherit_spawn_speaks_and_records(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-op-inh-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        init = run_of(tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)
        pack = run_of(
            tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "i1"
        )
        self.assertEqual(pack.returncode, 0, pack.stderr)
        proc = run_of(
            tmp,
            "spawn",
            "--adapter",
            "grok",
            "--packet",
            pack.stdout.splitlines()[0].strip(),
            "--dry-run",
            extra_env={"OF_SPAWN_ENV": "inherit"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("operator action: inherit", proc.stderr)
        self.assertIn("not a silent default", proc.stderr)
        meta = load_json(tmp / ".orderfield/waves/001/spawns/i1.json")
        self.assertEqual(meta["env_mode"], "inherit")
        self.assertEqual(meta["operator_actions"], ["inherit"])

    def test_escalated_alias_is_yolo_operator_action(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-op-esc-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        init = run_of(tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)
        pack = run_of(
            tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "e1"
        )
        self.assertEqual(pack.returncode, 0, pack.stderr)
        proc = run_of(
            tmp,
            "spawn",
            "--adapter",
            "grok",
            "--packet",
            pack.stdout.splitlines()[0].strip(),
            "--dry-run",
            extra_env={"OF_TRUST": "escalated"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("operator action: yolo", proc.stderr)
        meta = load_json(tmp / ".orderfield/waves/001/spawns/e1.json")
        self.assertEqual(meta["trust"], "yolo")
        self.assertEqual(meta["operator_actions"], ["yolo"])

    def test_collect_names_inherit(self) -> None:
        from of.cli.wave import CollectDiagnostic

        note = CollectDiagnostic.spawn_note(
            {
                "adapter": "generic",
                "trust": "conservative",
                "env_mode": "inherit",
                "operator_actions": ["inherit"],
                "outcome": "ok",
            }
        )
        self.assertIn("env_mode=inherit", note)
        quiet = CollectDiagnostic.spawn_note(
            {
                "adapter": "generic",
                "trust": "conservative",
                "env_mode": "allowlist",
                "outcome": "ok",
            }
        )
        self.assertNotIn("env_mode=", quiet)
        mcp = CollectDiagnostic.spawn_note(
            {
                "adapter": "agy",
                "trust": "conservative",
                "env_mode": "allowlist",
                "mcp_mode": "inherit",
                "outcome": "ok",
            }
        )
        self.assertIn("mcp_mode=inherit", mcp)
        quiet_mcp = CollectDiagnostic.spawn_note(
            {
                "adapter": "agy",
                "trust": "conservative",
                "env_mode": "allowlist",
                "mcp_mode": "isolate",
                "outcome": "ok",
            }
        )
        self.assertNotIn("mcp_mode=", quiet_mcp)

    def test_doctor_names_operator_actions(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-op-doc-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        init = run_of(tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)
        proc = run_of(tmp, "doctor")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("audited operator actions", proc.stdout)
        self.assertIn("not silent defaults", proc.stdout)
        self.assertIn("host-mcp", proc.stdout)
        self.assertIn("OF_SPAWN_MCP=inherit", proc.stdout)
        self.assertNotIn("active        yolo", proc.stdout)
        hot = run_of(
            tmp,
            "doctor",
            extra_env={"OF_TRUST": "yolo", "OF_SPAWN_ENV": "inherit"},
        )
        self.assertEqual(hot.returncode, 0, hot.stderr)
        self.assertIn("active        yolo,inherit", hot.stdout)


class CodexRecordedWorktree(unittest.TestCase):
    """Codex must honor the sibling worktree recorded for its packet child."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-codex-wt-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        git = lambda *args: subprocess.run(
            ["git", "-C", str(self.tmp), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        git("init")
        git("config", "user.email", "test@example.com")
        git("config", "user.name", "Test")
        (self.tmp / "README").write_text("root\n", encoding="utf-8")
        git("add", "README")
        git("commit", "-m", "init")
        init = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)
        pack = run_of(
            self.tmp,
            "pack",
            "--slice",
            "edit product in isolated worktree",
            "--role",
            "explorer",
            "--child-id",
            "wt1",
        )
        self.assertEqual(pack.returncode, 0, pack.stderr)
        self.packet = pack.stdout.splitlines()[0].strip()

    def _record_worktree(self) -> Path:
        added = run_of(self.tmp, "worktree", "add", "--child-id", "wt1")
        self.assertEqual(added.returncode, 0, added.stderr)
        dest = Path(
            next(
                line.split(None, 1)[1]
                for line in added.stdout.splitlines()
                if line.startswith("worktree")
            )
        )

        def cleanup() -> None:
            run_of(self.tmp, "worktree", "remove", "--child-id", "wt1")
            shutil.rmtree(dest, ignore_errors=True)

        self.addCleanup(cleanup)
        return dest

    @unittest.skipUnless(shutil.which("git"), "git not on PATH")
    def test_codex_dry_run_authorizes_worktree_field_and_git_commit_dirs(self) -> None:
        worktree = self._record_worktree()
        proc = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "codex",
            "--packet",
            self.packet,
            "--dry-run",
            extra_env={"OF_TRUST": "auto-edit"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        preview = dry_run_preview(proc)
        preview_tokens = preview.split()
        self.assertIn("-C", preview_tokens)
        self.assertIn("--approve-for-me", preview)
        roots = of_adapters.ChildWorktree.argv_flags(
            worktree,
            self.tmp / ".orderfield",
            "wt1",
        )
        common = (self.tmp / ".git").resolve()
        granted = [roots[i + 1] for i, tok in enumerate(roots) if tok == "--add-dir"]
        self.assertEqual(roots[:2], ["-C", str(worktree.resolve())])
        self.assertIn(str((self.tmp / ".orderfield").resolve()), granted)
        self.assertIn(str(common / "objects"), granted)
        self.assertIn(str(common / "refs"), granted)
        # config and hooks run in leader-side git: never granted to the child.
        self.assertNotIn(str(common), granted)
        self.assertEqual(preview_tokens.count("--add-dir"), len(granted))

    @unittest.skipUnless(shutil.which("git"), "git not on PATH")
    @unittest.skipUnless(shutil.which("git"), "git not on PATH")
    def test_codex_worktree_prompt_points_at_absolute_field_contract(self) -> None:
        self._record_worktree()
        proc = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "codex",
            "--packet",
            self.packet,
            "--dry-run",
            extra_env={"OF_TRUST": "auto-edit"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        prompt = (
            self.tmp
            / ".orderfield"
            / "waves"
            / "001"
            / "prompts"
            / "wt1.md"
        ).read_text(encoding="utf-8")
        expected = (self.tmp / ".orderfield" / "SLAVE.md").resolve()
        self.assertIn(str(expected), prompt)
        self.assertNotIn("relative to the repo root", prompt)

    def test_codex_refuses_record_naming_main_worktree_or_foreign_repo(self) -> None:
        with self.assertRaises(SystemExit):
            of_adapters.ChildWorktree.argv_flags(self.tmp, self.tmp / ".orderfield", "wt1")
        other = Path(tempfile.mkdtemp(prefix="of-foreign-"))
        self.addCleanup(shutil.rmtree, other, True)
        subprocess.run(["git", "init", "-q", str(other)], check=True)
        with self.assertRaises(SystemExit):
            of_adapters.ChildWorktree.argv_flags(other, self.tmp / ".orderfield", "wt1")

    def test_codex_refuses_stale_record_before_spawn(self) -> None:
        missing = self.tmp.parent / f"{self.tmp.name}-missing"
        of.save_worktrees(
            self.tmp,
            {"trees": {"wt1": {"path": str(missing), "head": "deadbeef"}}},
        )
        proc = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "codex",
            "--packet",
            self.packet,
            "--dry-run",
            extra_env={"OF_TRUST": "auto-edit"},
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("recorded worktree", proc.stderr)
        self.assertIn("of worktree remove", proc.stderr)
        self.assertNotIn("dry-run argv:", proc.stdout)


class SpawnEnvAllowlist(unittest.TestCase):
    """Children receive an allowlisted environment, not the parent's (SEC-002)."""

    def test_leader_credentials_are_excluded_in_every_mode(self) -> None:
        secrets = {"OF_LEADER_KEY": "fixture", "OF_LEADER_TOKEN": "fixture"}
        for adapter in of_adapters.ADAPTER_ORDER:
            for mode in ("", ",".join(secrets), "inherit"):
                with self.subTest(adapter=adapter, mode=mode):
                    env = of_adapters.spawn_env(adapter, {**secrets, "OF_SPAWN_ENV": mode})
                    self.assertTrue(secrets.keys().isdisjoint(env))

    def test_spawn_env_unit(self) -> None:
        parent = {
            "PATH": "/bin",
            "HOME": "/h",
            "LC_ALL": "C",
            "XDG_CONFIG_HOME": "/x",
            "SSL_CERT_FILE": "/c",
            "OF_TRUST": "conservative",
            "ANTHROPIC_API_KEY": "a",
            "XAI_API_KEY": "x",
            "AWS_SECRET_ACCESS_KEY": "leak",
            "GITHUB_TOKEN": "leak",
        }
        claude = of_adapters.spawn_env("claude", parent)
        self.assertIn("PATH", claude)
        self.assertIn("LC_ALL", claude)
        self.assertIn("XDG_CONFIG_HOME", claude)
        self.assertIn("SSL_CERT_FILE", claude)
        self.assertNotIn("OF_TRUST", claude)  # nested spawns re-choose trust
        self.assertIn("ANTHROPIC_API_KEY", claude)
        self.assertNotIn("XAI_API_KEY", claude)
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", claude)
        self.assertNotIn("GITHUB_TOKEN", claude)
        grok = of_adapters.spawn_env("grok", parent)
        self.assertIn("XAI_API_KEY", grok)
        self.assertNotIn("ANTHROPIC_API_KEY", grok)
        added = of_adapters.spawn_env("grok", {**parent, "OF_SPAWN_ENV": "GITHUB_TOKEN, AWS_SECRET_ACCESS_KEY"})
        self.assertIn("GITHUB_TOKEN", added)
        self.assertIn("AWS_SECRET_ACCESS_KEY", added)
        inherit = of_adapters.spawn_env("generic", {**parent, "OF_SPAWN_ENV": "inherit"})
        self.assertEqual(inherit, {**parent, "OF_SPAWN_ENV": "inherit"})
        leaked = of_adapters.spawn_env(
            "agy", {**parent, "OF_SPAWN_MCP": "inherit", "HOME": "/h"}
        )
        self.assertNotIn("OF_SPAWN_MCP", leaked)

    def _spawn_dump(self, extra_env: dict[str, str]) -> tuple[subprocess.CompletedProcess[str], dict]:
        tmp = Path(tempfile.mkdtemp(prefix="of-env-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        credentials = {"OF_LEADER_KEY": "fixture-key", "OF_LEADER_TOKEN": "fixture-token"}
        init = run_of(tmp, "init", "--mission", "m", "--phase", "explore", extra_env=credentials)
        self.assertEqual(init.returncode, 0, init.stderr)
        pack = run_of(tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "e1",
                      extra_env=credentials)
        self.assertEqual(pack.returncode, 0, pack.stderr)
        dump = tmp / "dump_env.py"
        out = tmp / "child_env.json"
        write_script(
            dump,
            """
            import json, os, sys
            names = ("PATH", "HOME", "OF_KEEP_ME", "OF_FIELD", "OF_CHILD", "CANARY_SECRET")
            info = {key: os.environ[key] for key in names if key in os.environ}
            info["has_leader_credentials"] = any(
                key in os.environ for key in ("OF_LEADER_KEY", "OF_LEADER_TOKEN")
            )
            with open(sys.argv[1], "w") as out:
                json.dump(info, out)
            """,
        )
        env = {
            "OF_AGENT": f"{sys.executable} {dump} {out}",
            "CANARY_SECRET": "leak-me",
            "OF_KEEP_ME": "yes",
            **credentials,
            **extra_env,
        }
        proc = run_of(
            tmp, "spawn", "--adapter", "generic", "--packet",
            pack.stdout.splitlines()[0].strip(), extra_env=env,
        )
        self.assertIn("exit=0 outcome=done_without_residual", proc.stdout, proc.stderr)
        child = load_json(out)
        self.assertFalse(child["has_leader_credentials"])
        return proc, child

    def test_generic_child_sees_allowlist_only(self) -> None:
        _, child = self._spawn_dump({})
        self.assertIn("PATH", child)
        self.assertIn("HOME", child)
        self.assertNotIn("OF_KEEP_ME", child)  # only OF_FIELD/OF_CHILD/OF_JSON/OF_NO_UPDATE_CHECK cross
        self.assertIn("OF_FIELD", child)
        self.assertEqual(child.get("OF_CHILD"), "e1")
        self.assertNotIn("CANARY_SECRET", child)

    def test_of_spawn_env_adds_names(self) -> None:
        _, child = self._spawn_dump({"OF_SPAWN_ENV": "CANARY_SECRET,OF_LEADER_KEY,OF_LEADER_TOKEN"})
        self.assertEqual(child.get("CANARY_SECRET"), "leak-me")

    def test_of_spawn_env_inherit_opts_out(self) -> None:
        _, child = self._spawn_dump({"OF_SPAWN_ENV": "inherit"})
        self.assertEqual(child.get("CANARY_SECRET"), "leak-me")


class HostMcpIsolate(unittest.TestCase):
    """#269: agy/grok isolate host global MCP; OF_SPAWN_MCP=inherit opts in."""

    def test_mode_default_isolate_only_agy_grok(self) -> None:
        self.assertEqual(of_adapters.HostMcp.mode("agy", {}), "isolate")
        self.assertEqual(of_adapters.HostMcp.mode("grok", {}), "isolate")
        self.assertEqual(of_adapters.HostMcp.mode("claude", {}), "n/a")
        self.assertEqual(of_adapters.HostMcp.mode("codex", {}), "n/a")
        self.assertEqual(
            of_adapters.HostMcp.mode("agy", {"OF_SPAWN_MCP": "inherit"}),
            "inherit",
        )
        self.assertEqual(
            of_adapters.HostMcp.mode("agy", {"OF_SPAWN_MCP": " INHERIT "}),
            "inherit",
        )
        self.assertIsNone(of_adapters.HostMcp.speak_line("agy", "isolate"))
        line = of_adapters.HostMcp.speak_line("agy", "inherit")
        self.assertIsNotNone(line)
        self.assertIn("OF_SPAWN_MCP=inherit", str(line))

    def test_materialize_empties_mcp_without_mutating_host(self) -> None:
        home = Path(tempfile.mkdtemp(prefix="of-host-home-"))
        scratch = Path(tempfile.mkdtemp(prefix="of-host-scratch-"))
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(shutil.rmtree, scratch, True)
        hanging = '{"mcpServers": {"pencil": {"command": "/Applications/Pencil.app/mcp"}}}\n'
        (home / ".gemini" / "config").mkdir(parents=True)
        (home / ".gemini" / "antigravity-cli" / "skills" / "orderfield").mkdir(
            parents=True
        )
        (home / ".gemini" / "config" / "mcp_config.json").write_text(
            hanging, encoding="utf-8"
        )
        (home / ".gemini" / "antigravity-cli" / "mcp_config.json").write_text(
            hanging, encoding="utf-8"
        )
        skill = home / ".gemini" / "antigravity-cli" / "skills" / "orderfield" / "SKILL.md"
        skill.write_text("skill", encoding="utf-8")
        (home / ".gitconfig").write_text("[user]\n\tname = t\n", encoding="utf-8")
        (home / ".grok").mkdir()
        (home / ".grok" / "config.toml").write_text(
            "[mcp_servers.github]\ncommand = \"npx\"\n",
            encoding="utf-8",
        )
        (home / ".claude.json").write_text('{"mcpServers": {"x": {}}}\n', encoding="utf-8")
        overlay = scratch / "spawn-home"
        of_adapters.HostMcp.materialize(overlay, home)
        self.assertEqual(
            (overlay / ".gemini" / "config" / "mcp_config.json").read_text(
                encoding="utf-8"
            ),
            of_adapters.HostMcp.EMPTY_MCP,
        )
        self.assertEqual(
            (home / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8"),
            hanging,
        )
        self.assertTrue(
            (overlay / ".gemini" / "antigravity-cli" / "skills" / "orderfield" / "SKILL.md")
            .resolve()
            .samefile(skill)
        )
        self.assertTrue((overlay / ".gitconfig").resolve().samefile(home / ".gitconfig"))
        self.assertFalse((overlay / ".claude.json").exists())
        grok_cfg = (overlay / ".grok" / "config.toml").read_text(encoding="utf-8")
        self.assertIn("mcps = false", grok_cfg)
        self.assertNotIn("mcp_servers.github", grok_cfg)

    def test_materialize_skips_overlay_ancestors_and_tree_links(self) -> None:
        home = Path(tempfile.mkdtemp(prefix="of-host-home-"))
        self.addCleanup(shutil.rmtree, home, True)
        repo = home / "work" / "repo"
        overlay = (
            repo / ".orderfield" / "fields" / "ord_deadbeef" / "work" / "scratch"
            / "c1" / "spawn-home"
        )
        overlay.mkdir(parents=True)
        (home / ".gitconfig").write_text("[user]\n\tname = t\n", encoding="utf-8")
        (home / "inside-link").symlink_to(overlay)
        (home / "work-link").symlink_to(home / "work")
        gemini = home / ".gemini"
        (gemini / "config").mkdir(parents=True)
        (gemini / "config" / "mcp_config.json").write_text(
            '{"mcpServers": {"x": {}}}\n', encoding="utf-8"
        )
        skill = gemini / "antigravity-cli" / "skills" / "orderfield" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("skill", encoding="utf-8")
        (gemini / "ancestor-link").symlink_to(repo)
        (gemini / "inside-link").symlink_to(overlay / "child")
        grok = home / ".grok"
        grok.mkdir()
        (grok / "config.toml").write_text(
            "[mcp_servers.github]\ncommand = \"npx\"\n", encoding="utf-8"
        )
        (grok / "ancestor-link").symlink_to(home / "work")
        cursor = home / ".cursor"
        cursor_skill = cursor / "skills" / "orderfield" / "SKILL.md"
        cursor_skill.parent.mkdir(parents=True)
        cursor_skill.write_text("cursor-skill", encoding="utf-8")
        (cursor / "inside-link").symlink_to(overlay)

        of_adapters.HostMcp.materialize(overlay, home)

        self.assertFalse((overlay / "work").exists())
        self.assertFalse((overlay / "work").is_symlink())
        self.assertFalse((overlay / "work-link").exists())
        self.assertFalse((overlay / "work-link").is_symlink())
        self.assertFalse((overlay / "inside-link").exists())
        self.assertFalse((overlay / "inside-link").is_symlink())
        self.assertTrue(
            (overlay / ".gitconfig").resolve().samefile(home / ".gitconfig")
        )
        for bad in (
            overlay / ".gemini" / "ancestor-link",
            overlay / ".gemini" / "inside-link",
            overlay / ".grok" / "ancestor-link",
            overlay / ".cursor" / "inside-link",
        ):
            self.assertFalse(bad.exists(), bad)
            self.assertFalse(bad.is_symlink(), bad)
        self.assertTrue(
            (overlay / ".gemini" / "antigravity-cli" / "skills" / "orderfield" / "SKILL.md")
            .resolve()
            .samefile(skill)
        )
        self.assertTrue(
            (overlay / ".cursor" / "skills" / "orderfield" / "SKILL.md")
            .resolve()
            .samefile(cursor_skill)
        )
        self.assertIn(
            "mcps = false",
            (overlay / ".grok" / "config.toml").read_text(encoding="utf-8"),
        )
        self.assertIn(
            '"mcpServers": {"x": {}}',
            (gemini / "config" / "mcp_config.json").read_text(encoding="utf-8"),
        )
        self.assertEqual(
            (overlay / ".gemini" / "config" / "mcp_config.json").read_text(
                encoding="utf-8"
            ),
            of_adapters.HostMcp.EMPTY_MCP,
        )
        overlay_res = overlay.resolve()
        for root, dirs, files in os.walk(overlay, followlinks=False):
            for name in dirs + files:
                path = Path(root) / name
                if not path.is_symlink():
                    continue
                target = path.resolve()
                self.assertNotEqual(target, overlay_res)
                self.assertNotIn(overlay_res, target.parents)
                self.assertNotIn(target, overlay_res.parents)
        seen = 0
        for _root, dirs, files in os.walk(overlay, followlinks=True):
            seen += len(dirs) + len(files)
            if seen > 200:
                break
        self.assertLessEqual(seen, 200)

    def test_materialize_skips_overlapping_tree_roots(self) -> None:
        home = Path(tempfile.mkdtemp(prefix="of-host-home-"))
        self.addCleanup(shutil.rmtree, home, True)
        repo = home / "work" / "repo"
        overlay = repo / ".orderfield" / "work" / "scratch" / "c1" / "spawn-home"
        overlay.mkdir(parents=True)
        (home / ".gemini").symlink_to(repo)
        (home / ".grok").symlink_to(overlay)
        (home / ".cursor").symlink_to(home / "work")

        of_adapters.HostMcp.materialize(overlay, home)

        for name in (".gemini", ".grok", ".cursor"):
            path = overlay / name
            self.assertFalse(path.is_symlink(), name)
        self.assertFalse((overlay / ".cursor").exists())
        self.assertEqual(
            (overlay / ".gemini" / "config" / "mcp_config.json").read_text(
                encoding="utf-8"
            ),
            of_adapters.HostMcp.EMPTY_MCP,
        )
        self.assertIn(
            "mcps = false",
            (overlay / ".grok" / "config.toml").read_text(encoding="utf-8"),
        )

    def test_materialize_skips_nested_symlink_overlap_in_linked_tree(self) -> None:
        """HARDEN-001 F2: a nested link to an overlay ancestor is never linked."""
        home = Path(tempfile.mkdtemp(prefix="of-host-nested-"))
        self.addCleanup(shutil.rmtree, home, True)
        repo = home / "work" / "repo"
        overlay = repo / ".orderfield" / "work" / "scratch" / "c1" / "spawn-home"
        overlay.mkdir(parents=True)
        gemini = home / ".gemini"
        skills = gemini / "skills"
        skills.mkdir(parents=True)
        (skills / "orderfield").symlink_to(home / "work")
        (skills / "inside").symlink_to(overlay)
        commands = gemini / "commands"
        commands.mkdir()
        (commands / "safe.md").write_text("safe", encoding="utf-8")
        notes = home / "notes"
        notes.mkdir()
        (notes / "loop").symlink_to(repo)
        (notes / "keep.txt").write_text("keep", encoding="utf-8")
        of_adapters.HostMcp.materialize(overlay, home)
        self.assertFalse((overlay / ".gemini" / "skills").exists())
        self.assertFalse((overlay / ".gemini" / "skills").is_symlink())
        self.assertFalse((overlay / "notes").exists())
        self.assertFalse((overlay / "notes").is_symlink())
        self.assertTrue((overlay / ".gemini" / "commands").is_symlink())
        self.assertTrue(
            (overlay / ".gemini" / "commands" / "safe.md")
            .resolve()
            .samefile(commands / "safe.md")
        )
        overlay_res = overlay.resolve()
        seen = 0
        for root, dirs, files in os.walk(overlay, followlinks=True):
            seen += len(dirs) + len(files)
            self.assertLessEqual(seen, 200)
            for name in dirs + files:
                path = Path(root) / name
                if not path.is_symlink():
                    continue
                target = path.resolve()
                self.assertNotEqual(target, overlay_res)
                self.assertNotIn(overlay_res, target.parents)
                self.assertNotIn(target, overlay_res.parents)

    def test_materialize_links_large_normal_home_dirs_without_budget_cutoff(self) -> None:
        home = Path(tempfile.mkdtemp(prefix="of-host-large-"))
        self.addCleanup(shutil.rmtree, home, True)
        repo = home / "work" / "repo"
        overlay = repo / ".orderfield" / "work" / "scratch" / "c1" / "spawn-home"
        overlay.mkdir(parents=True)
        big = home / "big"
        big.mkdir()
        for i in range(2100):
            (big / f"f{i}.txt").write_text("x", encoding="utf-8")
        late = home / "late"
        late.mkdir()
        for i in range(2050):
            (late / f"f{i}.txt").write_text("x", encoding="utf-8")
        (late / "to-repo").symlink_to(repo)
        of_adapters.HostMcp.materialize(overlay, home)
        self.assertTrue((overlay / "big").is_symlink())
        self.assertFalse((overlay / "late").exists())
        self.assertFalse((overlay / "late").is_symlink())

    def test_materialize_skips_deep_nested_symlink_overlap(self) -> None:
        """Wave-4 F2: deep symlinks inside in-home overlay cannot loop."""
        home = Path(tempfile.mkdtemp(prefix="of-host-deep-"))
        self.addCleanup(shutil.rmtree, home, True)
        repo = home / "work" / "repo"
        overlay = repo / ".orderfield" / "work" / "scratch" / "c1" / "spawn-home"
        overlay.mkdir(parents=True)
        deep = home / "notes"
        for name in ("d1", "d2", "d3", "d4", "d5", "d6", "d7", "d8"):
            deep = deep / name
        deep.mkdir(parents=True)
        (deep / "escape").symlink_to(overlay)
        (deep / "escape-repo").symlink_to(repo)
        (home / "plain").mkdir()
        (home / "plain" / "keep.txt").write_text("keep", encoding="utf-8")
        of_adapters.HostMcp.materialize(overlay, home)
        self.assertFalse((overlay / "notes").exists())
        self.assertFalse((overlay / "notes").is_symlink())
        self.assertTrue((overlay / "plain").is_symlink())
        self.assertTrue(
            (overlay / "plain" / "keep.txt").resolve().samefile(
                home / "plain" / "keep.txt"
            )
        )

    def test_subtree_overlaps_fails_closed_on_budget_exhaustion(self) -> None:
        """OPENCODE-004: budget exhaustion skips the entry, never fail-open."""
        home = Path(tempfile.mkdtemp(prefix="of-budget-home-"))
        overlay = Path(tempfile.mkdtemp(prefix="of-spawn-home-budget-"))
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(of_adapters.HostMcp.cleanup, overlay)
        wide = home / "wide"
        wide.mkdir()
        for i in range(6):
            (wide / f"f{i}.txt").write_text("x", encoding="utf-8")
        (wide / "escape").symlink_to(overlay)
        self.assertTrue(
            of_adapters.HostMcp._subtree_overlaps(wide, overlay, max_entries=2)
        )
        deep = home / "notes"
        for name in ("d1", "d2", "d3", "d4", "d5"):
            deep = deep / name
        deep.mkdir(parents=True)
        (deep / "escape").symlink_to(overlay.parent)
        self.assertTrue(
            of_adapters.HostMcp._subtree_overlaps(home / "notes", overlay, max_dirs=2)
        )
        self.assertTrue(of_adapters.HostMcp._subtree_overlaps(home / "notes", overlay))
        clean = home / "clean"
        clean.mkdir()
        (clean / "keep.txt").write_text("keep", encoding="utf-8")
        self.assertFalse(of_adapters.HostMcp._subtree_overlaps(clean, overlay))

    def test_subtree_overlaps_fails_closed_on_scandir_oserror(self) -> None:
        """OPENCODE-005: unreadable execute-only dir skips the entry."""
        home = Path(tempfile.mkdtemp(prefix="of-unreadable-home-"))
        overlay = Path(tempfile.mkdtemp(prefix="of-spawn-home-unreadable-"))
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(of_adapters.HostMcp.cleanup, overlay)
        notes = home / "notes"
        hidden = notes / "hidden"
        hidden.mkdir(parents=True)
        (hidden / "escape").symlink_to(overlay)
        hidden.chmod(0o111)
        self.addCleanup(lambda: hidden.chmod(0o755))
        (home / "plain").mkdir()
        (home / "plain" / "keep.txt").write_text("keep", encoding="utf-8")
        self.assertTrue(of_adapters.HostMcp._subtree_overlaps(notes, overlay))
        of_adapters.HostMcp.materialize(overlay, home)
        self.assertFalse((overlay / "notes").exists())
        self.assertFalse((overlay / "notes").is_symlink())
        self.assertTrue((overlay / "plain").is_symlink())

    def test_subtree_overlaps_max_entries_is_total_across_dirs(self) -> None:
        """OPENCODE-005: max_entries bounds the whole traversal, not per dir."""
        home = Path(tempfile.mkdtemp(prefix="of-multi-dir-home-"))
        overlay = Path(tempfile.mkdtemp(prefix="of-spawn-home-multi-"))
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(of_adapters.HostMcp.cleanup, overlay)
        multi = home / "multi"
        for name in ("a", "b"):
            sub = multi / name
            sub.mkdir(parents=True)
            for i in range(2):
                (sub / f"f{i}.txt").write_text("x", encoding="utf-8")
        # 6 total entries, at most 2 per directory: max_entries=3 must trip.
        self.assertTrue(
            of_adapters.HostMcp._subtree_overlaps(multi, overlay, max_entries=3)
        )
        self.assertFalse(
            of_adapters.HostMcp._subtree_overlaps(multi, overlay, max_entries=6)
        )

    def test_apply_temp_overlay_excludes_repo_when_orderfield_symlinked(self) -> None:
        """OPENCODE-005: lexical .orderfield ancestry still excludes repo root."""
        base = Path(tempfile.mkdtemp(prefix="of-apply-symlink-repo-"))
        self.addCleanup(shutil.rmtree, base, True)
        repo = base / "repo"
        home = base / "home"
        repo.mkdir()
        home.mkdir()
        real_of = base / "real-orderfield"
        real_of.mkdir()
        (repo / ".orderfield").symlink_to(real_of)
        scratch = repo / ".orderfield" / "fields" / "ord_x" / "work" / "scratch" / "c1"
        scratch.mkdir(parents=True)
        repo_tmp = repo / "tmp"
        repo_tmp.mkdir()
        self.assertEqual(
            of_adapters.HostMcp._repo_root(scratch).resolve(), repo.resolve()
        )
        env = {"HOME": str(home), "PATH": "/bin"}
        with mock.patch.object(
            of_adapters.tempfile, "gettempdir", return_value=str(repo_tmp)
        ):
            mode = of_adapters.HostMcp.apply("agy", env, scratch)
            self.assertEqual(mode, "isolate")
            overlay = Path(env["HOME"])
            self.addCleanup(of_adapters.HostMcp.cleanup, overlay)
            repo_res = repo.resolve()
            overlay_res = overlay.resolve()
            self.assertNotEqual(overlay_res.parent, repo_tmp.resolve())
            self.assertNotIn(repo_res, overlay_res.parents)
            self.assertNotIn(overlay_res, repo_res.parents)
            self.assertTrue(
                (overlay_res / ".gemini" / "config" / "mcp_config.json").is_file()
            )
            of_adapters.HostMcp.cleanup(overlay)
            self.assertFalse(overlay.exists())

    def test_apply_temp_overlay_fails_closed_on_deep_symlink_to_tmp_ancestor(self) -> None:
        """OPENCODE-004: production temp overlay skips deep symlink to TMPDIR ancestor."""
        home = Path(tempfile.mkdtemp(prefix="of-apply-deep-home-"))
        scratch = Path(tempfile.mkdtemp(prefix="of-apply-deep-scratch-"))
        fake_tmp = Path(tempfile.mkdtemp(prefix="of-apply-deep-tmp-"))
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(shutil.rmtree, scratch, True)
        self.addCleanup(shutil.rmtree, fake_tmp, True)
        deep = home / "notes"
        chain = ("d1", "d2", "d3", "d4", "d5", "d6", "d7", "d8")
        for name in chain:
            deep = deep / name
        deep.mkdir(parents=True)
        (deep / "escape-tmp").symlink_to(fake_tmp)
        (home / "plain").mkdir()
        (home / "plain" / "keep.txt").write_text("keep", encoding="utf-8")
        env = {"HOME": str(home), "PATH": "/bin"}
        with mock.patch.object(
            of_adapters.tempfile, "gettempdir", return_value=str(fake_tmp)
        ):
            mode = of_adapters.HostMcp.apply("agy", env, scratch)
            self.assertEqual(mode, "isolate")
            overlay = Path(env["HOME"])
            self.addCleanup(of_adapters.HostMcp.cleanup, overlay)
            self.assertEqual(overlay.resolve().parent, fake_tmp.resolve())
            self.assertFalse((overlay / "notes").exists())
            self.assertFalse((overlay / "notes").is_symlink())
            self.assertTrue((overlay / "plain").is_symlink())
            self.assertTrue(
                (overlay / "plain" / "keep.txt").resolve().samefile(
                    home / "plain" / "keep.txt"
                )
            )
            of_adapters.HostMcp.cleanup(overlay)
            self.assertFalse(overlay.exists())

    def test_apply_temp_overlay_excludes_repo_root_when_tmpdir_inside_repo(self) -> None:
        """OPENCODE-004: _temp_overlay excludes repo root, not just real_home/scratch."""
        base = Path(tempfile.mkdtemp(prefix="of-apply-repo-"))
        self.addCleanup(shutil.rmtree, base, True)
        repo = base / "repo"
        home = base / "home"
        scratch = repo / ".orderfield" / "work" / "scratch" / "c1"
        repo_tmp = repo / "tmp"
        for path in (home, scratch, repo_tmp):
            path.mkdir(parents=True)
        env = {"HOME": str(home), "PATH": "/bin"}
        with mock.patch.object(
            of_adapters.tempfile, "gettempdir", return_value=str(repo_tmp)
        ):
            mode = of_adapters.HostMcp.apply("agy", env, scratch)
            self.assertEqual(mode, "isolate")
            overlay = Path(env["HOME"])
            self.addCleanup(of_adapters.HostMcp.cleanup, overlay)
            repo_res = repo.resolve()
            overlay_res = overlay.resolve()
            self.assertNotEqual(overlay_res.parent, repo_tmp.resolve())
            self.assertNotEqual(overlay_res, repo_res)
            self.assertNotIn(repo_res, overlay_res.parents)
            self.assertNotIn(overlay_res, repo_res.parents)
            self.assertTrue((overlay_res / ".gemini" / "config" / "mcp_config.json").is_file())
            of_adapters.HostMcp.cleanup(overlay)
            self.assertFalse(overlay.exists())

    def test_apply_temp_overlay_links_large_clean_home_dir(self) -> None:
        """OPENCODE-004: generous limits keep 2100-file normal HOME dirs linked."""
        home = Path(tempfile.mkdtemp(prefix="of-apply-large-home-"))
        scratch = Path(tempfile.mkdtemp(prefix="of-apply-large-scratch-"))
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(shutil.rmtree, scratch, True)
        big = home / "big"
        big.mkdir()
        for i in range(2100):
            (big / f"f{i}.txt").write_text("x", encoding="utf-8")
        env = {"HOME": str(home), "PATH": "/bin"}
        mode = of_adapters.HostMcp.apply("agy", env, scratch)
        self.assertEqual(mode, "isolate")
        overlay = Path(env["HOME"])
        self.addCleanup(of_adapters.HostMcp.cleanup, overlay)
        self.assertTrue((overlay / "big").is_symlink())
        self.assertTrue(
            (overlay / "big" / "f0.txt").resolve().samefile(big / "f0.txt")
        )

    def test_apply_rewrites_home_unless_inherit_or_other_adapter(self) -> None:
        home = Path(tempfile.mkdtemp(prefix="of-apply-home-"))
        scratch = Path(tempfile.mkdtemp(prefix="of-apply-scratch-"))
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(shutil.rmtree, scratch, True)
        env = {"HOME": str(home), "PATH": "/bin"}
        self.assertEqual(of_adapters.HostMcp.apply("claude", env, scratch), "n/a")
        self.assertEqual(env["HOME"], str(home))
        env_iso = dict(env)
        self.assertEqual(
            of_adapters.HostMcp.apply("agy", env_iso, scratch, home=home),
            "isolate",
        )
        overlay = Path(env_iso["HOME"])
        self.addCleanup(of_adapters.HostMcp.cleanup, overlay)
        home_res = home.resolve()
        scratch_res = scratch.resolve()
        overlay_res = overlay.resolve()
        for base in (home_res, scratch_res):
            self.assertNotEqual(overlay_res, base)
            self.assertNotIn(base, overlay_res.parents)
            self.assertNotIn(overlay_res, base.parents)
        self.assertTrue(overlay.is_dir())
        self.assertEqual(
            (overlay / ".gemini" / "config" / "mcp_config.json").read_text(
                encoding="utf-8"
            ),
            of_adapters.HostMcp.EMPTY_MCP,
        )
        self.assertEqual(
            overlay.parent,
            overlay.parent.resolve(),
        )
        of_adapters.HostMcp.cleanup(overlay)
        self.assertFalse(overlay.exists())
        env_in = {**env, "OF_SPAWN_MCP": "inherit"}
        self.assertEqual(of_adapters.HostMcp.apply("agy", env_in, scratch, home=home), "inherit")
        self.assertEqual(env_in["HOME"], str(home))
        child = {"HOME": str(home), "PATH": "/bin"}
        self.assertEqual(
            of_adapters.HostMcp.apply(
                "agy", child, scratch, home=home, parent={"OF_SPAWN_MCP": "inherit"}
            ),
            "inherit",
        )
        self.assertEqual(child["HOME"], str(home))

    def test_spawn_dry_run_records_isolate_and_inherit_speaks(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-mcp-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        init = run_of(tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)
        pack = run_of(
            tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "a1"
        )
        self.assertEqual(pack.returncode, 0, pack.stderr)
        packet = pack.stdout.splitlines()[0].strip()
        quiet = run_of(
            tmp, "spawn", "--adapter", "agy", "--packet", packet, "--dry-run"
        )
        self.assertEqual(quiet.returncode, 0, quiet.stderr)
        meta = load_json(tmp / ".orderfield/waves/001/spawns/a1.json")
        self.assertEqual(meta["mcp_mode"], "isolate")
        self.assertNotIn("OF_SPAWN_MCP=inherit", quiet.stderr)
        inherit = run_of(
            tmp,
            "spawn",
            "--adapter",
            "agy",
            "--packet",
            packet,
            "--dry-run",
            "--force-spawn",
            extra_env={"OF_SPAWN_MCP": "inherit"},
        )
        self.assertEqual(inherit.returncode, 0, inherit.stderr)
        self.assertIn("OF_SPAWN_MCP=inherit", inherit.stderr)
        meta = load_json(tmp / ".orderfield/waves/001/spawns/a1.json")
        self.assertEqual(meta["mcp_mode"], "inherit")


class SpawnFinalization(unittest.TestCase):
    """spawns/<child>.json ends with outcome + ended_at on every path (ERR-002)."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-fin-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        init = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)

    def pack(self, cid: str, *extra: str) -> str:
        pack = run_of(
            self.tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", cid, *extra
        )
        self.assertEqual(pack.returncode, 0, pack.stderr)
        return pack.stdout.splitlines()[0].strip()

    def meta(self, cid: str) -> dict:
        return load_json(self.tmp / f".orderfield/waves/001/spawns/{cid}.json")

    def spawn(self, packet: str, agent: str, *flags: str) -> subprocess.CompletedProcess[str]:
        return run_of(
            self.tmp, *(f for f in flags if f == "--json"),
            "spawn", "--adapter", "generic", "--packet", packet,
            *(f for f in flags if f != "--json"),
            extra_env={"OF_AGENT": agent},
        )

    def spawn_events(self, proc: subprocess.CompletedProcess[str]) -> list[dict]:
        events = []
        for line in proc.stderr.splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("event") == "spawn":
                    events.append(ev)
        return events

    def test_missing_binary_is_finalized(self) -> None:
        packet = self.pack("mb")
        proc = self.spawn(packet, str(self.tmp / "no-such-agent-binary"), "--json")
        self.assertNotEqual(proc.returncode, 0)
        meta = self.meta("mb")
        self.assertEqual(meta["outcome"], "missing_binary")
        self.assertFalse(meta["ok"])
        self.assertIn("ended_at", meta)
        events = self.spawn_events(proc)
        self.assertTrue(events, proc.stderr)
        self.assertFalse(events[-1]["ok"])
        self.assertEqual(events[-1]["outcome"], "missing_binary")

    def test_timeout_is_finalized(self) -> None:
        packet = self.pack("to")
        sleeper = self.tmp / "sleep.py"
        write_script(sleeper, "import time\ntime.sleep(10)\n")
        proc = self.spawn(packet, f"{sys.executable} {sleeper}", "--json", "--timeout", "1")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("timeout", proc.stderr)
        meta = self.meta("to")
        self.assertEqual(meta["outcome"], "timeout")
        self.assertFalse(meta["ok"])
        self.assertIn("ended_at", meta)
        self.assertEqual(meta["timeout_s"], 1)
        events = self.spawn_events(proc)
        self.assertTrue(events, proc.stderr)
        self.assertFalse(events[-1]["ok"])
        self.assertEqual(events[-1]["outcome"], "timeout")
        self.assertTrue((self.tmp / ".orderfield/waves/001/logs/to.log").is_file())

    def test_nonzero_exit_is_finalized(self) -> None:
        packet = self.pack("nz")
        failer = self.tmp / "fail.py"
        write_script(failer, "import sys\nprint('boom')\nsys.exit(3)\n")
        proc = self.spawn(packet, f"{sys.executable} {failer}", "--json")
        self.assertEqual(proc.returncode, 1, proc.stderr)  # a failed child fails the command
        meta = self.meta("nz")
        self.assertEqual(meta["outcome"], "nonzero_exit")
        self.assertEqual(meta["exit"], 3)
        self.assertFalse(meta["ok"])
        self.assertIn("ended_at", meta)
        events = self.spawn_events(proc)
        self.assertFalse(events[-1]["ok"])
        self.assertEqual(events[-1]["exit"], 3)

    def test_ok_exit_without_residual_is_done_without_residual(self) -> None:
        packet = self.pack("ok")
        okay = self.tmp / "ok.py"
        write_script(okay, "print('fine')\n")
        proc = self.spawn(packet, f"{sys.executable} {okay}", "--json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        meta = self.meta("ok")
        self.assertEqual(meta["outcome"], of.SpawnRecord.ENDED_WITHOUT_RESIDUAL)
        self.assertFalse(meta["ok"])
        self.assertFalse(meta["residual_present"])
        self.assertEqual(meta["exit"], 0)
        self.assertIn("ended_at", meta)
        event = self.spawn_events(proc)[-1]
        self.assertFalse(event["ok"])
        self.assertEqual(event["outcome"], of.SpawnRecord.ENDED_WITHOUT_RESIDUAL)

    def test_ok_exit_with_valid_residual_stays_ok(self) -> None:
        packet = self.pack("landed")
        pkt = load_json(self.tmp / ".orderfield/waves/001/packets/landed.json")
        residual = load_json(DONE)
        for key in of.PACKET_IDENTITY_FIELDS:
            residual[key] = pkt[key]
        residual["status"] = "blocked"
        dest = self.tmp / str(pkt["residual_path"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(residual, indent=2) + "\n", encoding="utf-8")
        okay = self.tmp / "ok.py"
        write_script(okay, "print('fine')\n")
        proc = self.spawn(packet, f"{sys.executable} {okay}", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        meta = self.meta("landed")
        self.assertEqual(meta["outcome"], of.SpawnRecord.OK)
        self.assertTrue(meta["ok"])
        self.assertTrue(meta["residual_present"])
        self.assertTrue(self.spawn_events(proc)[-1]["ok"])

    def test_no_started_only_metadata_survives(self) -> None:
        for cid in ("a1", "a2"):
            self.pack(cid)
        self.spawn(self.pack("a3"), str(self.tmp / "missing-bin"))
        for path in (self.tmp / ".orderfield/waves/001/spawns").glob("*.json"):
            meta = load_json(path)
            self.assertIn("outcome", meta, path)
            self.assertIn("ended_at", meta, path)
            self.assertIn("exit", meta, path)

    @unittest.skipUnless(os.name == "posix", "process groups")
    def test_timeout_finalizes_when_grandchild_keeps_stdout_open(self) -> None:
        """Leaked write-end must not leave started-only spawn metadata (#133)."""
        packet = self.pack("leak")
        pidfile = self.tmp / "leaked.pid"
        leaker = self.tmp / "leaker.py"
        write_script(
            leaker,
            f"""
            import os, time
            from pathlib import Path
            pid = os.fork()
            if pid == 0:
                os.setsid()
                Path({str(pidfile)!r}).write_text(str(os.getpid()))
                while True:
                    time.sleep(60)
            time.sleep(60)
            """,
        )
        env = {**os.environ, "OF_NO_UPDATE_CHECK": "1"}
        env.setdefault(
            "OF_LEARNINGS",
            str(Path(tempfile.gettempdir()) / "of-hermetic-learnings.json"),
        )
        for key in SPAWN_ENV_KEYS:
            env.pop(key, None)
        env["OF_AGENT"] = f"{sys.executable} {leaker}"
        proc = subprocess.run(
            [
                sys.executable,
                str(OF_PY),
                "spawn",
                "--adapter",
                "generic",
                "--packet",
                packet,
                "--timeout",
                "1",
            ],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            env=env,
            timeout=15,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("timeout", proc.stderr)
        meta = self.meta("leak")
        self.assertEqual(meta["outcome"], "timeout")
        self.assertFalse(meta["ok"])
        self.assertIn("ended_at", meta)
        self.assertIn("exit", meta)
        if pidfile.is_file():
            leaked = int(pidfile.read_text().strip())
            try:
                os.kill(leaked, 9)
            except ProcessLookupError:
                pass


class SiblingFieldPack(unittest.TestCase):
    """pack writes the packet at the physical field home (FLD-001)."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-fld-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.assertEqual(run_of(self.tmp, "init", "--mission", "first").returncode, 0)
        new = run_of(self.tmp, "new", "--mission", "second")
        self.assertEqual(new.returncode, 0, new.stderr)
        id_line = [ln for ln in new.stdout.splitlines() if ln.startswith("id=")][0]
        self.fid = id_line.split()[0].split("=", 1)[1]
        self.home = self.tmp / ".orderfield" / "fields" / self.fid
        self.assertTrue((self.home / "ORDER.json").is_file(), new.stdout)

    def of(self, *args: str) -> subprocess.CompletedProcess[str]:
        return run_of(self.tmp, "--field", self.fid, *args)

    def test_pack_handoff_spawn_collect_round_trip(self) -> None:
        pack = self.of("pack", "--slice", "s", "--role", "explorer", "--child-id", "c1")
        self.assertEqual(pack.returncode, 0, pack.stderr)
        printed = pack.stdout.splitlines()[0].strip()
        self.assertEqual(
            printed, f".orderfield/fields/{self.fid}/waves/001/packets/c1.json"
        )
        self.assertTrue((self.tmp / printed).is_file())
        self.assertFalse((self.tmp / ".orderfield" / "waves").exists())
        packet = load_json(self.tmp / printed)
        self.assertEqual(packet["residual_path"], ".orderfield/waves/001/residuals/c1.json")

        handoff = self.of("handoff", "--packet", printed)
        self.assertEqual(handoff.returncode, 0, handoff.stderr)
        self.assertTrue((self.home / "waves/001/prompts/c1.md").is_file())

        render = self.of("render", "--packet", printed)
        self.assertEqual(render.returncode, 0, render.stderr)
        start = render.stdout.find("{")
        end = render.stdout.rfind("}")
        self.assertGreater(end, start, render.stdout)
        shown = json.loads(render.stdout[start : end + 1])
        self.assertEqual(
            shown["residual_path"],
            f".orderfield/fields/{self.fid}/waves/001/residuals/c1.json",
        )
        self.assertEqual(
            shown["scratch_dir"],
            f".orderfield/fields/{self.fid}/work/scratch/c1",
        )
        if shown.get("spec_ref"):
            self.assertEqual(
                shown["spec_ref"],
                f".orderfield/fields/{self.fid}/SPEC.md",
            )
        nested = shown.get("order") or {}
        if nested.get("spec_ref"):
            self.assertEqual(
                nested["spec_ref"],
                f".orderfield/fields/{self.fid}/SPEC.md",
            )

        spawn = self.of("spawn", "--packet", printed, "--adapter", "claude", "--dry-run")
        self.assertEqual(spawn.returncode, 0, spawn.stderr)
        meta = load_json(self.home / "waves/001/spawns/c1.json")
        self.assertEqual(meta["outcome"], "dry_run")

        # child writes the canonical residual_path -> physical field home
        residual = load_json(DONE)
        for key in of.PACKET_IDENTITY_FIELDS:
            residual[key] = packet[key]
        notes = self.tmp / "notes.md"
        notes.write_text("done\n", encoding="utf-8")
        residual["result_ref"] = "notes.md"
        of.CloseEvidence.stamp(residual, notes, rollback="git checkout -- notes.md")
        res_path = self.home / "waves/001/residuals/c1.json"
        res_path.parent.mkdir(parents=True, exist_ok=True)
        res_path.write_text(json.dumps(residual), encoding="utf-8")
        collect = self.of("collect")
        self.assertEqual(collect.returncode, 0, collect.stdout + collect.stderr)
        self.assertIn("ok=1", collect.stdout)

    def test_collect_finds_leftover_canonical_residual(self) -> None:
        """#48: a child that trusted packet JSON wrote to .orderfield/waves/…"""
        pack = self.of("pack", "--slice", "s", "--role", "explorer", "--child-id", "c1")
        self.assertEqual(pack.returncode, 0, pack.stderr)
        printed = pack.stdout.splitlines()[0].strip()
        packet = load_json(self.tmp / printed)
        residual = load_json(DONE)
        for key in of.PACKET_IDENTITY_FIELDS:
            residual[key] = packet[key]
        notes = self.tmp / "notes.md"
        notes.write_text("done\n", encoding="utf-8")
        residual["result_ref"] = "notes.md"
        of.CloseEvidence.stamp(residual, notes, rollback="git checkout -- notes.md")
        leftover = self.tmp / ".orderfield/waves/001/residuals/c1.json"
        leftover.parent.mkdir(parents=True, exist_ok=True)
        leftover.write_text(json.dumps(residual), encoding="utf-8")
        self.assertFalse((self.home / "waves/001/residuals/c1.json").is_file())
        collect = self.of("collect")
        self.assertEqual(collect.returncode, 0, collect.stdout + collect.stderr)
        self.assertIn("ok=1", collect.stdout)

    def test_legacy_field_keeps_legacy_layout(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-legacy-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertEqual(run_of(tmp, "init", "--mission", "m").returncode, 0)
        pack = run_of(tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "c1")
        self.assertEqual(pack.returncode, 0, pack.stderr)
        self.assertEqual(
            pack.stdout.splitlines()[0].strip(), ".orderfield/waves/001/packets/c1.json"
        )
        self.assertTrue((tmp / ".orderfield/waves/001/packets/c1.json").is_file())


if __name__ == "__main__":
    unittest.main()


class SensorTrustProfile(unittest.TestCase):
    """Explorer/adversary/verifier: read-only commands + .orderfield writes."""

    def test_claude_sensor_allowlist(self) -> None:
        from of_adapters import SensorTrust

        # W4: writes are the child's scratch + exact residual, never .orderfield/**.
        pkt = {
            "role": "explorer",
            "scratch_dir": ".orderfield/work/scratch/e1",
            "residual_path": ".orderfield/waves/001/residuals/e1.json",
        }
        flags = SensorTrust.flags("claude", "auto-edit", pkt)
        self.assertEqual(flags[:2], ["--permission-mode", "dontAsk"])
        allowed = flags[flags.index("--allowedTools") + 1].split(",")
        for rule in ("Bash(npm test *)", "Bash(npm run lint *)", "Bash(npx tsc *)",
                     "Bash(git diff *)", "Bash(gh pr view *)", "Bash(shasum *)",
                     "Edit(./.orderfield/work/scratch/e1/**)",
                     "Write(./.orderfield/waves/001/residuals/e1.json)", "Read"):
            self.assertIn(rule, allowed)
        self.assertNotIn("Bash(*)", allowed)
        self.assertNotIn("Edit", allowed)
        self.assertNotIn("Edit(./.orderfield/**)", allowed)
        self.assertNotIn("of", SensorTrust.COMMANDS)
        self.assertFalse(any(rule.startswith("Bash(of") for rule in allowed))

    def test_roles_and_profiles(self) -> None:
        from of_adapters import SensorTrust

        for role in ("explorer", "adversary", "verifier"):
            self.assertIsNotNone(SensorTrust.flags("claude", "auto", {"role": role}))
        self.assertIsNone(SensorTrust.flags("claude", "auto-edit", {"role": "implementer"}))
        for profile in ("conservative", "plan", "yolo"):
            self.assertIsNone(SensorTrust.flags("claude", profile, {"role": "explorer"}))

    def test_qwen_opencode_codex_and_gaps(self) -> None:
        from of_adapters import SensorTrust

        pkt = {
            "role": "verifier",
            "scratch_dir": ".orderfield/work/scratch/v1",
            "residual_path": ".orderfield/waves/001/residuals/v1.json",
        }
        qwen = SensorTrust.flags("qwen", "auto-edit", pkt)
        self.assertIn("--allowed-tools=run_shell_command(npm test)", qwen)
        self.assertEqual(qwen[:2], ["--approval-mode", "auto-edit"])
        self.assertFalse(any("run_shell_command(of" in flag for flag in qwen))
        self.assertNotIn("of", SensorTrust.COMMANDS)
        # opencode v2: OPENCODE_CONFIG_CONTENT permissions enforce a sensor
        # allowlist and deny subagents by default; meta is allowlist.
        env = SensorTrust.env("opencode", "auto-edit", pkt)
        config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
        rules = config["permissions"]
        self.assertIn({"action": "edit", "resource": "*", "effect": "deny"}, rules)
        self.assertIn({"action": "shell", "resource": "*", "effect": "deny"}, rules)
        self.assertIn({"action": "subagent", "resource": "*", "effect": "deny"}, rules)
        conservative = SensorTrust.env("opencode", "conservative", pkt)
        c_rules = json.loads(conservative["OPENCODE_CONFIG_CONTENT"])["permissions"]
        self.assertNotIn({"action": "shell", "resource": "*", "effect": "deny"}, c_rules)
        self.assertIn({"action": "subagent", "resource": "*", "effect": "deny"}, c_rules)
        self.assertEqual(SensorTrust.mode("opencode", "auto-edit", pkt), "allowlist")
        self.assertIsNone(SensorTrust.speak_line("opencode", "auto-edit", pkt))
        self.assertEqual(SensorTrust.mode("codex", "auto-edit", pkt), "sandbox-workspace-write")
        for gap in ("cursor", "agy"):
            self.assertEqual(SensorTrust.mode(gap, "auto-edit", pkt), "unsupported")
            line = SensorTrust.speak_line(gap, "auto-edit", pkt)
            self.assertIn("leader re-runs", line)
            self.assertNotIn("ask the user to run", line)
        self.assertEqual(SensorTrust.mode("grok", "auto-edit", pkt), "allowlist")

    def test_grok_sensor_allowlist(self) -> None:
        from of_adapters import SensorTrust

        pkt = {
            "role": "explorer",
            "scratch_dir": ".orderfield/work/scratch/e1",
            "residual_path": ".orderfield/waves/001/residuals/e1.json",
        }
        flags = SensorTrust.flags("grok", "auto-edit", pkt)
        self.assertEqual(flags[:2], ["--permission-mode", "dontAsk"])
        self.assertNotIn("--always-approve", flags)
        allowed = [flags[i + 1] for i, tok in enumerate(flags) if tok == "--allow"]
        denied = [flags[i + 1] for i, tok in enumerate(flags) if tok == "--deny"]
        for rule in (
            "Read",
            "Grep",
            "Bash(npm test)",
            "Bash(npm test:*)",
            "Bash(git diff)",
            "Bash(git diff:*)",
            "Bash(git branch)",
            "Bash(git branch --show-current)",
            "Edit(./.orderfield/work/scratch/e1/**)",
            "Write(./.orderfield/waves/001/residuals/e1.json)",
        ):
            self.assertIn(rule, allowed)
        self.assertNotIn("Bash(git branch:*)", allowed)
        self.assertNotIn("Bash(*)", allowed)
        self.assertNotIn("Bash(of:*)", allowed)
        for rule in (
            "Bash(*;*)",
            "Bash(*&&*)",
            "Bash(*|*)",
            "Bash(*>*)",
            "Bash(git branch -d*)",
            "Bash(git branch -D*)",
            "Bash(git branch --delete*)",
            "Bash(git branch --move*)",
            "Bash(git branch --copy*)",
            "Bash(git branch --force*)",
            "Bash(git branch --edit-description*)",
            "Bash(git branch --unset-upstream*)",
            "Bash(git branch --track*)",
            "Bash(git branch --no-track*)",
            "Bash(git branch --create-reflog*)",
            "Bash(find *-delete*)",
            "WebFetch",
            "MCPTool",
        ):
            self.assertIn(rule, denied)
        self.assertEqual(SensorTrust.mode("grok", "auto-edit", pkt), "allowlist")
        self.assertIsNone(SensorTrust.speak_line("grok", "auto-edit", pkt))
        for profile in ("conservative", "plan", "yolo"):
            self.assertIsNone(SensorTrust.flags("grok", profile, pkt))
        self.assertIsNone(
            SensorTrust.flags("grok", "auto-edit", {"role": "implementer"})
        )

    def test_opencode_sensor_permissions_allowlist(self) -> None:
        from of_adapters import SensorTrust

        pkt = {
            "role": "explorer",
            "scratch_dir": ".orderfield/work/scratch/e1",
            "residual_path": ".orderfield/waves/001/residuals/e1.json",
        }
        env = SensorTrust.env("opencode", "auto-edit", pkt)
        rules = json.loads(env["OPENCODE_CONFIG_CONTENT"])["permissions"]
        actions = [(r["action"], r["resource"], r["effect"]) for r in rules]
        self.assertIn(("edit", "*", "deny"), actions)
        self.assertIn(("edit", ".orderfield/work/scratch/e1/**", "allow"), actions)
        self.assertIn(("edit", ".orderfield/waves/001/residuals/e1.json", "allow"), actions)
        self.assertLess(actions.index(("edit", "*", "deny")),
                        actions.index(("edit", ".orderfield/work/scratch/e1/**", "allow")))
        self.assertIn(("shell", "*", "deny"), actions)
        for cmd in ("npm test", "git diff", "gh pr view", "shasum"):
            self.assertIn(("shell", f"{cmd} *", "allow"), actions)
        self.assertNotIn(("shell", "of *", "allow"), actions)
        self.assertNotIn(("shell", "of", "allow"), actions)
        self.assertNotIn(("shell", "*", "allow"), actions)
        self.assertIn(("webfetch", "*", "deny"), actions)
        self.assertIn(("websearch", "*", "deny"), actions)
        self.assertIn(("subagent", "*", "deny"), actions)
        self.assertEqual(SensorTrust.mode("opencode", "auto-edit", pkt), "allowlist")
        self.assertIsNone(SensorTrust.speak_line("opencode", "auto-edit", pkt))
        nested = dict(pkt, allow_nested=True)
        nested_actions = [
            (r["action"], r["resource"], r["effect"])
            for r in json.loads(
                SensorTrust.env("opencode", "auto-edit", nested)["OPENCODE_CONFIG_CONTENT"]
            )["permissions"]
        ]
        self.assertNotIn(("subagent", "*", "deny"), nested_actions)
        self.assertIn(("shell", "*", "deny"), nested_actions)
        # non-sensor opencode children still deny subagents by default
        implementer = dict(pkt, role="implementer")
        impl_rules = json.loads(
            SensorTrust.env("opencode", "auto-edit", implementer)["OPENCODE_CONFIG_CONTENT"]
        )["permissions"]
        self.assertEqual(
            impl_rules, [{"action": "subagent", "resource": "*", "effect": "deny"}]
        )
        allowed_impl = dict(implementer, allow_nested=True)
        self.assertEqual(SensorTrust.env("opencode", "auto-edit", allowed_impl), {})

    def test_opencode_config_merges_existing_and_ignores_invalid(self) -> None:
        from of_adapters import SensorTrust

        pkt = {
            "role": "verifier",
            "scratch_dir": ".orderfield/work/scratch/v1",
            "residual_path": ".orderfield/waves/001/residuals/v1.json",
        }
        existing = json.dumps({
            "theme": "dark",
            "permissions": [
                {"action": "edit", "resource": "README.md", "effect": "allow"},
            ],
        })
        env = SensorTrust.env("opencode", "auto-edit", pkt, existing=existing)
        merged = json.loads(env["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(merged["theme"], "dark")
        self.assertEqual(
            merged["permissions"][0],
            {"action": "edit", "resource": "README.md", "effect": "allow"},
        )
        self.assertIn({"action": "edit", "resource": "*", "effect": "deny"},
                      merged["permissions"][1:])
        self.assertEqual(
            SensorTrust.env("opencode", "auto-edit", pkt, existing="{bad json"), {}
        )

    def test_opencode_shell_denies_write_and_destructive_bypasses(self) -> None:
        from of_adapters import SensorTrust

        pkt = {
            "role": "explorer",
            "scratch_dir": ".orderfield/work/scratch/e1",
            "residual_path": ".orderfield/waves/001/residuals/e1.json",
        }
        rules = json.loads(
            SensorTrust.env("opencode", "auto-edit", pkt)["OPENCODE_CONFIG_CONTENT"]
        )["permissions"]
        denied = (
            "cat README.md > out.txt",
            "cat README.md >> out.txt",
            "cat README.md 2> err.txt",
            "git diff --output=out.txt",
            "find . -delete",
            "find . -exec rm {} +",
            "git branch -D topic",
            "git branch created-topic",
            "git branch -m old new",
            "git branch -M old new",
            "git branch -c old new",
            "git branch -C old new",
            "git branch -f topic HEAD",
            "git branch -u origin/topic",
            "git branch --color=always -D topic",
            "git branch --abbrev=7 -D topic",
            "git branch --list feat*",
            "git branch --format='%(refname)'",
            "git branch --contains HEAD",
            "tee out.txt",
            "dd if=a of=b",
            "rm -rf x",
            "cat $(touch out.txt)",
            "cat `touch out.txt`",
            "cat x | tee out.txt",
            "ls; rm x",
            "ls && rm x",
            "rg --pre 'touch x' foo",
            "of patch --mission x",
            "of learn note",
            "of status",
            "of --json status",
            "of --json patch --mission x",
            "of --field ord_x learn note",
            "of collect",
        )
        for cmd in denied:
            self.assertEqual(
                opencode_effect(rules, "shell", cmd), "deny", cmd
            )
        allowed = (
            "npm test",
            "npm run lint",
            "python3 -m unittest tests.test_spawn_trust",
            "pytest -q",
            "git status --short",
            "git diff HEAD",
            "git log -n 5",
            "git show HEAD:scripts/of_adapters.py",
            "git branch",
            "git branch -a",
            "git branch --show-current",
            "git ls-files",
            "cat README.md",
            "ls -la",
            "grep -rn SensorTrust scripts",
            "rg SensorTrust scripts",
            "find . -name '*.py'",
            "head -5 README.md",
            "shasum -a 256 README.md",
            "gh pr view 1 --json title",
        )
        for cmd in allowed:
            self.assertEqual(
                opencode_effect(rules, "shell", cmd), "allow", cmd
            )

    def test_opencode_nested_child_isolates_inherited_sensor_rules(self) -> None:
        from of_adapters import SensorTrust

        parent_pkt = {
            "role": "explorer",
            "scratch_dir": ".orderfield/work/scratch/e1",
            "residual_path": ".orderfield/waves/001/residuals/e1.json",
            "allow_nested": True,
        }
        parent_raw = SensorTrust.env(
            "opencode", "auto-edit", parent_pkt, existing=""
        )["OPENCODE_CONFIG_CONTENT"]
        self.assertIn(
            '"permissions"', parent_raw
        )
        # Nested implementer (allow_nested) must not inherit parent sensor rules.
        impl_pkt = {
            "role": "implementer",
            "scratch_dir": ".orderfield/work/scratch/i1",
            "residual_path": ".orderfield/waves/001/residuals/i1.json",
            "allow_nested": True,
        }
        updates = SensorTrust.env(
            "opencode", "auto-edit", impl_pkt, existing=parent_raw
        )
        self.assertEqual(updates, {"OPENCODE_CONFIG_CONTENT": None})
        # Nested implementer without allow_nested gets only subagent deny.
        no_nest = dict(impl_pkt, allow_nested=False)
        raw = SensorTrust.env(
            "opencode", "auto-edit", no_nest, existing=parent_raw
        )["OPENCODE_CONFIG_CONTENT"]
        rules = json.loads(raw)["permissions"]
        self.assertEqual(
            rules, [{"action": "subagent", "resource": "*", "effect": "deny"}]
        )
        # Nested sensor gets its own scratch allowlist, not the parent's.
        child_sensor = {
            "role": "verifier",
            "scratch_dir": ".orderfield/work/scratch/v2",
            "residual_path": ".orderfield/waves/001/residuals/v2.json",
            "allow_nested": True,
        }
        child_raw = SensorTrust.env(
            "opencode", "auto-edit", child_sensor, existing=parent_raw
        )["OPENCODE_CONFIG_CONTENT"]
        child_rules = json.loads(child_raw)["permissions"]
        actions = [(r["action"], r["resource"], r["effect"]) for r in child_rules]
        self.assertNotIn(
            ("edit", ".orderfield/work/scratch/e1/**", "allow"), actions
        )
        self.assertIn(
            ("edit", ".orderfield/work/scratch/v2/**", "allow"), actions
        )
        self.assertNotIn(("subagent", "*", "deny"), actions)
        # Operator base config survives marker stripping on nested spawn.
        base = {
            "theme": "dark",
            "permissions": [
                {"action": "read", "resource": "*", "effect": "allow"}
            ],
        }
        marked = SensorTrust.env(
            "opencode", "auto-edit", parent_pkt,
            existing=json.dumps(base),
        )["OPENCODE_CONFIG_CONTENT"]
        restored = SensorTrust.env(
            "opencode", "auto-edit", impl_pkt, existing=marked
        )["OPENCODE_CONFIG_CONTENT"]
        self.assertEqual(json.loads(restored), base)

    def test_opencode_nested_spawn_env_strips_parent_sensor_rules(self) -> None:
        from of_adapters import SensorTrust

        tmp = Path(tempfile.mkdtemp(prefix="of-opencode-nested-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertEqual(
            run_of(tmp, "init", "--mission", "m", "--phase", "build").returncode, 0
        )
        pack = run_of(
            tmp, "pack", "--slice", "s", "--role", "implementer",
            "--child-id", "i1", "--allow-nested",
        )
        self.assertEqual(pack.returncode, 0, pack.stderr)
        packet = pack.stdout.splitlines()[0].strip()
        parent_pkt = {
            "role": "explorer",
            "scratch_dir": ".orderfield/work/scratch/e1",
            "residual_path": ".orderfield/waves/001/residuals/e1.json",
            "allow_nested": True,
        }
        parent_raw = SensorTrust.env(
            "opencode", "auto-edit", parent_pkt, existing=""
        )["OPENCODE_CONFIG_CONTENT"]
        bindir = tmp / "bin"
        bindir.mkdir()
        out = tmp / "env-dump.json"
        write_script(
            bindir / "opencode",
            "#!/usr/bin/env python3\n"
            "import json, os\n"
            "from pathlib import Path\n"
            "info = {k: os.environ.get(k) for k in ('OPENCODE_CONFIG_CONTENT',)}\n"
            f"Path({str(out)!r}).write_text(json.dumps(info), encoding='utf-8')\n",
        )
        (bindir / "opencode").chmod(0o755)
        spawned = run_of(
            tmp, "spawn", "--adapter", "opencode", "--packet", packet,
            extra_env={
                "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", ""),
                "OPENCODE_CONFIG_CONTENT": parent_raw,
            },
        )
        self.assertEqual(spawned.returncode, 1, spawned.stderr + spawned.stdout)
        dumped = load_json(out)
        self.assertIsNone(dumped["OPENCODE_CONFIG_CONTENT"])

    def test_opencode_refused_config_is_not_allowlist(self) -> None:
        from of_adapters import SensorTrust

        pkt = {
            "role": "explorer",
            "scratch_dir": ".orderfield/work/scratch/e1",
            "residual_path": ".orderfield/waves/001/residuals/e1.json",
        }
        for bad in ('{"permissions": {"edit": "allow"}}', "{bad json", "[]"):
            env = SensorTrust.env("opencode", "auto-edit", pkt, existing=bad)
            self.assertEqual(env, {}, bad)
            self.assertNotEqual(
                SensorTrust.mode("opencode", "auto-edit", pkt, existing=bad),
                "allowlist",
                bad,
            )
            line = SensorTrust.speak_line(
                "opencode", "auto-edit", pkt, existing=bad
            )
            self.assertIsNotNone(line, bad)
            self.assertIn("unconfined", line)
            self.assertNotIn("allowlist", line)
        self.assertEqual(
            SensorTrust.mode("opencode", "auto-edit", pkt, existing=""),
            "allowlist",
        )

    def test_opencode_refused_config_wave_meta_and_warning(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-opencode-refused-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertEqual(
            run_of(tmp, "init", "--mission", "m", "--phase", "explore").returncode, 0
        )
        pack = run_of(tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "s1")
        self.assertEqual(pack.returncode, 0, pack.stderr)
        packet = pack.stdout.splitlines()[0].strip()
        proc = run_of(
            tmp, "spawn", "--adapter", "opencode", "--packet", packet, "--dry-run",
            extra_env={"OPENCODE_CONFIG_CONTENT": "{bad json"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        meta = load_json(tmp / ".orderfield/waves/001/spawns/s1.json")
        self.assertNotEqual(meta.get("sensor_trust"), "allowlist")
        self.assertEqual(meta.get("sensor_trust"), "unconfined")
        self.assertIn("unconfined", proc.stderr)
        self.assertNotIn("sensor-trust allowlist", proc.stderr)

    def test_opencode_spawn_env_injects_merged_permissions(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-opencode-env-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertEqual(
            run_of(tmp, "init", "--mission", "m", "--phase", "explore").returncode, 0
        )
        pack = run_of(tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "o1")
        self.assertEqual(pack.returncode, 0, pack.stderr)
        packet = pack.stdout.splitlines()[0].strip()
        bindir = tmp / "bin"
        bindir.mkdir()
        out = tmp / "env-dump.json"
        write_script(
            bindir / "opencode",
            "#!/usr/bin/env python3\n"
            "import json, os\n"
            "from pathlib import Path\n"
            "info = {k: os.environ.get(k) for k in (\n"
            "    'OPENCODE_CONFIG_CONTENT', 'OPENCODE_DISABLE_FREE_MODELS')}\n"
            f"Path({str(out)!r}).write_text(json.dumps(info), encoding='utf-8')\n",
        )
        (bindir / "opencode").chmod(0o755)
        existing = json.dumps({
            "theme": "dark",
            "permissions": [{"action": "read", "resource": "*", "effect": "allow"}],
        })
        spawned = run_of(
            tmp,
            "spawn",
            "--adapter",
            "opencode",
            "--packet",
            packet,
            extra_env={
                "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", ""),
                "OPENCODE_CONFIG_CONTENT": existing,
            },
        )
        self.assertEqual(spawned.returncode, 1, spawned.stderr + spawned.stdout)
        dumped = load_json(out)
        self.assertEqual(dumped["OPENCODE_DISABLE_FREE_MODELS"], "1")
        config = json.loads(dumped["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(config["theme"], "dark")
        rules = config["permissions"]
        self.assertEqual(
            rules[0], {"action": "read", "resource": "*", "effect": "allow"}
        )
        actions = [(r["action"], r["resource"], r["effect"]) for r in rules]
        self.assertIn(("edit", "*", "deny"), actions)
        self.assertIn(("edit", ".orderfield/work/scratch/o1/**", "allow"), actions)
        self.assertIn(("shell", "*", "deny"), actions)
        self.assertIn(("shell", "npm test *", "allow"), actions)
        self.assertIn(("subagent", "*", "deny"), actions)

    def test_dry_run_records_sensor_meta(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-sensor-trust-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertEqual(run_of(tmp, "init", "--mission", "m", "--phase", "explore").returncode, 0)
        pack = run_of(tmp, "pack", "--slice", "s", "--role", "explorer", "--child-id", "s1")
        self.assertEqual(pack.returncode, 0, pack.stderr)
        packet = pack.stdout.splitlines()[0].strip()
        proc = run_of(tmp, "spawn", "--adapter", "claude", "--packet", packet, "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("dontAsk", dry_run_preview(proc))


class QuotaExhaustedHold(unittest.TestCase):
    """Documented quota stop → quota_exhausted + HOLD, packet intact, no retry."""

    PHRASE = "You've hit your session limit · resets 3:45pm"

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-quota-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        init = run_of(self.tmp, "init", "--mission", "m", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)
        self.bindir = self.tmp / "bin"
        self.bindir.mkdir()

    def pack(self, cid: str, *extra: str) -> tuple[str, Path]:
        pack = run_of(
            self.tmp,
            "pack",
            "--slice",
            "s",
            "--role",
            "explorer",
            "--child-id",
            cid,
            *extra,
        )
        self.assertEqual(pack.returncode, 0, pack.stderr)
        printed = pack.stdout.splitlines()[0].strip()
        path = Path(printed)
        if not path.is_absolute():
            path = self.tmp / printed
        return printed, path

    def stub(self, name: str, body: str) -> None:
        write_stub(self.bindir / name, textwrap.dedent(body))

    def stub_shell(self, name: str, body: str) -> None:
        """No interpreter startup between the 1 s budget and the phrase."""
        write_stub(self.bindir / name, "#!/bin/sh\n" + textwrap.dedent(body))

    def spawn(
        self, packet: str, adapter: str, *extra: str
    ) -> subprocess.CompletedProcess[str]:
        return run_of(
            self.tmp,
            "spawn",
            "--adapter",
            adapter,
            "--packet",
            packet,
            *extra,
            extra_env={
                "PATH": str(self.bindir) + os.pathsep + os.environ.get("PATH", "")
            },
        )

    def test_phrases_are_adapter_scoped(self) -> None:
        from of_adapters import QuotaSignal

        self.assertTrue(QuotaSignal.hit("claude", self.PHRASE))
        self.assertTrue(
            QuotaSignal.hit("agy", "Your AI credits balance is too low to continue.")
        )
        self.assertTrue(
            QuotaSignal.hit(
                "agy",
                "Your organization's prepaid balance is insufficient. Contact your administrator to add funds.",
            )
        )
        self.assertFalse(
            QuotaSignal.hit(
                "claude", "You've used 85% of your session limit · resets 3:45pm"
            )
        )
        for name in ("codex", "cursor", "grok", "opencode", "orca", "qwen", "generic"):
            self.assertNotIn(name, QuotaSignal.PHRASES)
            self.assertFalse(QuotaSignal.hit(name, self.PHRASE))
        self.assertEqual(
            of.SpawnRecord.outcome_for(1, False, adapter="claude", output=self.PHRASE),
            (of.SpawnRecord.QUOTA_EXHAUSTED, False),
        )
        self.assertEqual(
            of.SpawnRecord.outcome_for(1, False, adapter="generic", output=self.PHRASE),
            ("nonzero_exit", False),
        )
        self.assertEqual(
            of.SpawnRecord.outcome_for(0, False, adapter="claude", output=self.PHRASE),
            (of.SpawnRecord.ENDED_WITHOUT_RESIDUAL, False),
        )
        self.assertEqual(
            of.SpawnRecord.outcome_for(0, True, adapter="claude", output=self.PHRASE),
            (of.SpawnRecord.OK, True),
        )
        self.assertEqual(
            of.SpawnRecord.outcome_for(
                None, False, adapter="claude", output=self.PHRASE, timed_out=True
            ),
            (of.SpawnRecord.QUOTA_EXHAUSTED, False),
        )
        self.assertEqual(
            of.SpawnRecord.outcome_for(
                None, False, adapter="claude", output="still working", timed_out=True
            ),
            ("timeout", False),
        )
        self.assertEqual(
            of.SpawnRecord.outcome_for(
                1, True, adapter="claude", output=self.PHRASE
            ),
            ("nonzero_exit", False),
        )

    def test_fake_claude_quota_is_hold_without_retry(self) -> None:
        counter = self.tmp / "runs"
        self.stub(
            "claude",
            f"""\
            import pathlib, sys
            p = pathlib.Path({str(counter)!r})
            n = int(p.read_text()) if p.exists() else 0
            p.write_text(str(n + 1))
            print({self.PHRASE!r})
            sys.exit(1)
            """,
        )
        printed, packet = self.pack("q1")
        before = packet.read_bytes()
        proc = self.spawn(printed, "claude")
        self.assertEqual(proc.returncode, 1, proc.stderr + proc.stdout)
        meta = load_json(self.tmp / ".orderfield/waves/001/spawns/q1.json")
        self.assertEqual(meta["outcome"], "quota_exhausted")
        self.assertFalse(meta["ok"])
        self.assertEqual(meta["exit"], 1)
        self.assertEqual(counter.read_text(encoding="utf-8"), "1")
        self.assertEqual(packet.read_bytes(), before)
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("outcome=quota_exhausted", status.stdout)
        self.assertIn("HOLD", status.stdout)
        self.assertIn("no automatic retry", status.stdout)
        resume = run_of(self.tmp, "resume", "--json")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        doc = json.loads(resume.stdout)
        self.assertEqual(doc["action"], "hold")
        self.assertEqual(doc["reason_code"], "quota_exhausted")
        self.assertEqual(doc["targets"][0]["argv"], [])
        self.assertTrue(doc["targets"][0]["packet"])
        self.assertEqual(counter.read_text(encoding="utf-8"), "1")
        self.assertEqual(packet.read_bytes(), before)

    def test_generic_quoting_the_phrase_stays_nonzero_exit(self) -> None:
        script = self.tmp / "fail.py"
        script.write_text(
            f"import sys\nprint({self.PHRASE!r})\nsys.exit(1)\n", encoding="utf-8"
        )
        printed, _packet = self.pack("g1")
        proc = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            printed,
            extra_env={"OF_AGENT": f"{sys.executable} {script}"},
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        meta = load_json(self.tmp / ".orderfield/waves/001/spawns/g1.json")
        self.assertEqual(meta["outcome"], "nonzero_exit")

    def test_unrelated_claude_failure_stays_spawn_next(self) -> None:
        self.stub(
            "claude",
            """\
            import sys
            print("boom")
            sys.exit(3)
            """,
        )
        printed, _packet = self.pack("b1")
        proc = self.spawn(printed, "claude")
        self.assertEqual(proc.returncode, 1, proc.stderr + proc.stdout)
        meta = load_json(self.tmp / ".orderfield/waves/001/spawns/b1.json")
        self.assertEqual(meta["outcome"], "nonzero_exit")
        resume = run_of(self.tmp, "resume", "--json")
        self.assertEqual(resume.returncode, 0, resume.stderr)
        doc = json.loads(resume.stdout)
        self.assertEqual(doc["action"], "spawn")
        self.assertTrue(any("spawn" in (t.get("argv") or []) for t in doc["targets"]))

    def test_timeout_with_documented_phrase_is_quota(self) -> None:
        # A shell stub prints immediately; 3 s leaves room for process start
        # under a loaded parallel runner. A 1 s budget raced the print and
        # sometimes produced plain `timeout`, not `quota_exhausted`.
        self.stub_shell(
            "claude",
            f'printf "%s\\n" "{self.PHRASE}"\n'
            "sleep 30\n",
        )
        printed, _packet = self.pack("t1")
        proc = self.spawn(printed, "claude", "--timeout", "3")
        self.assertEqual(proc.returncode, 1, proc.stderr + proc.stdout)
        meta = load_json(self.tmp / ".orderfield/waves/001/spawns/t1.json")
        self.assertEqual(meta["outcome"], "quota_exhausted")
        status = run_of(self.tmp, "status")
        self.assertIn("outcome=quota_exhausted", status.stdout)
        self.assertIn("HOLD", status.stdout)
