# Executable invariants — audit and counterexample log

Date: 2026-11-29. Tip: 0.11.1 release. Mode: hardcore
minimization audit, read-mostly, verified batches.

This file is the human index of the laws the kernel claims. The executable
form is `tests/test_properties.py`; the example regressions stay in the
per-feature modules. A law is listed as **proven** only when the argument is
mechanical: construction, induction over an append-only log, or exhaustive
enumeration of a finite model. Everything else is **tested** (property or
example) or **protocol** (the kernel cannot enforce it).

## Verdict

- 20 laws indexed. 10 are proven by construction, induction, or finite-model
  exhaustion; 8 are property- or example-tested; 2 are protocol-only.
- 3 counterexamples found in a security-critical law (redaction closure).
  All 3 are fixed and pinned by example and property tests.
- No open counterexample remains: case-folded path collisions on
  case-insensitive hosts (#459) are closed by fail-closed conflict detection
  (`case_insensitive_host` folds `owns_paths_overlap`, `require_owns_paths`
  dedupe, and `ScopeWrite` collect matching on Darwin/Windows;
  `CaseFoldOwnsPathCollision`, `CaseFoldCollectMatching`, `OwnsPathProperties`).
  The check/write TOCTOU under `.orderfield/` (#460) is closed on POSIX
  platforms with dir_fd/O_NOFOLLOW traversal across field bytes, leader-key
  create, synced CURRENT/MANIFEST/MATERIALIZED writes, WAL blobs, and hardlink
  reuse (fallback platforms keep the check-only path; see law 5). The #464
  read-only dirty baseline accepts unchanged tracked, untracked, and ignored
  generated paths and still refuses churn (`ReadOnlyExplorerDirtyBaseline`).
- The 50% deletion target is **rejected on evidence**: 45,373 production
  Python lines, 774 module constants, 0 dead definitions, 0 duplicate
  function bodies (>= 6 statements), 14/14 top-level scripts referenced, 83 test
  modules and 1,858 tests. There is no 50% of executable code that can go
  without deleting behavior the contract names. The safe deletion inventory
  is 196 KB of committed verification evidence and ~60 KB of historical audit
  notes; that is under 10% of the markdown tree and 0% of the kernel.
- The 100x latency target is **not physically available** at the CLI:
  interpreter + import floor is ~40–60 ms and `of resume` already runs in
  ~60 ms warm. The one CPU-bound algorithmic win found is the rewrite
  counter (`_apply_hunks`): 0.79 s → 0.54 s (1.46x) on this checkout, with a
  differential property test proving the output identical. `of doctor` is
  network-bound (~2.4 s in two `gh` calls), not kernel-bound.

## Method

1. Baseline: `python3 scripts/run_tests.py --top 25` (1,858 tests, 572 s
   wall, 8,124 s module sum). The baseline overlapped this audit's other
   commands, so the wall is contended and is not used as an improvement
   claim. The one baseline failure was the flaky quota timeout
   (`test_spawn_trust.QuotaExhaustedHold.test_timeout_with_documented_phrase_is_quota`):
   a Python stub under a 1 s budget raced interpreter startup. It is fixed in
   this pass (shell stub + 3 s budget, 10/10 under 10-way parallel load).
   Final pass: 1,880 tests, 84 modules, 360.7 s wall / 3,784 s module sum,
   green.
2. Static evidence: `check_dead_defs.py`, `check_unused_imports.py`, an AST
   duplicate-body scan, a constant-reference scan, and a reference count for
   every script.
3. Property runner: fixed seed `0x0F1E1D`, first counterexample printed with
   the seed, simple list shrink. WAL and containment laws drive the shipped
   CLI; the rest call the kernel surface.
4. Model checks: exhaustive boolean/phase enumerations, not sampled.
5. Adversarial walks: `OF_FUZZ_SEED=7,13,42,99 OF_FUZZ_STEPS=120` (four
   extra state-machine walks, all green).

## Ledger

| # | Law | Enforcement | Status | Evidence |
|---|---|---|---|---|
| 1 | WAL commits form one causal chain (seq +1, parent = previous, parent hash, leader HMAC) | `of.wal` commit path; `LeaderKey.verify_head` | **proven** by induction over commits | `WalChainProperties`, `test_wal_chain`, `test_wal_head` |
| 2 | A single flipped byte in the head manifest or a listed head file refuses the next write | generation hash check + HMAC | **proven** by construction (SHA-256 covers every listed byte) | `WalChainProperties.test_one_flipped_byte...` (6 sampled flips) |
| 3 | Mutating commands are serialized by one field lock (read-only `of spec` is a view read) | `field_lock`; dispatch wraps mutating invocations of `MUTATING_COMMANDS`; read-only `of spec` takes the shared verified view | **proven** by single lock file | `test_field_lock_race`, `test_field_lock_race` roster checks |
| 4 | A spawned child cannot forge a leader verb | `refuse_child_forge` on every mutating invocation + `ChildForge.refuse` on pack/unpack; read-only `of spec` is a view read | **proven** by universal quantification over the command set | `ChildForgeProperties` (14 commands x 2 identities) |
| 5 | A write stays inside its base and never follows a planted symlink | `write_field_bytes`/`append_field_text`/`dump_bytes` under `.orderfield/`: dir_fd traversal with `O_NOFOLLOW` + pinned-dir temp+rename (POSIX); 0.11.1 pins leader-key create, `_write_synced`, WAL blobs, and hardlink reuse; fallback `verify_no_symlink_under` | **tested**; #460 closed on dir_fd platforms, fallback caveat below | `PathContainmentProperties` (120 escapes), `HotPathCutTests` (`test_write_field_bytes_pins_dir_fd_across_symlink_swap`, `test_leader_key_create_pins_dir_fd_across_symlink_swap`, `test_write_synced_pins_dir_fd_across_symlink_swap`, `test_wal_blob_write_pins_dir_fd_across_symlink_swap`, `test_wal_hardlink_pins_dir_fd_across_symlink_swap`) |
| 6 | Supported secrets never survive redaction; redaction is idempotent | `of.redact` regex set | **tested**; 3 counterexamples fixed | `RedactionProperties` (800 cases), `test_redaction` |
| 7 | A secret flag's value never reaches an argv preview | `ArgvRedact.apply` | **proven** for the flag forms the parser emits | `RedactionProperties` (500 cases) |
| 8 | Owns-path normalization is idempotent and overlap is exactly segment-prefix, casefolded on case-insensitive hosts (#459) | `posix_owns_path`, `case_insensitive_host`, `owns_paths_overlap`, `require_owns_paths`, `ScopeWrite._within` | **tested** (2,000 generated pairs) | `OwnsPathProperties`, `CaseFoldOwnsPathCollision`, `CaseFoldCollectMatching` |
| 9 | Only the next official phase is accepted; no target at or before the current phase | `phase_transition_errors` | **proven** by exhaustive model (1,500 combos) | `PhaseMachineProperties` |
| 10 | The close checklist is exactly the conjunction of its five blockers | `CloseChecklist.document` | **proven** by exhaustion (32 boolean combos) | `CloseGateProperties` |
| 11 | `next` is READY exactly when no blocker remains | `CloseChecklist.next_line` | **proven** by exhaustion (128 combos) | `CloseGateProperties` |
| 12 | The bisect hunk shift equals the linear reference | `_apply_hunks` | **proven** by differential property (2,000 cases) | `RepoMetricsProperties` |
| 13 | The same disk state yields the same `next` under TZ/locale/harness/copy skew | `resume` reconstruction; reference model in the fuzzer | **tested** (seeds 11, 2026, 90210 + 7, 13, 42, 99) | `test_field_model` |
| 14 | Integration is content-addressed; spawn-owned keys are omitted and any reduction-affecting input changes the hash | `integration_input_digest` | **tested** (300 generated + order permutation) | `IntegrationDigestProperties`, `test_wave_integrity`, `test_replay_policy` |
| 15 | Escalate-up sets `spawn_blocked` until a later ORDER revision | `regime` set/clear + `spawn_is_blocked` | **proven** by state flag | `test_kernel_regime` |
| 16 | Packets bind id, content hash, ORDER rev, wave, child, role, canonical path | `Packet` validation | **tested** | `test_kernel_pack`, `test_wave_integrity` |
| 17 | SPEC is truth; close needs contrast RESOLVED, empty residual, CLOSE.json in one generation | `ContrastReport`, `CloseProof`, `CloseChecklist` | **tested** | `test_close_proof`, `test_review_witness`, `ReviewWitnessProperties`, #455 |
| 18 | Mission checklist is separate from phase checklist | `done_when_closed` phase scoping | **tested** | `test_done_when_evidence` |
| 19 | One phase at a time; roles obey their contracts; children do not write product paths they do not own | prose + packet | **protocol** (kernel cannot see the child's writes) | `references/principles.md` |
| 20 | The harness does not judge; ORDER moves slowly; better-not-first | prose | **protocol** | `SKILL.md`, `PRINCIPLES.md` |

## Proofs and counterexamples

### 1–2. WAL chain (induction)

Base: `init` publishes generation 1 with `seq=1` and no parent. Step: every
commit reads the intact CURRENT, builds `seq+1`, records
`parent=CURRENT.generation`, hashes the parent manifest bytes into
`parent_manifest_sha256`, signs the canonical manifest body with
HMAC-SHA256 under the leader key, and only then flips CURRENT. By induction
every head is reachable from generation 1 through intact parents, and any
mutation of a signed field changes the HMAC input. A listed file is covered
by its SHA-256; a manifest byte is covered by the HMAC. The test samples six
random single-bit flips across `MANIFEST.json` and every listed file, and
asserts the next write refuses and `CURRENT.seq` does not move.

### 1–2 addendum: WAL blob reuse (0.10.0, tested; honest limits)

The 0.10.0 WAL still stages one complete generation, writes a MANIFEST over every listed file's SHA-256, signs it, and flips CURRENT. Only the physical copy step changes: an unchanged parent blob (same relative path and equal parent-manifest digest) is hardlinked with `os.link` after `_link_reused_blob` rejects symlink components/non-regular files (`lstat`) and re-hashes the source against the digest; any `OSError` falls back to write + fsync. `tests/test_wal_incremental.py::WalIncremental` checks shared inodes for unchanged blobs, fresh inodes for changed/new blobs, recovery/materialize over hardlinked bytes, survival when the parent generation or an old generation is removed, and the `EXDEV` copy fallback. Laws 1–2 are unchanged because manifest content digests and the HMAC still cover the committed bytes.

Honest limits: the link shares an inode, so a same-OS-user process with write permission under `wal/<generation>/` could change parent and child bytes through that link (the kernel never writes generation blobs in place; tamper evidence and the C-155 same-user caveat still apply). Links work only inside one filesystem; cross-device/permission errors take the write + fsync fallback. This is byte reuse for unchanged blobs, not compression or content-defined dedup, and it is not a security boundary. Measured with `scripts/bench_of.py`: baseline mean 19,266.7 B written/commit (0 linked) → after mean 4,225.7 B written/commit, 15,041 B reused/commit, 44 linked file entries over 7 commits; steady checkpoint ~426 B written / ~26,857 B reused (`docs/plans/quality-100x/`).

### 3. One writer (construction)

`_dispatch` wraps every mutating invocation in `MUTATING_COMMANDS` with
`field_lock(root, command)`. Read-only `of spec` is a view read: it skips the
writer lock and child-forge refusal and binds the shared verified view.
`spawn`, `handoff`, `learn`, and `worktree` are outside the wrapper by design
and commit their own snapshot paths. The lock is one `flock`/`msvcrt` file
under `.orderfield/`. This proves serialization of kernel mutations, not of
direct filesystem writes by a child — that is law 19 and stays protocol.

### 3 addendum: command-scoped read cache (1.13.2, tested)

The 1.13.2 read cache lasts one command invocation. Every command still
verifies CURRENT and MANIFEST. Verified blob hashes remain keyed by stat
signature; writes clear mutable entries. Read-only `of spec` writes nothing.
Proof: `tests/test_field_wal.py`; `tests/test_hotpath_cuts.py`;
`tests/test_properties.py`; `tests/test_kernel_cli.py`.

### 4. Child forge (universal)

Every mutating command calls `refuse_child_forge`, which refuses when
`spawned_child_id()` is non-None or `OF_HANDOFF_CHILD` is non-empty. The
property enumerates all 14 mutating commands for both identities. `pack` and
`unpack` additionally call `ChildForge.refuse`. The proof is by universal
quantification over the finite command set, not by sampling.

### 5. Containment (dir_fd construction + fallback caveat)

On POSIX with `dir_fd` support (macOS/Linux), writes under `.orderfield/`
(`write_field_bytes`, `append_field_text`, `dump_bytes`) traverse from `base`
with `_open_verified_parent`: `base` and every intermediate component are
opened through `dir_fd` with `O_DIRECTORY|O_NOFOLLOW`, missing intermediates
are created through the open descriptor, and the leaf is checked with
`lstat(dir_fd=...)`. Temp creation and `os.replace(..., src_dir_fd=,
dst_dir_fd=)` stay inside the pinned directory inode. A symlink swap after
the check either dies on `O_NOFOLLOW` or is replaced by rename inside the
pinned inode; it cannot redirect bytes outside. `tests/test_hotpath_cuts.py`
injects a symlink swap between the parent open and the leaf write and
asserts no bytes land outside. `PathContainmentProperties` still drives 120
cases across `..`, absolute, symlink-parent, and symlink-leaf.

Fallback platforms without `dir_fd` keep `verify_no_symlink_under(base,
target)` + `mkstemp`/`os.replace`: containment is checked per component, but
the check and write remain separate syscalls. That residual window is
limited to those platforms and documented as fallback, not claimed proven.

### 6–7. Redaction (specification + counterexamples)

Three real leaks were found before the fix:

```
Authorization: Basic dXNlcjpwYXNzd29yZA==   ->  the base64 survived
AWS_SECRET_ACCESS_KEY=wJalr...              ->  the key survived
mysql://root:hunter2@localhost/db           ->  the password survived
```

Root cause: the assignment rule only matched keys ending in
`api_key|token|secret|password|authorization`; the bearer rule only knew
`Bearer`; and the e-mail rule needs a TLD, so a `localhost` connection URL
was invisible. Fix: a Basic/Digest/NTLM scheme rule, a provider-assignment
rule, and a URL-userinfo rule, each idempotent. The property generates
supported secret shapes and asserts the credential never survives and
`redact_text(redact_text(x)) == redact_text(x)`. This is a closure property
over the generator, not a proof over all strings; the regex set is the
trusted specification.

### 8. Owns-path algebra (definition)

`owns_paths_overlap(a,b)` is true exactly when the normalized paths are equal
or one is a segment-prefix of the other. On case-insensitive hosts (Darwin /
Windows) both sides are casefolded before that comparison, so `Src/a.py` and
`src/a.py` collide (#459); elsewhere the lexical comparison stays
case-sensitive. The property checks idempotence, symmetry, reflexivity, and
equality with that definition over 2,000 generated pairs. Empty owns sets own
nothing.

### 9. Phase machine (exhaustive model)

`phase_transition_errors` computes `expected = PHASES[index(current)+1]` and
rejects any other target. It then requires the current phase closed, no
flying children, and a covering wave report with regime `phase` (or an empty
wave). The model enumerates current x target x closed x flying x report
regime x coverage x packets x deliver-gap; the law `accepted => target is
expected and every gate held` holds in the full 2,400-combination product and
in the separate final-phase sweep. `--force` is the audited override and is
outside this model.

### 10–11. Close gate (exhaustion)

`CloseChecklist.document` sets
`ok = contrast_ok and residual_empty and not blocked and not gaps and not
undecided`, and `next_line` returns READY exactly when contrast is resolved,
residual is empty, no input is lost, no done_when gap remains, and no review
witness is stale. Both are checked over every boolean combination, so a new
blocker added to the document but not to `ok` (or vice versa) fails.

### 12. Rewrite counter (differential)

The optimized `_apply_hunks` folds equal hunk boundaries into a prefix sum
and locates each surviving line with `bisect_left`; the reference keeps the
old per-line scan. The property generates random source maps and hunk lists
and asserts identical `(rewritten, added, mapped)` triples. This is the proof
that the 1.46x optimization is behavior-preserving.

### 13. Determinism (adversarial walks)

The existing fuzzer models leader ops and checks after every step that
`resume --json` changes no byte, that `(action, reason_code, targets,
inputs_digest)` is stable under TZ/locale/harness and metadata-free copies,
that ORDER.rev never decreases, and that following `next` progresses. Four
extra seeds at 120 steps each passed. This is evidence, not a proof over all
inputs.

## Bug classes that now have a property

The example suite still pins the individual issue. This table is the
generalization: the law a future regression must break.

| Bug class (closed issues) | Property |
|---|---|
| False-green close: verified contract or residual gating (#383, #414, #378, #356, #388, #455) | `CloseGateProperties` |
| Residual/replay identity: spawn-owned keys, packet order, changed input (#361, #372, #371, #274) | `IntegrationDigestProperties` |
| WAL tamper and rollback (#424, #455) | `WalChainProperties` |
| Path/owns false claims: prose slashes, cited plans, case (#364, #375, #354, #353) | `OwnsPathProperties`, `PathContainmentProperties` |
| Child forge and argv secrecy (#290, #294, #328) | `ChildForgeProperties`, `RedactionProperties` |
| Phase skip/backward and closure proof | `PhaseMachineProperties` |
| Secret/PII leaks in logs (security audits) | `RedactionProperties` |
| Nondeterministic resume (#450) | `test_field_model` seeded walks (7 seeds) |

## Closed counterexamples

### C4. Case-folded path collision (macOS/Windows) — closed (#459)

On a case-insensitive host, `Src/a.py` and `src/a.py` are the same file.
`owns_paths_overlap` folds both normalized spellings with `casefold()` when
`case_insensitive_host()` is true (Darwin / Windows), fail-closed; Linux keeps
the lexical comparison. `same_wave_owns_path_conflict`, cross-field/prior-wave
conflicts and `OwnsPathCoverage` reuse that overlap predicate, so a case-folded
collision is refused on `of pack` (test: `CaseFoldOwnsPathCollision`). 0.11.1
also folds `require_owns_paths` dedupe and `ScopeWrite._within` / collect
matching (`CaseFoldCollectMatching`), so an owned spelling accepts the same
path regardless of case on those hosts. The tradeoff is accepted per issue
#459: a case-sensitive APFS volume may over-refuse rather than silently sharing
a path.

### C5. Check/write TOCTOU under a child-writable `.orderfield/` — closed (#460)

See law 5. The original check-then-write window (per-component lstat check,
then a later `mkstemp` + `os.replace` by path) is closed on POSIX by
`_open_verified_parent` + `_write_atomic_dirfd` in `scripts/of/fs.py`: the
write uses a pinned parent descriptor with `O_NOFOLLOW` and dir_fd-relative
temp/rename, so swapping a checked directory for a symlink cannot redirect
the write outside. The regression test injects that swap and checks the
outside canary is untouched. 0.11.1 extends the same pinned-parent traversal to
exclusive leader-key create (`create_private_nofollow`), `_write_synced`
(`CURRENT` / `MANIFEST` / `MATERIALIZED`), WAL generation blobs
(`_write_generation_blob`), and hardlink reuse; each race test swaps a checked
directory for a symlink and asserts the outside canary is untouched. Platforms
without `dir_fd` keep the documented check-only fallback (not claimed proven).

## Deletion ledger (the 50% question)

Mechanical inventory at the audited tip:

| Axis | Measured |
|---|---|
| Production Python | 45,373 lines across `scripts/` |
| Test Python | 51,079 lines across 83 modules |
| Functions/classes with zero callers | 0 (`check_dead_defs.py`) |
| Duplicate whole function bodies (>= 6 statements) | 1 at baseline; 0 after this pass |
| Module constants with <= 1 reference | 1 (a test-local alias) |
| Top-level scripts with no reference | 0 of 14 |
| Comment + docstring share | 4.9% of Python lines |
| Docs (tracked) | ~800 KB |

The only clean removals are not code:

- `.cursor/skills/verify-of/runs/`: 33 committed evidence files, 196 KB.
  This is persisted proof from earlier runs; deleting it needs the owner's
  approval, not a mechanical cut.
- Historical audit notes (`docs/audit/p0-stall-latency.md`,
  `pstack-v0.8.16.md`, role notes): ~60 KB. They are design evidence for
  decisions the code still references.

A 50% cut would have to remove tests, security guards, or the WAL/close
contract. That contradicts the hard rules and would make the product easier
to break, which is the one outcome this pass is not allowed to trade for a
line count.

## Acceleration ledger (the 100x question)

| Path | Baseline | After | Limit |
|---|---|---|---|
| `of resume` (12 fields, warm) | ~60 ms | unchanged | ~40 ms interpreter + import floor |
| `of help` | ~60 ms | unchanged | same floor |
| `of doctor` | 4.0–5.2 s | ~0.1–0.25 s warm local default | 0.10.0 local-only default skips `gh`/network/repo metrics; `--online` brings back the repo block. Target <0.5 s |
| `of pulse` | repo mtime walk | spawn metadata + scratch only | no `git ls-files` / `repo_newest_mtime`; bounded `--wait` is not a daemon |
| WAL bytes / commit | 19,266.7 B mean (0 linked) | 4,225.7 B mean written + 15,041 B reused | unchanged parent blobs hardlinked after regular/digest check with copy fallback; steady checkpoint 426 B written / 26,857 B reused |
| `rewrite_rate` (90 days) | 0.79 s | 0.54 s (1.46x) | git log parse + 132k lines |
| Fast smoke tier | full suite only | `scripts/run_tests.py --fast` 55 tests / ~3.1 s | 8-module smoke gate, not a replacement for the full suite |
| Full test suite wall | 572 s (contended) | 360.7 s, green (0.9.20 line) | 84 modules, 1,880 subprocess-heavy tests |

A 100x latency gain at the CLI would need a persistent daemon (not this
product), deletion of the suite, or removal of the WAL/close guarantees. The
honest optimizations are the algorithmic one (`_apply_hunks` is
`O(lines log hunks)` instead of `O(lines × hunks)`, proven identical by the
differential property), removing the repo walk/network from the default hot
paths, and reusing unchanged WAL blobs with hardlinks (with the honest
inode-sharing limit above).

## Rerun

```sh
python3 -m unittest tests.test_properties -v
OF_FUZZ_SEED=7 OF_FUZZ_STEPS=120 python3 -m unittest tests.test_field_model.FieldModelFuzz
python3 scripts/check_dead_defs.py
python3 scripts/run_tests.py --top 25
```
