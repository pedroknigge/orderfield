"""`of issue`: tell the Orderfield project about a defect of Orderfield, after the user said yes.

The first call posts nothing: it prints the exact text, the open issues that look the same, and a code. The code belongs
to that text, so the yes of the user is for what the user saw. It works in each directory, with or without a field.
"""
from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from direct.core import VERSION, Stop, message
from direct.redact import redact_text

REPO = "pedroknigge/orderfield"  # never the repository of the user
LIMIT = 32 * 1024
LATE = "gh gave no answer in 30 s"


def gh(*a: str) -> tuple[bool, str]:
    exe = shutil.which("gh")
    if not exe:
        return False, "gh is not on PATH"
    try:
        r = subprocess.run([exe, *a], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=30, env={**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"})
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, LATE if isinstance(e, subprocess.TimeoutExpired) else f"gh failed: {e.__class__.__name__}"
    return r.returncode == 0, (r.stdout if r.returncode == 0 else r.stderr or r.stdout).strip()


def similar(query: str) -> str:
    """The open issues that share words with the query. The search is here, so the query does not go out."""
    ok, out = gh("issue", "list", "--repo", REPO, "--state", "open", "--limit", "500", "--json", "number,title",
                 "--jq", r'.[] | "#\(.number) \(.title)"')
    if not ok:
        return f"cannot read the open issues: {out}"
    words = set(re.findall(r"\w{4,}", query.casefold()))
    rows = [(len(words & set(re.findall(r"\w{4,}", x.casefold()))), x) for x in out.splitlines()]
    return "\n".join(x for n, x in sorted(rows, key=lambda r: -r[0])[:10] if n or not words) or "none"


def clean(text: str) -> str:
    home = str(Path.home())
    return redact_text(text.replace(home, "~") if len(home) > 1 else text)


def issue(o) -> None:
    if o.search is not None:
        return print(similar(o.search))
    if not o.title:
        raise Stop("give a title, and the text on stdin: of issue 'TITLE' <<'EOF'")
    title, body = clean(" ".join(o.title.split())), clean(message()).strip()
    if len(title) > 200 or len(body.encode()) > LIMIT:
        raise Stop("the report is too long: 200 characters for the title, 32 KB for the text")
    body += f"\n\n---\nOrderfield {VERSION}, Python {platform.python_version()}, {platform.system()}"
    code = hashlib.sha256(f"{o.label}\n{title}\n{body}".encode()).hexdigest()[:8]
    if o.yes == code:
        ok, out = gh("issue", "create", "--repo", REPO, "--title", title, "--body", body, "--label", o.label)
        if out == LATE:
            raise Stop(f"{out}, so it is not known if GitHub has the report. Before a second try, look for its title: of issue --search", 1)
        if not ok:
            raise Stop(f"nothing was posted: {out}\nThe user can do it by hand: https://github.com/{REPO}/issues/new", 1)
        return print(f"posted {out}")
    print(f"{title}\nlabel: {o.label}\n\n{body}\n\nopen issues that look the same:\n{similar(title)}\n")
    if o.yes:
        print("The text changed after the user saw it, so nothing was posted.", file=sys.stderr)
    print(f"NOTHING WAS POSTED. This goes to the public repository {REPO}. Show the user this text and ask. "
          f"Only after the user says yes: the same command with --yes {code}")
    raise SystemExit(1 if o.yes else 0)


RULES = """rules of a report:
- of issue 'TITLE' <<'EOF', with the command, the result, and the wanted result on stdin.
- This posts nothing: it prints the text, similar open issues and a code. If one is the same, stop.
- Show the user that text and ask. Only after the user says yes: the same command with --yes CODE.
- The repository is public, so use no name, path or data of the user's project.
- A security defect goes to SECURITY.md, not here."""


def register(verb) -> None:
    a = verb("issue", issue, "report a defect of Orderfield; posts only after the user says yes", RULES)
    a.add_argument("title", nargs="?", help="one line; the text comes from stdin: what you ran, what you wanted, what you got")
    a.add_argument("--label", choices=("bug", "enhancement"), default="bug")
    a.add_argument("--yes", metavar="CODE", help="the code from the first call, after the user said yes to that text")
    a.add_argument("--search", nargs="?", const="", metavar="WORDS", help="list the open issues that look the same; posts nothing")
