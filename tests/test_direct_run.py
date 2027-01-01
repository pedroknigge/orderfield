import contextlib
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from tests.test_direct_core import FALSE, OF, TRUE, Base

FAKE = '''#!{py}
import json, os, sys, time
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
text = sys.stdin.read()
open("prompt.txt", "w").write(text)
open("pwd.txt", "w").write(os.environ["PWD"])
say = lambda **k: print(json.dumps(k), flush=True)
say(type="assistant", message={{"content": [{{"type": "tool_use", "name": "Write", "input": {{"file_path": "/x/a.py"}}}}]}})
say(type="system", subtype="permission_denied", tool_name="Bash")
print("not json", flush=True)
mode = os.environ.get("FAKE", "")
if mode in ("slow", "stubborn", "leave"):
    import signal, subprocess
    if mode == "stubborn": signal.signal(signal.SIGTERM, signal.SIG_IGN)
    k = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=mode == "slow")
    open("kid", "w").write(str(k.pid))
    say(type="assistant", message={{"content": [{{"type": "tool_use", "name": "Ready"}}]}})
if mode in ("slow", "stubborn"): time.sleep(30)
if mode == "late": time.sleep(4)
if mode == "die": sys.exit(3)
if mode == "busy":  # silent, but at work
    t = time.time()
    while time.time() - t < 12: pass
if mode == "short":  # many processes, one after the other
    import subprocess
    t = time.time()
    while time.time() - t < 12: subprocess.run([sys.executable, "-c", "import time; t = time.process_time()\\nwhile time.process_time() - t < .6: pass\\ntime.sleep(2.3)"])  # a look comes each 2 s, so it sees each one after its work
if mode == "pipe":  # the tool is in its own group, and the harness ends on its closed pipe
    import subprocess
    open("kid", "w").write(str(subprocess.Popen(["sleep", "40"], stdout=subprocess.DEVNULL, start_new_session=True).pid))
    while True: say(type="assistant", message={{"content": [{{"type": "tool_use", "name": "Ready"}}]}}); time.sleep(.2)
if mode == "delete":
    [os.remove(x) for x in ("old.py", "src/sub/old.py") if os.path.exists(x)]; say(type="result", is_error=False, result="gone"); sys.exit()
if mode == "linger":  # the final message, and then it does not end
    import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN)
if mode == "alive":
    while True: say(type="keep_alive"); time.sleep(.3)
if mode == "rate_limit":
    while True: say(type="rate_limit_event", status="throttled"); time.sleep(.3)
if mode == "die_pipe":
    import subprocess
    open("kid", "w").write(str(subprocess.Popen(["sleep", "20"]).pid))
    sys.exit(3)
if mode == "drain_big":
    say(type="assistant", message={{"content": "thinking as string"}})
    say(type="system", subtype="api_error", error={{"message": "overloaded"}})
    open("a.py", "w").write("x = 1")
    say(type="result", is_error=False, result="big-ok-" + "z" * (2 * 1024 * 1024), usage={{"input_tokens": 5, "output_tokens": 3}})
    sys.exit(0)
if mode != "idle": open("a.py", "w").write("x = 1")
say(type="result", is_error=mode == "error", result="all done", total_cost_usd=0.5, usage={{"input_tokens": 7, "output_tokens": 2}})
time.sleep(30)
'''



@unittest.skipIf(os.name == "nt", "uses a POSIX script as a fake harness")
class Run(Base):
    def setUp(self):
        super().setUp()
        self.bin = self.d / "bin"
        self.bin.mkdir()
        fake = self.bin / "claude"
        fake.write_text(FAKE.format(py=sys.executable))
        fake.chmod(0o755)
        self.of("start", "--no-loop", text="general rule\nbuild a\nbuild b\n")

    def child(self, *extra, name="a", lines="L2", files="a.py", check=TRUE, mode="", wait=True, ready="Ready"):
        env = dict({k: v for k, v in os.environ.items() if not k.startswith('ORCA')}, PATH=f"{self.bin}:/usr/bin:/bin", FAKE=mode, OF_HARNESS="claude")
        p = subprocess.Popen([sys.executable, OF, "run", name, lines, "do it", "--files", files, "--check", check, *extra],
                             cwd=self.d, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if not wait:
            self.addCleanup(lambda: (p.poll() is None and p.terminate(), p.wait(), p.stdout.close()))
            live = self.d / f".orderfield/live/{name}.json"
            for _ in range(600):  # a machine with load needs more than 5 s
                if live.exists() and json.loads(live.read_text())["last"].startswith(ready):
                    return p
                time.sleep(.05)
            self.fail("the child did not start")
        out = p.communicate(timeout=90)[0]
        return p.returncode, out

    def test_fx_child_reads_stream_events_and_never_uses_full_access(self):
        fake = self.bin / "fx"
        fake.write_text(f"""#!{sys.executable}
import json, sys
if "--version" in sys.argv:
    print("fx 0.0.21"); raise SystemExit(0)
open("argv.txt", "w").write(" ".join(sys.argv[1:]))
text = sys.stdin.read()
open("prompt.txt", "w").write(text)
say = lambda **k: print(json.dumps(k), flush=True)
say(type="tool_start", name="write_file", target="a.py", arguments={{"path": "a.py"}})
open("a.py", "w").write("x = 1")
say(type="tool_end", name="write_file", status="completed")
say(type="result", final_output="fx done", exit_code=0, usage={{"input_tokens": 3, "output_tokens": 1}})
""")
        fake.chmod(0o755)
        env = dict({k: v for k, v in os.environ.items() if not k.startswith("ORCA")}, PATH=f"{self.bin}:/usr/bin:/bin", OF_HARNESS="fx")
        r = subprocess.run([sys.executable, OF, "run", "a", "L2", "do it", "--files", "a.py", "--check", TRUE, "--with", "fx", "--model", "m", "--effort", "low"],
                           cwd=self.d, env=env, capture_output=True, text=True, timeout=90)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        argv = (self.d / "argv.txt").read_text()
        self.assertIn("ask --stream-events --auto", argv)
        self.assertIn("--model m", argv)
        self.assertIn("--effort low", argv)
        self.assertNotIn("full-access", argv)
        self.assertIn("do it", (self.d / "prompt.txt").read_text())

    def test_fx_on_native_windows_stops_with_a_clear_message(self):
        import io
        from unittest.mock import patch
        import direct.run as runmod
        err = io.StringIO()
        here = os.getcwd()
        os.chdir(self.d)
        try:
            with patch.object(runmod.sys, "platform", "win32"), contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
                runmod.run(type("O", (), {"files": ["a.py"], "check": TRUE, "harness": "fx", "lines": "L2",
                                          "name": "a", "task": "do it", "model": "", "effort": "", "review": False,
                                          "quiet_limit": 0})())
        finally:
            os.chdir(here)
        self.assertIn("fx has no native Windows build", err.getvalue())

    def test_ends_at_the_report_and_proves_the_lines(self):
        t = time.time()
        rc, out = self.child()
        self.assertEqual(rc, 0, out)
        self.assertLess(time.time() - t, 25)  # the fake stays alive for 30 s
        for s in ("Write a.py", "PERMISSION DENIED: Bash", "all done", "check PASSED for L2"):
            self.assertIn(s, out)
        self.assertIn("[x] L2", self.of("resume"))
        last = json.loads((self.d / ".orderfield/log.jsonl").read_text().splitlines()[-1])
        self.assertEqual((last["usd"], last["tok_in"]), (0.5, 7))

    def test_prompt_has_the_order_and_marks_the_slice(self):
        self.child()
        text = (self.d / "prompt.txt").read_text()
        self.assertIn(">> build a", text)
        self.assertIn("   general rule", text)

    def test_the_word_of_a_child_is_no_proof(self):
        rc, out = self.child(check=f'"{sys.executable}" -c "raise SystemExit(1)"')
        self.assertEqual(rc, 1)
        self.assertIn("check FAILED", out)
        self.assertIn("[!] L2", self.of("resume"))

    def test_child_that_dies_or_errors_is_not_success(self):
        for mode in ("die", "error"):
            rc, out = self.child(mode=mode)
            self.assertEqual(rc, 1, out)
            self.assertIn("FAILED", out)
            self.assertIn("exit 3" if mode == "die" else "all done", out)

    def test_second_writer_is_refused_and_a_disjoint_one_runs(self):
        self.child(mode="slow", wait=False)
        self.assertIn("collides", self.child(name="b", lines="L3", files="A.py")[1])
        self.assertEqual(self.child(name="b", lines="L2", files="b.py")[0], 0)  # a line can have many children
        self.assertEqual(self.child(name="b", lines="L3", files="b.py")[0], 0)
        self.assertIn("[>] L2", self.of("resume"))
        self.assertRegex(self.of("watch", "--line"), r"of 1/3 \| a \d+s Ready")

    def test_stop_ends_the_process_tree(self):
        p = self.child(mode="slow", wait=False)
        pid = json.loads((self.d / ".orderfield/live/a.json").read_text())["pid"]
        self.of("stop", "a")
        self.assertEqual(p.wait(timeout=25), 130)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_stop_does_not_touch_the_next_child_with_the_same_name(self):
        from unittest import mock
        from direct import core, run
        self.child(mode="slow", wait=False)
        path, f, end = self.d / ".orderfield/live/a.json", core.Field(self.d / ".orderfield"), run.end

        def later(known, sig, **kw):  # the next child starts while `of stop` ends the processes of the first
            end(known, sig, **kw)
            path.write_text(json.dumps({**json.loads(path.read_text()), "t0": 1, "state": "running"}))
        with mock.patch.object(core.Field, "find", lambda: f), mock.patch.object(run, "end", later), mock.patch.object(core, "table"):
            run.stop(type("O", (), {"name": "a"}))
        self.assertEqual(json.loads(path.read_text())["state"], "running")

    def test_killed_launcher_leaves_a_visible_orphan(self):
        p = self.child(mode="slow", wait=False)
        p.send_signal(signal.SIGKILL)
        p.wait()
        self.assertIn("lost", self.of("resume"))
        self.assertIn("still running", self.child()[1])
        self.of("stop", "a")
        self.assertEqual(self.child()[0], 0)

    def test_children_that_share_a_line_all_need_a_good_check(self):
        self.child(name="a", files="a.py")
        self.child(name="b", files="b.py", check=FALSE)
        self.assertIn("[!] L2", self.of("resume"))
        self.child(name="b2", files="b.py")  # the same files: it replaces the result of b
        self.assertIn("[x] L2", self.of("resume"))
        self.child(name="b", files="b.py", check=FALSE)
        self.of("prove", "L2", TRUE)  # the leader proves the line as a whole
        self.assertIn("[x] L2", self.of("resume"))

    def test_close_runs_the_check_of_each_child(self):
        self.of("note", "L1,L3", "context")
        for n in "ab":
            self.child(name=n, files=f"{n}.py", check=f'"{sys.executable}" -c "open(\'flag{n}\')"', mode="flag")
        self.assertIn("[!] L2", self.of("resume"))
        for n in "ab":
            (self.d / f"flag{n}").touch()
            self.child(name=n, files=f"{n}.py", check=f'"{sys.executable}" -c "open(\'flag{n}\')"')
        self.of("close")
        (self.d / "flaga").unlink()
        self.assertIn("flaga", self.of("close", rc=1))

    def test_a_good_check_is_no_proof_if_the_child_did_not_finish(self):
        rc, out = self.child(mode="die")
        self.assertEqual(rc, 1)
        self.assertIn("did not finish, so L2 has no proof", out)
        self.assertIn("of prove L2 ", out)
        self.assertIn("[ ] L2", self.of("resume"))

    def test_the_leader_sees_what_a_child_wrote(self):
        self.assertIn("changed nothing in a.py", self.child(mode="idle")[1])
        (self.bin / "grok").write_text(f"""#!{sys.executable}
import json, os, sys
if "--version" in sys.argv:
    print("grok 2.0.31 (deadbeef, public 1.0.122) [unified]"); raise SystemExit(0)
open("a.py", "w").write("x")
for path in ("a.py", "other.py", "../out.py", os.path.expanduser("~/.zshrc"), os.path.expanduser("~/.grok/config.toml"), os.path.expanduser("~/.grok/sessions/1/plan.md")):
    print(json.dumps(dict(type="tool_call", subtype="started", tool_call=dict(function=dict(name="write", arguments=json.dumps(dict(file_path=os.path.abspath(path))))))))
print(json.dumps(dict(type="result", is_error=False, result="ok", usage={{}})))
""")
        (self.bin / "grok").chmod(0o755)
        out = self.child("--with", "grok")[1]
        self.assertIn("WROTE OUTSIDE ITS FILES: other.py", out)
        self.assertIn("WROTE OUTSIDE ITS FILES: ../out.py", out)
        self.assertNotIn("FILES: a.py", out)
        self.assertRegex(out, "FILES: .*\\.zshrc")  # it says so in its stream; the test writes nothing there
        self.assertRegex(out, "FILES: .*config\\.toml")
        self.assertNotRegex(out, r"FILES: .*plan\.md")
        self.assertNotIn("changed nothing", out)

    def test_the_message_of_a_failed_harness_is_its_report(self):
        (self.bin / "codex").write_text("""#!/bin/sh
if [ "$1" = "--version" ]; then echo "codex-cli 0.180.0"; exit 0; fi
echo '{"type":"turn.failed","error":{"message":"usage limit reached"}}'
sleep 20
""")
        (self.bin / "codex").chmod(0o755)
        self.assertNotIn("no final message", self.child("--with", "codex")[1])
        self.assertIn("usage limit reached", self.of("resume"))

    def test_during_its_check_a_child_still_runs(self):
        p = self.child(check="sleep 20", wait=False, ready="check: ")
        self.assertIn("[>] L2", self.of("resume"))
        self.assertIn("collides", self.child(name="b", lines="L3")[1])
        self.of("stop", "a")
        self.assertEqual(p.wait(timeout=25), 130)
        self.assertIn("[ ] L2", self.of("resume"))

    def test_a_child_of_another_request_has_its_own_name_and_shares_the_files(self):
        self.of("start", "--new", text="another\n")
        os.environ["OF_REQUEST"] = "1"
        self.addCleanup(os.environ.pop, "OF_REQUEST", None)
        self.child(mode="slow", wait=False)
        os.environ["OF_REQUEST"] = "2"
        self.assertIn("collides", self.child(lines="L1")[1])
        self.assertEqual(self.child(lines="L1", files="z.py")[0], 0)  # the same name in another request

    def test_a_silent_child_at_work_is_not_stopped_but_a_keep_alive_is_no_work(self):
        with ThreadPoolExecutor() as x:
            busy = x.submit(self.child, "--quiet-limit", "8", mode="busy")
            alive = x.submit(self.child, "--quiet-limit", "3", name="b", lines="L3", files="b.py", mode="alive")
            self.assertEqual(busy.result()[0], 0, busy.result()[1])
            self.assertIn("HUNG", alive.result()[1])

    def test_a_project_behind_a_link_has_one_path(self):
        self.child()  # the permission rules of a harness have the real path, so a child must not see the link
        link = self.d.parent / (self.d.name + "-link")
        link.symlink_to(self.d)
        self.addCleanup(link.unlink)
        env = {**os.environ, "PATH": f"{self.bin}:/usr/bin:/bin", "OF_HARNESS": "claude", "PWD": str(link)}
        subprocess.run([sys.executable, OF, "run", "l", "L2", "x", "--files", "a.py", "--check", TRUE], cwd=link, env=env, capture_output=True)
        self.assertEqual((self.d / "pwd.txt").read_text(), str(self.d))

    def test_an_unknown_harness_asks_the_user(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "GROK", "GEMINI", "ANTIGRAVITY", "OPENCODE", "OF_", "AGY"))}
        r = subprocess.run([sys.executable, OF, "run", "a", "L2", "x", "--files", "a.py", "--check", TRUE], cwd=self.d, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("Ask the user which one", r.stderr)

    def test_quiet_child_is_stopped(self):
        rc, out = self.child("--quiet-limit", "2", mode="slow")
        self.assertEqual(rc, 1)
        self.assertIn("HUNG", out)

    def test_a_quiet_limit_of_0_never_stops_a_child(self):
        self.assertIn("HUNG", self.child("--quiet-limit", "1", mode="slow")[1])
        self.assertEqual(self.child("--quiet-limit", "0", mode="late")[0], 0)

    def test_the_limit_of_children_counts_all_requests(self):
        env = {**os.environ, "PATH": f"{self.bin}:/usr/bin:/bin", "OF_HARNESS": "claude", "OF_MAX_CHILDREN": "1"}
        self.child(mode="slow", wait=False)
        self.of("new", text="other\n")
        p = subprocess.Popen([sys.executable, OF, "run", "b", "L1", "x", "--files", "b.py", "--check", TRUE], cwd=self.d,
                             env={**env, "OF_REQUEST": "2"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stdout.close()))
        self.assertIn("waits for a free place", p.stdout.readline())
        subprocess.run([sys.executable, OF, "close", "--abandon", "the user cancelled"], cwd=self.d, env={**env, "OF_REQUEST": "2"}, check=True, capture_output=True)
        self.assertIn("b did not start: the request ended", p.communicate(timeout=60)[0])  # child a still runs

    def test_files_must_be_in_the_project(self):
        for bad in ("../x", "/etc", ".orderfield/ORDER.md"):
            self.assertEqual(self.child(files=bad)[0], 2)

    def kid_is_gone(self):
        kid = int((self.d / "kid").read_text())
        for _ in range(50):
            state = subprocess.run(["ps", "-o", "stat=", "-p", str(kid)], capture_output=True, text=True).stdout.strip()
            if not state or state.startswith("Z"):
                return True
            time.sleep(.05)
        return False

    def test_a_tool_that_starts_during_the_stop_does_not_stay(self):
        from direct import core, run
        name = f"48.{os.getpid()}"
        code = f"import subprocess, time\nfor _ in range(900): subprocess.Popen(['sleep', '{name}'], start_new_session=True); time.sleep(.003)"
        p = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
        time.sleep(.5)
        known = {p.pid: core.born(p.pid)}
        run.end(known, signal.SIGKILL)
        p.wait()
        time.sleep(.2)
        rows = [x.split(None, 2) for x in subprocess.run(["ps", "-axo", "pid=,stat=,command="], capture_output=True, text=True).stdout.splitlines()]
        stay = [int(x[0]) for x in rows if x[1:][-1] == f"sleep {name}" and x[1][0] != "Z"]
        for x in stay:
            os.kill(x, signal.SIGKILL)
        self.assertEqual(stay, [])

    def test_no_process_stays(self):
        self.assertEqual(self.child(mode="leave")[0], 0)
        self.assertTrue(self.kid_is_gone())
        for sig in (signal.SIGHUP, signal.SIGTERM):
            p = self.child(mode="stubborn", wait=False)
            p.send_signal(sig)
            time.sleep(.3)
            p.send_signal(signal.SIGTERM)  # the second signal must not stop the cleanup
            self.assertEqual(p.wait(timeout=25), 130)
            self.assertTrue(self.kid_is_gone(), sig)

    def test_many_short_processes_are_work(self):
        rc, out = self.child("--quiet-limit", "6", mode="short")
        self.assertEqual(rc, 0, out)

    def test_a_tool_that_lives_longer_than_its_harness_is_found(self):
        p = self.child(mode="pipe", wait=False)
        time.sleep(2.5)  # the state is saved each 2 s
        p.send_signal(signal.SIGKILL)
        p.wait()
        time.sleep(.5)
        self.assertIn("still running", self.child()[1])
        self.of("note", "L1-L3", "x")
        self.assertIn("of stop a", self.of("close", rc=2))
        self.of("stop", "a")
        self.assertTrue(self.kid_is_gone())
        self.of("close")

    def test_the_check_of_a_dead_launcher_is_found(self):
        p = self.child(check="echo $$ > kid; sleep 40; test -s kid", wait=False, ready="check:")
        live = self.d / ".orderfield/live/a.json"  # the launcher saves the number of the check some milliseconds after its start
        while not (self.d / "kid").exists() or (self.d / "kid").read_text().strip() != str(json.loads(live.read_text())["pid"]):
            time.sleep(.05)
        p.send_signal(signal.SIGKILL)
        p.wait()
        self.assertIn("collides", self.child(name="b")[1])
        self.of("stop", "a")
        self.assertTrue(self.kid_is_gone())

    def test_a_stop_in_the_cleanup_is_not_lost(self):
        p = self.child(mode="linger", wait=False, ready="Write")
        time.sleep(1.2)
        self.assertIn("stopped a", self.of("stop", "a"))
        self.assertEqual(p.wait(timeout=25), 130)
        self.assertIn("[ ] L2", self.of("resume"))
        self.assertEqual(self.child()[0], 0)  # the name and the files are free

    def test_a_signal_while_the_process_starts_leaves_nothing(self):
        for n in range(6):
            env = {**os.environ, "PATH": f"{self.bin}:/usr/bin:/bin", "FAKE": "slow", "OF_HARNESS": "claude"}
            p = subprocess.Popen([sys.executable, OF, "run", "a", "L2", "x", "--files", "a.py", "--check", TRUE], cwd=self.d, env=env, stdout=subprocess.DEVNULL)
            live = self.d / ".orderfield/live/a.json"
            while not live.exists() and p.poll() is None:
                time.sleep(.001)
            time.sleep(n * .006)
            p.terminate()
            p.wait(timeout=25)
            pid = json.loads(live.read_text())["pid"]
            self.assertFalse(pid and subprocess.run(["ps", "-p", str(pid)], capture_output=True).returncode == 0)
            live.unlink()
        left = subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True).stdout
        self.assertNotIn(str(self.bin / "claude"), left)

    def test_names_that_differ_in_case_are_one_name(self):
        self.child(mode="slow", wait=False)
        self.assertIn("still running", self.child(name="A", files="b.py")[1])

    def test_a_deleted_file_is_a_change_and_the_list_for_people_is_new(self):
        (self.d / "old.py").write_text("x")
        os.utime(self.d / "old.py", (1, 1))
        rc, out = self.child(files="old.py", mode="delete", check="test ! -f old.py")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("changed nothing", out)
        self.assertIn("L2 **proved**", (self.d / ".orderfield/REQUIREMENTS.md").read_text())

    def test_a_file_deleted_in_a_subdirectory_is_a_change(self):
        (self.d / "src/sub").mkdir(parents=True)
        for x in ("src/sub/old.py", "src/sub/stay.py", "src/sub", "src"):
            (self.d / x).touch()
            os.utime(self.d / x, (1, 1))
        self.assertNotIn("changed nothing", self.child(files="src", mode="delete")[1])

    def test_stop_does_not_kill_a_process_that_got_the_old_number(self):
        other = subprocess.Popen(["sleep", "30"])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        live = self.d / ".orderfield/live"
        live.mkdir()
        (live / "a.json").write_text(json.dumps(dict(
            name="a", state="running", launcher=other.pid, launcher_born="Mon Jan  1 00:00:00 2001", pid=other.pid,
            born="Mon Jan  1 00:00:00 2001", t0=1, seen=1, lines=[2], files=["a.py"], last="")))
        self.of("stop", "a")
        self.assertIsNone(other.poll())
        old = json.loads((live / "a.json").read_text())
        (live / "a.json").write_text(json.dumps({**old, "state": "running", "launcher_born": "", "born": ""}))
        self.of("stop", "a")
        self.assertIsNone(other.poll())
        self.assertEqual(self.child()[0], 0)

    def test_a_correction_of_the_clock_does_not_lose_a_process(self):
        sys.path.insert(0, os.path.dirname(OF))
        from direct.core import born
        from direct.run import tree
        p = subprocess.Popen(["sleep", "20"], start_new_session=True)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        day = "%a %b %d %H:%M:%S %Y"
        moved = lambda s: " ".join(time.strftime(day, time.localtime(time.mktime(time.strptime(born(p.pid), day)) + s)).split())  # noqa: E731
        self.assertIn(p.pid, tree({p.pid: moved(2)}))
        self.assertNotIn(p.pid, tree({p.pid: moved(60)}))

    def test_a_ps_with_other_options_does_not_leave_tools(self):
        (self.bin / "ps").write_text("#!/bin/sh\necho 'ps: unrecognized option: x' >&2\nexit 1\n")
        (self.bin / "ps").chmod(0o755)
        p = self.child(mode="stubborn", wait=False)
        kid = (self.d / "kid").read_text()
        p.terminate()
        p.wait(timeout=25)
        for _ in range(100):
            if subprocess.run(["/bin/ps", "-p", kid], capture_output=True).returncode:
                return
            time.sleep(.1)
        self.fail("the tool of the child still runs")

    def test_overlap_with_spaces_and_the_whole_project(self):
        self.child(mode="slow", wait=False)
        for files in ("x.py, a.py", ".", "./a.py"):
            self.assertIn("collides", self.child(name="b", lines="L3", files=files)[1])

    def test_a_link_is_the_same_file(self):
        (self.d / "lib").mkdir()
        (self.d / "short").symlink_to("lib")
        (self.d / "away").symlink_to("/")
        self.assertIn("outside the project", self.child(files="away/x")[1])
        p = self.child(files="lib/x.py", mode="slow", wait=False)
        self.assertIn("collides", self.child(name="b", lines="L3", files="short/x.py")[1])
        p.terminate()
        p.wait()
        self.child(files="short/x.py")
        self.assertIn("lib/x.py", (self.d / "prompt.txt").read_text())  # the harness looks at the real name too

    def test_line_changed_while_the_child_works_stays_open(self):
        p = self.child(mode="slow", wait=False)
        self.of("amend", "--changes", "L2", text="a is different\n")
        self.of("stop", "a")
        self.assertNotIn("in work", (self.d / ".orderfield/REQUIREMENTS.md").read_text())
        p.wait(timeout=25)
        self.assertIn("[ ] L2", self.of("resume"))
        flag = f'"{sys.executable}" "{OF}" amend --changes L2 < /dev/null; echo more | "{sys.executable}" "{OF}" amend --changes L2'
        rc, out = self.child(check=flag)
        self.assertEqual(rc, 1)
        self.assertIn("changed while a worked", out)
        self.assertIn("[ ] L2", self.of("resume"))

    def test_string_content_api_error_and_large_exit_result(self):
        rc, out = self.child(mode="drain_big")
        self.assertEqual(rc, 0, out)
        self.assertIn("api_error: overloaded", out)
        self.assertIn("big-ok-", out)
        self.assertIn("check PASSED for L2", out)
        self.assertIn("[x] L2", self.of("resume"))

    def test_rate_limit_events_do_not_count_as_work(self):
        rc, out = self.child("--quiet-limit", "2", mode="rate_limit")
        self.assertEqual(rc, 1, out)
        self.assertIn("HUNG", out)

    def test_dead_harness_with_grandchild_holding_stdout_cleans_up(self):
        t = time.time()
        rc, out = self.child(mode="die_pipe")
        self.assertEqual(rc, 1, out)
        self.assertLess(time.time() - t, 15)
        self.assertIn("exit 3", out)
        self.assertTrue(self.kid_is_gone())

    def test_exited_harness_group_is_cleaned_even_when_born_is_empty(self):
        import shutil
        real_ps = shutil.which("ps") or "/bin/ps"
        flag = self.d / "ps_once"
        (self.bin / "ps").write_text(f"#!/bin/sh\nif [ ! -f '{flag}' ]; then touch '{flag}'; exit 0; fi\nexec '{real_ps}' \"$@\"\n")
        (self.bin / "ps").chmod(0o755)
        rc, out = self.child(mode="die_pipe")
        self.assertEqual(rc, 1, out)
        self.assertIn("exit 3", out)
        self.assertTrue(self.kid_is_gone())

    def test_siblings_share_invariant_prompt_prefix_and_keep_decisions(self):
        self.of("keep", "shared decision")
        (self.bin / "claude").write_text(f"""#!{sys.executable}
import json, os, sys
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
open(f"prompt-{{os.environ['OF_CHILD']}}.txt", "w").write(sys.stdin.read())
print(json.dumps({{"type": "result", "is_error": False, "result": "ok", "usage": {{}}}}), flush=True)
""")
        (self.bin / "claude").chmod(0o755)
        self.assertEqual(self.child(name="a", lines="L2", files="a.py")[0], 0)
        self.assertEqual(self.child(name="b", lines="L3", files="b.py")[0], 0)
        pa = (self.d / "prompt-a.txt").read_text()
        pb = (self.d / "prompt-b.txt").read_text()
        marker = "Your lines:\n"
        self.assertEqual(pa.split(marker)[0], pb.split(marker)[0])
        self.assertIn("shared decision", pa.split(marker)[0])
        self.assertIn(">> build a", pa.split(marker)[1])
        self.assertIn(">> build b", pb.split(marker)[1])

    def test_stagger_waits_for_older_cold_sibling(self):
        from direct import core, run
        live = self.d / ".orderfield/live"
        live.mkdir(exist_ok=True)
        now = time.time()
        (live / "a.json").write_text(json.dumps({
            "name": "a", "state": "running", "harness": "claude", "model": "sonnet", "effort": "medium", "warm": False,
            "launcher": os.getpid(), "launcher_born": core.born(os.getpid()),
            "t0": now, "seen": now, "lines": [2], "files": ["a.py"], "last": "starting"}))
        f = core.Field(self.d / ".orderfield")
        o = type("O", (), {"name": "b", "model": "sonnet", "effort": "medium"})()
        t0 = time.monotonic()
        os.environ["OF_PREFIX_STAGGER_S"] = "0.4"
        self.addCleanup(os.environ.pop, "OF_PREFIX_STAGGER_S", None)
        run.stagger(f, o, "claude", {"t0": now + 0.05, "name": "b"}, [])
        self.assertGreaterEqual(time.monotonic() - t0, 0.25)
        os.environ["OF_PREFIX_STAGGER_S"] = "0"
        t1 = time.monotonic()
        run.stagger(f, o, "claude", {"t0": now + 0.05, "name": "b"}, [])
        self.assertLess(time.monotonic() - t1, 0.1)

    def test_circuit_breaker_stops_repeated_denials_and_repeated_steps(self):
        (self.bin / "claude").write_text(f"""#!{sys.executable}
import json, os, sys, time
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
mode = os.environ.get("FAKE", "")
if mode == "many_deny":
    for _ in range(10):
        print(json.dumps({{"type": "system", "subtype": "permission_denied", "tool_name": "Bash"}}), flush=True)
        time.sleep(0.05)
    time.sleep(30)
for _ in range(10):
    print(json.dumps({{"type": "assistant", "message": {{"content": [{{"type": "tool_use", "name": "Bash", "input": {{"command": "pytest -q"}}}}]}}}}), flush=True)
    time.sleep(0.05)
time.sleep(30)
""")
        (self.bin / "claude").chmod(0o755)
        rc, out = self.child(mode="many_deny")
        self.assertEqual(rc, 1, out)
        self.assertIn("permission denied 5 times", out)
        rc2, out2 = self.child(mode="repeat_step")
        self.assertEqual(rc2, 1, out2)
        self.assertIn("repeated Bash pytest -q 6 times", out2)

    def test_git_snapshot_flags_shell_writes_outside_files_and_ignores_peers(self):
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.d, check=True)
        subprocess.run(["git", "config", "user.name", "T"], cwd=self.d, check=True)
        (self.d / "a.py").write_text("base\n")
        subprocess.run(["git", "add", "a.py"], cwd=self.d, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.d, check=True)
        (self.bin / "codex").write_text(f"""#!{sys.executable}
import json, pathlib, sys
if "--version" in sys.argv:
    print("codex-cli 0.180.0"); raise SystemExit(0)
pathlib.Path("a.py").write_text("ok\\n")
pathlib.Path("sneaky.py").write_text("bad\\n")
pathlib.Path("peer.py").write_text("peer\\n")
print(json.dumps({{"type": "item.completed", "item": {{"type": "agent_message", "text": "done"}}}}), flush=True)
print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 5, "output_tokens": 2}}}}), flush=True)
""")
        (self.bin / "codex").chmod(0o755)
        live = self.d / ".orderfield/live"
        live.mkdir(exist_ok=True)
        now = time.time()
        (live / "peer.json").write_text(json.dumps({
            "name": "peer", "state": "reported", "t0": now - 1, "t1": now + 60,
            "files": ["peer.py"], "lines": [3], "last": "done"}))
        rc, out = self.child("--with", "codex", name="a", files="a.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("WROTE OUTSIDE ITS FILES: sneaky.py", out)
        self.assertNotIn("FILES: peer.py", out)

    def test_git_snapshot_works_inside_git_subdirectory(self):
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.d, check=True)
        subprocess.run(["git", "config", "user.name", "T"], cwd=self.d, check=True)
        sub = self.d / "sub"
        sub.mkdir()
        (sub / "a.py").write_text("base\n")
        subprocess.run(["git", "add", "sub/a.py"], cwd=self.d, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.d, check=True)
        self.of("start", "--no-loop", text="build a\n", cwd=sub)
        (self.bin / "codex").write_text(f"""#!{sys.executable}
import json, pathlib, sys
if "--version" in sys.argv:
    print("codex-cli 0.180.0"); raise SystemExit(0)
pathlib.Path("a.py").write_text("ok\\n")
pathlib.Path("sneaky.py").write_text("bad\\n")
print(json.dumps({{"type": "item.completed", "item": {{"type": "agent_message", "text": "done"}}}}), flush=True)
print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 5, "output_tokens": 2}}}}), flush=True)
""")
        (self.bin / "codex").chmod(0o755)
        env = dict({k: v for k, v in os.environ.items() if not k.startswith("ORCA")}, PATH=f"{self.bin}:/usr/bin:/bin", OF_HARNESS="codex")
        r = subprocess.run([sys.executable, OF, "run", "a", "L1", "do it", "--files", "a.py", "--check", TRUE, "--with", "codex"],
                           cwd=sub, env=env, capture_output=True, text=True, timeout=90)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("WROTE OUTSIDE ITS FILES: sneaky.py", r.stdout)
        self.assertNotIn("FILES: a.py", r.stdout)
        self.assertNotIn("changed nothing in a.py", r.stdout)

    def test_rerun_receives_prior_failure_context_and_rate_limit_blocks_next(self):
        rc, out = self.child(check=f'"{sys.executable}" -c "print(\'boom-42\'); raise SystemExit(1)"')
        self.assertEqual(rc, 1, out)
        rc2, _ = self.child(check=TRUE)
        self.assertEqual(rc2, 0)
        text = (self.d / "prompt.txt").read_text()
        self.assertIn("Prior failed run of a:", text)
        self.assertIn("boom-42", text)
        (self.bin / "claude").write_text(f"""#!{sys.executable}
import json, sys, time
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
print(json.dumps({{"type": "rate_limit_event", "rate_limit_info": {{"status": "rejected", "resetsAt": (time.time()+120)*1000}}}}), flush=True)
print(json.dumps({{"type": "result", "is_error": True, "result": "rate limit reached", "usage": {{}}}}), flush=True)
""")
        (self.bin / "claude").chmod(0o755)
        self.assertEqual(self.child()[0], 1)
        rc3, out3 = self.child(name="b", lines="L3", files="b.py")
        self.assertEqual(rc3, 2, out3)
        self.assertIn("rate limit", out3)

    def test_an_old_codex_stops_before_the_child_and_a_supported_one_runs(self):
        fake = f"""#!{sys.executable}
import json, pathlib, sys
if "--version" in sys.argv:
    print("codex-cli VERSION"); raise SystemExit(0)
pathlib.Path("a.py").write_text("ok\\n")
print(json.dumps({{"type": "item.completed", "item": {{"type": "agent_message", "text": "done"}}}}), flush=True)
print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 1, "output_tokens": 1}}}}), flush=True)
"""
        (self.bin / "codex").write_text(fake.replace("VERSION", "0.179.0"))
        (self.bin / "codex").chmod(0o755)
        rc, out = self.child("--with", "codex", "--effort", "low")
        self.assertEqual(rc, 2, out)
        self.assertIn("codex 0.179.0 is older than 0.180.0. Update Codex.", out)
        self.assertFalse((self.d / "a.py").exists())
        (self.bin / "codex").write_text(fake.replace("VERSION", "0.180.0"))
        (self.bin / "codex").chmod(0o755)
        rc, out = self.child("--with", "codex", "--effort", "high")
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.d / "a.py").read_text(), "ok\n")

    def test_amend_stops_running_child_early(self):
        p = self.child(mode="slow", wait=False)
        self.of("amend", "--changes", "L2", text="build a differently\n")
        rc = p.wait(timeout=25)
        self.assertEqual(rc, 1)
        kid = json.loads((self.d / ".orderfield/live/a.json").read_text())
        self.assertEqual(kid["state"], "amended")

    def test_budget_warn_block_and_running_stop(self):
        from direct import core
        self.of("amend", "--budget-usd", "1.0", text="")
        f = core.Field(self.d / ".orderfield")
        with f.lock():
            f.add("proof", lines=[1], cmd=TRUE, ok=True, usd=0.86)
        rc, out = self.child()
        self.assertEqual(rc, 0, out)
        self.assertIn("budget at 86%", out)
        rc2, out2 = self.child(name="b", lines="L3", files="b.py")
        self.assertEqual(rc2, 2, out2)
        self.assertIn("budget exceeded", out2)
        self.of("amend", "--budget-usd", "2.0", text="")
        p = self.child(name="c", mode="slow", wait=False)
        self.of("amend", "--budget-usd", "1.0", text="")
        self.assertEqual(p.wait(timeout=25), 1)
        kid = json.loads((self.d / ".orderfield/live/c.json").read_text())
        self.assertEqual(kid["state"], "budget")

    def test_protect_blocks_launch_allows_override_and_stops_advisory_write(self):
        self.of("amend", "--protect", "migrations/", text="")
        rc, out = self.child(files="migrations/001.sql")
        self.assertEqual(rc, 2, out)
        self.assertIn("protected pattern migrations/", out)
        fake = self.bin / "claude"
        fake.write_text(f"""#!{sys.executable}
import json, pathlib, sys
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
p = pathlib.Path("migrations/001.sql"); p.parent.mkdir(parents=True, exist_ok=True); p.write_text("ok")
print(json.dumps({{"type": "result", "is_error": False, "result": "done", "usage": {{}}}}), flush=True)
""")
        fake.chmod(0o755)
        rc_ok, out_ok = self.child(files="migrations/001.sql", *("--allow-protected",))
        self.assertEqual(rc_ok, 0, out_ok)
        fake_g = self.bin / "grok"
        fake_g.write_text(f"""#!{sys.executable}
import json, sys, time
if "--version" in sys.argv:
    print("2.0.31"); raise SystemExit(0)
print(json.dumps({{"type": "tool_call", "subtype": "started", "tool_call": {{"function": {{"name": "write", "arguments": json.dumps({{"file_path": "migrations/002.sql"}})}}}}}}), flush=True)
time.sleep(5)
""")
        fake_g.chmod(0o755)
        rc_g, out_g = self.child("--with", "grok", name="g", files="a.py")
        self.assertEqual(rc_g, 1, out_g)
        self.assertIn("protected pattern migrations/", out_g)

    def test_live_warm_retries_claude_codex_cost_accumulation_and_nudge(self):
        fake = self.bin / "claude"
        fake.write_text(f"""#!{sys.executable}
import json, pathlib, sys
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
turn = 0
for raw in sys.stdin:
    if not raw.strip():
        continue
    turn += 1
    msg = json.loads(raw)["message"]["content"]
    if turn == 1:
        pathlib.Path("a.py").write_text("bad")
        print(json.dumps({{"type": "result", "is_error": False, "result": "FACT: tried v1", "total_cost_usd": 0.1, "usage": {{"input_tokens": 10, "output_tokens": 5}}}}), flush=True)
    else:
        assert "Check failed" in msg, msg
        pathlib.Path("a.py").write_text("good")
        print(json.dumps({{"type": "result", "is_error": False, "result": "FACT: fixed v2", "total_cost_usd": 0.2, "usage": {{"input_tokens": 20, "output_tokens": 7}}}}), flush=True)
        break
""")
        fake.chmod(0o755)
        check = f'"{sys.executable}" -c "import pathlib,sys; sys.exit(0 if pathlib.Path(\'a.py\').read_text()==\'good\' else 1)"'
        rc, out = self.child("--retries", "1", check=check)
        self.assertEqual(rc, 0, out)
        self.assertIn("sending warm retry 1/1", out)
        kid = json.loads((self.d / ".orderfield/live/a.json").read_text())
        self.assertEqual((kid["tok_in"], kid["tok_out"], kid["usd"]), (30, 12, 0.3))
        fake_cx = self.bin / "codex"
        fake_cx.write_text(f"""#!{sys.executable}
import json, pathlib, sys
if "--version" in sys.argv:
    print("codex-cli 0.180.0"); raise SystemExit(0)
turn = 0
for raw in sys.stdin:
    if not raw.strip():
        continue
    m = json.loads(raw)
    if m.get("method") == "thread/start":
        print(json.dumps({{"id": m["id"], "result": {{"thread": {{"id": "t-9"}}}}}}), flush=True)
    elif m.get("method") == "turn/start":
        turn += 1
        pathlib.Path("b.py").write_text("bad" if turn == 1 else "good")
        print(json.dumps({{"method": "item/completed", "params": {{"item": {{"type": "agentMessage", "text": "cx-" + str(turn)}}}}}}), flush=True)
        print(json.dumps({{"method": "turn/completed", "params": {{"usage": {{"input_tokens": 5, "output_tokens": 2}}}}}}), flush=True)
        if turn == 2:
            break
""")
        fake_cx.chmod(0o755)
        check_b = f'"{sys.executable}" -c "import pathlib,sys; sys.exit(0 if pathlib.Path(\'b.py\').read_text()==\'good\' else 1)"'
        rc_cx, out_cx = self.child("--with", "codex", "--retries", "1", name="cx", lines="L3", files="b.py", check=check_b)
        self.assertEqual(rc_cx, 0, out_cx)
        self.assertIn("sending warm retry 1/1", out_cx)
        fake.write_text(f"""#!{sys.executable}
import json, pathlib, sys
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
first = json.loads(sys.stdin.readline())
second = json.loads(sys.stdin.readline())["message"]["content"]
assert "Nudge:" in second, second
pathlib.Path("a.py").write_text("ok")
print(json.dumps({{"type": "result", "is_error": False, "result": "nudged", "usage": {{"input_tokens": 1, "output_tokens": 1}}}}), flush=True)
""")
        fake.chmod(0o755)
        rc_n, out_n = self.child("--retries", "1", "--nudge-after", "1", name="n1", check=TRUE)
        self.assertEqual(rc_n, 0, out_n)
        self.assertIn("sent silence nudge", out_n)

    def test_child_notes_extracted_and_child_read_only_keep(self):
        from direct import board, core
        fake = self.bin / "claude"
        fake.write_text(f"""#!{sys.executable}
import json, pathlib, sys
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
pathlib.Path("a.py").write_text("ok")
print(json.dumps({{"type": "result", "is_error": False, "result": "done\\nFACT: uses utf-8\\nFAIL: avoid glob *\\n", "usage": {{}}}}), flush=True)
""")
        fake.chmod(0o755)
        rc, out = self.child()
        self.assertEqual(rc, 0, out)
        f = core.Field(self.d / ".orderfield")
        self.assertEqual({r["kind"] for r in board.entries(f)}, {"FACT", "FAIL"})
        detail = self.d / "det.txt"
        detail.write_text("full trace\n", encoding="utf-8")
        self.of("keep", "--fact", "has detail", "--detail", str(detail))
        env = {**os.environ, "OF_CHILD": "kid"}
        r_u = subprocess.run([sys.executable, OF, "keep", "--unfold", "G3"], cwd=self.d, env=env, capture_output=True, text=True)
        self.assertEqual(r_u.returncode, 0, r_u.stderr)
        self.assertIn("full trace", r_u.stdout)
        r_g = subprocess.run([sys.executable, OF, "keep", "--grep", "utf-8"], cwd=self.d, env=env, capture_output=True, text=True)
        self.assertEqual(r_g.returncode, 0, r_g.stderr)
        self.assertIn("uses utf-8", r_g.stdout)
        r_m = subprocess.run([sys.executable, OF, "keep", "--fact", "blocked"], cwd=self.d, env=env, capture_output=True, text=True)
        self.assertEqual(r_m.returncode, 2)


if __name__ == "__main__":
    unittest.main()
