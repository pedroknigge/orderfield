#!/usr/bin/env python3
"""Consented per-task model hints. Not a router. Not a silent switch."""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import of  # noqa: E402  — shipped kernel, not a copy
from tests._fixtures import (
    packet_path,
)


OF_PY = SCRIPTS / "of.py"


def run_of(
    cwd: Path,
    *args: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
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
    )


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))




class AdapterHintsUnit(unittest.TestCase):
    def test_role_does_not_invent_a_hint_without_consent(self) -> None:
        order = {"adapter_hints": {}}
        self.assertIsNone(
            of.AdapterHints.resolve_pack(order, 1, "explorer")
        )
        self.assertIsNone(of.AdapterHints.resolve_pack({}, 1, "explorer"))

    def test_field_consent_maps_explorer_cheap_implementer_frontier(self) -> None:
        order = {"adapter_hints": {"consent": "field"}}
        self.assertEqual(
            of.AdapterHints.resolve_pack(order, 1, "explorer"),
            {"tier": "cheap"},
        )
        self.assertEqual(
            of.AdapterHints.resolve_pack(order, 1, "implementer"),
            {"tier": "frontier"},
        )

    def test_wave_consent_does_not_inherit_on_the_next_wave(self) -> None:
        order = {"adapter_hints": {"consent": "wave", "wave": 1}}
        self.assertEqual(
            of.AdapterHints.resolve_pack(order, 1, "explorer"),
            {"tier": "cheap"},
        )
        self.assertIsNone(of.AdapterHints.resolve_pack(order, 2, "explorer"))

    def test_pack_flags_are_explicit_consent(self) -> None:
        self.assertEqual(
            of.AdapterHints.resolve_pack({}, 1, "verifier", pack_tier="cheap"),
            {"tier": "cheap"},
        )
        self.assertEqual(
            of.AdapterHints.resolve_pack(
                {}, 1, "explorer", pack_model="gpt-5.4"
            ),
            {"model": "gpt-5.4"},
        )

    def test_claude_tier_alias_codex_needs_model(self) -> None:
        cheap = {"adapter_hints": {"tier": "cheap"}}
        named = {"adapter_hints": {"tier": "cheap", "model": "gpt-5-mini"}}
        self.assertEqual(of.AdapterHints.spawn_model("claude", cheap), "haiku")
        self.assertIsNone(of.AdapterHints.spawn_model("codex", cheap))
        self.assertEqual(of.AdapterHints.spawn_model("codex", named), "gpt-5-mini")
        self.assertIsNone(of.AdapterHints.spawn_model("cursor", cheap))
        self.assertEqual(of.AdapterHints.spawn_model("cursor", named), "gpt-5-mini")
        self.assertIsNone(of.AdapterHints.spawn_model("grok", cheap))
        self.assertEqual(of.AdapterHints.spawn_model("grok", named), "gpt-5-mini")
        self.assertIsNone(of.AdapterHints.spawn_model("agy", cheap))
        self.assertEqual(of.AdapterHints.spawn_model("agy", named), "gpt-5-mini")
        self.assertIsNone(of.AdapterHints.spawn_model("orca", named))
        self.assertIsNone(of.AdapterHints.spawn_model("qwen", named))

    def test_cursor_tier_only_refuses_named_model_or_alias_ok(self) -> None:
        cheap = {"adapter_hints": {"tier": "cheap"}}
        frontier = {"adapter_hints": {"tier": "frontier"}}
        named = {"adapter_hints": {"tier": "frontier", "model": "grok-4.6"}}
        with patch("sys.stderr", new=StringIO()) as err:
            with self.assertRaises(SystemExit):
                of.AdapterHints.require_named_model("cursor", cheap, verb="spawn")
            self.assertIn("no cheap alias", err.getvalue())
        with patch("sys.stderr", new=StringIO()) as err:
            with self.assertRaises(SystemExit):
                of.AdapterHints.spawn_flags("cursor", frontier)
            text = err.getvalue()
            self.assertIn("no frontier alias", text)
            self.assertIn("pass --model", text)
        self.assertEqual(
            of.AdapterHints.spawn_flags("cursor", named),
            ["--model", "grok-4.6"],
        )
        of.AdapterHints.require_named_model("claude", frontier, verb="pack")
        of.AdapterHints.require_named_model("grok", cheap, verb="spawn")
        of.AdapterHints.require_named_model(None, frontier, verb="pack")

    def test_apply_patch_refuses_tier_without_consent(self) -> None:
        order: dict = {}
        with self.assertRaises(SystemExit):
            of.AdapterHints.apply_patch(order, 1, tier="cheap")

    def test_apply_patch_off_clears(self) -> None:
        order = {"adapter_hints": {"consent": "field", "tier": "cheap"}}
        self.assertTrue(of.AdapterHints.apply_patch(order, 1, consent="off"))
        self.assertNotIn("adapter_hints", order)


class AdapterHintsCli(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-model-hints-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "model hints", "--phase", "explore")
        self.assertEqual(r.returncode, 0, r.stderr)

    def _pack(self, child: str, role: str = "explorer", *extra: str) -> subprocess.CompletedProcess[str]:
        return run_of(
            self.tmp,
            "pack",
            "--slice",
            "map files, do not decide the phase",
            "--role",
            role,
            "--child-id",
            child,
            *extra,
        )

    def _spawn_argv(self, child: str, adapter: str, wave: int = 1) -> str:
        pkt = f".orderfield/waves/{wave:03d}/packets/{child}.json"
        r = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            adapter,
            "--packet",
            pkt,
            "--dry-run",
        )
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        return r.stdout

    def test_no_consent_writes_no_hint_and_spawn_stays_silent(self) -> None:
        r = self._pack("plain")
        self.assertEqual(r.returncode, 0, r.stderr)
        packet = load_json(packet_path(self.tmp, "plain"))
        self.assertNotIn("adapter_hints", packet)
        self.assertNotIn("adapter_hints=", r.stdout)
        for adapter in ("claude", "grok", "agy"):
            out = self._spawn_argv("plain", adapter)
            self.assertNotIn("--model", out, adapter)

    def test_pack_model_tier_is_per_packet_consent(self) -> None:
        r = self._pack("cheap1", "explorer", "--model-tier", "cheap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("adapter_hints=cheap", r.stdout)
        packet = load_json(packet_path(self.tmp, "cheap1"))
        self.assertEqual(
            packet["adapter_hints"], {"tier": "cheap", "effort": "medium"}
        )
        out = self._spawn_argv("cheap1", "claude")
        self.assertIn("--model", out)
        self.assertIn("haiku", out)

    def test_field_consent_inherits_role_tier(self) -> None:
        r = run_of(self.tmp, "patch", "--model-hints", "field")
        self.assertEqual(r.returncode, 0, r.stderr)
        order = load_json(self.tmp / ".orderfield" / "ORDER.json")
        self.assertEqual(order["adapter_hints"]["consent"], "field")
        r = self._pack("e1", "explorer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            load_json(packet_path(self.tmp, "e1"))["adapter_hints"],
            {"tier": "cheap", "effort": "medium"},
        )
        r = self._pack("i1", "implementer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            load_json(packet_path(self.tmp, "i1"))["adapter_hints"],
            {"tier": "frontier", "effort": "medium"},
        )
        claude = self._spawn_argv("i1", "claude")
        self.assertIn("opus", claude)

    def test_wave_consent_stops_after_next_wave(self) -> None:
        r = run_of(self.tmp, "patch", "--model-hints", "wave")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self._pack("w1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            load_json(packet_path(self.tmp, "w1"))["adapter_hints"]["tier"],
            "cheap",
        )
        r = run_of(self.tmp, "patch", "--mission", "a different field")
        self.assertEqual(r.returncode, 0, r.stderr)
        nxt = run_of(self.tmp, "next-wave")
        self.assertEqual(nxt.returncode, 0, nxt.stderr)
        r = self._pack("w2")
        self.assertEqual(r.returncode, 0, r.stderr)
        later = load_json(packet_path(self.tmp, "w2", wave=2))
        self.assertNotIn("adapter_hints", later)

    def test_explicit_model_passthrough_and_unsupported_noop(self) -> None:
        r = self._pack(
            "named",
            "explorer",
            "--model-tier",
            "frontier",
            "--model",
            "gpt-5.4",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        packet = load_json(packet_path(self.tmp, "named"))
        self.assertEqual(
            packet["adapter_hints"],
            {"tier": "frontier", "model": "gpt-5.4", "effort": "medium"},
        )
        for adapter in ("claude", "codex", "cursor", "grok", "agy", "opencode"):
            out = self._spawn_argv("named", adapter)
            self.assertIn("--model", out, adapter)
            self.assertIn("gpt-5.4", out, adapter)
        for adapter in ("orca", "qwen"):
            out = self._spawn_argv("named", adapter)
            self.assertNotIn("--model", out, adapter)
        generic = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "generic",
            "--packet",
            ".orderfield/waves/001/packets/named.json",
            "--dry-run",
            extra_env={"OF_AGENT": "my-agent --headless"},
        )
        self.assertEqual(generic.returncode, 0, generic.stderr)
        self.assertNotIn("--model", generic.stdout)

    def test_codex_tier_only_is_noop_argv(self) -> None:
        r = self._pack("tieronly", "explorer", "--model-tier", "cheap")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self._spawn_argv("tieronly", "codex")
        self.assertNotIn("--model", out)
        out = self._spawn_argv("tieronly", "grok")
        self.assertNotIn("--model", out)
        out = self._spawn_argv("tieronly", "agy")
        self.assertNotIn("--model", out)

    def test_cursor_tier_only_refuses_spawn_named_model_passes(self) -> None:
        r = self._pack("tieronly", "synthesizer", "--model-tier", "frontier")
        self.assertEqual(r.returncode, 0, r.stderr)
        pkt = ".orderfield/waves/001/packets/tieronly.json"
        refused = run_of(
            self.tmp, "spawn", "--adapter", "cursor", "--packet", pkt, "--dry-run"
        )
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("no frontier alias", refused.stderr)
        self.assertIn("pass --model", refused.stderr)
        self.assertIn("refusing spawn", refused.stderr)
        claude = self._spawn_argv("tieronly", "claude")
        self.assertIn("--model", claude)
        self.assertIn("opus", claude)
        r = self._pack(
            "named",
            "synthesizer",
            "--model-tier",
            "frontier",
            "--model",
            "grok-4.6",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self._spawn_argv("named", "cursor")
        self.assertIn("--model", out)
        self.assertIn("grok-4.6", out)

    def test_cursor_harness_pack_tier_only_refuses(self) -> None:
        pinned = run_of(self.tmp, "patch", "--harness", "cursor")
        self.assertEqual(pinned.returncode, 0, pinned.stderr)
        r = self._pack("pinned", "implementer", "--model-tier", "frontier")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no frontier alias", r.stderr)
        self.assertIn("pass --model", r.stderr)
        self.assertFalse(packet_path(self.tmp, "pinned").is_file())
        ok = self._pack(
            "okcursor",
            "implementer",
            "--model-tier",
            "frontier",
            "--model",
            "grok-4.6",
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(
            load_json(packet_path(self.tmp, "okcursor"))["adapter_hints"],
            {"tier": "frontier", "model": "grok-4.6", "effort": "medium"},
        )

    def test_patch_tier_without_consent_dies(self) -> None:
        r = run_of(self.tmp, "patch", "--model-tier", "cheap")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("consent first", r.stderr)
        order = load_json(self.tmp / ".orderfield" / "ORDER.json")
        self.assertNotIn("adapter_hints", order)

    def test_patch_off_clears_and_later_pack_is_silent(self) -> None:
        r = run_of(
            self.tmp, "patch", "--model-hints", "field", "--model-tier", "cheap"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(self.tmp, "patch", "--model-hints", "off")
        self.assertEqual(r.returncode, 0, r.stderr)
        order = load_json(self.tmp / ".orderfield" / "ORDER.json")
        self.assertNotIn("adapter_hints", order)
        r = self._pack("after")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("adapter_hints", load_json(packet_path(self.tmp, "after")))

    def test_agy_slug_dry_run_emits_one_effort(self) -> None:
        packed = self._pack(
            "neon", "explorer", "--model", "gemini-4-neon-high"
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        self.assertIn("adapter_hints=gemini-4-neon-high", packed.stdout)
        self.assertNotIn("adapter_hints=gemini-4-neon-high medium", packed.stdout)
        out = self._spawn_argv("neon", "agy")
        argv = shlex.split(out.split("dry-run argv:\n", 1)[1])
        self.assertEqual(Path(argv[0]).stem, "agy")
        self.assertEqual(argv[argv.index("--model") + 1], "gemini-4-neon-high")
        self.assertNotIn("--effort", argv)
        packed_x = self._pack(
            "xhigh", "explorer", "--model", "gemini-4-neon-xhigh"
        )
        self.assertEqual(packed_x.returncode, 0, packed_x.stderr)
        out_x = self._spawn_argv("xhigh", "agy")
        argv_x = shlex.split(out_x.split("dry-run argv:\n", 1)[1])
        self.assertEqual(Path(argv_x[0]).stem, "agy")
        self.assertEqual(argv_x[argv_x.index("--model") + 1], "gemini-4-neon-xhigh")
        self.assertNotIn("--effort", argv_x)

    def test_invalid_model_dies(self) -> None:
        r = self._pack("bad", "explorer", "--model", "has space")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("model id", r.stderr)

    def test_doctor_names_pass_and_noop(self) -> None:
        r = run_of(self.tmp, "doctor")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("model_hints", r.stdout)
        self.assertIn("agy,claude,codex,cursor,grok,opencode", r.stdout)
        self.assertIn("task-create has no --model", r.stdout)
        self.assertIn("cheap=haiku", r.stdout)
        self.assertIn("refuse      cursor tier-only", r.stdout)
        self.assertIn("catalog", r.stdout)
        self.assertIn("model-catalog.md", r.stdout)
        self.assertIn("not a token budget", r.stdout)

    def test_status_prints_consented_hints(self) -> None:
        r = run_of(self.tmp, "patch", "--model-hints", "field", "--model-tier", "cheap")
        self.assertEqual(r.returncode, 0, r.stderr)
        status = run_of(self.tmp, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("model_hints field cheap", status.stdout)


class AdapterHintsArgv(unittest.TestCase):
    def setUp(self) -> None:
        self.residual = Path("/tmp/of-residual.json")
        self._trust = os.environ.pop("OF_TRUST", None)

    def tearDown(self) -> None:
        if self._trust is None:
            os.environ.pop("OF_TRUST", None)
        else:
            os.environ["OF_TRUST"] = self._trust

    def argv(self, adapter: str, packet: dict) -> list:
        return of.build_spawn_argv(
            adapter, "PROMPT", packet, self.residual, dry_run=True
        )

    def test_default_packet_never_adds_model(self) -> None:
        packet = {"child_id": "c1", "budget": {"seconds": 60}}
        for adapter in of.ADAPTER_ORDER:
            if adapter == "generic":
                continue
            joined = " ".join(self.argv(adapter, packet))
            self.assertNotIn("--model", joined, adapter)

    def test_qwen_stays_without_model_even_when_hinted(self) -> None:
        packet = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"tier": "cheap", "model": "haiku"},
        }
        argv = self.argv("qwen", packet)
        self.assertNotIn("--model", argv)
        self.assertNotIn("-m", argv)

    def test_grok_agy_named_model_precedes_dash_p(self) -> None:
        packet = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"model": "grok-4.5"},
        }
        grok = self.argv("grok", packet)
        self.assertEqual(grok[grok.index("--model") + 1], "grok-4.5")
        self.assertLess(grok.index("--model"), grok.index("-p"))
        agy_pkt = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"model": "gemini-3.5-flash-medium"},
        }
        agy = self.argv("agy", agy_pkt)
        self.assertEqual(agy[agy.index("--model") + 1], "gemini-3.5-flash-medium")
        self.assertNotIn("--effort", agy)
        self.assertLess(agy.index("--model"), agy.index("-p"))

    def test_grok_agy_without_consent_stay_unchanged(self) -> None:
        packet = {"child_id": "c1", "budget": {"seconds": 60}}
        hinted = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"tier": "cheap"},
        }
        for adapter in ("grok", "agy"):
            bare = self.argv(adapter, packet)
            self.assertNotIn("--model", bare, adapter)
            self.assertEqual(self.argv(adapter, hinted), bare, adapter)

    def test_cursor_tier_only_argv_dies_named_passes(self) -> None:
        hinted = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"tier": "frontier"},
        }
        named = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"tier": "frontier", "model": "grok-4.6"},
        }
        with self.assertRaises(SystemExit):
            self.argv("cursor", hinted)
        argv = self.argv("cursor", named)
        self.assertEqual(argv[argv.index("--model") + 1], "grok-4.6")

    def test_opencode_named_model_precedes_prompt_and_runs_standalone(self) -> None:
        packet = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"model": "opencode-go/glm-5.3-flash"},
        }
        argv = self.argv("opencode", packet)
        self.assertIn("--standalone", argv)
        self.assertIn("--archived", argv)
        self.assertEqual(argv[argv.index("--model") + 1], "opencode-go/glm-5.3-flash")
        self.assertLess(argv.index("--model"), argv.index("PROMPT"))

    def test_agy_no_server_and_named_model_stay_before_dash_p(self) -> None:
        packet = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"model": "gemini-3.5-flash-medium"},
        }
        argv = self.argv("agy", packet)
        self.assertIn("--no-server", argv)
        self.assertEqual(argv[argv.index("--model") + 1], "gemini-3.5-flash-medium")
        self.assertLess(argv.index("--no-server"), argv.index("-p"))
        self.assertLess(argv.index("--model"), argv.index("-p"))

    def test_codex_named_model_keeps_write_floor_review_and_schema(self) -> None:
        packet = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"model": "gpt-5.4"},
        }
        argv = self.argv("codex", packet)
        self.assertEqual(argv[argv.index("--model") + 1], "gpt-5.4")
        self.assertNotIn("--sandbox", argv)
        self.assertIn("--approve-for-me", argv)
        self.assertIn("--output-schema", argv)
        self.assertLess(argv.index("--model"), argv.index("PROMPT"))
        self.assertLess(argv.index("--approve-for-me"), argv.index("PROMPT"))

    def test_opencode_tier_only_stays_noop(self) -> None:
        packet = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"tier": "cheap"},
        }
        argv = self.argv("opencode", packet)
        self.assertNotIn("--model", argv)
        self.assertNotIn("-m", argv)

    def test_opencode_children_disable_free_endpoints_by_default(self) -> None:
        from of_adapters import spawn_env

        env = spawn_env("opencode", parent={})
        self.assertEqual(env.get("OPENCODE_DISABLE_FREE_MODELS"), "1")
        optin = spawn_env("opencode", parent={"OF_SPAWN_FREE_MODELS": "1"})
        self.assertNotIn("OPENCODE_DISABLE_FREE_MODELS", optin)
        other = spawn_env("claude", parent={})
        self.assertNotIn("OPENCODE_DISABLE_FREE_MODELS", other)


class AgyEffortArgv(unittest.TestCase):
    """agy emits one effort channel. A suffix on the model id owns it."""

    def argv(self, packet: dict) -> list:
        return of.build_spawn_argv(
            "agy", "PROMPT", packet, Path("/tmp/of-residual.json"), dry_run=True
        )

    def test_model_emits_default_medium_effort(self) -> None:
        packet = {
            "child_id": "c1",
            "budget": {"seconds": 3300},
            "adapter_hints": {"model": "gemini-3.8-flash"},
        }
        argv = self.argv(packet)
        self.assertEqual(argv[argv.index("--model") + 1], "gemini-3.8-flash")
        self.assertEqual(argv[argv.index("--effort") + 1], "medium")
        self.assertEqual(argv[argv.index("--print-timeout") + 1], "0s")
        self.assertLess(argv.index("--effort"), argv.index("-p"))
        self.assertLess(argv.index("--print-timeout"), argv.index("-p"))

    def test_packet_effort_high_passes(self) -> None:
        packet = {
            "child_id": "c1",
            "budget": {"seconds": 90},
            "adapter_hints": {"model": "gemini-3.8-flash", "effort": "high"},
        }
        argv = self.argv(packet)
        self.assertEqual(argv[argv.index("--effort") + 1], "high")
        self.assertEqual(argv[argv.index("--print-timeout") + 1], "0s")

    def test_print_timeout_follows_only_an_explicit_limit(self) -> None:
        argv = of.build_spawn_argv(
            "agy", "PROMPT", {"child_id": "c1", "budget": {"seconds": 600}},
            Path("/tmp/of-residual.json"), dry_run=True, timeout_s=90,
        )
        self.assertEqual(argv[argv.index("--print-timeout") + 1], "1m30s")

    def test_unknown_effort_dies_before_spawn(self) -> None:
        packet = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"model": "gemini-3.8-flash", "effort": "turbo"},
        }
        with self.assertRaises(SystemExit):
            self.argv(packet)

    def test_harness_refuse_hint_names_effort(self) -> None:
        from of.cli.wave import SpawnResidual

        hint = SpawnResidual.harness_refuse_hint(
            'error: invalid model selection (--model "gemini-3.8-flash" --effort ""): '
            "--model gemini-3.8-flash requires --effort (available: low, medium, high)"
        )
        self.assertIsNotNone(hint)
        assert hint is not None
        self.assertIn("requires --effort", hint)

    def test_xhigh_and_max_on_a_bare_model_pass(self) -> None:
        for effort in ("xhigh", "max"):
            packet = {
                "child_id": "c1",
                "budget": {"seconds": 60},
                "adapter_hints": {"model": "gemini-4-neon", "effort": effort},
            }
            argv = self.argv(packet)
            self.assertEqual(argv[argv.index("--model") + 1], "gemini-4-neon")
            self.assertEqual(argv[argv.index("--effort") + 1], effort)

    def test_slug_effort_omits_the_flag(self) -> None:
        conflict = {
            "child_id": "c1",
            "budget": {"seconds": 600},
            "adapter_hints": {"model": "gemini-4-neon-high", "effort": "medium"},
        }
        with self.assertRaises(SystemExit):
            self.argv(conflict)
        owned = {
            "child_id": "c1",
            "budget": {"seconds": 600},
            "adapter_hints": {"model": "gemini-4-neon-xhigh"},
        }
        argv = self.argv(owned)
        self.assertEqual(argv[argv.index("--model") + 1], "gemini-4-neon-xhigh")
        self.assertNotIn("--effort", argv)
        self.assertEqual(argv[argv.index("--print-timeout") + 1], "0s")
        agreed = {
            "child_id": "c1",
            "budget": {"seconds": 60},
            "adapter_hints": {"model": "gemini-4-neon-high", "effort": "high"},
        }
        argv = self.argv(agreed)
        self.assertEqual(argv[argv.index("--model") + 1], "gemini-4-neon-high")
        self.assertNotIn("--effort", argv)

    def test_xhigh_hint_validates_on_the_packet_schema(self) -> None:
        schema = json.loads(
            (ROOT / "schemas" / "packet.schema.json").read_text(encoding="utf-8")
        )["properties"]["adapter_hints"]
        self.assertEqual(
            of.validate_schema(
                {"model": "gemini-4-neon", "effort": "xhigh"}, schema, "hints"
            ),
            [],
        )
        self.assertEqual(
            of.validate_schema(
                {"model": "gemini-4-hydrogen", "effort": "max"}, schema, "hints"
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
