#!/usr/bin/env python3
"""Hot-path cuts: doctor local, pulse no repo walk/wait, CLI lifecycle help, closed archive hint."""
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
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import of  # noqa: E402
from of.cli import _COMMANDS, build_parser, main as cli_main  # noqa: E402
from of.cli import ops  # noqa: E402
from of.field import clear_field_home as ops_clear_field_home  # noqa: E402

OF_PY = SCRIPTS / "of.py"


def run_of(
    cwd: Path,
    *args: str,
    extra_env: dict[str, str] | None = None,
    timeout: float | None = 90,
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
        timeout=timeout,
    )


def make_field() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="of-hotpath-"))
    init = run_of(
        tmp,
        "init",
        "--mission",
        "hotpath",
        "--phase",
        "build",
        extra_env={"HOME": str(tmp / "home")},
    )
    if init.returncode != 0:
        raise AssertionError(init.stdout + init.stderr)
    return tmp


def pack_child(tmp: Path, child_id: str = "c1") -> None:
    r = run_of(
        tmp,
        "pack",
        "--slice",
        "map the hot path",
        "--role",
        "explorer",
        "--child-id",
        child_id,
    )
    if r.returncode != 0:
        raise AssertionError(r.stdout + r.stderr)


def plant_spawn(tmp: Path, child_id: str, started_at: str) -> None:
    dest = tmp / ".orderfield" / "waves" / "001" / "spawns" / f"{child_id}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        json.dumps({"child_id": child_id, "started_at": started_at}, indent=2) + "\n",
        encoding="utf-8",
    )


class DoctorLocalOnly(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = make_field()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.home = cls.tmp / "home"
        cls.home.mkdir(exist_ok=True)
        cls.bindir = cls.tmp / "bin"
        cls.bindir.mkdir()
        marker = cls.tmp / "called"
        for name in ("gh", "git"):
            script = cls.bindir / name
            script.write_text(
                "#!/bin/sh\n"
                f"echo {name} >> {marker}\n"
                "exit 1\n",
                encoding="utf-8",
            )
            script.chmod(0o755)
        cls.marker = marker
        cls.env = {
            "HOME": str(cls.home),
            "PATH": str(cls.bindir),
            "OF_JSON": "1",
        }

    def setUp(self) -> None:
        if self.marker.exists():
            self.marker.unlink()

    def test_default_doctor_is_local_and_skips_repo_metrics(self) -> None:
        started = time.monotonic()
        proc = run_of(self.tmp, "doctor", extra_env=self.env)
        elapsed = time.monotonic() - started
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("doctor        ok", proc.stdout)
        self.assertFalse(self.marker.exists(), "doctor default called gh/git")
        self.assertNotIn("revert        ", proc.stdout)
        self.assertNotIn("rewrite       ", proc.stdout)
        self.assertLess(elapsed, 10.0)
        event = next(
            json.loads(line)
            for line in proc.stderr.splitlines()
            if '"event": "doctor"' in line
        )
        self.assertEqual(event["repo"], "skipped")
        self.assertEqual(event["pr"], "skipped")
        self.assertTrue(event["ok"])

    def test_doctor_online_runs_repo_metrics(self) -> None:
        proc = run_of(self.tmp, "doctor", "--online", extra_env=self.env)
        # Fake git fails cleanly; repo_report still runs and prints the repo block.
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(self.marker.exists(), "doctor --online did not run git")
        self.assertIn("repo", proc.stdout)
        event = next(
            json.loads(line)
            for line in proc.stderr.splitlines()
            if '"event": "doctor"' in line
        )
        self.assertIn(event["repo"], ("measured", "skipped"))

    def test_doctor_default_never_calls_repo_report(self) -> None:
        env = {k: v for k, v in self.env.items() if k != "OF_JSON"}
        with patch.dict(os.environ, env, clear=False):
            with patch("of.repo_metrics.repo_report", side_effect=AssertionError("called")):
                old = os.getcwd()
                os.chdir(self.tmp)
                try:
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        ops.cmd_doctor(type("Args", (), {"online": False})())
                finally:
                    os.chdir(old)
                    ops_clear_field_home()
        self.assertIn("doctor        ok", out.getvalue())


class PulseNoRepoWalk(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = make_field()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        pack_child(cls.tmp)

    def setUp(self) -> None:
        ops_clear_field_home()

    def test_pulse_once_uses_spawn_meta_and_scratch_without_git(self) -> None:
        plant_spawn(self.tmp, "c1", of.utc_now())
        scratch = self.tmp / ".orderfield" / "work" / "scratch" / "c1"
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "PULSE").write_text(of.utc_now() + " working\n", encoding="utf-8")
        order = of.load_order(self.tmp)
        state = of.load_state(self.tmp)
        out = io.StringIO()
        with (
            patch("of.field.repo_newest_mtime", side_effect=AssertionError("repo walk")),
            patch("of.field.newest_mtime", side_effect=AssertionError("git ls-files")),
            patch("subprocess.run", side_effect=AssertionError("subprocess")),
            contextlib.redirect_stdout(out),
        ):
            code, idle = ops.pulse_once(self.tmp, order, state, 1, 30.0)
        text = out.getvalue()
        self.assertEqual(code, 0, text)
        self.assertFalse(idle)
        self.assertIn("ALIVE", text)
        self.assertIn("scratch: last write", text)
        self.assertNotIn("shared repo", text)

    def test_pulse_cli_does_not_print_repo_context(self) -> None:
        shutil.rmtree(
            self.tmp / ".orderfield" / "work" / "scratch" / "c1",
            ignore_errors=True,
        )
        plant_spawn(self.tmp, "c1", "2020-01-01T00:00:00Z")
        proc = run_of(self.tmp, "pulse")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("STALE", proc.stdout)
        self.assertNotIn("shared repo", proc.stdout)


class PulseWaitBounded(unittest.TestCase):
    def test_wait_cli_idle_exit0_and_inflight_timeout_exit2_bounded(self) -> None:
        tmp = make_field()
        self.addCleanup(shutil.rmtree, tmp, True)
        started = time.monotonic()
        idle = run_of(tmp, "pulse", "--wait", "--timeout", "1", timeout=15)
        idle_elapsed = time.monotonic() - started
        self.assertEqual(idle.returncode, 0, idle.stdout + idle.stderr)
        self.assertIn("idle", idle.stdout)
        self.assertLess(idle_elapsed, 15.0)

        bad = run_of(tmp, "pulse", "--wait", "--timeout", "0", timeout=15)
        self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)
        self.assertIn("positive", bad.stderr)

        pack_child(tmp)
        plant_spawn(tmp, "c1", "2020-01-01T00:00:00Z")
        started = time.monotonic()
        proc = run_of(tmp, "pulse", "--wait", "--timeout", "0.3", timeout=15)
        elapsed = time.monotonic() - started
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("timeout", proc.stdout)
        self.assertIn("still in flight", proc.stdout)
        self.assertGreaterEqual(elapsed, 0.25)
        self.assertLess(elapsed, 15.0)

    def test_wait_returns_when_child_settles(self) -> None:
        tmp = make_field()
        self.addCleanup(shutil.rmtree, tmp, True)
        pack_child(tmp)
        plant_spawn(tmp, "c1", of.utc_now())
        env = {**os.environ, "OF_NO_UPDATE_CHECK": "1"}
        proc = subprocess.Popen(
            [sys.executable, str(OF_PY), "pulse", "--wait", "--timeout", "10"],
            cwd=str(tmp),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        time.sleep(0.5)
        pkt = json.loads(
            (tmp / ".orderfield" / "waves" / "001" / "packets" / "c1.json").read_text(
                encoding="utf-8"
            )
        )
        residual = tmp / str(pkt["residual_path"])
        residual.parent.mkdir(parents=True, exist_ok=True)
        residual.write_text("{}\n", encoding="utf-8")
        spawn_path = (
            tmp / ".orderfield" / "waves" / "001" / "spawns" / "c1.json"
        )
        meta = json.loads(spawn_path.read_text(encoding="utf-8"))
        meta["outcome"] = "ok"
        meta["ended_at"] = of.utc_now()
        spawn_path.write_text(json.dumps(meta) + "\n", encoding="utf-8")
        try:
            stdout, stderr = proc.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
            self.fail(f"pulse --wait did not settle\n{stdout}\n{stderr}")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()
        self.assertEqual(proc.returncode, 0, stdout + stderr)
        self.assertIn("idle", stdout)


class CliLifecycleHelp(unittest.TestCase):
    def test_help_groups_all_verbs_by_lifecycle(self) -> None:
        proc = run_of(ROOT, "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        for title in ("start / plan", "run / wave", "close / verify", "admin"):
            self.assertIn(title, out)
        for verb in _COMMANDS:
            self.assertRegex(out, rf"(?m)^\s+{re.escape(verb)}\b")
        self.assertIn("--json", out)

    def test_unknown_verb_suggests_closest_and_next(self) -> None:
        proc = run_of(ROOT, "docotr")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("doctor", proc.stderr)
        self.assertIn("did you mean 'doctor'", proc.stderr)
        self.assertIn("next: of doctor --help", proc.stderr)

    def test_existing_flags_still_parse(self) -> None:
        parser = build_parser()
        self.assertTrue(parser.parse_args(["doctor", "--online"]).online)
        ns = parser.parse_args(["pulse", "--wait", "--timeout", "0.25"])
        self.assertTrue(ns.wait)
        self.assertAlmostEqual(ns.timeout, 0.25)
        self.assertEqual(parser.parse_args(["patch", "--constraints-add", "x"]).cmd, "patch")
        self.assertTrue(parser.parse_args(["learn", "--list", "--all"]).list_all)
        self.assertEqual(parser.parse_args(["wave", "show", "2"]).wave_n, 2)


class ClosedFieldArchiveHint(unittest.TestCase):
    def test_doctor_and_fields_report_closed_unarchived_then_archive_clears(self) -> None:
        tmp = make_field()
        self.addCleanup(shutil.rmtree, tmp, True)
        nobin = tmp / "nobin"
        nobin.mkdir()
        env = {"HOME": str(tmp / "home"), "PATH": str(nobin)}
        created = run_of(
            tmp,
            "new",
            "--mission",
            "to archive",
            "--phase",
            "build",
            extra_env=env,
        )
        self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
        fields = tmp / ".orderfield" / "fields"
        fid = next(
            json.loads(p.read_text(encoding="utf-8"))["id"]
            for p in fields.glob("*/ORDER.json")
            if json.loads(p.read_text(encoding="utf-8")).get("mission") == "to archive"
        )
        closed = run_of(
            tmp,
            "--field",
            fid,
            "close",
            "--abandoned",
            "--reason",
            "done",
            extra_env=env,
        )
        self.assertEqual(closed.returncode, 0, closed.stdout + closed.stderr)

        home = fields / fid
        before = sorted(str(p.relative_to(home)) for p in home.rglob("*"))
        doctor = run_of(tmp, "doctor", extra_env=env)
        self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)
        self.assertIn("doctor        ok", doctor.stdout)
        self.assertNotIn("doctor        FAIL", doctor.stdout)
        self.assertIn(fid, doctor.stdout)
        self.assertIn(f"of gc --archive-field {fid}", doctor.stdout)
        listed = run_of(tmp, "fields", extra_env=env)
        self.assertEqual(listed.returncode, 0, listed.stdout + listed.stderr)
        self.assertIn(fid, listed.stdout)
        self.assertIn(f"of gc --archive-field {fid}", listed.stdout)
        after = sorted(str(p.relative_to(home)) for p in home.rglob("*"))
        self.assertEqual(before, after, "reporting must not delete or move files")
        self.assertFalse((tmp / ".orderfield" / "archive" / fid).exists())

        archived = run_of(
            tmp, "gc", "--archive-field", fid, extra_env=env
        )
        self.assertEqual(archived.returncode, 0, archived.stdout + archived.stderr)
        doctor_after = run_of(tmp, "doctor", extra_env=env)
        self.assertEqual(doctor_after.returncode, 0, doctor_after.stdout + doctor_after.stderr)
        self.assertNotIn(f"of gc --archive-field {fid}", doctor_after.stdout)
        listed_after = run_of(tmp, "fields", extra_env=env)
        self.assertNotIn(f"of gc --archive-field {fid}", listed_after.stdout)


if __name__ == "__main__":
    unittest.main()
