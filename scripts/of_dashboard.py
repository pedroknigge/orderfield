#!/usr/bin/env python3
"""Read-only single-file HTML dashboard for Orderfield (stdlib, outside kernel).

Runs ``of fields --json`` and ``of status --json`` through subprocess and
renders one self-contained HTML file: inline CSS, no JavaScript, every
dynamic value escaped with ``html.escape``.

Usage::

    python3 scripts/of_dashboard.py --root . --out dashboard.html
    python3 scripts/of_dashboard.py --out /tmp/orderfield.html
    python3 scripts/of_dashboard.py              # HTML to stdout

``--root`` selects the checkout/field directory (default: current dir).
``--of`` selects the ``of.py`` entry point (default: sibling of this script).
The dashboard is read-only: it never writes into the field.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OF = Path(__file__).resolve().parent / "of.py"
ENV_DROP = ("OF_CHILD", "OF_HANDOFF_CHILD", "OF_FIELD", "OF_FIELD_STRICT", "OF_JSON", "OF_SESSION_ID")
CSS = """
:root { color-scheme: light dark; --bg:#f6f7f9; --fg:#16181d; --muted:#5b6472;
  --card:#ffffff; --line:#d8dde6; --accent:#0b5cad; --warn:#9a5b00; }
@media (prefers-color-scheme: dark) { :root { --bg:#111419; --fg:#e8ecf2;
  --muted:#9aa6b8; --card:#191e26; --line:#2d3542; --accent:#6db3ff; --warn:#ffb454; } }
* { box-sizing: border-box; }
body { margin:0; padding:24px; font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  background:var(--bg); color:var(--fg); }
main { max-width:1100px; margin:0 auto; }
h1 { font-size:1.5rem; margin:0 0 4px; }
h2 { font-size:1.05rem; margin:0 0 12px; }
p.meta, footer { color:var(--muted); font-size:.85rem; margin:0 0 18px; }
section, .card { background:var(--card); border:1px solid var(--line); border-radius:10px;
  padding:16px 18px; margin:0 0 16px; }
.grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:10px; }
.stat { border:1px solid var(--line); border-radius:8px; padding:10px 12px; }
.stat .k { color:var(--muted); font-size:.78rem; text-transform:uppercase; letter-spacing:.04em; }
.stat .v { font-size:1.2rem; font-weight:600; overflow-wrap:anywhere; }
.mission { font-size:1.05rem; margin:8px 0 14px; overflow-wrap:anywhere; }
.next { border-left:4px solid var(--accent); padding:8px 12px; margin:10px 0; }
.warn { border-left:4px solid var(--warn); }
table { width:100%; border-collapse:collapse; font-size:.9rem; }
th, td { text-align:left; padding:7px 8px; border-bottom:1px solid var(--line);
  vertical-align:top; overflow-wrap:anywhere; }
th { color:var(--muted); font-weight:600; font-size:.78rem; text-transform:uppercase; }
code { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:.85em; }
ul { margin:4px 0 0; padding-left:18px; }
footer { margin-top:18px; }
""".strip()


class DashboardError(RuntimeError):
    pass


def esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def show(value: object) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value) if value else "—"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def cell(value: object) -> str:
    return esc(show(value))


def run_of_json(of_py: Path, root: Path, args: list[str]) -> tuple[dict, int]:
    env = {k: v for k, v in os.environ.items() if k not in ENV_DROP}
    env["OF_NO_UPDATE_CHECK"] = "1"
    argv = [sys.executable, str(of_py), *args]
    try:
        proc = subprocess.run(
            argv, cwd=str(root), env=env, capture_output=True, text=True, timeout=120
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DashboardError(f"cannot run of {' '.join(args)}: {exc}") from exc
    raw = (proc.stdout or "").strip()
    try:
        doc = json.loads(raw)
    except ValueError as exc:
        tail = ((proc.stderr or proc.stdout or "").strip().splitlines() or [""])[-1]
        raise DashboardError(
            f"of {' '.join(args)} exit {proc.returncode}: invalid JSON ({tail})"
        ) from exc
    if not isinstance(doc, dict):
        raise DashboardError(f"of {' '.join(args)}: JSON is not an object")
    if proc.returncode != 0 and not (
        proc.returncode == 2 and doc.get("kind") in ("roster", "status", "fields")
    ):
        raise DashboardError(
            f"of {' '.join(args)} exit {proc.returncode}: {show(doc)}"
        )
    return doc, int(proc.returncode)


def render_html(fields: dict, status: dict, *, generated_at: str | None = None) -> str:
    stamp = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    kind = str(status.get("kind") or "status")
    title_id = str(status.get("id") or fields.get("active") or "no active field")

    field_stats = [
        ("fields", fields.get("count")),
        ("open", fields.get("open")),
        ("closed", fields.get("closed")),
        ("archived", fields.get("archived")),
        ("active", fields.get("active")),
        ("in-flight packs", fields.get("in_flight")),
    ]
    status_stats = [
        ("field", title_id),
        ("phase", status.get("phase")),
        ("wave", status.get("wave")),
        ("rev", status.get("rev")),
        ("state", status.get("field")),
        ("spec_closed", status.get("spec_closed")),
        ("spawned", f"{show(status.get('spawned'))} / {show(status.get('max_children'))}"),
        ("in-flight", status.get("in_flight")),
        ("spawn_blocked", status.get("spawn_blocked")),
        ("last_regime", status.get("last_regime")),
    ]

    parts: list[str] = []
    parts.append("<!doctype html>")
    parts.append('<html lang="en">')
    parts.append("<head>")
    parts.append('<meta charset="utf-8">')
    parts.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    parts.append(f"<title>Orderfield dashboard — {esc(title_id)}</title>")
    parts.append(f"<style>\n{CSS}\n</style>")
    parts.append("</head>")
    parts.append("<body>")
    parts.append("<main>")
    parts.append("<header>")
    parts.append("<h1>Orderfield dashboard</h1>")
    parts.append(
        f'<p class="meta">Generated <time datetime="{esc(stamp)}">{esc(stamp)}</time>'
        " · read-only · from <code>of fields --json</code> and "
        "<code>of status --json</code></p>"
    )
    parts.append("</header>")

    if kind != "status":
        parts.append(
            '<section class="card warn"><h2>Status notice</h2>'
            f"<p><code>of status --json</code> returned kind <strong>{esc(kind)}</strong> "
            f"(next: {esc(show(status.get('next')))}). Bind one field with "
            "<code>of fields --use &lt;id&gt;</code> or run with a single field.</p>"
            "</section>"
        )
    if fields.get("ok") is False:
        parts.append(
            '<section class="card warn"><h2>Fields notice</h2>'
            f"<p><code>of fields --json</code> reported ok={esc(show(fields.get('ok')))}.</p>"
            "</section>"
        )

    parts.append('<section id="status">')
    parts.append("<h2>Active field status</h2>")
    parts.append('<div class="grid">')
    for label, value in status_stats:
        parts.append(
            f'<div class="stat"><div class="k">{esc(label)}</div>'
            f'<div class="v">{cell(value)}</div></div>'
        )
    parts.append("</div>")
    if kind == "status":
        if status.get("mission"):
            parts.append(f'<p class="mission">{esc(status.get("mission"))}</p>')
        next_label = show(status.get("next_label") or status.get("next"))
        next_detail = show(status.get("next_detail"))
        reason = ""
        plan = status.get("next_plan")
        if isinstance(plan, dict) and plan.get("reason_code"):
            reason = f" [{show(plan.get('reason_code'))}]"
        parts.append(
            '<div class="next"><strong>Next action:</strong> '
            f"<code>{esc(next_label)}</code>{esc(reason)} — {esc(next_detail)}</div>"
        )
        if status.get("signal"):
            parts.append(f'<p class="meta">Signal: {esc(show(status.get("signal")))}</p>')
        if status.get("spec_mismatch"):
            parts.append(
                '<p class="meta"><strong>Warning:</strong> spec hash mismatch '
                "(<code>of spec --revise-file</code>).</p>"
            )
        reqs = status.get("requirements")
        if isinstance(reqs, dict) and reqs:
            parts.append("<h2>Requirements</h2>")
            parts.append('<div class="grid">')
            for key in (
                "total", "owned", "verified", "verified_contract",
                "verified_internal", "failed", "unowned", "unverified",
            ):
                if key in reqs:
                    parts.append(
                        f'<div class="stat"><div class="k">{esc(key)}</div>'
                        f'<div class="v">{cell(reqs.get(key))}</div></div>'
                    )
            parts.append("</div>")
    parts.append("</section>")

    parts.append('<section id="fields">')
    parts.append("<h2>Fields roster</h2>")
    parts.append('<div class="grid">')
    for label, value in field_stats:
        parts.append(
            f'<div class="stat"><div class="k">{esc(label)}</div>'
            f'<div class="v">{cell(value)}</div></div>'
        )
    parts.append("</div>")
    parts.append("</section>")

    packs = [row for row in (fields.get("packs") or []) if isinstance(row, dict)]
    parts.append('<section id="packs">')
    parts.append("<h2>Recent packs (open / in-flight)</h2>")
    if packs:
        parts.append(
            "<table><thead><tr><th>field</th><th>active</th><th>child_id</th>"
            "<th>role</th><th>wave</th><th>residual</th><th>age_s</th>"
            "<th>packet</th></tr></thead><tbody>"
        )
        for row in packs:
            parts.append(
                "<tr>"
                f"<td><code>{cell(row.get('field'))}</code></td>"
                f"<td>{cell(row.get('active'))}</td>"
                f"<td><code>{cell(row.get('child_id'))}</code></td>"
                f"<td>{cell(row.get('role'))}</td>"
                f"<td>{cell(row.get('wave'))}</td>"
                f"<td>{cell(row.get('residual'))}</td>"
                f"<td>{cell(row.get('age_s'))}</td>"
                f"<td><code>{cell(row.get('packet'))}</code></td>"
                "</tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append('<p class="meta">No open packs reported by <code>of fields --json</code>.</p>')
    parts.append("</section>")

    detail = [row for row in (status.get("in_flight_detail") or []) if isinstance(row, dict)]
    packed_age = [row for row in (status.get("packed_age") or []) if isinstance(row, dict)]
    parts.append('<section id="in-flight">')
    parts.append("<h2>In-flight children</h2>")
    if detail:
        parts.append(
            "<table><thead><tr><th>child_id</th><th>pulse</th><th>residual</th>"
            "<th>scratch</th><th>parked</th><th>progress</th><th>extra</th>"
            "</tr></thead><tbody>"
        )
        for row in detail:
            progress = row.get("progress")
            if isinstance(progress, list) and progress:
                prog_html = "<ul>" + "".join(
                    f"<li>{esc(item)}</li>" for item in progress
                ) + "</ul>"
            else:
                prog_html = "—"
            extra = []
            if row.get("over_budget"):
                extra.append(f"over_budget={show(row.get('over_budget'))}")
            if row.get("outcome"):
                extra.append(f"outcome={show(row.get('outcome'))}")
            parts.append(
                "<tr>"
                f"<td><code>{cell(row.get('child_id'))}</code></td>"
                f"<td>{cell(row.get('pulse'))}</td>"
                f"<td>{cell(row.get('residual'))}</td>"
                f"<td><code>{cell(row.get('scratch'))}</code></td>"
                f"<td>{cell(row.get('parked_reason'))}</td>"
                f"<td>{prog_html}</td>"
                f"<td>{cell(', '.join(extra) if extra else None)}</td>"
                "</tr>"
            )
        parts.append("</tbody></table>")
    elif status.get("in_flight"):
        ids = status.get("in_flight_ids") or []
        parts.append(f"<p>In-flight: {esc(show(ids))}</p>")
    else:
        parts.append('<p class="meta">No children in flight.</p>')
    if packed_age:
        parts.append("<h2>Packed age watch</h2><table><thead><tr><th>child_id</th>"
                     "<th>age_s</th></tr></thead><tbody>")
        for row in packed_age:
            parts.append(
                f"<tr><td><code>{cell(row.get('child_id'))}</code></td>"
                f"<td>{cell(row.get('age_s'))}</td></tr>"
            )
        parts.append("</tbody></table>")
    parts.append("</section>")

    parts.append(
        '<footer>Orderfield read-only dashboard · single file · inline CSS · '
        "no JavaScript · no external assets.</footer>"
    )
    parts.append("</main>")
    parts.append("</body>")
    parts.append("</html>")
    return "\n".join(parts) + "\n"


def build_dashboard(root: Path, of_py: Path) -> str:
    fields, _frc = run_of_json(of_py, root, ["fields", "--json"])
    status, _src = run_of_json(of_py, root, ["status", "--json"])
    return render_html(fields, status)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Read-only single-file HTML dashboard for Orderfield.")
    ap.add_argument("--root", default=".", help="checkout/field directory (default: current dir)")
    ap.add_argument("--out", default=None, help="write HTML file here (default: stdout)")
    ap.add_argument("--of", default=str(DEFAULT_OF), help="path to scripts/of.py")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = Path(args.root).resolve()
    of_py = Path(args.of).resolve()
    if not root.is_dir():
        print(f"of_dashboard: --root is not a directory: {root}", file=sys.stderr)
        return 2
    if not of_py.is_file():
        print(f"of_dashboard: missing of.py: {of_py}", file=sys.stderr)
        return 2
    try:
        markup = build_dashboard(root, of_py)
    except DashboardError as exc:
        print(f"of_dashboard: {exc}", file=sys.stderr)
        return 2
    if args.out is None:
        sys.stdout.write(markup)
        return 0
    out = Path(args.out)
    try:
        if out.parent and not out.parent.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markup, encoding="utf-8")
    except OSError as exc:
        print(f"of_dashboard: cannot write {out}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
