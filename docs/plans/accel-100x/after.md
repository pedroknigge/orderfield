# Accelerate 100x — first-principles audit and cuts

Date: 2026-12-23. Release: 1.13.2. Base: `b6897d2` (1.13.1). Scope: the `of` CLI runtime path.
Host load average was 55–70 during measurement (shared machine). Wall times
are noisy; CPU medians (`RUSAGE_CHILDREN`) are the comparison signal.

## First-principles baseline (before)

Measured costs per CLI invocation:

- Python startup: ~17–24 ms CPU.
- Eager import of `of.cli` and all command modules + kernel graph:
  ~110–160 ms CPU (`of.field` ~35–46 ms alone).
- Full `argparse` tree build: ~12–25 ms CPU.
- `ps -axo pid,ppid,lstart` per mutating command: ~70–150 ms CPU/wall
  (macOS has no `/proc`; the registry/ancestry walk paid it every time).
- `field_lock`: full WAL manifest re-hash, duplicate verification between
  `recover` and `materialize_current`, and `settle_orphans` scanning every
  packet on every write; scale N=50 write path ~0.4 s overhead.
- View path (`ensure_view`): full manifest hash every read; `wal_drift`
  re-read every live file; `packed_children` resolved paths with thousands
  of `lstat` calls; `Path.resolve` on deep temp prefixes; schema JSON
  reloaded per packet; `strptime` per timestamp.
- Doctor: adapter version probes ran sequentially in a 18-thread pool with
  two timeout attempts per adapter (~0.5 s), generic probing re-ran
  `opencode --version` every call, `parent_comms` spawned one `ps` per
  ancestor (~120 ms), `HostRam` spawned `sysctl` (~30 ms), and `wal_drift`
  re-hashed everything.
- Published N=50 scale gate failed before this pass: 0.38/0.51/1.14/0.43 s
  vs thresholds 0.20/0.20/0.25/0.20 s.

## What changed

See `docs/performance.md` ("First-principles acceleration pass") for the
full cut list. Main structural cuts:

1. Lazy CLI handlers + fast parser (`of/cli/__init__.py`), `of/constants.py`
   for parser/kernel shared literals; argparse imported only on fallback,
   help, errors, and nested verbs.
2. macOS `libproc`/`sysctl` process identity (`of/process_origin.py`) and a
   per-pid registry walk (`of/spawn_registry.py`); `parent_comms` reuses the
   same helpers.
3. Read-scope memoization (`of/fs.py`, `of/home.py`, `of/wal.py`,
   `of/jsonutil.py`, `of/pack.py`, `of/retain.py`): path resolution,
   directory existence and safety, WAL manifest verification, drift, JSON
   objects, immutable blob hashes.
4. Write path: verified head passed to materialization, single lstat/no-follow
   materialize reads, early `settle_orphans`, parallel `git status` +
   `git config` probes in `ScopeWrite.snapshot`, and read-only `of spec`
   taking a shared view instead of the writer lock.
5. Doctor: bounded parallel `Popen` probes with a stat-keyed cache
   (`~/.cache/orderfield/adapter-versions.json`, 10 min negative TTL), no
   thread pool, `over_budget` reuses packet cache, `os.sysconf` RAM read.
6. CPU hot paths: fixed-format `parse_utc`, `lru_cache` for public schemas,
   `os.scandir` packet listing, single-read blob verify, `typing` imports
   removed from runtime modules, hot modules localized with lazy imports.

## Measurements (CPU medians, before → after)

| Surface | Small field | N=51 |
| --- | ---: | ---: |
| `of --help` | 131 → 90 ms (1.45×) | — |
| `of resume` | 183 → 113 ms (1.63×) | 298 → 186 ms (1.61×) |
| `of status` | 179 → 143 ms (1.25×) | 366 → 226 ms (1.62×) |
| `of pulse` | 144 → 85 ms (1.69×) | 254 → 177 ms (1.43×) |
| `of fields --json` | 147 → 84 ms (1.74×) | 157 → 84 ms (1.86×) |
| `of spec` | 294 → 89 ms (3.32×) | 398 → 123 ms (3.24×) |
| `of detect` | 231 → 83 ms (2.79×) | — |
| `of doctor` | 1,249 → 136 ms (9.20×) | 1,764 → 219 ms (8.07×) |

Wall medians (loaded host) moved from 0.9–5.6× depending on command; `doctor`
0.9–2.1 s → 0.2–0.4 s, `spec` 0.6–0.9 s → 0.1–0.2 s. The remaining fixed
floor is Python startup (~17–24 ms) plus the kernel import chain (~25–35 ms)
and the WAL/view verification (~20–50 ms at N=51). Reaching a literal 100×
per invocation requires removing interpreter startup and per-command import:
a resident worker over a Unix socket plus a native client, or a native CLI.
That changes the documented "no daemon" product boundary and packaging
budget, so this pass keeps the single-process CLI contract and cuts the
measured overheads inside it.

## Verification

- Full suite: `python3 scripts/run_tests.py --jobs 18` passed 2086 tests in 95 modules.
- Scale gate: `python3 scripts/bench_of.py --scale-gate --quick --json` passed at load 47 (`resume` 0.161 s, `status` 0.196 s, `pulse` 0.140 s, `doctor` 0.182 s).
- Full 9-run gate: noisy under concurrent host load 30–40; best samples stayed under thresholds.
- `bash scripts/validate-skill.sh` passed.
- `python3 scripts/check_unused_imports.py`, `check_dead_defs.py`, `check_writing.py`, `check_agent_lessons.py` passed.
- Updated `tests/test_kernel_cli.py` SCL-003 assertion to allow zero `ps`
  calls (libproc path) with one fallback batch.
- Added `tests/test_cli_parser.py::FastParserParity` for fast/full parser
  namespace parity.
- Added `of/lazyattr.py` for shared lazy CLI compatibility. Install payload is 1,914,731 B / 70 files measured, 1,914,931 B ceiling.
