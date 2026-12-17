# Performance — wave wall-clock

No database. No HTTP server. Load is how long a wave takes at the caps you actually use.

Measure pack→collect with handoff spawn. Residual `metrics.*` are uncertainty, not SLOs.

Caps in `ORDER.caps` throttle. Reserved accounting is not performance data.

A cut, a resume, a different model — the probe is still wall-clock. The results do not have to change.

Orderfield has no database and no HTTP server. The only load that matters is **how long a wave takes** at the child caps you actually use.

## Published probe

`PackCollectWallClock` is in the `of eval --kernel` manifest. The split test module runs it in the suite; `of eval --kernel` resolves the manifest names and does not re-run the tests. The probe times **N=4** (default `max_children`) pack → generic handoff spawn → done residuals → collect. It fails above 30s as a disk-thrash smoke. It is not a product SLO, not `budget.seconds` (spawn kill), and not the 7-day `packed_age` SLA. Residual `metrics.*` stay uncertainty.

```bash
python3 -m unittest tests.test_kernel_pack.PackCollectWallClock
```

There is no kernel soft-warn and no release-notes threshold. A slow loop is a CI fail, not a stderr note.

## Measure

Operator recipe (same loop as the probe; exclude agent think time). From a throwaway worktree (or temp dir) with `of` on PATH:

```bash
# N=4 (default max_children)
ROOT=$(mktemp -d)
cd "$ROOT"
of init --mission "perf probe" --phase explore --source "noop pack collect probe"
START=$(python3 -c 'import time; print(time.time())')
for i in 1 2 3 4; do
  of pack --slice "noop slice $i" --role explorer --child-id "c$i"
  of spawn --adapter generic --packet ".orderfield/waves/001/packets/c$i.json"
done
python3 - <<'EOF'
import hashlib, json, os
from pathlib import Path
for i in range(1, 5):
    cid = f"c{i}"
    packet = json.load(open(f".orderfield/waves/001/packets/{cid}.json"))
    ref = f".orderfield/work/scratch/{cid}/notes.md"
    os.makedirs(os.path.dirname(ref), exist_ok=True)
    open(ref, "w").write(f"{cid} mapped\n")
    digest = hashlib.sha256(open(ref, "rb").read()).hexdigest()
    residual = {k: packet[k] for k in (
        "packet_id", "packet_hash", "order_id", "order_rev", "wave", "child_id", "role"
    )}
    residual.update(
        status="done",
        result_ref=ref,
        residual={
            "wants_to_change": [],
            "evidence": (
                f"{cid}: mapped\nartifact_sha: {digest}\n"
                f"rollback: git checkout -- {ref}"
            ),
            "proposed_patch": None,
        },
        metrics={
            "uncertainty": 0.1,
            "divergence": 0.0,
            "tool_failures": 0,
            "novelty": False,
        },
    )
    dest = Path(f".orderfield/waves/001/residuals/{cid}.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(residual, indent=2) + "\n", encoding="utf-8")
EOF
of collect --wave 1
python3 -c "import time; print('elapsed_s', round(time.time()-float('$START'), 3))"
```

Repeat with N=16 only after raising `caps.max_children` via `of patch` (or a test ORDER). Record wall-clock for **pack→collect**. That optional loop is not CI-gated.

## 0.10.0 measurements (before / after)

Measured with `scripts/bench_of.py` (stdlib only, outside the kernel). The evidence directory is `docs/plans/quality-100x/` (`before.json`, `after.json`, and the leader's `after.md`). The probe uses a throwaway git repo, `N=50` runs and `N=50` packs:

```bash
python3 scripts/bench_of.py --runs 50 --packs 50 --label probe50 --json
```

| Surface | Before (0.9.23) | After (0.10.0) | Notes |
|---|---|---|---|
| `of doctor` (default) | ~4–5 s when repo metrics ran | ~0.1–0.25 s warm | Local-only by default: no `gh`, no repo metrics, no network. Target <0.5 s. `--online` adds the repo block. |
| `of pulse` verdict | repo mtime walk (`repo_newest_mtime` / `git ls-files`) | spawn metadata + scratch only | No repo walk, no subprocess; bounded `--wait [--timeout N]` (default 60 s; exit 0 idle/settled, exit 2 timeout while in flight; not a daemon). |
| WAL bytes written / commit (pack) | mean 19,266.7 B, 0 linked file entries | mean 4,225.7 B written, 15,041 B reused, 44 linked file entries over 7 commits | Unchanged parent blobs are hardlinked with `os.link` only after a regular non-symlink file check and a matching parent-manifest digest; otherwise write + fsync. |
| Steady checkpoint | full parent snapshot rewritten | ~426 B written / ~26,857 B reused | Same hardlink path; MANIFEST/HMAC/recovery/materialize/prune unchanged. |
| `scripts/run_tests.py --fast` | full suite only | 8-module curated tier, 55 tests, ~3.1 s | Default / full / `--shard` / `--jobs` / `--top` / module filters are unchanged. |

`bench_of.py` reports `commands` for `doctor`, `pulse`, `resume_json`, and `help` (`n`, `samples_s`, `median_s`, `best_s`, `worst_s`, `ok`, `exit_codes`), plus `wal` (`packs`, `commits[]`, median written/new-generation bytes). `wal.commits[].written_bytes` counts WAL files with new inodes, so hardlink reuse is excluded from written bytes; `new_generation_bytes` is the logical size of the new generation and stays comparable across baseline and optimized runs. Flags: `--json`, `--quick` (2 runs / 1 pack), `--label`, `--repo`, `--with-repo`, `--with-fast-tier`, `--runs N`, `--packs N`. `scripts/of_dashboard.py` is the read-only HTML view over the same `of fields --json` / `of status --json` JSON; it does not write into the field and has no JavaScript.

The fast tier names `test_cli_parser`, `test_field_form`, `test_schema_subset`, `test_python_floor`, `test_version_stamp`, `test_claims_honesty`, `test_gb_protocol`, `test_sources_triage`. It is a smoke gate, not a replacement for the full suite or the invariant properties.

Hardlink honesty limits: reuse is per unchanged relative path with equal manifest SHA-256 and a same-filesystem regular file. A cross-device / permission / filesystem error falls back to the normal write + fsync path. Hardlinked generations share one inode, so a same-user process that can write inside `wal/<generation>/` could change both parent and child bytes through the link; the kernel never mutates generation blobs in place and still verifies digests + HMAC on recovery. This is byte reuse, not compression, not content-defined dedup, and not a security boundary.

## 0.11.1 audit closure

0.11.1 is a correctness cut (#464/#459/#460) with no new performance claim. The 0.11.0 read-path numbers and the N=50 scale gate below remain the current measurements; `dir_fd` pinned WAL writes and case-folded equality keep the same command shapes.

## 0.11.0 scale gate N=50

`scripts/bench_of.py --scale-gate` is an opt-in gate over a throwaway git field with **50 packed children in flight**. It measures `of resume`, `of status`, `of doctor` and `of pulse` and fails with exit 1 when a command median is above its threshold:

| Command | Threshold (median) |
|---|---:|
| `of resume` | <= 0.20 s |
| `of status` | <= 0.20 s |
| `of doctor` | <= 0.25 s |
| `of pulse` | <= 0.20 s |

```bash
python3 scripts/bench_of.py --scale-gate --json
python3 scripts/bench_of.py --scale-gate --quick --json
```

`--quick` stays compatible: it uses 2 timed runs instead of 9 but still packs 50 children. `--scale-gate` forces `--packs 50` (an explicit different `--packs` is a CLI error). Without the flag, default and `--quick` runs keep their previous shape and exit behaviour. The JSON report adds a `scale_gate` object (`children`, `runs`, `thresholds`, per-command `median_s` / `best_s` / `worst_s` / `threshold_s` / `pass`, `failures`, `ok`); it is `null` when the gate is not requested. Any failed command or exceeded median makes the run exit non-zero while still printing the JSON.

Baseline 0.10.0 numbers (before the O(1) read path) are in `docs/plans/scale-100x/baseline.md`: at 50 children `resume` 1.14–1.17 s, `status` 2.18–2.71 s, `doctor` 0.79–1.01 s, `pulse` 0.15–0.18 s. The gate is regression evidence for the 0.11.0 targets; it is not a daemon or a product SLO.

## Product note

Realistic load for this package is “a handful of parallel children,” not thousands of rows. Caps in `ORDER.caps` are the primary throttle.
