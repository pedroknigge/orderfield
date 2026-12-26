#!/usr/bin/env python3
"""Hot-path cuts: doctor local, pulse no repo walk/wait, CLI lifecycle help, closed archive hint."""
from __future__ import annotations

import contextlib
import hashlib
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


class HotPathCutTests(unittest.TestCase):
    def setUp(self) -> None:
        ops_clear_field_home()

    def tearDown(self) -> None:
        ops_clear_field_home()

    def test_newest_mtime_never_spawns_git_subprocess(self) -> None:
        import of.field as field_mod

        tmp = Path(tempfile.mkdtemp(prefix="of-mtime-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        target = tmp / "scratch" / "c1"
        target.mkdir(parents=True)
        (target / "PULSE").write_text("2026-12-16T00:00:00Z working\n", encoding="utf-8")
        with patch(
            "of.field.subprocess.run", side_effect=AssertionError("git subprocess")
        ):
            found = field_mod.newest_mtime(target)
        self.assertIsNotNone(found)
        self.assertEqual(found[1], "PULSE")

    def test_wal_snapshot_cache_is_per_invocation_and_write_invalidates(self) -> None:
        import of.field as field_mod
        import of.wal as wal_mod

        tmp = make_field()
        self.addCleanup(shutil.rmtree, tmp, True)
        home = tmp / ".orderfield"
        field_mod.set_field_home(home)
        real_read = wal_mod._read_manifest
        calls = 0

        def counting(gen_dir, digest=None):
            nonlocal calls
            calls += 1
            return real_read(gen_dir, digest)

        with patch.object(wal_mod, "_read_manifest", side_effect=counting):
            first = wal_mod.committed_bytes(tmp, "ORDER.json")
            second = wal_mod.committed_bytes(tmp, "ORDER.json")
            self.assertIsNotNone(first)
            self.assertEqual(first, second)
            self.assertEqual(calls, 1, "manifest read was not cached per invocation")
            with wal_mod.field_generation(tmp):
                wal_mod.dump_text(home / "PHASE.md", "phase after write\n")
            third = wal_mod.committed_bytes(tmp, "PHASE.md")
            self.assertEqual(third, b"phase after write\n")
            after_write = calls
            self.assertGreaterEqual(calls, 2, "write did not invalidate the snapshot")
            fourth = wal_mod.committed_bytes(tmp, "PHASE.md")
            self.assertEqual(fourth, third)
            self.assertEqual(calls, after_write, "post-write snapshot was not cached")

    def test_packed_children_and_verdicts_are_read_once_per_command(self) -> None:
        import of.field as field_mod
        import of.pack as pack_mod

        tmp = make_field()
        self.addCleanup(shutil.rmtree, tmp, True)
        pack_child(tmp, "c1")
        home = tmp / ".orderfield"
        field_mod.set_field_home(home)
        token = field_mod.begin_read_command()
        try:
            real_load = pack_mod.load_packet
            loads: list[Path] = []

            def count_load(path):
                loads.append(Path(path))
                return real_load(path)

            with patch.object(pack_mod, "load_packet", side_effect=count_load):
                first = pack_mod.packed_children(tmp, 1)
                second = pack_mod.packed_children(tmp, 1)
            self.assertEqual([p["child_id"] for p in first], ["c1"])
            self.assertEqual(len(second), 1)
            self.assertEqual(len(loads), 1, "packed_children re-read the packet")
            packet = first[0]
            with patch.object(
                field_mod, "child_pulse_age", wraps=field_mod.child_pulse_age
            ) as age:
                v1 = field_mod.child_pulse_verdict(tmp, packet, time.time())
                v2 = field_mod.child_pulse_verdict(tmp, packet, time.time())
            self.assertEqual(v1, "PACKED")
            self.assertEqual(v2, "PACKED")
            self.assertEqual(age.call_count, 1, "verdict recomputed in command")
            calls_before = len(loads)
            pack_mod.require_packet_artifact_paths(tmp, packet)
            with patch.object(
                pack_mod, "safe_relative_path", side_effect=AssertionError("rechecked")
            ):
                pack_mod.require_packet_artifact_paths(tmp, packet)
            self.assertEqual(len(loads), calls_before)
        finally:
            field_mod.end_read_command(token)
        # Outside a command the cache is inert; a fresh call loads again.
        real_load = pack_mod.load_packet
        loads = []

        def count_load_outer(path):
            loads.append(Path(path))
            return real_load(path)

        with patch.object(pack_mod, "load_packet", side_effect=count_load_outer):
            pack_mod.packed_children(tmp, 1)
        self.assertEqual(len(loads), 1)

    def test_write_field_bytes_pins_dir_fd_across_symlink_swap(self) -> None:
        import of.fs as fs_mod
        import of.field as field_mod

        tmp = Path(tempfile.mkdtemp(prefix="of-dirfd-race-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        base = tmp / ".orderfield"
        work = base / "work"
        work.mkdir(parents=True)
        real_work = base / "work-real"
        outside = tmp / "outside"
        outside.mkdir()
        target = work / "final.txt"
        real_open = os.open
        swapped = False

        def racing_open(path, flags, mode=0o777, *, dir_fd=None):
            nonlocal swapped
            fd = real_open(path, flags, mode, dir_fd=dir_fd)
            if str(path) == "work" and dir_fd is not None and not swapped:
                os.rename(work, real_work)
                os.symlink(outside, work)
                swapped = True
            return fd

        with patch("of.fs.os.open", side_effect=racing_open):
            leaf = field_mod.write_field_bytes(base, target, b"payload\n")
        self.assertTrue(swapped, "race injection did not fire")
        self.assertTrue(work.is_symlink())
        self.assertFalse((outside / "final.txt").exists())
        self.assertEqual((real_work / "final.txt").read_bytes(), b"payload\n")
        self.assertEqual(leaf, target)

    def _race_wal_swap(self, tmp: Path, rel: str, *, setup=None):
        base = tmp / ".orderfield"
        work = base / "wal"
        work.mkdir(parents=True)
        if setup is not None:
            setup(work)
        real_work = base / "wal-real"
        outside = tmp / "outside"
        outside.mkdir()
        target = work / rel
        real_open = os.open
        swapped = [False]

        def racing_open(path, flags, mode=0o777, *, dir_fd=None):
            fd = real_open(path, flags, mode, dir_fd=dir_fd)
            if str(path) == "wal" and dir_fd is not None and not swapped[0]:
                os.rename(work, real_work)
                os.symlink(outside, work)
                swapped[0] = True
            return fd

        return base, work, real_work, outside, target, swapped, racing_open

    def test_leader_key_create_pins_dir_fd_across_symlink_swap(self) -> None:
        import of.wal as wal_mod

        tmp = Path(tempfile.mkdtemp(prefix="of-key-race-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        base, work, real_work, outside, _target, swapped, racing_open = (
            self._race_wal_swap(tmp, ".leader_key")
        )
        with patch("of.fs.os.open", side_effect=racing_open):
            token = wal_mod.LeaderKey.ensure(tmp)
        self.assertTrue(swapped[0], "race injection did not fire")
        self.assertTrue(work.is_symlink())
        self.assertFalse((outside / ".leader_key").exists())
        self.assertEqual(
            (real_work / ".leader_key").read_bytes(), token + b"\n"
        )

    def test_write_synced_pins_dir_fd_across_symlink_swap(self) -> None:
        import of.wal as wal_mod

        for rel in (
            "CURRENT.json",
            "MATERIALIZED.json",
            "00000001-gen/MANIFEST.json",
        ):
            with self.subTest(rel=rel):
                tmp = Path(tempfile.mkdtemp(prefix="of-walsync-race-"))
                self.addCleanup(shutil.rmtree, tmp, True)
                base, work, real_work, outside, target, swapped, racing_open = (
                    self._race_wal_swap(
                        tmp,
                        rel,
                        setup=lambda w: (w / "00000001-gen").mkdir(exist_ok=True)
                        if rel.startswith("00000001-gen/")
                        else None,
                    )
                )
                with patch("of.fs.os.open", side_effect=racing_open):
                    wal_mod._write_synced(target, b"payload-synced\n")
                self.assertTrue(swapped[0], "race injection did not fire")
                self.assertTrue(work.is_symlink())
                self.assertFalse((outside / rel).exists())
                self.assertEqual(
                    (real_work / rel).read_bytes(), b"payload-synced\n"
                )

    def test_wal_blob_write_pins_dir_fd_across_symlink_swap(self) -> None:
        import of.wal as wal_mod

        tmp = Path(tempfile.mkdtemp(prefix="of-walblob-race-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        base, work, real_work, outside, target, swapped, racing_open = (
            self._race_wal_swap(tmp, "00000001-gen/waves/001/packets/e1.json")
        )
        with patch("of.fs.os.open", side_effect=racing_open):
            wal_mod._write_generation_blob(target, b"blob-payload\n")
        self.assertTrue(swapped[0], "race injection did not fire")
        self.assertTrue(work.is_symlink())
        self.assertFalse((outside / "00000001-gen/waves/001/packets/e1.json").exists())
        self.assertEqual(
            (real_work / "00000001-gen/waves/001/packets/e1.json").read_bytes(),
            b"blob-payload\n",
        )

    def test_wal_hardlink_pins_dir_fd_across_symlink_swap(self) -> None:
        import of.wal as wal_mod

        tmp = Path(tempfile.mkdtemp(prefix="of-wallink-race-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        payload = b"parent-blob\n"
        digest = hashlib.sha256(payload).hexdigest()

        def setup(work: Path) -> None:
            (work / "00000001-parent").mkdir()
            (work / "00000001-parent" / "ORDER.json").write_bytes(payload)
            (work / "00000002-child").mkdir()

        base, work, real_work, outside, dest, _swapped, _racing_open = (
            self._race_wal_swap(tmp, "00000002-child/ORDER.json", setup=setup)
        )
        prev = real_work / "00000001-parent"
        real_open = os.open
        swapped_flag = [False]

        def racing_on_child(path, flags, mode=0o777, *, dir_fd=None):
            fd = real_open(path, flags, mode, dir_fd=dir_fd)
            if (
                str(path) == "00000002-child"
                and dir_fd is not None
                and not swapped_flag[0]
            ):
                os.rename(work, real_work)
                os.symlink(outside, work)
                swapped_flag[0] = True
            return fd

        with patch("of.fs.os.open", side_effect=racing_on_child):
            linked = wal_mod._link_reused_blob(
                base / "wal" / "00000001-parent", "ORDER.json", dest, digest
            )
        self.assertTrue(linked)
        self.assertTrue(swapped_flag[0], "race injection did not fire")
        self.assertTrue(work.is_symlink())
        self.assertFalse((outside / "00000002-child" / "ORDER.json").exists())
        child = real_work / "00000002-child" / "ORDER.json"
        self.assertEqual(child.read_bytes(), payload)
        self.assertEqual(child.stat().st_ino, (prev / "ORDER.json").stat().st_ino)

    def test_resume_compact_text_is_bounded_with_action_rows(self) -> None:
        from of.cli import ops as ops_mod

        flying = [
            {"child_id": f"c{i:02d}", "scratch_dir": f".orderfield/work/scratch/c{i:02d}"}
            for i in range(1, 51)
        ]
        rows = {
            f"c{i:02d}": {
                "child_id": f"c{i:02d}",
                "packet": f".orderfield/waves/001/packets/c{i:02d}.json",
                "state": "live_spawn",
                "residual": "MISSING",
                "scratch": True,
                "lease": "none",
                "spawn": "none",
            }
            for i in range(1, 51)
        }
        plan = {
            "action": "hold",
            "reason_code": "in_flight",
            "label": "HOLD",
            "detail": "continue existing packets; do not repack",
            "protocol_hint": "wait",
            "targets": [
                {"child_id": f"c{i:02d}", "packet": f".orderfield/w/{i}.json", "argv": []}
                for i in range(1, 51)
            ],
            "inputs_digest": "0" * 64,
            "drift": [],
            "children": list(rows.values()),
            "flying": flying,
            "closed": False,
        }
        order = {
            "id": "ord_deadbeef",
            "rev": 1,
            "phase": "build",
            "mission": "scale test",
            "spec_closed": False,
        }
        state = {"wave": 1, "last_regime": "hold", "spawn_blocked": False}
        session = {"last_cmd": "pack"}
        verdicts = {f"c{i:02d}": "ALIVE" for i in range(1, 51)}
        activity = {
            "contract": {
                "total": 8,
                "verified": 3,
                "in_flight": 2,
                "unowned": 2,
                "failed": 1,
                "remaining": 5,
            },
            "evidence": {
                "last_evidence_age_s": 40,
                "silence_after_s": 300,
                "silent": False,
            },
            "budget": {
                "child_id": "c01",
                "in_flight": 50,
                "budget_s": 1200,
                "used_s": 420,
                "left_s": 780,
                "over": False,
            },
        }
        text = ops_mod._resume_compact_text(
            order=order,
            state=state,
            wave=1,
            session=session,
            plan=plan,
            flying=flying,
            completed=[],
            verdicts=verdicts,
            rows=rows,
            homes=[],
            packets=flying,
            ac_label="yes",
            ac_detail="go",
            repaired=[],
            closed=False,
            now=time.time(),
            home_rel=".orderfield",
            activity=activity,
        )
        self.assertLessEqual(len(text.encode("utf-8")), 4096)
        for i in range(1, 51):
            self.assertIn(f"c{i:02d}", text)
        self.assertIn("next", text)
        self.assertIn("HOLD", text)
        self.assertIn("of resume --json", text)
        self.assertIn("3/8 verified · 2 in flight · 2 unowned · 1 failed", text)
        self.assertIn("last evidence 40s ago", text)
        self.assertIn("soonest c01: 7m00s elapsed of an estimated 20m00s · 13m00s left", text)
        self.assertIn(ops_mod.InFlightSignal.speak_line(key_width=14), text)

    def test_resume_text_is_compact_at_scale_and_json_keeps_detail(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-hotpath-compact-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        init = run_of(
            tmp,
            "init",
            "--mission",
            "compact scale",
            "--phase",
            "build",
            "--agent-band",
            "10-50",
            extra_env={"HOME": str(tmp / "home")},
        )
        self.assertEqual(init.returncode, 0, init.stdout + init.stderr)
        for i in range(1, 12):
            pack_child(tmp, f"c{i:02d}")
        text = run_of(tmp, "resume")
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertLessEqual(len(text.stdout.encode("utf-8")), 4096)
        self.assertIn("in_flight     11", text.stdout)
        self.assertIn("next", text.stdout)
        for i in range(1, 12):
            self.assertIn(f"c{i:02d}", text.stdout)
        machine = run_of(tmp, "resume", "--json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        doc = json.loads(machine.stdout)
        self.assertEqual(len(doc["children"]), 11)
        self.assertEqual(len(doc["pulse_verdicts"]), 11)
        self.assertEqual(len(doc["targets"]), 11)


if __name__ == "__main__":
    unittest.main()
