"""Typed epistemic board on `log.jsonl` with `G<n>` detail files and boolean grep. Stdlib only."""
from __future__ import annotations

import contextlib
import os
import re
from pathlib import Path

from direct import core as of

BOARD_TYPES = ("FACT", "OBSERVED", "FAIL", "CLAIM", "SUGGESTION", "UPDATE_SUMMARY", "ONBOARD", "RETIRE")
SHORT_CAP = 100
LONG_CAP = 300
MAX_DETAIL_BYTES = 1024 * 1024
MAX_UNFOLD = 100
MAX_MATCHES = 500
MAX_DEPTH = 32
NOTICE_CAP = 4000
INVALID_PLACEHOLDERS = (
    "tbd",
    "pending",
    "not verified",
    "unverified",
    "should work",
    "should pass",
    "looks right",
    "looks correct",
    "seems to work",
    "to be verified",
    "will verify",
    "n/a",
)
STOP_WORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "when", "then",
        "are", "was", "were", "has", "have", "had", "not", "all", "any", "one", "two",
        "build", "make", "work", "works", "add", "update", "fix", "line", "file", "files",
    }
)
_LABEL_RE = re.compile(r"G(\d+)")
_NOTE_LINE = re.compile(r"^\s*(FAIL|FACT|OBSERVED|SUGGESTION)\s*:\s*(.+)$", re.I | re.M)
_RETIRE_LINE = re.compile(r"^\s*RETIRE\s*:\s*more_work\s*=\s*(yes|no)\b", re.I | re.M)
_WORD_RE = re.compile(r"[a-z0-9_]+")
_SPECIAL = "|&()"


def cap_for(kind: str) -> int:
    return LONG_CAP if kind in ("UPDATE_SUMMARY", "SUGGESTION") else SHORT_CAP


def parse_field(content: str, field_name: str) -> str | None:
    prefix = field_name.lower() + "="
    for part in str(content or "").split("|"):
        s = part.strip()
        if s.lower().startswith(prefix):
            return s[len(prefix):].strip()
    return None


def _bad_evidence(content: str) -> bool:
    ev = parse_field(content, "evidence")
    if ev is None:
        return True
    norm = ev.strip().lower()
    if not norm:
        return True
    for phrase in INVALID_PLACEHOLDERS:
        if norm == phrase:
            return True
        if norm.startswith(phrase):
            tail = norm[len(phrase):]
            if not tail or not tail[0].isalpha():
                return True
    return False


def verify_entry(kind: str, text: str) -> str:
    """Validate a typed board entry. Returns normalized text or raises Stop."""
    kind = kind.strip().upper()
    if kind not in BOARD_TYPES:
        raise of.Stop(f"unknown board type {kind!r}")
    body = " ".join(str(text or "").split())
    if not body:
        raise of.Stop("board note text is empty")
    limit = cap_for(kind)
    if len(body) > limit:
        raise of.Stop(f"{kind} is {len(body)} chars; limit is {limit}. Put extra text in --detail")
    if kind in ("UPDATE_SUMMARY", "SUGGESTION") and _bad_evidence(body):
        raise of.Stop(f"{kind} needs concrete evidence= (not empty or a placeholder)")
    return body


def _notes_dir(f: of.Field) -> Path:
    return f.home / "notes"


def _write_detail(f: of.Field, gid: str, detail: str) -> None:
    data = detail.encode("utf-8", "replace")
    if len(data) > MAX_DETAIL_BYTES:
        raise of.Stop(f"--detail exceeds {MAX_DETAIL_BYTES} bytes")
    d = _notes_dir(f)
    d.mkdir(exist_ok=True)
    path = d / f"{gid}.md"
    tmp = d / f".{gid}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(data)
    os.replace(tmp, path)


def _next_gid(events: list[dict]) -> str:
    hi = 0
    for e in events:
        if m := _LABEL_RE.fullmatch(str(e.get("gid") or "")):
            hi = max(hi, int(m[1]))
    return f"G{hi + 1}"


def post(
    f: of.Field,
    kind: str,
    text: str,
    *,
    source: str = "",
    by: str = "",
    files: list[str] | None = None,
    work: str = "",
    detail: str = "",
    replaces: str = "",
) -> dict:
    """Append a typed board entry to `log.jsonl` and optional detail file."""
    body = verify_entry(kind, text)
    kind = kind.strip().upper()
    with f.lock():
        events = f.events()
        gid = _next_gid(events)
        if detail:
            _write_detail(f, gid, detail)
        payload: dict = {"kind": kind, "gid": gid, "text": body, "from": source}
        if by:
            payload["by"] = by
        if files:
            payload["files"] = list(dict.fromkeys(files))
        if work:
            payload["work"] = work
        if detail:
            payload["has_detail"] = True
        if replaces:
            payload["replaces"] = replaces
        f.add("keep", **payload)
    return payload


def release_claims(f: of.Field, by: str) -> None:
    """Release active claims held by `by`."""
    if not by:
        return
    with f.lock():
        f.add("claim_release", by=by)


def _replay(events: list[dict], *, include_history: bool = False) -> tuple[list[dict], dict[str, str]]:
    """Derive live board entries and replacement map from field events."""
    live: list[dict] = []
    history: list[dict] = []
    became: dict[str, str] = {}
    holders: dict[str, int] = {}

    for e in events:
        k = e["k"]
        if k == "claim_release":
            who = e.get("by") or ""
            for row in live:
                if row.get("kind") == "CLAIM" and row.get("by") == who:
                    row["_active"] = False
            continue
        if k == "unkeep":
            gone = e.get("text", "")
            for row in [r for r in live if r.get("text") == gone]:
                if row.get("gid"):
                    became[row["gid"]] = f"deleted: {gone}"
            live = [r for r in live if r.get("text") != gone]
            continue
        if k != "keep" or not e.get("kind"):
            continue
        row = dict(e)
        bkind = row["kind"]
        who = row.get("by") or ""
        if bkind == "ONBOARD" and who:
            holders[who] = holders.get(who, 0) + 1
        row["_holder"] = holders.get(who, 0)
        row["_active"] = bkind == "CLAIM"
        if bkind == "RETIRE" and who:
            for prev in live:
                if prev.get("kind") == "CLAIM" and prev.get("by") == who:
                    prev["_active"] = False
            holders[who] = holders.get(who, 0) + 1
        if rep := row.get("replaces"):
            became[rep] = f"replaced by {row.get('gid', '')}"
            live = [r for r in live if r.get("gid") != rep]
        if bkind == "CLAIM" and who:
            for prev in live:
                if prev.get("kind") == "CLAIM" and prev.get("by") == who:
                    prev["_active"] = False
        work = row.get("work") or ""
        if bkind == "FAIL" and work:
            for prev in reversed(live):
                if (
                    prev.get("kind") == "UPDATE_SUMMARY"
                    and prev.get("by") == who
                    and prev.get("work") == work
                    and prev.get("_holder") == row["_holder"]
                ):
                    prev["_invalidated"] = row["text"][:SHORT_CAP]
                    break
        if bkind == "UPDATE_SUMMARY" and work:
            live = [
                r for r in live
                if not (
                    r.get("kind") == "UPDATE_SUMMARY"
                    and r.get("by") == who
                    and r.get("work") == work
                    and r.get("_holder") == row["_holder"]
                )
            ]
        live.append(row)
        history.append(row)
    return (history if include_history else live), became


def entries(f: of.Field, *, include_history: bool = False) -> list[dict]:
    rows, _ = _replay(f.events(), include_history=include_history)
    return rows


def active_claims(f: of.Field) -> list[dict]:
    return [r for r in entries(f) if r.get("kind") == "CLAIM" and r.get("_active")]


def _fold(rows: list[dict]) -> list[dict]:
    out: list[dict] = []
    seen: dict[tuple, dict] = {}
    for r in rows:
        label = r.get("gid") if r.get("has_detail") else None
        if r.get("kind") in ("CLAIM", "ONBOARD", "RETIRE", "UPDATE_SUMMARY"):
            out.append({**r, "_dup": 1})
            continue
        key = (r.get("kind"), r.get("text"), label)
        if key in seen:
            seen[key]["_dup"] += 1
        else:
            item = {**r, "_dup": 1}
            seen[key] = item
            out.append(item)
    return out


def _fmt_row(r: dict) -> str:
    gid = r.get("gid", "")
    who = f" {r['by']}" if r.get("by") else ""
    dup = f" (x{r['_dup']})" if r.get("_dup", 1) > 1 else ""
    inv = f" [invalidated: {r['_invalidated']}]" if r.get("_invalidated") else ""
    det = " [detail]" if r.get("has_detail") else ""
    return f"- [{gid}{who}] {r['text']}{dup}{inv}{det}"


def render(f: of.Field, *, for_files: list[str] | None = None, limit: int = 2500) -> str:
    """Render compact typed board sections for prompts."""
    rows = _fold(entries(f))
    if not rows:
        return ""
    fails = [r for r in rows if r["kind"] == "FAIL"]
    claims = [r for r in rows if r["kind"] == "CLAIM" and r.get("_active")]
    suggests = [
        r for r in rows if r["kind"] == "SUGGESTION"
        and (not for_files or not r.get("files") or of.clash(r["files"], for_files))
    ]
    facts = [r for r in rows if r["kind"] in ("FACT", "OBSERVED")]
    sums = [r for r in rows if r["kind"] == "UPDATE_SUMMARY"]
    parts: list[str] = []
    for head, group in (
        ("FAIL — do not repeat:", fails[-12:]),
        ("Active claims:", claims),
        ("Suggestions for your files:", suggests[-8:]),
        ("Shared facts:", facts[-15:]),
        ("Update summaries:", sums[-8:]),
    ):
        if group:
            parts.append(head + "\n" + "\n".join(_fmt_row(r) for r in group))
    unfoldable = [r["gid"] for r in rows if r.get("has_detail") and r.get("gid")][-12:]
    if unfoldable:
        parts.append(f"Unfold detail with: of keep --unfold {','.join(unfoldable)}")
    text = "\n\n".join(parts)
    return text[:limit]


def unfold(f: of.Field, raw_labels: str) -> str:
    """Read stored detail text for `G<n>` labels."""
    _, became = _replay(f.events())
    wanted = [x.strip() for x in re.split(r"[,\s]+", raw_labels or "") if x.strip()][:MAX_UNFOLD]
    blocks: list[str] = []
    for label in wanted:
        if not _LABEL_RE.fullmatch(label):
            blocks.append(f"[{label}] invalid label")
            continue
        if label in became:
            blocks.append(f"[{label}] {became[label]}")
            continue
        path = _notes_dir(f) / f"{label}.md"
        if path.is_file():
            blocks.append(f"[{label}] detail:\n{path.read_text(encoding='utf-8', errors='replace')}")
        else:
            blocks.append(f"[{label}] no detail stored")
    return "\n\n".join(blocks) or "no labels requested"


def _tokenize(expr: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    buf: list[str] = []

    def flush() -> None:
        w = "".join(buf).strip()
        buf.clear()
        if w:
            out.append(("WORD", w))

    esc = False
    for ch in expr or "":
        if esc:
            buf.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch in _SPECIAL:
            flush()
            out.append((ch, ch))
        else:
            buf.append(ch)
    if esc:
        buf.append("\\")
    flush()
    return out


def parse_query(expr: str):
    """Parse boolean `&`, `|`, parentheses, and escapes up to MAX_DEPTH."""
    toks = _tokenize(expr)
    if not toks:
        raise ValueError("empty query")
    pos = 0
    depth = 0

    def peek() -> str:
        return toks[pos][0] if pos < len(toks) else ""

    def parse_or():
        nonlocal pos
        parts = [parse_and()]
        while peek() == "|":
            pos += 1
            parts.append(parse_and())
        return parts[0] if len(parts) == 1 else ("or", parts)

    def parse_and():
        nonlocal pos
        parts = [parse_factor()]
        while peek() == "&":
            pos += 1
            parts.append(parse_factor())
        return parts[0] if len(parts) == 1 else ("and", parts)

    def parse_factor():
        nonlocal pos, depth
        k = peek()
        if k == "(":
            pos += 1
            depth += 1
            if depth > MAX_DEPTH:
                raise ValueError(f"groups nest at most {MAX_DEPTH} deep")
            if peek() == ")":
                raise ValueError("empty group '()'")
            inner = parse_or()
            if peek() != ")":
                raise ValueError("missing closing ')'")
            pos += 1
            depth -= 1
            return inner
        if k == "WORD":
            w = toks[pos][1]
            pos += 1
            return ("term", w.casefold())
        raise ValueError(f"unexpected token {k or 'end'}")

    node = parse_or()
    if pos != len(toks):
        raise ValueError("unexpected trailing token")
    return node


def _match_node(node, haystack: str) -> bool:
    op = node[0]
    if op == "term":
        return node[1] in haystack
    if op == "and":
        return all(_match_node(c, haystack) for c in node[1])
    return any(_match_node(c, haystack) for c in node[1])


def gquery(f: of.Field, expr: str, types: list[str] | None = None) -> tuple[list[dict], int, bool]:
    """Search full board history in `log.jsonl` with boolean query syntax."""
    node = parse_query(expr)
    want = {t.strip().upper() for t in types or () if t.strip()}
    rows = entries(f, include_history=True)
    hits: list[dict] = []
    for r in rows:
        if want and r.get("kind") not in want:
            continue
        hay = f"{r.get('gid', '')} {r.get('kind', '')} {r.get('by', '')} {r.get('text', '')}".casefold()
        if _match_node(node, hay):
            hits.append(r)
    total = len(hits)
    return hits[:MAX_MATCHES], total, total > MAX_MATCHES


def _safe_id(reader_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", reader_id or "leader")[:80]


def drain_notices(f: of.Field, reader_id: str, owned_files: list[str] | None = None, owned_lines: list[int] | None = None) -> str:
    """Return unread board notices and relevant amends since reader cursor."""
    events = f.events()
    cursor_path = f.live / f"{_safe_id(reader_id)}.cursor"
    start = 0
    with contextlib.suppress(OSError, ValueError):
        start = max(0, int(cursor_path.read_text(encoding="utf-8").strip()))
    if start > len(events):
        start = 0
    lines_out: list[str] = []
    seen_end = start
    size = 0
    owned_set = set(owned_lines or ())
    for idx in range(start, len(events)):
        e = events[idx]
        msg = ""
        if e["k"] == "keep" and e.get("kind") in ("FAIL", "FACT", "OBSERVED", "SUGGESTION"):
            if reader_id and e.get("by") == reader_id:
                seen_end = idx + 1
                continue
            if e["kind"] == "SUGGESTION" and owned_files and e.get("files") and not of.clash(e["files"], owned_files):
                seen_end = idx + 1
                continue
            msg = f"[{e.get('gid', '')} {e['kind']}] {e['text']}"
            if e.get("has_detail"):
                msg += " (detail: of keep --unfold " + e["gid"] + ")"
        elif e["k"] == "amend":
            touched = set(e.get("changes", [])) | {of.base(i) for i in e.get("ends", [])}
            if not owned_set or (touched & {of.base(i) for i in owned_set}):
                msg = f"[AMEND] User updated the request at L{e.get('at', '?')}."
        if msg:
            if size + len(msg) + 1 > NOTICE_CAP and lines_out:
                break
            lines_out.append(msg)
            size += len(msg) + 1
        seen_end = idx + 1
    if seen_end != start:
        with contextlib.suppress(OSError):
            f.live.mkdir(parents=True, exist_ok=True)
            tmp = cursor_path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(str(seen_end), encoding="utf-8")
            os.replace(tmp, cursor_path)
    return "\n".join(lines_out)


def parse_retire_answer(report: str) -> str:
    """Return 'yes', 'no', or '' from a child's RETIRE line."""
    hits = _RETIRE_LINE.findall(report or "")
    return hits[-1].lower() if hits else ""


def record_child_notes(f: of.Field, name: str, files: list[str], report: str, ok: bool, check_out: str) -> None:
    """Extract typed board lines from a child report and log check failures."""
    for kind_raw, raw_text in _NOTE_LINE.findall(report or ""):
        kind = kind_raw.upper()
        text = " ".join(raw_text.split())
        if not text:
            continue
        lim = cap_for(kind)
        short, detail = (text[:lim - 3] + "...", text) if len(text) > lim else (text, "")
        if kind == "SUGGESTION" and _bad_evidence(short):
            continue
        with contextlib.suppress(SystemExit, OSError):
            post(f, kind, short, by=name, files=files, detail=detail)
    if not ok and check_out and check_out.strip():
        tail_line = check_out.strip().splitlines()[-1].strip()
        prefix = f"{name} check failed: "
        room = max(10, SHORT_CAP - len(prefix))
        gist = (prefix + tail_line[:room])[:SHORT_CAP]
        with contextlib.suppress(SystemExit, OSError):
            post(f, "FAIL", gist, by=name, files=files, detail=check_out[-8000:])


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall((text or "").casefold()) if len(w) > 2 and w not in STOP_WORDS}


def claim_overlap(new_text: str, new_files: list[str], claims: list[dict], *, by: str = "") -> tuple[str, str]:
    """Compare a proposed claim against active and finished claims."""
    new_toks = _tokens(new_text)
    best = ("none", "")
    rank = {"none": 0, "marginal": 1, "large": 2, "complete": 3}
    for c in claims:
        if by and c.get("by") == by:
            continue
        c_files = c.get("files") or []
        if new_files and c_files and c.get("_active") and of.clash(new_files, c_files):
            return ("complete", c.get("gid", ""))
        other_toks = _tokens(c.get("text", ""))
        if not new_toks or not other_toks:
            continue
        shared = len(new_toks & other_toks)
        ratio = shared / min(len(new_toks), len(other_toks))
        verdict = "complete" if ratio >= 0.85 else "large" if ratio >= 0.60 else "marginal" if ratio >= 0.30 else "none"
        if rank[verdict] > rank[best[0]]:
            best = (verdict, c.get("gid", ""))
    return best


def handle_keep(f: of.Field, o) -> bool:
    """Handle extended `of keep` board flags. Returns True if handled."""
    if o.unfold:
        print(unfold(f, o.unfold))
        return True
    if o.grep is not None:
        try:
            hits, total, cut = gquery(f, o.grep)
        except ValueError as exc:
            raise of.Stop(f"bad query: {exc}")
        if not hits:
            print("no board matches")
            return True
        for r in hits:
            print(f"[{r.get('gid', '')} {r.get('kind', '')}" + (f" {r['by']}" if r.get("by") else "") + f"] {r['text']}")
        if cut:
            print(f"({len(hits)} of {total} matches shown)")
        return True
    kind = next(
        (name for flag, name in (
            ("fail", "FAIL"), ("fact", "FACT"), ("observed", "OBSERVED"),
            ("suggest", "SUGGESTION"), ("summary", "UPDATE_SUMMARY"), ("claim", "CLAIM"),
        ) if getattr(o, flag, False)),
        "",
    )
    if not kind:
        return False
    detail = ""
    if o.detail:
        src = Path(o.detail)
        if not src.is_file():
            raise of.Stop(f"--detail {o.detail}: file not found")
        with src.open("rb") as fh:
            raw = fh.read(MAX_DETAIL_BYTES + 1)
        if len(raw) > MAX_DETAIL_BYTES:
            raise of.Stop(f"--detail exceeds {MAX_DETAIL_BYTES} bytes")
        detail = raw.decode("utf-8", "replace")
    files = [x.strip() for x in (o.files or "").split(",") if x.strip()]
    row = post(f, kind, o.text, source=o.source or "", by=os.environ.get("OF_CHILD", "leader"),
               files=files, work=o.work or "", detail=detail)
    of.table(f)
    print(f"kept {row['gid']} {kind}   {of.status_line(f)}")
    return True
