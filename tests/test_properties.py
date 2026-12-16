#!/usr/bin/env python3
"""Property tests for the kernel's enforceable invariants (stdlib only).

Every test here states a general law, generates inputs with a fixed seed, and
either proves the law by exhaustive enumeration over a small model or reports
the first counterexample with the seed needed to reproduce it. These are the
laws the example-based suite cannot state:

  INV-1  redaction closure: a supported secret never survives redaction, and
         redaction is idempotent.
  INV-2  argv closure: a secret flag's value never reaches an argv preview.
  INV-3  path algebra: normalization is idempotent, overlap is symmetric, and
         overlap is exactly the segment-prefix relation.
  INV-4  phase machine: the only accepted transition is the next official
         phase; no target at or before the current phase is ever accepted.
  INV-5  close gate: the checklist's `ok` is exactly the conjunction of its
         five blockers, and `next` is READY exactly when that conjunction holds.
  INV-6  child forge: every mutating command refuses a spawned child identity.
  INV-7  path containment: a write target outside the field base, or through a
         symlink component, is refused and leaves the outside bytes untouched.
  INV-8  WAL chain: each commit increments seq by one, names the previous
         generation as parent, hashes that parent's manifest, verifies its
         HMAC, and leaves committed generation bytes unchanged.
  INV-9  WAL tamper: one flipped byte in the head manifest or any listed head
         file refuses the next write and leaves CURRENT.seq unchanged.
  INV-10 integration digest: spawn-owned residual keys are omitted, every
         reduction-affecting input changes the hash, and packet order does not.

The WAL tests drive the shipped CLI; the rest call the kernel surface directly.
A failure prints `seed=<n> case=<repr>` so the counterexample is deterministic.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import os
import random
import shutil
import string
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import of.field as field  # noqa: E402
import of.pack as pack  # noqa: E402
import of.regime as regime  # noqa: E402
import of.wal as wal  # noqa: E402
from of.redact import ArgvRedact, redact_text  # noqa: E402

SEED = int(os.environ.get("OF_FUZZ_SEED", "0x0F1E1D"), 0)
OF_PY = SCRIPTS / "of.py"


def seed_text(seed: int) -> str:
    return f"seed={seed} (OF_FUZZ_SEED={seed})"


def letters(rng: random.Random, n: int) -> str:
    return "".join(rng.choice(string.ascii_letters + string.digits) for _ in range(n))


class PropertyCase(unittest.TestCase):
    """Minimal property runner: fixed seed, first counterexample, shrink."""

    def check(self, gen, prop, label: str, cases: int = 300) -> None:
        rng = random.Random(SEED)
        for _ in range(cases):
            value = gen(rng)
            try:
                ok, detail = prop(value)
            except Exception as exc:  # noqa: BLE001 — a raised law is a failure
                self.fail(f"{label}: {seed_text(SEED)} case={value!r} raised {exc!r}")
            if not ok:
                self.fail(f"{label}: {seed_text(SEED)} case={value!r} detail={detail!r}")

    def check_exhaustive(self, values, prop, label: str) -> None:
        for value in values:
            ok, detail = prop(value)
            if not ok:
                self.fail(f"{label}: case={value!r} detail={detail!r}")


# ---------------------------------------------------------------- INV-1/2
_SECRET_BUILDERS = (
    lambda r: "sk-" + letters(r, 40),
    lambda r: "sk-proj-" + letters(r, 40),
    lambda r: "sk-ant-" + letters(r, 40),
    lambda r: "ghp_" + letters(r, 36),
    lambda r: "github_pat_" + letters(r, 36),
    lambda r: "AKIA" + "".join(r.choice(string.ascii_uppercase + string.digits) for _ in range(16)),
    lambda r: "hf_" + letters(r, 30),
    lambda r: "glpat-" + letters(r, 24),
    lambda r: "xai-" + letters(r, 30),
    lambda r: "xoxb-" + letters(r, 20),
    lambda r: "AIza" + letters(r, 35),
    lambda r: "eyJ" + letters(r, 20) + ".eyJ" + letters(r, 20) + "." + letters(r, 20),
    lambda r: f"user{letters(r, 6)}@example.com",
    lambda r: "+1%09d" % r.randrange(2000000000, 9999999999),
    lambda r: "token=" + letters(r, 24),
    lambda r: "password: " + letters(r, 24),
    lambda r: "Bearer " + letters(r, 32),
    lambda r: "Authorization: Basic " + letters(r, 32),
    lambda r: "Proxy-Authorization: Basic " + letters(r, 32),
    lambda r: "AWS_SECRET_ACCESS_KEY=" + letters(r, 40),
    lambda r: "client_secret: " + letters(r, 32),
    lambda r: "mysql://root:" + letters(r, 20) + "@localhost/db",
    lambda r: "postgres://user:" + letters(r, 20) + "@host/db",
    lambda r: "-----BEGIN RSA PRIVATE KEY-----\n" + letters(r, 48) + "\n-----END RSA PRIVATE KEY-----",
)


class RedactionProperties(PropertyCase):
    def secret(self, rng: random.Random) -> str:
        return _SECRET_BUILDERS[rng.randrange(len(_SECRET_BUILDERS))](rng)

    def test_supported_secret_never_survives_and_redaction_is_idempotent(self) -> None:
        def prop(secret: str):
            out = redact_text(secret)
            token = secret.split("=", 1)[-1].split(": ", 1)[-1].strip()
            if "Basic " in token or token.startswith("Bearer "):
                token = token.split()[-1]
            if "://" in secret and "@" in secret:
                token = secret.split("@", 1)[0].rsplit(":", 1)[-1]
            leaked = bool(token) and token in out
            return (not leaked and redact_text(out) == out, {"out": out, "token": token})

        self.check(self.secret, prop, "redaction closure", cases=800)

    def test_benign_identifiers_survive(self) -> None:
        benign = (
            "sk-learn-pipeline",
            "wave/sk-runner-abcdefgh",
            "git@github.com:org/repo.git",
            "hf_hub",
            "api_key_name",
            "https://example.com/a/b",
        )
        for text in benign:
            self.assertEqual(redact_text(text), text)

    def test_secret_flag_value_never_reaches_argv_preview(self) -> None:
        flags = sorted(field.SECRET_FLAG_NAMES)

        def gen(rng: random.Random):
            flag = rng.choice(flags)
            secret = letters(rng, rng.randrange(12, 40))
            form = rng.choice(("space", "equals"))
            return flag, secret, form

        def prop(case):
            flag, secret, form = case
            argv = (
                ["of", "spawn", flag, secret, "--ok"]
                if form == "space"
                else ["of", "spawn", f"{flag}={secret}", "--ok"]
            )
            out = ArgvRedact.preview(argv)
            return (secret not in out, out)

        self.check(gen, prop, "argv secret closure", cases=500)

    def test_approval_flag_never_reaches_argv_preview(self) -> None:
        flags = sorted(field.APPROVAL_FLAG_NAMES)

        def prop(flag: str):
            out = ArgvRedact.apply(["of", "spawn", flag])
            return (field.APPROVAL_REDACTED in out and flag not in out, out)

        self.check_exhaustive(flags, prop, "argv approval closure")


# ---------------------------------------------------------------- INV-3
class OwnsPathProperties(PropertyCase):
    SEGMENTS = ("a", "b", "a/b", "./a/b", "a//b", "/a/b", "a/../b", "a/b/", "", ".", "..", "A/B", "a/b/c")

    def test_normalization_is_idempotent_and_overlap_is_exact(self) -> None:
        def gen(rng: random.Random):
            return rng.choice(self.SEGMENTS), rng.choice(self.SEGMENTS)

        def prop(case):
            left, right = case
            norm = pack.posix_owns_path(left)
            right_norm = pack.posix_owns_path(right)
            idempotent = pack.posix_owns_path(norm) == norm
            symmetric = pack.owns_paths_overlap(left, right) == pack.owns_paths_overlap(right, left)
            if not norm or not right_norm:
                expected = False  # an empty owns set owns nothing
            else:
                a, b = norm, right_norm
                if pack.case_insensitive_host():
                    a, b = a.casefold(), b.casefold()
                expected = (
                    a == b
                    or a.startswith(b + "/")
                    or b.startswith(a + "/")
                )
            return (idempotent and symmetric and pack.owns_paths_overlap(left, right) == expected,
                    {"norm": norm, "expected": expected})

        self.check(gen, prop, "path algebra", cases=2000)

        self.assertTrue(pack.owns_paths_overlap("a", "a/b"))
        self.assertFalse(pack.owns_paths_overlap("a/b", "a/bc"))
        self.assertFalse(pack.owns_paths_overlap("a/b", "a/c"))
        with mock.patch.object(pack, "case_insensitive_host", return_value=True):
            self.assertTrue(pack.owns_paths_overlap("Src/a.py", "src/a.py"))
            self.assertTrue(pack.owns_paths_overlap("Src", "src/file.py"))
        with mock.patch.object(pack, "case_insensitive_host", return_value=False):
            self.assertFalse(pack.owns_paths_overlap("Src/a.py", "src/a.py"))

    def test_conflict_detection_is_exactly_pairwise_overlap(self) -> None:
        paths = ("a", "a/b", "a/bc", "src/x.py", "src/y.py", "docs/z.md", "")

        def gen(rng: random.Random):
            packets = [
                {"child_id": f"c{i}", "owns_paths": list(rng.sample(paths, rng.randrange(0, 3)))}
                for i in range(rng.randrange(0, 4))
            ]
            child = rng.choice(("c0", "c1", "c9"))
            mine = list(rng.sample(paths, rng.randrange(0, 3)))
            return packets, child, mine

        def prop(case):
            packets, child, mine = case
            expected = any(
                pack.owns_paths_overlap(mine_path, theirs)
                for packet in packets
                if str(packet.get("child_id")) != child
                for theirs in pack.packet_owns_paths(packet)
                for mine_path in mine
            )
            got = pack.same_wave_owns_path_conflict(packets, child, mine)
            return ((got is not None) == expected, {"got": got, "expected": expected})

        self.check(gen, prop, "owns conflict detection", cases=1000)


# ---------------------------------------------------------------- INV-4
class PhaseMachineProperties(PropertyCase):
    def test_only_the_next_official_phase_is_accepted(self) -> None:
        cases = itertools.product(
            regime.PHASES,
            regime.PHASES,
            (True, False),
            (True, False),
            (None, "phase", "other"),
            (True, False),
            (0, 1),
            ("", "deliver-gap"),
        )

        def prop(case):
            current, target, done, flying, report_regime, covers, packets, deliver_gap = case
            report = None if report_regime is None else {"regime": report_regime, "wave": 1}
            order = {"phase": current}
            state = {"wave": 1}
            with mock.patch.object(regime, "done_when_closed", return_value=done), \
                 mock.patch.object(regime, "in_flight_children", return_value=[{"child_id": "c"}] if flying else []), \
                 mock.patch.object(regime, "current_wave_report", return_value=report), \
                 mock.patch.object(regime, "packed_children", return_value=[{}] * packets), \
                 mock.patch.object(regime, "wave_report_covers_packets", return_value=covers), \
                 mock.patch.object(regime, "phase_deliver_errors", return_value=[deliver_gap] if deliver_gap else []):
                errors = regime.phase_transition_errors(Path("/nonexistent"), order, state, target)
            expected_next = regime.PHASES[regime.PHASES.index(current) + 1] if current != regime.PHASES[-1] else None
            is_next = target == expected_next
            deliver_gate = bool(deliver_gap) and target == "deliver"
            if report is None:
                wave_gate = packets == 0
            else:
                wave_gate = covers and report_regime == "phase"
            gated = done and not flying and wave_gate and not deliver_gate
            # Law: accepted implies the target is the legal next phase and every
            # gate held. Refused is always allowed (fail-closed).
            bad = not errors and not (is_next and gated)
            # Law: a target at or before the current phase is never accepted.
            backward = regime.PHASES.index(target) <= regime.PHASES.index(current) and not errors
            return (not bad and not backward, {"errors": errors, "is_next": is_next, "gated": gated})

        self.check_exhaustive(cases, prop, "phase machine")

    def test_final_phase_accepts_no_target(self) -> None:
        current = regime.PHASES[-1]
        for target in regime.PHASES:
            errors = regime.phase_transition_errors(
                Path("/nonexistent"),
                {"phase": current},
                {"wave": 1},
                target,
            )
            self.assertTrue(errors, f"{current} -> {target} must refuse")


# ---------------------------------------------------------------- INV-5
class CloseGateProperties(PropertyCase):
    GATE_KEYS = ("contrast_ok", "residual_empty", "lost_clear", "gaps_clear", "review_decided")

    def test_checklist_ok_is_the_conjunction_of_its_blockers(self) -> None:
        # The checklist lives in of.cli.spec_cmd; import it lazily so this
        # module still imports when the CLI package is unavailable.
        from of.cli import spec_cmd

        cases = itertools.product((True, False), repeat=len(self.GATE_KEYS))

        def prop(values):
            contrast_ok, residual_empty, lost_clear, gaps_clear, review_decided = values
            contrast = {"gate": "RESOLVED" if contrast_ok else "OPEN", "ok": contrast_ok}
            review = {"ok": review_decided}
            with mock.patch.object(spec_cmd.ContrastReport, "document", return_value=contrast), \
                 mock.patch.object(spec_cmd.ContrastReport, "open", return_value=not contrast_ok), \
                 mock.patch.object(spec_cmd.CloseChecklist, "flying", return_value=[] if residual_empty else [{"child_id": "c"}]), \
                 mock.patch.object(spec_cmd.CloseChecklist, "_lost_inputs", return_value=([], [] if lost_clear else ["r:path"])), \
                 mock.patch.object(spec_cmd.DoneWhenEvidence, "gaps", return_value=[] if gaps_clear else ["D1"]), \
                 mock.patch.object(spec_cmd.ReviewWitness, "document", return_value=review), \
                 mock.patch.object(spec_cmd.ReviewWitness, "undecided", return_value=[] if review_decided else ["reviewer"]), \
                 mock.patch.object(spec_cmd.EvaluatorPacket, "document", return_value={}), \
                 mock.patch.object(spec_cmd.WaveRoster, "live_wave", return_value=1), \
                 mock.patch.object(spec_cmd.WaveRoster, "numbers", return_value=[1]):
                doc = spec_cmd.CloseChecklist.document(Path("/nonexistent"), {"phase": "deliver"}, {"wave": 1})
            expected = contrast_ok and residual_empty and lost_clear and gaps_clear and review_decided
            return (doc["ok"] is expected, {"ok": doc["ok"], "expected": expected, "doc": doc})

        self.check_exhaustive(cases, prop, "close gate conjunction")

    def test_next_is_ready_exactly_when_no_blocker_remains(self) -> None:
        from of.cli import spec_cmd

        cases = itertools.product(
            (True, False),
            (True, False),
            (0, 1),
            ("", "of contrast"),
            ([], ["input"]),
            ([], ["D1"]),
            ([], ["reviewer"]),
        )

        def prop(case):
            contrast_ok, residual_empty, live, contrast_next, lost, gaps, stale = case
            out = spec_cmd.CloseChecklist.next_line(
                contrast_ok=contrast_ok,
                residual_empty=residual_empty,
                live=live,
                contrast_next=contrast_next,
                lost=lost,
                gaps=gaps,
                review_stale=stale,
            )
            ready = contrast_ok and residual_empty and not lost and not gaps and not stale
            return ((out == spec_cmd.CloseChecklist.NEXT_READY) is ready, {"out": out, "ready": ready})

        self.check_exhaustive(cases, prop, "close next readiness")


# ---------------------------------------------------------------- INV-6
class ChildForgeProperties(unittest.TestCase):
    def test_every_mutating_command_refuses_a_child_identity(self) -> None:
        import contextlib
        import io

        for command in sorted(field.MUTATING_COMMANDS):
            with self.subTest(env="OF_CHILD", command=command), \
                 mock.patch.object(field, "spawned_child_id", return_value="child-1"):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as raised:
                        field.refuse_child_forge(f"of {command}")
                self.assertEqual(raised.exception.code, 1)
                self.assertIn("child-forge", stderr.getvalue())
            with self.subTest(env="OF_HANDOFF_CHILD", command=command), \
                 mock.patch.object(field, "spawned_child_id", return_value=None), \
                 mock.patch.dict(os.environ, {"OF_HANDOFF_CHILD": "child-1"}, clear=False):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as raised:
                        field.refuse_child_forge(f"of {command}")
                self.assertEqual(raised.exception.code, 1)
                self.assertIn("child-forge", stderr.getvalue())


# ---------------------------------------------------------------- INV-7
class PathContainmentProperties(PropertyCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-prop-path-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.base = self.tmp / "field"
        self.base.mkdir()
        self.outside = self.tmp / "outside"
        self.outside.mkdir()
        (self.outside / "keep.txt").write_text("ORIGINAL\n", encoding="utf-8")

    def test_escape_and_symlink_targets_are_refused_without_writing_outside(self) -> None:
        def gen(rng: random.Random):
            kind = rng.choice(("dotdot", "absolute", "symlink-parent", "symlink-leaf"))
            name = "keep.txt" if rng.random() < 0.5 else f"f{rng.randrange(5)}.txt"
            return kind, name

        def prop(case):
            import contextlib
            import io

            kind, name = case
            before = (self.outside / "keep.txt").read_bytes()
            link = self.base / f"link{rng_placeholder(case)}"
            if link.exists() or link.is_symlink():
                link.unlink()
            if kind == "dotdot":
                target = self.base / ".." / "outside" / name
            elif kind == "absolute":
                target = self.outside / name
            elif kind == "symlink-parent":
                link.symlink_to(self.outside, target_is_directory=True)
                target = link / name
            else:
                link.symlink_to(self.outside / "keep.txt")
                target = link
            refused = False
            with contextlib.redirect_stderr(io.StringIO()):
                try:
                    field.write_field_bytes(self.base, target, b"OVERWRITTEN\n")
                except SystemExit:
                    refused = True
            after = (self.outside / "keep.txt").read_bytes()
            if kind == "symlink-parent":
                for p in self.outside.iterdir():
                    if p.name != "keep.txt":
                        p.unlink()
            if link.is_symlink():
                link.unlink()
            return (refused and after == before, {"kind": kind, "target": str(target)})

        def rng_placeholder(case):
            return abs(hash(case)) % 1000000

        self.check(gen, prop, "path containment", cases=120)


# ---------------------------------------------------------------- INV-3b
class RepoMetricsProperties(PropertyCase):
    """The bisect hunk shift is exactly the old per-line hunk scan."""

    @staticmethod
    def _reference(src, hunks, when, limit):
        deleted = set()
        added = rewritten = 0
        for old_start, old_count, _new_start, new_count in hunks:
            added += new_count
            if old_count <= 0:
                continue
            for line in range(old_start, old_start + old_count):
                deleted.add(line)
                origin = src.get(line)
                if origin is not None and when - origin <= limit:
                    rewritten += 1
        mapped = {}
        for line, origin in src.items():
            if line in deleted:
                continue
            shift = 0
            for old_start, old_count, _new_start, new_count in hunks:
                boundary = old_start if old_count == 0 else old_start + old_count - 1
                if line > boundary:
                    shift += new_count - old_count
            mapped[line + shift] = origin
        for _old_start, _old_count, new_start, new_count in hunks:
            for offset in range(new_count):
                mapped[new_start + offset] = when
        return rewritten, added, mapped

    def test_hunk_shift_matches_the_linear_reference(self) -> None:
        from of.repo_metrics import _apply_hunks

        def gen(rng: random.Random):
            src = {
                line: rng.randrange(1, 500)
                for line in range(1, rng.randrange(1, 60))
                if rng.random() < 0.8
            }
            hunks = []
            for _ in range(rng.randrange(0, 6)):
                old_start = rng.randrange(1, 60)
                old_count = rng.randrange(0, 8)
                new_start = rng.randrange(1, 60)
                new_count = rng.randrange(0, 8)
                hunks.append((old_start, old_count, new_start, new_count))
            hunks.sort()
            when = rng.randrange(1, 600)
            limit = rng.choice((0, 7, 14, 3650))
            return src, hunks, when, limit

        def prop(case):
            src, hunks, when, limit = case
            got = _apply_hunks(src, hunks, when, limit)
            want = self._reference(src, hunks, when, limit)
            return (got == want, {"got": got, "want": want})

        self.check(gen, prop, "hunk shift", cases=2000)


# ---------------------------------------------------------------- INV-17b
class ReviewWitnessProperties(PropertyCase):
    """#455 F1: only ``noted`` and a cited ``dismissed`` are terminal."""

    def test_state_is_terminal_only_for_noted_or_a_cited_dismissal(self) -> None:
        from of.cli.spec_cmd import ReviewWitness

        def gen(rng: random.Random):
            bucket = rng.choice(("open", "noted", "dismissed", "act", "consider", "?"))
            cited = rng.choice((True, False))
            evidence = "src/app.py:10" if cited else "LGTM"
            return bucket, evidence, cited

        def prop(case):
            bucket, evidence, cited = case
            state = ReviewWitness.state(bucket, evidence)
            terminal = state in ("noted", "dismissed")
            expected = bucket == "noted" or (bucket == "dismissed" and cited)
            return (terminal is expected, {"state": state, "expected": expected})

        self.check(gen, prop, "review witness terminality", cases=300)

    def test_free_prose_is_not_a_cite(self) -> None:
        from of.cli.spec_cmd import ReviewWitness

        words = ("looks", "fine", "to", "me", "no", "issues", "found", "thanks")

        def gen(rng: random.Random):
            prose = " ".join(rng.choice(words) for _ in range(rng.randrange(1, 8)))
            return prose

        def prop(prose):
            return (not ReviewWitness.cited(prose), {"prose": prose})

        self.check(gen, prop, "prose is not a cite", cases=200)
        for evidence in ("src/app.py:10", "test_kernel_pack", "a" * 40, "a" * 64):
            self.assertTrue(ReviewWitness.cited(evidence), evidence)


# ---------------------------------------------------------------- INV-14
class IntegrationDigestProperties(PropertyCase):
    """#168: spawn-owned residual keys are not reduction-affecting."""

    ROOT = Path("/nonexistent")

    def digest(self, packets, residuals, **overrides):
        from of.regime import integration_input_digest
        args = dict(
            wave=1,
            packets=packets,
            partial=False,
            apply=False,
            order={"done_when": []},
            packet_hashes={str(p["child_id"]): "h-" + str(p["child_id"]) for p in packets},
            residuals_override=residuals,
        )
        args.update(overrides)
        return integration_input_digest(self.ROOT, **args)

    def test_spawn_owned_keys_never_change_the_digest(self) -> None:
        def gen(rng: random.Random):
            packet = {"child_id": f"c{rng.randrange(3)}"}
            residual = {
                "status": rng.choice(("done", "blocked", "threshold")),
                "summary": letters(rng, 12),
            }
            extra = {}
            if rng.random() < 0.7:
                extra["session_id"] = letters(rng, 12)
            if rng.random() < 0.7:
                extra["denied_actions"] = [letters(rng, 6)]
            return packet, residual, extra

        def prop(case):
            packet, residual, extra = case
            base = self.digest([packet], {packet["child_id"]: dict(residual)})
            with_extra = self.digest(
                [packet], {packet["child_id"]: {**residual, **extra}}
            )
            return (base == with_extra, {"base": base, "with_extra": with_extra})

        self.check(gen, prop, "integration spawn-owned keys", cases=300)

    def test_affecting_inputs_change_the_digest(self) -> None:
        base_packet = {"child_id": "a"}
        base = self.digest(
            [base_packet], {"a": {"status": "done"}}, packet_hashes={"a": "h"}
        )
        variants = {
            "wave": {"wave": 2},
            "partial": {"partial": True},
            "apply": {"apply": True},
            "packet-hash": {"packet_hashes": {"a": "other"}},
            "residual": {"residuals_override": {"a": {"status": "blocked"}}},
        }
        for name, override in variants.items():
            with self.subTest(name):
                args = {
                    "packet_hashes": {"a": "h"},
                    "residuals_override": {"a": {"status": "done"}},
                }
                args.update(override)
                changed = self.digest(
                    [base_packet], args.pop("residuals_override"), **args
                )
                self.assertNotEqual(base, changed, name)

    def test_packet_order_does_not_change_the_digest(self) -> None:
        packets = [{"child_id": "a"}, {"child_id": "b"}, {"child_id": "c"}]
        residuals = {cid: {"status": "done"} for cid in ("a", "b", "c")}
        first = self.digest(packets, residuals)
        rng = random.Random(SEED)
        for _ in range(30):
            shuffled = list(packets)
            rng.shuffle(shuffled)
            self.assertEqual(self.digest(shuffled, residuals), first)


# ---------------------------------------------------------------- INV-8/9
class WalChainProperties(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-prop-wal-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / ".orderfield"

    def run_of(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = {
            **os.environ,
            "OF_NO_UPDATE_CHECK": "1",
            "OF_LEARNINGS": str(self.tmp / "learnings.json"),
            "OF_NO_GC_AUTO": "1",
        }
        for key in ("OF_CHILD", "OF_HANDOFF_CHILD", "OF_FIELD", "OF_JSON", "OF_WAL_ADOPT_LIVE"):
            env.pop(key, None)
        return subprocess.run(
            [sys.executable, str(OF_PY), *args],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            env=env,
        )

    def ok(self, *args: str) -> subprocess.CompletedProcess[str]:
        result = self.run_of(*args)
        self.assertEqual(result.returncode, 0, f"of {' '.join(args)}: {result.stderr}")
        return result

    def current(self) -> dict:
        return json.loads((self.home / "wal" / "CURRENT.json").read_text(encoding="utf-8"))

    def test_commit_chain_is_causal_and_append_only(self) -> None:
        self.ok("init", "--mission", "m")
        previous = self.current()
        committed: dict[str, bytes] = {}
        for i in range(3):
            self.ok("checkpoint", "--summary", f"s{i}")
            current = self.current()
            generation = str(current["generation"])
            manifest_path = self.home / "wal" / generation / "MANIFEST.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(current["seq"], previous["seq"] + 1)
            self.assertEqual(manifest["seq"], current["seq"])
            self.assertEqual(manifest["parent"], previous["generation"])
            parent_manifest = self.home / "wal" / str(previous["generation"]) / "MANIFEST.json"
            self.assertEqual(
                manifest["parent_manifest_sha256"],
                hashlib.sha256(parent_manifest.read_bytes()).hexdigest(),
            )
            self.assertTrue(wal.LeaderKey.verify_head(self.tmp, current, manifest))
            self.assertEqual(wal.wal_drift(self.tmp), [])
            for name, payload in committed.items():
                path = self.home / "wal" / name / "MANIFEST.json"
                if path.exists():
                    self.assertEqual(path.read_bytes(), payload, "committed generation changed")
            committed[generation] = manifest_path.read_bytes()
            previous = current

    def copy_field(self, name: str) -> Path:
        dest = self.tmp.parent / f"{self.tmp.name}-{name}"
        self.addCleanup(shutil.rmtree, dest, True)
        shutil.copytree(self.tmp, dest, copy_function=shutil.copy)
        return dest

    def test_one_flipped_byte_in_the_head_is_always_refused(self) -> None:
        self.ok("init", "--mission", "m")
        self.ok("checkpoint", "--summary", "a")
        base_current = self.current()
        base_seq = base_current["seq"]
        generation = str(base_current["generation"])
        manifest = json.loads(
            (self.home / "wal" / generation / "MANIFEST.json").read_text(encoding="utf-8")
        )
        targets = ["MANIFEST.json"] + sorted(manifest["files"])
        rng = random.Random(SEED)
        for trial in range(6):
            rel = rng.choice(targets)
            copy = self.copy_field(f"tamper{trial}")
            path = copy / ".orderfield" / "wal" / generation / rel
            raw = bytearray(path.read_bytes())
            offset = rng.randrange(len(raw))
            raw[offset] ^= 1 << rng.randrange(8)
            path.write_bytes(bytes(raw))
            env = {
                **os.environ,
                "OF_NO_UPDATE_CHECK": "1",
                "OF_LEARNINGS": str(copy / "learnings.json"),
                "OF_NO_GC_AUTO": "1",
            }
            result = subprocess.run(
                [sys.executable, str(OF_PY), "checkpoint", "--summary", "after"],
                cwd=str(copy),
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertNotEqual(result.returncode, 0, f"tampered {rel} was published")
            self.assertIn("wal", (result.stderr + result.stdout).lower())
            after = json.loads(
                (copy / ".orderfield" / "wal" / "CURRENT.json").read_text(encoding="utf-8")
            )
            self.assertEqual(after["seq"], base_seq, f"tampered {rel} advanced the chain")


if __name__ == "__main__":
    unittest.main()
