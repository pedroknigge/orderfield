"""Process tree, wake schedule, glob/budget helpers, and `of wait` exit codes."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from direct import core, proc
from tests.test_direct_core import OF, Base


class ProcHelpers(unittest.TestCase):
    def test_wake_schedule_parsing_and_ramps(self):
        self.assertEqual(proc.parse_schedule("5"), ((1, 0, 5.0),))
        self.assertEqual(proc.parse_schedule("2:-1,10:2-3,20:4-"), ((1, 1, 2.0), (2, 3, 10.0), (4, 0, 20.0)))
        self.assertEqual(proc.wake_delay(0, "2:-1,10:2-"), 2.0)
        self.assertEqual(proc.wake_delay(65, "2:-1,10:2-"), 10.0)
        with self.assertRaises(ValueError):
            proc.parse_schedule("bad")
        with self.assertRaises(ValueError):
            proc.parse_schedule("5:3-2")
        with self.assertRaises(ValueError):
            proc.parse_schedule("-1")
        old_s = os.environ.pop("OF_PREFIX_STAGGER_S", None)
        old_w = os.environ.pop("OF_WAKE_SCHEDULE", None)
        try:
            os.environ["OF_WAKE_SCHEDULE"] = "3:-1,9:2-"
            self.assertEqual(proc.wake_delay(0), 3.0)
            self.assertEqual(proc.wake_delay(120), 9.0)
            os.environ["OF_PREFIX_STAGGER_S"] = "0"
            self.assertEqual(proc.wake_delay(120), 0.0)
        finally:
            if old_s is not None:
                os.environ["OF_PREFIX_STAGGER_S"] = old_s
            else:
                os.environ.pop("OF_PREFIX_STAGGER_S", None)
            if old_w is not None:
                os.environ["OF_WAKE_SCHEDULE"] = old_w
            else:
                os.environ.pop("OF_WAKE_SCHEDULE", None)

    def test_match_glob_handles_dirs_wildcards_braces_and_backslashes(self):
        pats = ["src/core", "migrations/", "config/*.{yml,yaml}", "**/secrets.env"]
        self.assertEqual(proc.match_glob("src/core/auth.py", pats), "src/core")
        self.assertEqual(proc.match_glob("src\\core", pats), "src/core")
        self.assertEqual(proc.match_glob("migrations/001.sql", pats), "migrations/")
        self.assertEqual(proc.match_glob("config/prod.yaml", pats), "config/*.{yml,yaml}")
        self.assertEqual(proc.match_glob("secrets.env", pats), "**/secrets.env")
        self.assertEqual(proc.match_glob("app/sub/secrets.env", pats), "**/secrets.env")
        self.assertEqual(proc.match_glob("src/other.py", pats), "")
        self.assertEqual(proc.match_glob("src/core2/a.py", pats), "")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux /proc and subreaper")
    def test_linux_proc_discovers_and_kills_tagged_detached_process(self):
        tag = f"test-tag-{os.getpid()}-{time.time_ns()}"
        env = {**os.environ, proc.TAG_ENV: tag}
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], env=env, start_new_session=True)
        try:
            known: dict[int, str] = {}
            found = proc.tree(known, tag=tag)
            self.assertIn(p.pid, found)
            proc.end(known, signal.SIGTERM, tag=tag)
            p.wait(timeout=10)
            self.assertIsNotNone(p.returncode)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        self.assertIsInstance(proc.enable_subreaper(), bool)


class WaitVerb(Base):
    def setUp(self):
        super().setUp()
        self.of("start", "--no-loop", text="alpha\nbeta\n")
        self.live = self.d / ".orderfield/live"
        self.live.mkdir(parents=True, exist_ok=True)

    def put_child(self, name: str, **fields):
        base = {
            "name": name, "state": "reported", "lines": [1], "files": ["a.py"],
            "launcher": os.getpid(), "launcher_born": core.born(os.getpid()),
            "t0": time.time() - 5, "t1": time.time(), "seen": time.time(), "last": "done",
        }
        base.update(fields)
        (self.live / f"{name}.json").write_text(json.dumps(base), encoding="utf-8")

    def wait_rc(self, *args, rc=0):
        r = subprocess.run([sys.executable, OF, "wait", *args], cwd=self.d, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_wait_exit_codes(self):
        self.assertIn("no children", self.wait_rc(rc=0))
        self.put_child("a", state="reported", check_ok=True)
        self.assertIn("done: 1", self.wait_rc("a", rc=0))
        self.put_child("b", state="failed", last="boom", check_out="AssertionError")
        self.assertIn("boom", self.wait_rc("a", "b", rc=5))
        self.put_child("c", state="reported", check_ok=False)
        self.assertIn("c:", self.wait_rc("c", rc=5))
        self.put_child("d", state="running", seen=time.time() - 500, last="waiting")
        self.assertIn("stalled:", self.wait_rc("d", "--idle", "5", "--timeout", "10", rc=4))
        self.put_child("e", state="running", seen=time.time(), last="working")
        self.assertIn("timeout:", self.wait_rc("e", "--idle", "60", "--timeout", "0", rc=3))
        self.wait_rc("missing", rc=2)


if __name__ == "__main__":
    unittest.main()
