"""of issue: the user sees the text before it goes to the public repository."""
import argparse
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from tests.test_direct_core import OF, Base


@unittest.skipIf(os.name == "nt", "uses a POSIX script as a fake gh")
class Issue(Base):
    def setUp(self):
        super().setUp()
        self.bin = self.d / "bin"
        self.bin.mkdir()
        self.calls = self.d / "calls"
        self.gh("['#7 resume shows a closed request', '#8 color of the site']")

    def gh(self, rows, code=0):
        exe = self.bin / "gh"
        exe.write_text(f"#!{sys.executable}\nimport json, sys\nopen({str(self.calls)!r}, 'a').write(json.dumps(sys.argv[1:]) + chr(10))\n"
                       f"if {code}: print('no login', file=sys.stderr); sys.exit({code})\n"
                       f"print(chr(10).join({rows}) if sys.argv[2] == 'list' else 'https://example.com/9')\n")
        exe.chmod(0o755)

    def issue(self, *a, text="ran it\n", rc=0, **env):
        r = subprocess.run([sys.executable, OF, "issue", *a], cwd=self.d, input=text, text=True, capture_output=True,
                           env={"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.d), **env})
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def posts(self):
        rows = [json.loads(x) for x in self.calls.read_text().splitlines()] if self.calls.exists() else []
        return [r for r in rows if r[:2] == ["issue", "create"]]

    def test_the_first_call_posts_nothing_and_the_code_posts_that_text(self):
        out = self.issue("resume is wrong")
        self.assertIn("NOTHING WAS POSTED", out)
        self.assertIn("#7 resume shows", out)
        self.assertNotIn("#8", out)
        self.assertEqual(self.posts(), [])
        code = out.rsplit("--yes ", 1)[1].strip()
        self.assertIn("text changed", self.issue("resume is wrong", "--yes", code, text="other\n", rc=1))
        self.assertEqual(self.posts(), [])
        self.assertIn("posted https://example.com/9", self.issue("resume is wrong", "--yes", code))
        self.assertEqual(self.posts()[0][2:4], ["--repo", "pedroknigge/orderfield"])

    def test_a_child_posts_nothing(self):
        self.assertIn("only the leader", self.issue("x", rc=2, OF_CHILD="a"))
        self.assertFalse(self.calls.exists())

    def test_secrets_and_the_home_directory_do_not_go_out(self):
        out = self.issue("key sk-ant-abcdefghijklmnopqrstuvwx", text=f"in {self.d}/x with token=abc123 of me@example.com\n")
        for word in ("sk-ant", "abc123", "me@example.com", str(self.d)):
            self.assertNotIn(word, out)
        self.assertIn("in ~/x with", out)

    def test_a_post_with_no_answer_is_not_called_a_failure(self):
        sys.path.insert(0, os.path.dirname(OF))
        from direct import issue
        with mock.patch.object(issue.shutil, "which", return_value="gh"), mock.patch.object(issue.subprocess, "run", side_effect=subprocess.TimeoutExpired("gh", 30)):
            self.assertEqual(issue.gh("issue", "create"), (False, issue.LATE))
            o = argparse.Namespace(search=None, title="T", label="bug", yes=None)
            text = f"x\n\n---\nOrderfield {issue.VERSION}, Python {issue.platform.python_version()}, {issue.platform.system()}"
            o.yes = hashlib.sha256(f"bug\nT\n{text}".encode()).hexdigest()[:8]
            err = io.StringIO()
            with mock.patch.object(issue, "message", return_value="x"), contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
                issue.issue(o)
        self.assertIn("not known", err.getvalue())
        self.assertNotIn("nothing was posted", err.getvalue())

    def test_without_gh_the_user_gets_the_address(self):
        code = self.issue("x").rsplit("--yes ", 1)[1].strip()
        self.gh("[]", 1)
        out = self.issue("x", "--yes", code, rc=1)
        self.assertIn("no login", out)
        self.assertIn("issues/new", out)


if __name__ == "__main__":
    unittest.main()
