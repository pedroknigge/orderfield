"""A child is judged by signs of life; the leader sees every requirement.

Real processes: signals, process groups and exit codes are the subject.
"""
from __future__ import annotations

INPROCESS_OPT_OUT = True

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
OF_PY = ROOT / "scripts" / "of.py"
sys.path.insert(0, str(ROOT / "scripts"))

import of  # noqa: E402
from of.field import SpawnRecord  # noqa: E402
from of.progress import Progress  # noqa: E402
from of.supervise import ChildTree, ChildWatch, StopRequest, _cpu_field  # noqa: E402

PACKET = ".orderfield/waves/001/packets/{}.json"

# Publishes a bound done residual, then follows the mode in argv[1].
AGENT = r'''
import hashlib, json, os, pathlib, subprocess, sys, time
mode = sys.argv[1]
home = pathlib.Path(os.environ.get("OF_FIELD_HOME") or ".orderfield")
root = home.resolve().parent
kid = os.environ["OF_CHILD"]
pathlib.Path(root / f"{kid}.pid").write_text(str(os.getpid()))
if mode == "sleep":
    time.sleep(120)
if mode in ("tool", "drain"):
    # A harness may run its tools in a session of their own.
    code = "import time\nend=time.time()+60\nwhile time.time()<end: pass" if mode == "tool" else "import time; time.sleep(60)"
    tool = subprocess.Popen([sys.executable, "-c", code], start_new_session=mode == "tool")
    pathlib.Path(root / f"{kid}.tool").write_text(str(tool.pid))
    if mode == "drain":
        sys.exit(0)
    tool.wait()
if mode == "fail":
    print("error: the flag --nope is not known", file=sys.stderr)
    sys.exit(3)
packet = json.loads((home / "waves/001/packets" / f"{kid}.json").read_text())
scratch = home / "work/scratch" / kid
scratch.mkdir(parents=True, exist_ok=True)
(scratch / "notes.md").write_text("mapped\n")
ref = f".orderfield/work/scratch/{kid}/notes.md"
sha = hashlib.sha256(b"mapped\n").hexdigest()
residual = {
    "status": "done", "result_ref": ref,
    "residual": {"wants_to_change": [], "proposed_patch": None,
                 "evidence": f"mapped\nartifact_sha: {ref} sha256={sha}\nrollback: git checkout -- {ref}"},
    "metrics": {"uncertainty": 0.2, "divergence": 0.0, "tool_failures": 0, "novelty": False},
}
for key in __IDENTITY__:
    residual[key] = packet[key]
if mode == "slow":
    time.sleep(2)
dest = root / packet["residual_path"]
dest.parent.mkdir(parents=True, exist_ok=True)
dest.write_text(json.dumps(residual))
'''


class Field:
    def __init__(self, test: unittest.TestCase) -> None:
        self.test = test
        self.tmp = Path(tempfile.mkdtemp(prefix="of-supervise-")).resolve()
        test.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("OF_")}
        self.env.update(OF_NO_UPDATE_CHECK="1", OF_LEARNINGS=str(self.tmp / "learn.json"),
                        OF_SPAWN_REGISTRY=str(self.tmp / "registry.json"))
        self.agent = self.tmp / "agent.py"
        self.agent.write_text(AGENT.replace("__IDENTITY__", repr(tuple(of.PACKET_IDENTITY_FIELDS))))
        self.ok("init", "--mission", "m", "--phase", "explore")
        self.ok("spec", "--add", "MAP-001", "--text", "map the storage layer")
        self.ok("spec", "--add", "MAP-002", "--text", "map the network layer")

    def argv(self, *args: str) -> list[str]:
        return [sys.executable, str(OF_PY), *args]

    def of(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(self.argv(*args), cwd=self.tmp, env={**self.env, **env},
                              capture_output=True, text=True, timeout=60)

    def ok(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        r = self.of(*args, **env)
        self.test.assertEqual(r.returncode, 0, f"{args}\n{r.stdout}\n{r.stderr}")
        return r

    def pack(self, child: str, *req: str) -> None:
        flags = [x for r in req for x in ("--owns-requirement", r)]
        self.ok("pack", "--slice", f"map {child}", "--role", "explorer", "--child-id", child, *flags)

    def spawn_argv(self, child: str, *extra: str) -> list[str]:
        return self.argv("spawn", "--adapter", "generic", "--packet", PACKET.format(child), *extra)

    def agent_env(self, mode: str) -> dict[str, str]:
        return {**self.env, "OF_AGENT": f"{sys.executable} {self.agent} {mode}"}

    def spawn(self, child: str, mode: str, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(self.spawn_argv(child, *extra), cwd=self.tmp, env=self.agent_env(mode),
                              capture_output=True, text=True, timeout=60)

    def start(self, child: str, mode: str, *extra: str) -> tuple[subprocess.Popen[str], int]:
        # A runner started with `&` hands down an ignored SIGINT, and Python keeps it.
        proc = subprocess.Popen(self.spawn_argv(child, *extra), cwd=self.tmp, env=self.agent_env(mode),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        self.test.addCleanup(lambda: proc.poll() is None and proc.kill())
        pidfile = self.tmp / f"{child}.pid"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if pidfile.is_file() and pidfile.read_text() and self.meta(child).get("pid"):
                return proc, int(pidfile.read_text())
            time.sleep(0.05)
        proc.kill()
        self.test.fail(f"child never started: {proc.communicate()}")

    def meta(self, child: str) -> dict:
        return json.loads((self.tmp / f".orderfield/waves/001/spawns/{child}.json").read_text())

    def progress(self) -> dict:
        return json.loads(self.ok("progress", "--json").stdout)


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


class Watch(unittest.TestCase):
    def watch(self, **over):
        self.now, self.sign = 1000.0, None
        self.states: list[str] = []
        args = dict(hang_s=1800, progress_s=0, clock=lambda: self.now,
                    work=lambda elapsed: self.sign, on_change=lambda w, s: self.states.append(s))
        return ChildWatch(**{**args, **over})

    def run_for(self, watch, seconds: int, sign: str | None = None) -> str:
        self.sign = sign
        for _ in range(seconds):
            self.now += 1
            if watch.tick() in (ChildWatch.HUNG, ChildWatch.LINGER):
                break
        return watch.state

    def test_silence_is_quiet_then_hung(self) -> None:
        watch = self.watch()
        self.assertEqual(self.run_for(watch, 299), "active")
        self.assertEqual(self.run_for(watch, 2), "quiet")
        self.assertEqual(self.run_for(watch, 2000), "hung")
        self.assertEqual(self.states, ["quiet", "hung"])

    def test_a_suspended_machine_is_not_silence(self) -> None:
        for jump in (40_000, -40_000):
            with self.subTest(jump):
                watch = self.watch()
                self.run_for(watch, 100)
                self.now += jump
                self.assertEqual(watch.tick(), "active")
                self.assertAlmostEqual(watch.silence(), 100, delta=2)
                self.assertEqual(self.run_for(watch, 2000), "hung")

    def test_work_of_a_tree_is_judged_per_process(self) -> None:
        """A finished tool takes its CPU time out of ps; a new one is a sign."""
        tree, me = ChildTree(10), {10: (1, 10, 1.0)}
        with mock.patch.object(ChildTree, "table", side_effect=[
            {**me, 11: (10, 10, 50.0)},
            {**me, 12: (10, 12, 0.1), 99: (1, 99, 900.0)},
            {**me, 12: (1, 12, 9.0)},
            {**me, 12: (1, 12, 9.1)},
            {},
        ]):
            self.assertEqual([tree.sign(15) for _ in range(5)],
                             [None, "new process", "cpu", None, None])

    def test_work_output_and_scratch_keep_a_long_child_alive(self) -> None:
        self.assertEqual(self.run_for(self.watch(), 20000, "cpu"), "active")
        watch = self.watch()
        for _ in range(100):
            self.run_for(watch, 200)
            watch.output()
        self.assertEqual(watch.state, "active")
        watch = self.watch(scratch_mtime=lambda: self.now // 200)
        self.assertEqual(self.run_for(watch, 5000), "active")

    def test_zero_never_stops(self) -> None:
        self.assertEqual(self.run_for(self.watch(hang_s=0), 90000), "quiet")

    def test_silent_process_after_a_valid_residual_is_closed(self) -> None:
        watch = self.watch(landed=lambda: True)
        self.assertEqual(self.run_for(watch, 1000), "lingering")
        self.assertLess(self.now, 1130)

    def test_ps_time_forms(self) -> None:
        self.assertEqual(_cpu_field("0:01.50"), 1.5)
        self.assertEqual(_cpu_field("1-02:03:04"), 93784.0)
        self.assertIsNone(_cpu_field("-"))


@unittest.skipUnless(os.name == "posix", "process groups")
class SpawnEnds(unittest.TestCase):
    def test_interrupting_spawn_stops_the_child(self) -> None:
        for name in ("SIGINT", "SIGTERM"):
            with self.subTest(name):
                field = Field(self)
                field.pack("c1", "MAP-001")
                proc, pid = field.start("c1", "sleep")
                proc.send_signal(getattr(signal, name))
                out, err = proc.communicate(timeout=30)
                self.assertNotEqual(proc.returncode, 0, out + err)
                self.assertTrue(gone(pid), "the child outlived its watcher")
                self.assertEqual(field.meta("c1")["outcome"], "interrupted")

    def test_silent_child_is_stopped_as_hung_without_a_time_limit(self) -> None:
        field = Field(self)
        field.pack("c1", "MAP-001")
        r = field.spawn("c1", "sleep", "--hang-seconds", "2")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("quiet", r.stderr)
        self.assertIn("hung child_id=c1", r.stderr)
        self.assertEqual(field.meta("c1")["outcome"], "hung")
        row = {x["id"]: x for x in field.progress()["requirements"]}["MAP-001"]
        self.assertEqual((row["group"], row["child_id"]), ("attention", "c1"))

    def tool_pid(self, f: Field, child: str) -> int:
        path = f.tmp / f"{child}.tool"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not (path.is_file() and path.read_text()):
            time.sleep(0.05)
        return int(path.read_text())

    def test_a_silent_tool_in_its_own_session_is_work_and_ends_with_the_child(self) -> None:
        f = Field(self)
        f.pack("a", "MAP-001")
        proc, pid = f.start("a", "tool", "--hang-seconds", "20")
        tool = self.tool_pid(f, "a")
        time.sleep(26)
        self.assertIsNone(proc.poll(), "a busy tool was called silence")
        self.assertEqual(f.ok("stop", "--child-id", "a").returncode, 0)
        out, _err = proc.communicate(timeout=30)
        self.assertTrue(gone(pid) and gone(tool))
        self.assertEqual(f.meta("a")["outcome"], "stopped")
        self.assertIn("cause        of stop", out)

    def test_interrupt_while_the_pipes_drain_ends_the_tool(self) -> None:
        f = Field(self)
        f.pack("a", "MAP-001")
        proc, _pid = f.start("a", "drain")
        tool = self.tool_pid(f, "a")
        time.sleep(1)
        self.assertIn("finishing", f.ok("progress").stdout)
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 130)
        self.assertTrue(gone(tool))

    def test_a_signal_during_the_launch_leaves_no_child(self) -> None:
        """The signal arrives as Popen returns, before the pid is recorded."""
        f = Field(self)
        f.pack("a", "MAP-001")
        driver = f.tmp / "driver.py"
        driver.write_text(
            "import os, runpy, signal, subprocess, sys, time\n"
            f"sys.path.insert(0, {str(ROOT / 'scripts')!r})\n"
            "real = subprocess.Popen\n"
            "class P(real):\n"
            "    def __init__(self, argv, *a, **k):\n"
            "        super().__init__(argv, *a, **k)\n"
            "        if 'agent.py' in ' '.join(map(str, argv)):\n"
            f"            open({str(f.tmp / 'born')!r}, 'w').write(str(self.pid))\n"
            "            os.kill(os.getpid(), signal.SIGTERM)\n"
            "subprocess.Popen = P\n"
            f"sys.argv = {f.spawn_argv('a')[1:]!r}\n"
            f"runpy.run_path({str(OF_PY)!r}, run_name='__main__')\n"
        )
        r = subprocess.run([sys.executable, str(driver)], cwd=f.tmp, env=f.agent_env("sleep"),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 130, r.stderr)
        self.assertTrue(gone(int((f.tmp / "born").read_text())))
        self.assertEqual(f.meta("a")["outcome"], "interrupted")

    def test_a_closed_pipe_does_not_end_the_child(self) -> None:
        f = Field(self)
        f.pack("a", "MAP-001")
        read, write = os.pipe()
        proc = subprocess.Popen(f.spawn_argv("a"), cwd=f.tmp, stdout=write, stderr=write,
                                env={**f.agent_env("slow"), "OF_PROGRESS_SECONDS": "1"})
        os.close(read)
        os.close(write)
        self.assertEqual(proc.wait(timeout=60), 0)
        self.assertEqual(f.meta("a")["outcome"], "ok")

    def test_a_bad_setting_refuses_before_the_claim(self) -> None:
        f = Field(self)
        f.pack("a", "MAP-001")
        r = subprocess.run(f.spawn_argv("a"), cwd=f.tmp, capture_output=True, text=True, timeout=60,
                           env={**f.agent_env("done"), "OF_PROGRESS_SECONDS": "30s"})
        self.assertEqual(r.returncode, 1)
        self.assertFalse((f.tmp / ".orderfield/waves/001/spawns/a.json").exists())
        self.assertEqual(f.spawn("a", "done").returncode, 0)

    def test_packet_seconds_never_stops_the_child(self) -> None:
        field = Field(self)
        field.ok("pack", "--slice", "map c1", "--role", "explorer", "--child-id", "c1",
                 "--owns-requirement", "MAP-001", "--seconds", "1")
        r = field.spawn("c1", "slow")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_report_at_the_end_names_each_requirement(self) -> None:
        field = Field(self)
        field.pack("c1", "MAP-001")
        r = field.spawn("c1", "done")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"report +c1: reported done after \d+s, outcome=ok")
        self.assertIn("requirement  MAP-001: reported done; not verified yet", r.stdout)
        self.assertIn("progress     0/2 verified", r.stdout)
        field.pack("c2", "MAP-002")
        bad = field.spawn("c2", "fail")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("MAP-002: ended without report", bad.stdout)

    def test_failed_child_reports_the_words_of_the_harness(self) -> None:
        f = Field(self)
        f.pack("a", "MAP-001")
        r = f.spawn("a", "fail")
        self.assertEqual(r.returncode, 1)
        self.assertIn("cause        error: the flag --nope is not known", r.stdout)
        resume = f.ok("resume").stdout
        self.assertIn("the child ended with no residual", resume)
        self.assertNotIn("packed children have no spawn record", resume)

    def test_a_log_without_output_gives_no_cause(self) -> None:
        from of.progress import ChildReport

        log = Path(tempfile.mkdtemp(prefix="of-cause-")) / "a.log"
        self.addCleanup(shutil.rmtree, log.parent, True)
        log.write_text("# stdout\n\n\n# stderr\n\n")
        self.assertEqual(ChildReport.cause({"outcome": "nonzero_exit", "log": str(log)}), "")

    def test_a_claim_with_a_live_launcher_is_starting_not_dead(self) -> None:
        f = Field(self)
        f.pack("a", "MAP-001")
        path = f.tmp / ".orderfield/waves/001/spawns/a.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        # Older than any fixed grace: trust probes can take a minute.
        record = {"child_id": "a", "wave": 1, "adapter": "generic",
                  "started_at": "2026-01-01T00:00:00Z", "launcher": SpawnRecord.launcher()}
        path.write_text(json.dumps(record))
        self.assertIn("starting", f.ok("progress").stdout)
        r = f.spawn("a", "done", "--force-spawn", "--reason", "looks dead")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("already has a spawn in flight", r.stderr)
        gone = subprocess.Popen(["true"])
        gone.wait()
        record["launcher"]["pid"] = gone.pid
        path.write_text(json.dumps(record))
        self.assertIn("process gone", f.of("progress").stdout)

    def test_json_mode_keeps_stderr_machine_readable(self) -> None:
        field = Field(self)
        field.pack("c1", "MAP-001")
        argv = field.spawn_argv("c1")
        argv.insert(2, "--json")
        r = subprocess.run(argv, cwd=field.tmp, env=field.agent_env("done"),
                           capture_output=True, text=True, timeout=60)
        events = [json.loads(line) for line in r.stderr.splitlines() if line.strip()]
        report = next(e for e in events if e["event"] == "child_report")
        self.assertEqual(report["requirements"], {"MAP-001": "reported done; not verified yet"})


@unittest.skipUnless(os.name == "posix", "process groups")
class Stop(unittest.TestCase):
    def test_stop_ends_one_child_and_leaves_the_sibling(self) -> None:
        field = Field(self)
        field.pack("c1", "MAP-001")
        field.pack("c2", "MAP-002")
        one, pid1 = field.start("c1", "sleep")
        two, pid2 = field.start("c2", "sleep")
        states = {c["child_id"]: c["state"] for c in field.progress()["children"]}
        self.assertEqual(states, {"c1": "running", "c2": "running"})
        r = field.ok("stop", "--child-id", "c1", "--reason", "wrong slice")
        self.assertIn(f"stopped      c1 pid={pid1}", r.stdout)
        one.communicate(timeout=30)
        self.assertEqual(one.returncode, 1)
        meta = field.meta("c1")
        self.assertEqual((meta["outcome"], meta["stop_reason"]), ("stopped", "wrong slice"))
        self.assertTrue(gone(pid1))
        self.assertFalse(gone(pid2))
        field.ok("stop", "--child-id", "c2")
        two.communicate(timeout=30)
        self.assertIn("already ended", field.ok("stop", "--child-id", "c1").stdout)

    def test_stop_settles_the_record_when_the_watcher_was_killed(self) -> None:
        field = Field(self)
        field.pack("c1", "MAP-001")
        proc, pid = field.start("c1", "sleep")
        proc.kill()
        proc.communicate(timeout=30)
        self.assertFalse(gone(pid))
        field.ok("stop", "--child-id", "c1")
        self.assertTrue(gone(pid))
        self.assertEqual(field.meta("c1")["outcome"], "stopped")
        self.assertFalse(StopRequest.marker(
            field.tmp / ".orderfield/waves/001/spawns/c1.json").exists())

    def test_stop_refuses_a_child_and_an_unknown_id(self) -> None:
        field = Field(self)
        field.pack("c1", "MAP-001")
        self.assertNotEqual(field.of("stop", "--child-id", "nope").returncode, 0)
        self.assertIn("no of spawn record", field.of("stop", "--child-id", "c1").stderr)
        self.assertNotEqual(field.of("stop", "--child-id", "c1", OF_CHILD="c1").returncode, 0)


@unittest.skipUnless(os.name == "posix", "process groups")
class Follow(unittest.TestCase):
    def test_follow_ends_with_the_child_and_prints_the_change(self) -> None:
        field = Field(self)
        field.pack("c1", "MAP-001")
        proc, _pid = field.start("c1", "slow")
        r = field.of("progress", "--follow")
        proc.communicate(timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MAP-001  in progress (running)", r.stdout)
        self.assertRegex(r.stdout, r"\d\d:\d\d:\d\d  MAP-001  reported done; not verified yet")
        self.assertIn("done         c1 reported", r.stdout)

    def test_follow_exits_2_when_a_child_needs_the_leader(self) -> None:
        field = Field(self)
        field.pack("c1", "MAP-001")
        proc, _pid = field.start("c1", "sleep", "--hang-seconds", "3")
        r = field.of("progress", "--follow")
        proc.communicate(timeout=30)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("attention    c1", r.stdout)

    def test_the_hang_window_of_the_spawn_is_the_window_of_every_reader(self) -> None:
        f = Field(self)
        f.pack("a", "MAP-001")
        proc, pid = f.start("a", "sleep", "--hang-seconds", "7200")
        proc.kill()  # the watcher only; its child lives on
        proc.communicate()
        self.addCleanup(lambda: gone(pid) or os.kill(pid, signal.SIGKILL))
        path = f.tmp / ".orderfield/waves/001/spawns/a.json"
        meta = json.loads(path.read_text())
        old = "2026-01-01T00:00:00Z"
        for window, code in ((0, 0), (1800, 2)):
            meta.update(started_at=old, hang_s=window)
            meta.setdefault("activity", {})["last_sign_at"] = old
            path.write_text(json.dumps(meta))
            targets = json.loads(f.ok("resume", "--json").stdout)["targets"]
            stops = any("stop" in t["argv"] for t in targets)
            self.assertEqual(stops, bool(window), targets)
            if window:
                r = f.of("progress", "--follow")
                self.assertEqual(r.returncode, code, r.stdout)
                self.assertIn("attention    a", r.stdout)

    def test_json_without_a_field_is_json(self) -> None:
        empty = Path(tempfile.mkdtemp(prefix="of-empty-"))
        self.addCleanup(shutil.rmtree, empty, True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("OF_")}
        r = subprocess.run([sys.executable, str(OF_PY), "progress", "--json"], cwd=empty, env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(r.stdout)["kind"], "no_order")

    def test_snapshot_with_nothing_running(self) -> None:
        field = Field(self)
        doc = field.progress()
        self.assertEqual(doc["summary"], {"total": 2, "verified": 0, "unassigned": 2})
        r = field.of("progress", "--follow")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("no child is running", r.stdout)
        self.assertEqual(set(Progress.CHILD), {
            value for name, value in vars(of.ChildState).items()
            if name.isupper() and isinstance(value, str) and value in Progress.CHILD
        })


if __name__ == "__main__":
    unittest.main()
