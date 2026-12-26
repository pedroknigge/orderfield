#!/usr/bin/env python3
"""SCL-004: safe in-process CLI test runner, isolation, opt-out, real-process edges."""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
SCRIPTS = ROOT / "scripts"
for entry in (str(TESTS), str(SCRIPTS)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import _harness  # noqa: E402
from of.field import field_lock, holds_field_lock  # noqa: E402

OF_PY = SCRIPTS / "of.py"
RUN_TESTS = SCRIPTS / "run_tests.py"


def load_run_tests():
    spec = importlib.util.spec_from_file_location("run_tests_scl004", RUN_TESTS)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InprocessIsolation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-inproc-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_cwd_env_streams_isolated_and_restored(self) -> None:
        other = self.tmp / "other"
        other.mkdir()
        cache = self.tmp / "protocol.json"
        env = _harness.hermetic_env({"OF_LEARNINGS": str(cache)})
        saved_env = dict(os.environ)
        saved_cwd = os.getcwd()
        result = _harness.inprocess_run(
            [sys.executable, str(OF_PY), "learn", "--protocol", "in-process note"],
            cwd=self.tmp, env=env, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(cache.is_file(), result.stdout + result.stderr)
        self.assertEqual(os.getcwd(), saved_cwd)
        self.assertEqual(dict(os.environ), saved_env)

        binary = _harness.inprocess_run(
            [sys.executable, str(OF_PY), "--help"],
            cwd=other, env=env, text=False,
        )
        self.assertEqual(binary.returncode, 0, binary.stderr)
        self.assertIsInstance(binary.stdout, bytes)
        self.assertIn(b"usage:", binary.stdout)
        self.assertEqual(binary.stderr, b"")
        self.assertEqual(os.getcwd(), saved_cwd)

        bad = _harness.inprocess_run(
            [sys.executable, str(OF_PY), "bogus-verb"], cwd=other, env=env, text=True,
        )
        self.assertNotEqual(bad.returncode, 0)
        self.assertEqual(bad.stdout, "")
        self.assertTrue(bad.stderr.strip())
        self.assertEqual(os.getcwd(), saved_cwd)
        self.assertEqual(dict(os.environ), saved_env)

    def test_context_and_flags_reset_between_invocations(self) -> None:
        env = _harness.hermetic_env()
        one = self.tmp / "one"
        two = self.tmp / "two"
        one.mkdir()
        two.mkdir()
        seed = _harness.inprocess_run(
            [sys.executable, str(OF_PY), "init", "--mission", "one", "--phase", "explore"],
            cwd=one, env=env, text=True,
        )
        self.assertEqual(seed.returncode, 0, seed.stderr)
        bare = _harness.inprocess_run(
            [sys.executable, str(OF_PY), "learn", "no field here"],
            cwd=two, env=env, text=True,
        )
        self.assertNotEqual(bare.returncode, 0, bare.stdout)
        self.assertIn("--protocol", bare.stderr)

    def test_field_lock_held_in_process_still_serializes_cli(self) -> None:
        env = _harness.hermetic_env({"OF_FIELD_LOCK_WAIT_SECONDS": "0.05"})
        init = _harness.inprocess_run(
            [sys.executable, str(OF_PY), "init", "--mission", "lock", "--phase", "explore"],
            cwd=self.tmp, env=env, text=True,
        )
        self.assertEqual(init.returncode, 0, init.stderr)
        with field_lock(self.tmp, "test-holder", wait_seconds=0.05):
            self.assertTrue(holds_field_lock(self.tmp))
            blocked = _harness.inprocess_run(
                [
                    sys.executable, str(OF_PY), "pack", "--slice", "blocked",
                    "--role", "explorer", "--child-id", "c1",
                ],
                cwd=self.tmp, env=env, text=True,
            )
            self.assertTrue(holds_field_lock(self.tmp))
        self.assertNotEqual(blocked.returncode, 0, blocked.stdout)
        self.assertIn("field lock wait exceeded", blocked.stderr)
        self.assertFalse(holds_field_lock(self.tmp))


class InprocessOptOut(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-inproc-opt-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_timeout_and_child_env_opt_out_to_real_subprocess(self) -> None:
        argv = [sys.executable, str(OF_PY), "status"]
        base = {"cwd": str(self.tmp), "capture_output": True, "text": True}
        self.assertIs(
            _harness._intercept((argv,), {**base, "timeout": 5.0}),
            _harness._NOT_INTERCEPTED,
        )
        env = _harness.hermetic_env({"OF_CHILD": "kid"})
        self.assertIs(
            _harness._intercept((argv,), {**base, "env": env, "timeout": None}),
            _harness._NOT_INTERCEPTED,
        )
        with mock.patch.object(_harness, "inprocess_run", side_effect=AssertionError("in-process")):
            proc = subprocess.run(
                argv, cwd=str(self.tmp), env=_harness.hermetic_env(),
                capture_output=True, text=True, timeout=30,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_explicit_opt_out_and_env_switch(self) -> None:
        with mock.patch.dict(
            os.environ,
            {_harness.INPROCESS_ENV: "1", _harness.REAL_ENV: "1"},
            clear=False,
        ):
            self.assertFalse(_harness.inprocess_enabled())
        with mock.patch.dict(
            os.environ,
            {_harness.INPROCESS_ENV: "1", _harness.REAL_ENV: "0"},
            clear=False,
        ):
            self.assertTrue(_harness.inprocess_enabled())
        with mock.patch.object(_harness, "inprocess_run", side_effect=AssertionError("in-process")):
            result = _harness.run_of(
                self.tmp, "status", timeout=30, real_subprocess=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_popen_of_is_a_real_process(self) -> None:
        proc = _harness.popen_of(self.tmp, "status")
        self.assertIsInstance(proc, subprocess.Popen)
        self.assertGreater(proc.pid, 0)
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0)

    def test_owned_real_process_modules_are_marked(self) -> None:
        for name in (
            "test_quickstart.py",
            "test_field_lock_race.py",
            "test_kernel_verify_argv0.py",
        ):
            text = (TESTS / name).read_text(encoding="utf-8")
            self.assertIn("INPROCESS_OPT_OUT = True", text, name)


class RunnerWiring(unittest.TestCase):
    def setUp(self) -> None:
        self.rt = load_run_tests()

    def test_real_process_modules_opt_out_and_others_opt_in(self) -> None:
        for mod in ("test_quickstart", "test_field_lock_race", "test_kernel_verify_argv0"):
            self.assertTrue(_harness.uses_real_subprocess(mod), mod)
            env = self.rt.module_env(mod)
            self.assertEqual(env.get("OF_TEST_REAL_SUBPROCESS"), "1")
            self.assertNotIn("OF_TEST_INPROCESS", env)
            cmd = self.rt.module_command(mod)
            self.assertIn("-c", cmd)
            self.assertIn("install_inprocess_shim", cmd[2])
        for mod in ("test_field_form", "test_kernel_field"):
            self.assertFalse(_harness.uses_real_subprocess(mod), mod)
            env = self.rt.module_env(mod)
            self.assertEqual(env.get("OF_TEST_INPROCESS"), "1")
            self.assertNotIn("OF_TEST_REAL_SUBPROCESS", env)
            cmd = self.rt.module_command(mod)
            self.assertIn("-c", cmd)
            self.assertIn("install_inprocess_shim", cmd[2])
        self.assertFalse(_harness.uses_real_subprocess("test_field_model"))
        spawn_argv = [sys.executable, str(OF_PY), "spawn", "--packet", "p.json"]
        spawn_kw = {
            "cwd": str(ROOT), "capture_output": True, "text": True,
            "env": _harness.hermetic_env(),
        }
        self.assertIs(
            _harness._intercept((spawn_argv,), spawn_kw),
            _harness._NOT_INTERCEPTED,
        )
        dry_argv = [*spawn_argv, "--dry-run"]
        fake = subprocess.CompletedProcess(dry_argv, 0, "", "")
        with mock.patch.dict(
            os.environ,
            {_harness.INPROCESS_ENV: "1", _harness.REAL_ENV: "0"},
            clear=False,
        ), mock.patch.object(_harness, "inprocess_run", return_value=fake) as runs:
            self.assertIs(_harness._intercept((dry_argv,), spawn_kw), fake)
        runs.assert_called_once()

    def test_module_env_drops_child_identity(self) -> None:
        with mock.patch.dict(os.environ, {"OF_CHILD": "kid", "OF_HANDOFF_CHILD": "kid2"}):
            env = self.rt.module_env("test_field_form")
        self.assertNotIn("OF_CHILD", env)
        self.assertNotIn("OF_HANDOFF_CHILD", env)
        self.assertEqual(env.get("OF_NO_UPDATE_CHECK"), "1")

    def test_discover_shard_fast_and_flags_preserved(self) -> None:
        mods = self.rt.discover([])
        self.assertGreater(len(mods), len(self.rt.FAST_TIER))
        self.assertTrue(set(self.rt.FAST_TIER) <= set(mods))
        first = self.rt.shard_mods(mods, "1/2")
        second = self.rt.shard_mods(mods, "2/2")
        self.assertEqual(set(first) | set(second), set(mods))
        self.assertFalse(set(first) & set(second))
        proc = subprocess.run(
            [sys.executable, str(RUN_TESTS), "--help"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for flag in ("--fast", "--shard", "--jobs", "--top", "--timeout", "--verbose"):
            self.assertIn(flag, proc.stdout)

    def test_fast_tier_invocation_stays_green(self) -> None:
        env = self.rt.module_env("test_field_form")
        env.pop("OF_TEST_INPROCESS", None)
        env.pop("OF_TEST_REAL_SUBPROCESS", None)
        proc = subprocess.run(
            [sys.executable, str(RUN_TESTS), "--fast", "test_field_form",
             "--jobs", "1", "--top", "1"],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("fast tier: 1 modules", proc.stdout)
        self.assertIn("OK", proc.stdout)


class GranularUnits(unittest.TestCase):
    """SCL-004: slow modules fan out by class/test across parallel workers."""

    def setUp(self) -> None:
        self.rt = load_run_tests()

    def test_plan_splits_large_classes_and_packs_small_blocks(self) -> None:
        ids = [f"tests.test_x.BigC.test_{i}" for i in range(23)]
        ids += [f"tests.test_x.Small.test_{i}" for i in range(3)]
        ids += [f"tests.test_x.Other.test_{i}" for i in range(2)]
        units = self.rt.plan_module_units("test_x", ids)
        self.assertGreater(len(units), 2)
        flat = [tid for unit in units for tid in unit]
        self.assertEqual(sorted(flat), sorted(ids))
        for unit in units:
            self.assertLessEqual(len(unit), self.rt.UNIT_CHUNK)
            self.assertTrue(unit)
        # The small classes stay whole inside a worker bin (not split).
        bins = [set(unit) for unit in units]
        small = set(ids[23:26])
        other = set(ids[26:])
        self.assertTrue(any(small <= bin_ids for bin_ids in bins))
        self.assertTrue(any(other <= bin_ids for bin_ids in bins))
        self.assertEqual(self.rt.plan_module_units("test_x", []), [None])
        self.assertEqual(self.rt.plan_module_units("test_x", None), [None])

    def test_class_fixture_never_split_across_workers(self) -> None:
        ids = [f"tests.test_spawn_trust.WriteFloorCli.test_{i}" for i in range(6)]
        units = self.rt.plan_module_units("test_spawn_trust", ids, chunk=2)
        self.assertEqual(units, [ids])

    def test_discovery_lists_real_ids_and_loader_shim_falls_back(self) -> None:
        ids = self.rt.discover_unit_ids("test_field_form", 60)
        self.assertTrue(ids)
        self.assertTrue(all(one.startswith("tests.test_field_form.") for one in ids))
        self.assertEqual(sorted(self.rt.static_unit_ids("test_field_form")), sorted(ids))
        self.assertEqual(self.rt.plan_module_units("test_kernel", []), [None])
        shim_ids = self.rt.discover_unit_ids("test_kernel", 60)
        self.assertEqual(shim_ids, [])

    def test_module_command_carries_split_targets(self) -> None:
        base = _harness.module_command("test_field_form")
        split = _harness.module_command(
            "test_field_form", ["tests.test_field_form.Class.test_one"]
        )
        self.assertEqual(split[: len(base)], base)
        self.assertEqual(split[-1], "tests.test_field_form.Class.test_one")

    def test_granular_invocation_still_green(self) -> None:
        env = self.rt.module_env("test_cli_parser")
        env.pop("OF_TEST_INPROCESS", None)
        env.pop("OF_TEST_REAL_SUBPROCESS", None)
        proc = subprocess.run(
            [sys.executable, str(RUN_TESTS), "test_cli_parser", "--jobs", "2", "--top", "1"],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("tests.test_cli_parser", proc.stdout)
        self.assertIn("OK", proc.stdout)


@unittest.skipUnless(os.name == "posix", "shebang launchers")
class StubLauncher(unittest.TestCase):
    """Fake CLIs share one started launcher: macOS inspects new executables."""

    def test_stub_runs_its_body_under_its_own_name(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            body = "import sys\nprint(Path(sys.argv[0]).name, sys.argv[1:])\nsys.exit(3)\n"
            one = _harness.write_stub(tmp / "grok", body)
            shell = _harness.write_stub(tmp / "agy", '#!/bin/sh\necho "$1"\nexit 4\n')
            ran = subprocess.run([str(one), "a"], capture_output=True, text=True)
            self.assertEqual((ran.stdout, ran.returncode), ("grok ['a']\n", 3))
            ran = subprocess.run([str(shell), "b"], capture_output=True, text=True)
            self.assertEqual((ran.stdout, ran.returncode), ("b\n", 4))

    def test_stubs_share_one_read_only_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            one = _harness.write_stub(tmp / "grok", "print(1)\n")
            two = _harness.write_stub(tmp / "codex", "print(2)\n")
            self.assertEqual(one.resolve(), two.resolve())
            self.assertEqual(one.resolve().stat().st_mode & 0o222, 0)


if __name__ == "__main__":
    unittest.main()
