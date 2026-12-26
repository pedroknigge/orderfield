#!/usr/bin/env python3
"""Adapter resume/continue only when residual already has a session id."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import of  # noqa: E402
sys.path.insert(0, str(ROOT / "tests"))
from _harness import write_stub  # noqa: E402

OF_PY = SCRIPTS / "of.py"
DONE = ROOT / "assets" / "fixtures" / "residual.done.json"
RESIDUAL_SCHEMA = ROOT / "schemas" / "residual.schema.json"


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
    env.pop("OF_TRUST", None)
    env.pop("OF_ADAPTER", None)
    env.pop("OF_AGENT", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(OF_PY), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=env,
    )


class AdapterResumeGate(unittest.TestCase):
    """Cold residual no-ops. Real session_id resumes. Never invent. Never --continue."""

    def setUp(self) -> None:
        self._trust = os.environ.get("OF_TRUST")
        os.environ.pop("OF_TRUST", None)
        self.packet = {"child_id": "c1", "budget": {"seconds": 60}}
        self.residual_path = Path("/tmp/of-adapter-resume-residual.json")

    def tearDown(self) -> None:
        if self._trust is None:
            os.environ.pop("OF_TRUST", None)
        else:
            os.environ["OF_TRUST"] = self._trust

    def argv(
        self,
        adapter: str,
        residual: dict | None = None,
        prior_meta: dict | None = None,
    ) -> list:
        return of.build_spawn_argv(
            adapter,
            "PROMPT",
            self.packet,
            self.residual_path,
            dry_run=True,
            residual=residual,
            prior_meta=prior_meta,
        )

    def test_session_id_reads_residual_only(self) -> None:
        self.assertEqual(of.AdapterResume.session_id(None), "")
        self.assertEqual(of.AdapterResume.session_id({}), "")
        self.assertEqual(of.AdapterResume.session_id({"session_id": "  "}), "")
        self.assertEqual(of.AdapterResume.session_id({"session_id": "-1"}), "")
        self.assertEqual(of.AdapterResume.session_id({"session_id": "0"}), "")
        self.assertEqual(
            of.AdapterResume.session_id({"session_id": "sess_abc"}),
            "sess_abc",
        )
        self.assertEqual(
            of.AdapterResume.session_id({"origin": {"session_id": "leader"}}),
            "",
        )

    def test_cold_residual_is_fresh_spawn(self) -> None:
        for adapter in ("claude", "cursor", "codex", "agy", "grok"):
            with self.subTest(adapter=adapter, residual=None):
                argv = self.argv(adapter)
                self.assertNotIn("--resume", argv)
                self.assertNotIn("--continue", argv)
                self.assertNotIn("-c", argv)
            with self.subTest(adapter=adapter, residual="empty"):
                argv = self.argv(adapter, {"status": "done"})
                self.assertNotIn("--resume", argv)
                self.assertNotIn("--continue", argv)

    def test_session_id_emits_resume_for_documented_adapters(self) -> None:
        residual = {"session_id": "sess_abc"}
        claude = self.argv("claude", residual)
        self.assertIn("--resume", claude)
        self.assertEqual(claude[claude.index("--resume") + 1], "sess_abc")
        self.assertLess(claude.index("--resume"), claude.index("-p"))
        self.assertNotIn("--continue", claude)
        cursor = self.argv("cursor", residual)
        self.assertIn("--resume", cursor)
        self.assertEqual(cursor[cursor.index("--resume") + 1], "sess_abc")
        self.assertLess(cursor.index("--resume"), cursor.index("-p"))
        self.assertNotIn("--continue", cursor)

    def test_session_id_resume_shapes_per_adapter(self) -> None:
        residual = {"session_id": "sess_abc"}
        codex = self.argv("codex", residual)
        # codex resume is a subcommand: `codex exec resume <id> ...`
        self.assertEqual(
            codex[codex.index("exec"): codex.index("exec") + 4],
            ["exec", "--approve-for-me", "resume", "sess_abc"],
        )
        self.assertLess(codex.index("resume"), codex.index("PROMPT"))
        grok = self.argv("grok", residual)
        self.assertEqual(grok[grok.index("--resume") + 1], "sess_abc")
        self.assertLess(grok.index("--resume"), grok.index("-p"))
        agy = self.argv("agy", residual)
        self.assertEqual(agy[agy.index("--conversation") + 1], "sess_abc")
        self.assertLess(agy.index("--conversation"), agy.index("-p"))
        self.assertEqual(
            of.AdapterResume.argv_flags(
                "agy", {"session_id": "sess_abc", "session_adapter": "agy"}
            ),
            ["--conversation", "sess_abc"],
        )
        qwen = self.argv("qwen", residual)
        self.assertEqual(qwen[qwen.index("--resume") + 1], "sess_abc")
        self.assertLess(qwen.index("--resume"), qwen.index("PROMPT"))
        opencode = self.argv("opencode", residual)
        self.assertEqual(opencode[opencode.index("--session") + 1], "sess_abc")
        self.assertLess(opencode.index("--session"), opencode.index("PROMPT"))

    def test_session_id_omits_unwired_resume(self) -> None:
        residual = {"session_id": "sess_abc"}
        for adapter in ("orca", "generic"):
            with self.subTest(adapter=adapter):
                argv = self.argv(adapter, residual)
                self.assertNotIn("--resume", argv)
                self.assertNotIn("--continue", argv)
                self.assertIn(adapter, of.AdapterResume.OMIT)

    def test_claude_resume_never_opts_out_of_account_switch_guard(self) -> None:
        for profile in ("conservative", "plan", "auto-edit", "auto", "yolo"):
            os.environ["OF_TRUST"] = profile
            argv = self.argv("claude", {"session_id": "sess_abc"})
            self.assertNotIn("--allow-account-switch", argv)
            self.assertNotIn(
                "CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG", " ".join(argv)
            )
        self.assertIn("--resume", argv)

    def test_codex_resume_keeps_explicit_trust_sandbox(self) -> None:
        """Explicit trust flags override saved sandbox on codex resume (0.172+/0.178+)."""
        residual = {"session_id": "sess_abc", "session_adapter": "codex"}
        os.environ["OF_TRUST"] = "auto-edit"
        argv = self.argv("codex", residual)
        self.assertEqual(
            argv[argv.index("exec"): argv.index("exec") + 4],
            ["exec", "--approve-for-me", "resume", "sess_abc"],
        )
        os.environ["OF_TRUST"] = "plan"
        argv = self.argv("codex", residual)
        self.assertEqual(argv[argv.index("--sandbox") + 1], "read-only")
        self.assertLess(argv.index("--sandbox"), argv.index("resume"))
        self.assertNotIn("--approve-for-me", argv)
        os.environ["OF_TRUST"] = "conservative"
        argv = self.argv("codex", residual)
        self.assertNotIn("--sandbox", argv)
        self.assertNotIn("--approve-for-me", argv)

    def test_prior_spawn_record_resumes_after_timeout(self) -> None:
        """No residual, prior meta carries the id the same adapter minted."""
        prior = {"session_id": "ses_deadbeef", "session_adapter": "opencode"}
        argv = self.argv("opencode", None, prior_meta=prior)
        self.assertEqual(argv[argv.index("--session") + 1], "ses_deadbeef")
        self.assertLess(argv.index("--session"), argv.index("PROMPT"))

    def test_prior_spawn_record_provenance_rules(self) -> None:
        """Cross-adapter stamp refuses; unknown provenance keeps legacy resume."""
        prior = {"session_id": "sess_abc", "session_adapter": "claude"}
        argv = self.argv("codex", None, prior_meta=prior)
        self.assertNotIn("resume", argv)
        argv = self.argv("claude", None, prior_meta={"session_id": "sess_abc"})
        self.assertIn("--resume", argv)

    def test_from_event_copies_reported_id_only(self) -> None:
        self.assertEqual(
            of.AdapterResume.from_event(
                {"type": "system", "subtype": "init", "session_id": "s1"}
            ),
            "s1",
        )
        self.assertEqual(
            of.AdapterResume.from_event({"session": {"session_id": "nested"}}),
            "nested",
        )
        self.assertEqual(of.AdapterResume.from_event({"session_id": "-1"}), "")
        self.assertEqual(of.AdapterResume.from_event({}), "")
        self.assertEqual(of.AdapterResume.from_event(None), "")

    def test_merge_does_not_overwrite_or_invent(self) -> None:
        residual = {"status": "done", "session_id": "child"}
        merged = of.AdapterResume.merge(residual, "later")
        self.assertEqual(merged["session_id"], "child")
        self.assertIs(merged, residual)
        filled = of.AdapterResume.merge({"status": "done"}, "s2")
        self.assertEqual(filled["session_id"], "s2")
        cold = {"status": "done"}
        self.assertIs(of.AdapterResume.merge(cold, ""), cold)
        self.assertIs(of.AdapterResume.merge(cold, "-1"), cold)


class ResidualSessionIdSchema(unittest.TestCase):
    def test_optional_session_id_collects(self) -> None:
        residual = json.loads(DONE.read_text(encoding="utf-8"))
        self.assertEqual(of.validate_residual(residual), [])
        residual["session_id"] = "sess_abc"
        self.assertEqual(of.validate_residual(residual), [])
        schema = json.loads(RESIDUAL_SCHEMA.read_text(encoding="utf-8"))
        self.assertIn("session_id", schema["properties"])
        self.assertNotIn("session_id", schema.get("required") or [])
        self.assertEqual(schema["properties"]["session_id"]["type"], "string")
        extra = json.loads(json.dumps(residual))
        extra["unexpected"] = True
        errs = of.validate_residual(extra)
        self.assertTrue(any("unexpected properties" in err for err in errs), errs)

    def test_session_id_never_required_on_codex_schema(self) -> None:
        from tests.test_kernel_regime import CODEX_RESIDUAL_SCHEMA

        canonical = json.loads(RESIDUAL_SCHEMA.read_text(encoding="utf-8"))
        codex = json.loads(CODEX_RESIDUAL_SCHEMA.read_text(encoding="utf-8"))
        self.assertIn("session_id", canonical["properties"])
        self.assertNotIn("session_id", canonical.get("required") or [])
        self.assertNotIn("session_id", codex.get("required") or [])
        self.assertNotIn("session_id", codex.get("properties") or {})


class AdapterResumeSpawn(unittest.TestCase):
    """Landed residual with session_id resumes; missing residual stays fresh."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-adapter-resume-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        init = run_of(self.tmp, "init", "--mission", "resume gate", "--phase", "explore")
        self.assertEqual(init.returncode, 0, init.stderr)
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "gate resume",
            "--role",
            "explorer",
            "--child-id",
            "r1",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        self.packet_rel = ".orderfield/waves/001/packets/r1.json"
        self.packet = json.loads((self.tmp / self.packet_rel).read_text(encoding="utf-8"))
        self.bindir = self.tmp / "bin"
        self.bindir.mkdir()

    def _bound_residual(self) -> dict:
        residual = json.loads(DONE.read_text(encoding="utf-8"))
        for key in of.PACKET_IDENTITY_FIELDS:
            residual[key] = self.packet[key]
        notes = self.tmp / ".orderfield/work/scratch/r1/notes.md"
        notes.parent.mkdir(parents=True, exist_ok=True)
        notes.write_text("resume notes\n", encoding="utf-8")
        residual["result_ref"] = ".orderfield/work/scratch/r1/notes.md"
        residual["role"] = "explorer"
        of.CloseEvidence.stamp(
            residual, notes, rollback="git checkout -- .orderfield/work/scratch/r1/notes.md"
        )
        return residual

    def _install(self, name: str, body: str) -> None:
        write_stub(self.bindir / name, textwrap.dedent(body).lstrip("\n"))

    def _spawn(self, adapter: str, binary: str) -> subprocess.CompletedProcess[str]:
        return run_of(
            self.tmp,
            "spawn",
            "--adapter",
            adapter,
            "--packet",
            self.packet_rel,
            "--dry-run",
            extra_env={"PATH": f"{self.bindir}:{os.environ.get('PATH', '/usr/bin')}"},
        )

    def test_dry_run_without_residual_stays_fresh(self) -> None:
        self._install("claude", "print('ok')\n")
        spawned = self._spawn("claude", "claude")
        self.assertEqual(spawned.returncode, 0, spawned.stderr + spawned.stdout)
        preview = spawned.stdout.split("dry-run argv:", 1)[1]
        self.assertNotIn("--resume", preview)
        self.assertNotIn("--continue", preview)

    def test_dry_run_with_session_id_resumes_claude(self) -> None:
        residual = self._bound_residual()
        residual["session_id"] = "sess_landed"
        dest = self.tmp / ".orderfield/waves/001/residuals/r1.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(residual, indent=2) + "\n", encoding="utf-8")
        self._install("claude", "print('ok')\n")
        spawned = self._spawn("claude", "claude")
        self.assertEqual(spawned.returncode, 0, spawned.stderr + spawned.stdout)
        preview = spawned.stdout.split("dry-run argv:", 1)[1]
        self.assertIn("--resume", preview)
        self.assertIn("sess_landed", preview)
        self.assertNotIn("--continue", preview)

    def test_dry_run_cold_residual_does_not_resume(self) -> None:
        residual = self._bound_residual()
        dest = self.tmp / ".orderfield/waves/001/residuals/r1.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(residual, indent=2) + "\n", encoding="utf-8")
        self._install("claude", "print('ok')\n")
        spawned = self._spawn("claude", "claude")
        self.assertEqual(spawned.returncode, 0, spawned.stderr + spawned.stdout)
        preview = spawned.stdout.split("dry-run argv:", 1)[1]
        self.assertNotIn("--resume", preview)
        self.assertNotIn("--continue", preview)

    def test_spawn_merges_reported_session_id(self) -> None:
        residual = self._bound_residual()
        # Scratch before the first spawn is unwatched work (a second writer);
        # the child writes its notes, so the fake binary does.
        notes = self.tmp / ".orderfield/work/scratch/r1/notes.md"
        notes_text = notes.read_text(encoding="utf-8")
        notes.unlink()
        dest = self.tmp / ".orderfield/waves/001/residuals/r1.json"
        event = {"type": "system", "subtype": "init", "session_id": "from-stream"}
        self._install(
            "claude",
            f"""
            from pathlib import Path
            Path({str(notes)!r}).write_text({notes_text!r}, encoding="utf-8")
            dest = Path({str(dest)!r})
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text({json.dumps(json.dumps(residual))}, encoding="utf-8")
            print({json.dumps(json.dumps(event))})
            """,
        )
        spawned = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "claude",
            "--packet",
            self.packet_rel,
            extra_env={"PATH": f"{self.bindir}:{os.environ.get('PATH', '/usr/bin')}"},
        )
        self.assertEqual(spawned.returncode, 0, spawned.stderr + spawned.stdout)
        landed = json.loads(dest.read_text(encoding="utf-8"))
        self.assertEqual(landed["session_id"], "from-stream")
        collected = run_of(self.tmp, "collect")
        self.assertEqual(collected.returncode, 0, collected.stderr)

    def test_agy_stale_prior_conversation_fails_loud_nonzero(self) -> None:
        spawn_meta = self.tmp / ".orderfield/waves/001/spawns/r1.json"
        spawn_meta.parent.mkdir(parents=True, exist_ok=True)
        spawn_meta.write_text(
            json.dumps(
                {
                    "session_id": "stale-conv",
                    "session_adapter": "agy",
                    "adapter": "agy",
                    "outcome": "timeout",
                    "ended_at": "2026-12-22T00:00:00Z",
                    "ok": False,
                }
            ),
            encoding="utf-8",
        )
        self._install(
            "agy",
            """
            import json, sys
            if "--conversation" in sys.argv:
                cid = sys.argv[sys.argv.index("--conversation") + 1]
                print(json.dumps({
                    "conversation_id": cid,
                    "status": "ERROR",
                    "error": f'conversation "{cid}" not found',
                }))
                print(f'error: conversation "{cid}" not found', file=sys.stderr)
                sys.exit(1)
            sys.exit(0)
            """,
        )
        spawned = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "agy",
            "--packet",
            self.packet_rel,
            extra_env={"PATH": f"{self.bindir}:{os.environ.get('PATH', '/usr/bin')}"},
        )
        self.assertEqual(spawned.returncode, 1, spawned.stderr + spawned.stdout)
        meta = json.loads(spawn_meta.read_text(encoding="utf-8"))
        self.assertEqual(meta["outcome"], "nonzero_exit")
        self.assertEqual(meta["exit"], 1)
        self.assertFalse(
            (self.tmp / ".orderfield/waves/001/residuals/r1.json").is_file()
        )

    def test_claude_is_error_result_is_nonzero_without_residual(self) -> None:
        self._install(
            "claude",
            """
            import json, sys
            print(json.dumps({
                "type": "result",
                "subtype": "error_during_execution",
                "is_error": True,
                "session_id": "sess_err",
                "result": "auto mode could not check action",
            }))
            sys.exit(1)
            """,
        )
        spawned = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "claude",
            "--packet",
            self.packet_rel,
            extra_env={"PATH": f"{self.bindir}:{os.environ.get('PATH', '/usr/bin')}"},
        )
        self.assertEqual(spawned.returncode, 1, spawned.stderr + spawned.stdout)
        meta = json.loads(
            (self.tmp / ".orderfield/waves/001/spawns/r1.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(meta["outcome"], "nonzero_exit")
        self.assertEqual(meta["exit"], 1)
        self.assertFalse(
            (self.tmp / ".orderfield/waves/001/residuals/r1.json").is_file()
        )

    def test_timeout_session_is_kept_and_respawn_resumes(self) -> None:
        """Ceiling kills the child; the minted session survives in the spawn
        record; a re-run of the same packet continues that session."""
        packed = run_of(
            self.tmp,
            "pack",
            "--slice",
            "gate timeout resume",
            "--role",
            "explorer",
            "--child-id",
            "r2",
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        packet_rel = ".orderfield/waves/001/packets/r2.json"
        self._install(
            "grok",
            """
            import json, sys, time
            print(json.dumps({"type": "thread.started", "thread_id": "sess_time0ut"}))
            sys.stdout.flush()
            time.sleep(300)
            """,
        )
        spawned = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "grok",
            "--packet",
            packet_rel,
            "--timeout",
            "5",
            extra_env={"PATH": f"{self.bindir}:{os.environ.get('PATH', '/usr/bin')}"},
        )
        self.assertNotEqual(spawned.returncode, 0, spawned.stderr)
        self.assertIn("timeout", spawned.stderr + spawned.stdout)
        meta = json.loads(
            (self.tmp / ".orderfield/waves/001/spawns/r2.json").read_text(encoding="utf-8")
        )
        self.assertEqual(meta["outcome"], "timeout")
        self.assertEqual(meta["session_id"], "sess_time0ut")
        self.assertEqual(meta["session_adapter"], "grok")
        again = run_of(
            self.tmp,
            "spawn",
            "--adapter",
            "grok",
            "--packet",
            packet_rel,
            "--dry-run",
            extra_env={"PATH": f"{self.bindir}:{os.environ.get('PATH', '/usr/bin')}"},
        )
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        preview = again.stdout.split("dry-run argv:", 1)[1]
        self.assertIn("--resume", preview)
        self.assertIn("sess_time0ut", preview)
        # flags stay before the positional prompt
        argv = preview.strip().splitlines()
        self.assertLess(preview.index("--resume"), preview.index("PROMPT") if "PROMPT" in preview else len(preview))


class AdapterResumeSkill(unittest.TestCase):
    """Skill drives the cut: resume only with residual.session_id."""

    def test_skill_and_alias_teach_resume_gate(self) -> None:
        skill = (ROOT / "references" / "kernel-1x.md").read_text(encoding="utf-8")
        alias = (ROOT / "references" / "kernel-1x-alias.md").read_text(encoding="utf-8")
        table = skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]
        folded = table.casefold()
        self.assertIn("session_id", folded)
        self.assertIn("resume", folded)
        self.assertIn("do not invent", folded)
        self.assertIn("residual.session_id", skill.casefold())
        self.assertIn("--continue", skill)


if __name__ == "__main__":
    unittest.main()
