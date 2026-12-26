"""Shared hermetic CLI runner for new tests (not collected: no test_ prefix).

`run_of` drives the shipped `scripts/of.py` with HOME, XDG_CACHE_HOME,
OF_LEARNINGS and TMPDIR pointed into one per-process sandbox, the update
check off, PATH cut to python + git, and every OF_* / harness-detection
variable from the caller's shell stripped, so a test sees only the env it
passes. Older modules keep
their own runners; do not refactor them onto this one.

Under ``scripts/run_tests.py`` (``OF_TEST_INPROCESS=1``) the shipped CLI runs
in-process with cwd/env/stdout/stderr isolated unless the test opts out with
``OF_TEST_REAL_SUBPROCESS=1`` or ``real_subprocess=True``. ``popen_of``,
``spawn`` and short timeout tests stay real subprocesses; 60/120s safety
caps from local helpers run in-process.
"""
from __future__ import annotations

import atexit
import contextlib
import contextvars
import functools
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OF_PY = ROOT / "scripts" / "of.py"
INPROCESS_ENV = "OF_TEST_INPROCESS"
REAL_ENV = "OF_TEST_REAL_SUBPROCESS"
# Local run_of helpers pass 60/120s safety caps to subprocess.run; those are
# not timeout tests and run in-process. Shorter timeouts (signals/watch tests)
# keep the real subprocess.
SAFETY_TIMEOUT_FLOOR = 60.0

# Caller-shell variables that change kernel behavior or harness detection.
_STRIP_PREFIXES = ("OF_", "ORDERFIELD_", "CODEX_", "CURSOR_", "CLAUDE", "OPENCODE", "GROK_", "QWEN_", "ORCA_", "AGY_")
# python + git + the system dirs only: real harness CLIs on the developer's
# PATH (claude, codex, agent, opencode, ...) are never probed or spawned.
_PATH = os.pathsep.join(dict.fromkeys(
    [str(Path(os.path.realpath(sys.executable)).parent)]
    + [str(Path(os.path.realpath(g)).parent) for g in [shutil.which("git")] if g]
    + ["/usr/bin", "/bin"]
))
_SANDBOX: Path | None = None
_LOCK = threading.Lock()
_INPROCESS_LOCK = threading.RLock()
_ENV_LOCK = threading.RLock()
_DEPTH = threading.local()
_SHIM_ATTR = "_of_inprocess_shim"
_ORIGINAL_RUN = getattr(subprocess.run, "_of_original_run", subprocess.run)
_UNSET = object()

REAL_SUBPROCESS_MODULES = frozenset({
    "test_quickstart",
    "test_field_lock_race",
    "test_kernel_verify_argv0",
})
# `spawn` runs a real child whose parent pid/exit is observed by tests.
_REAL_COMMANDS = frozenset({"spawn"})
_KERNEL_ENV_DROP = (
    "OF_CHILD", "OF_HANDOFF_CHILD", "OF_FIELD", "OF_LEADER_KEY", "OF_JSON",
    "OF_DEBUG", "OF_SESSION_ID",
)
_WORKER_CODE = (
    "import gc,os,sys,unittest;"
    "gc.disable();"  # short-lived worker: refcount frees; skip cyclic scans
    "sys.path[:0]=[os.getcwd(),os.path.join(os.getcwd(),'tests')];"
    "import _harness;_harness.install_inprocess_shim();"
    "names=sys.argv[2:] or ['tests.'+sys.argv[1]];"
    "sys.argv=[sys.argv[0],'-v',*names];"
    "unittest.main(module=None)"
)
_DISCOVER_CODE = (
    "import json,os,sys;"
    "sys.path[:0]=[os.getcwd(),os.path.join(os.getcwd(),'tests')];"
    "import _harness;"
    "print('OF_TEST_IDS:'+json.dumps(_harness.list_test_ids(sys.argv[1])))"
)


def uses_real_subprocess(mod: str) -> bool:
    if mod in REAL_SUBPROCESS_MODULES:
        return True
    try:
        text = (ROOT / "tests" / f"{mod}.py").read_text(encoding="utf-8")
    except OSError:
        return False
    return "INPROCESS_OPT_OUT = True" in text


def module_env(mod: str, tmpdir: Path | str | None = None) -> dict[str, str]:
    """Hermetic env for one module subprocess.

    Strips every ambient OF_*/ORDERFIELD_*/harness variable and routes temp
    files, learnings and the spawn registry into a per-module directory so
    parallel modules cannot share locks, caches or child ancestry state.
    """
    with _ENV_LOCK:
        env = {
            k: v for k, v in os.environ.items()
            if not k.startswith(_STRIP_PREFIXES) and not k.startswith("OF_TEST_")
        }
    env["OF_NO_UPDATE_CHECK"] = "1"
    env["OF_NO_GC_AUTO"] = "1"
    if tmpdir is None:
        base = Path(tempfile.gettempdir()) / f"of-test-{os.getpid()}-{mod}"
    else:
        base = Path(tmpdir)
        (base / "tmp").mkdir(parents=True, exist_ok=True)
    env["TMPDIR"] = str(base / "tmp")
    env["OF_LEARNINGS"] = str(base / "learnings.json")
    env["OF_SPAWN_REGISTRY"] = str(base / "spawn-registry.json")
    env["OF_TEST_REAL_SUBPROCESS" if uses_real_subprocess(mod) else "OF_TEST_INPROCESS"] = "1"
    return env


def module_command(mod: str, targets: list[str] | None = None) -> list[str]:
    cmd = [sys.executable, "-c", _WORKER_CODE, mod]
    if targets:
        cmd.extend(targets)
    return cmd


def discover_command(mod: str) -> list[str]:
    return [sys.executable, "-c", _DISCOVER_CODE, mod]


def list_test_ids(mod: str) -> list[str]:
    """Enumerate real unittest ids for one module without running tests."""
    import unittest  # noqa: PLC0415

    name = mod if "." in mod else f"tests.{mod}"
    suite = unittest.defaultTestLoader.loadTestsFromName(name)
    ids: list[str] = []

    def walk(item) -> None:
        if isinstance(item, unittest.TestSuite):
            for child in item:
                walk(child)
        else:
            ids.append(item.id())

    walk(suite)
    return ids

_NOT_INTERCEPTED = object()


def sandbox() -> Path:
    """One HOME/TMPDIR/cache sandbox per test process, removed at exit."""
    global _SANDBOX
    with _LOCK:  # tests may drive several fields from threads
        if _SANDBOX is None:
            box = Path(tempfile.mkdtemp(prefix="of-harness-"))
            for sub in ("home", "cache", "tmp"):
                (box / sub).mkdir()
            atexit.register(shutil.rmtree, box, True)
            _SANDBOX = box
    return _SANDBOX


_STUB_LAUNCHERS = {
    "py": (
        f"#!{sys.executable}\n"
        "import sys\n"
        "from pathlib import Path\n"
        "_p = Path(sys.argv[0])\n"
        "_b = _p.with_name('.' + _p.name + '.body')\n"
        "if _b.exists():\n"
        "    exec(compile(_b.read_text(encoding='utf-8'), str(_b), 'exec'))\n"
    ),
    "sh": (
        "#!/bin/sh\n"
        "_b=\"${0%/*}/.${0##*/}.body\"\n"
        "if [ -f \"$_b\" ]; then . \"$_b\"; fi\n"
    ),
}


def write_stub(path: Path, body: str) -> Path:
    """Install a fake CLI at ``path`` that starts fast on its first run.

    macOS inspects each new executable file on its first start: about 0.5 s
    idle, several seconds under load. That wait used up the short product
    timeouts under test. Here each stub is a link to one launcher per process,
    started once before any deadline, and ``body`` is a plain data file.
    A body with a ``#!/bin/sh`` line runs in sh, any other body in Python.
    """
    kind = "sh" if body.startswith("#!/bin/sh") else "py"
    launcher = sandbox() / f"stub-launcher-{kind}"
    with _LOCK:
        if not launcher.exists():
            fresh = launcher.with_suffix(".new")
            fresh.write_text(_STUB_LAUNCHERS[kind], encoding="utf-8")
            # Read-only: a write through a stub link must fail, not edit it.
            fresh.chmod(0o555)
            fresh.rename(launcher)
            _ORIGINAL_RUN([str(launcher)], check=True, timeout=60)
    path.with_name(f".{path.name}.body").write_text(body, encoding="utf-8")
    path.unlink(missing_ok=True)
    path.symlink_to(launcher)
    return path


def hermetic_env(env: dict[str, str] | None = None) -> dict[str, str]:
    box = sandbox()
    with _ENV_LOCK:
        full = {
            k: v for k, v in os.environ.items()
            if not k.startswith(_STRIP_PREFIXES)
        }
    full.update({
        "PATH": _PATH,
        "HOME": str(box / "home"),
        "XDG_CACHE_HOME": str(box / "cache"),
        "TMPDIR": str(box / "tmp"),
        "OF_LEARNINGS": str(box / "learnings.json"),
        "OF_SPAWN_REGISTRY": str(box / "spawn-registry.json"),
        "OF_NO_UPDATE_CHECK": "1",
        "OF_NO_GC_AUTO": "1",
    })
    full.update(env or {})
    return full


def inprocess_enabled() -> bool:
    with _ENV_LOCK:
        return (
            os.environ.get(INPROCESS_ENV) == "1"
            and os.environ.get(REAL_ENV) != "1"
        )


def _reset_kernel_state() -> None:
    for module, attr in (
        ("of.events", "_JSON_EVENTS"),
        ("of.learn", "_LEARNING_SKIP_WARNED"),
        ("of.pack", "_ARTIFACT_PROVE_WARNED"),
    ):
        mod = sys.modules.get(module)
        if mod is not None and hasattr(mod, attr):
            setattr(mod, attr, False)
    wal = sys.modules.get("of.wal")
    if wal is not None and hasattr(wal, "_REPAIRED"):
        wal._REPAIRED = []


def _reset_contextvars():
    saved = []
    seen = set()
    for name, mod in list(sys.modules.items()):
        if not (
            name == "of" or name.startswith("of.")
            or name == "of_adapters" or name.startswith("of_adapters.")
        ):
            continue
        for value in vars(mod).values():
            if not isinstance(value, contextvars.ContextVar) or id(value) in seen:
                continue
            seen.add(id(value))
            try:
                saved.append((value, value.get()))
                value.set(contextvars.Context().run(value.get))
            except Exception:  # noqa: BLE001 — best-effort per-invocation reset
                pass
    return saved


def _restore_contextvars(saved) -> None:
    for value, previous in reversed(saved):
        try:
            value.set(previous)
        except Exception:  # noqa: BLE001
            pass


def _save_lock_state():
    field = sys.modules.get("of.field")
    if field is None:
        return None
    local = getattr(field, "_HELD_FIELD_LOCK_LOCAL", None)
    saved_local = getattr(local, "path", None) if local is not None else None
    guard = getattr(field, "_HELD_FIELD_LOCK_GUARD", None)
    if guard is None:
        return None
    with guard:
        saved_map = dict(field._HELD_FIELD_LOCKS_BY_THREAD)
        saved_global = field._HELD_FIELD_LOCK
        field._HELD_FIELD_LOCKS_BY_THREAD.pop(threading.get_ident(), None)
        field._HELD_FIELD_LOCK = next(
            iter(field._HELD_FIELD_LOCKS_BY_THREAD.values()), None
        )
    if local is not None:
        local.path = None
    return field, local, saved_local, saved_map, saved_global


def _restore_lock_state(token) -> None:
    if token is None:
        return
    field, local, saved_local, saved_map, saved_global = token
    with field._HELD_FIELD_LOCK_GUARD:
        field._HELD_FIELD_LOCKS_BY_THREAD.clear()
        field._HELD_FIELD_LOCKS_BY_THREAD.update(saved_map)
        field._HELD_FIELD_LOCK = saved_global
    if local is not None:
        local.path = saved_local


def _stdin_stream(data, encoding: str, errors: str):
    if isinstance(data, str):
        raw = data.encode(encoding, errors)
    elif isinstance(data, (bytes, bytearray)):
        raw = bytes(data)
    else:
        return None
    return io.TextIOWrapper(io.BytesIO(raw), encoding=encoding, errors=errors)


_FAST_CACHES: set[str] = set()


def _install_fast_caches() -> None:
    """Cache immutable per-process facts inside the in-process test worker.

    A real CLI process calls these once; in-process calls repeat them for
    every test. Process starttime/ppid/exec-env for a live pid are constant,
    and the argparse tree is rebuilt unchanged on every dispatch.
    """
    if "origin" not in _FAST_CACHES:
        from of import field, process_origin, spawn_registry  # noqa: PLC0415

        if not getattr(process_origin, "_of_test_cached", False):
            cached_ppid = functools.lru_cache(maxsize=4096)(process_origin._proc_ppid)
            cached_start = functools.lru_cache(maxsize=4096)(process_origin._proc_starttime)
            cached_exec = functools.lru_cache(maxsize=4096)(process_origin._proc_exec_environ)
            process_origin._proc_ppid = cached_ppid
            process_origin._proc_starttime = cached_start
            process_origin._proc_exec_environ = cached_exec
            spawn_registry._proc_ppid = cached_ppid
            spawn_registry._proc_starttime = cached_start
            spawn_registry._proc_exec_environ = cached_exec
            field._proc_starttime = cached_start
            process_origin._of_test_cached = True
        _FAST_CACHES.add("origin")
    if "parser" not in _FAST_CACHES:
        import of.cli as cli_mod  # noqa: PLC0415

        if not getattr(cli_mod, "_of_test_parser_cached", False):
            original = cli_mod.build_parser
            cache: list[object] = []

            def cached_build_parser():
                if not cache:
                    cache.append(original())
                return cache[0]

            cli_mod.build_parser = cached_build_parser
            cli_mod._of_test_parser_cached = True
        _FAST_CACHES.add("parser")


def inprocess_run(
    argv: list[str],
    *,
    cwd: Path | str | None = None,
    env: dict[str, str] | None = None,
    text: bool = True,
    encoding: str | None = None,
    errors: str | None = None,
    input: str | bytes | None = None,
    merge_stderr: bool = False,
    _locked: bool = False,
) -> subprocess.CompletedProcess:
    """Run ``of <argv[2:]>`` in this process with isolated cwd/env/stdio."""
    enc = encoding or "utf-8"
    errs = errors or "strict"
    with (contextlib.nullcontext() if _locked else _INPROCESS_LOCK):
        scripts_dir = str(ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        _install_fast_caches()
        from of.cli import main as cli_main  # noqa: PLC0415

        _reset_kernel_state()
        lock_token = _save_lock_state()
        saved_contextvars = _reset_contextvars()
        with _ENV_LOCK:
            saved_env = dict(os.environ)
        saved_cwd = os.getcwd()
        saved_argv = list(sys.argv)
        saved_stdin = sys.stdin
        saved_stdout = sys.stdout
        saved_stderr = sys.stderr
        saved_tmpdir = tempfile.tempdir
        out_buf = io.StringIO()
        err_buf = out_buf if merge_stderr else io.StringIO()
        stdin = _stdin_stream(input, enc, errs) if input is not None else _UNSET
        depth = getattr(_DEPTH, "value", 0)
        try:
            target_env = saved_env if env is None else {str(k): str(v) for k, v in env.items()}
            with _ENV_LOCK:
                os.environ.clear()
                os.environ.update(target_env)
            if "TZ" in target_env and hasattr(time, "tzset"):
                time.tzset()
            if cwd is not None:
                os.chdir(os.fspath(cwd))
            tempfile.tempdir = None
            sys.argv = [str(OF_PY), *argv[2:]]
            if stdin is not _UNSET:
                sys.stdin = stdin
            sys.stdout = out_buf
            sys.stderr = err_buf
            _reset_kernel_state()
            _DEPTH.value = depth + 1
            try:
                cli_main()
                code = 0
            except SystemExit as exc:
                if exc.code is None:
                    code = 0
                elif isinstance(exc.code, int):
                    code = exc.code
                else:
                    err_buf.write(f"{exc.code}\n")
                    code = 1
            except KeyboardInterrupt:
                code = 130
            except BaseException:  # noqa: BLE001 — mirror script boundary
                traceback.print_exc(file=err_buf)
                code = 1
            finally:
                _DEPTH.value = depth
        finally:
            sys.argv = saved_argv
            sys.stdout = saved_stdout
            sys.stderr = saved_stderr
            sys.stdin = saved_stdin
            os.chdir(saved_cwd)
            with _ENV_LOCK:
                os.environ.clear()
                os.environ.update(saved_env)
            if "TZ" in saved_env and hasattr(time, "tzset"):
                time.tzset()
            tempfile.tempdir = saved_tmpdir
            if stdin is not _UNSET and stdin is not None:
                stdin.close()
            _restore_lock_state(lock_token)
            _restore_contextvars(saved_contextvars)
            _reset_kernel_state()
    if text or encoding is not None or errors is not None:
        out = out_buf.getvalue()
        err = None if merge_stderr else err_buf.getvalue()
    else:
        out = out_buf.getvalue().encode(enc, errs)
        err = None if merge_stderr else err_buf.getvalue().encode(enc, errs)
    return subprocess.CompletedProcess(argv, code, out, err)


def _command_verb(argv) -> str | None:
    i = 2
    while i < len(argv):
        arg = argv[i]
        if arg == "--json":
            i += 1
        elif arg == "--field":
            i += 2
        elif arg.startswith("-"):
            return None
        else:
            return arg
    return None


def _is_repo_of_call(argv, cwd) -> bool:
    if not isinstance(argv, (list, tuple)) or len(argv) < 2:
        return False
    if not isinstance(argv[0], str) or not isinstance(argv[1], str):
        return False
    if not Path(argv[0]).name.startswith("python") and argv[0] != sys.executable:
        return False
    if any(not isinstance(part, str) for part in argv):
        return False
    script = Path(argv[1])
    if not script.is_absolute():
        base = Path(cwd) if cwd is not None else Path.cwd()
        script = base / script
    try:
        return script.resolve() == OF_PY.resolve()
    except OSError:
        return False


def _intercept(popenargs, kwargs):
    if not inprocess_enabled():
        return _NOT_INTERCEPTED
    if len(popenargs) > 1 or not popenargs:
        return _NOT_INTERCEPTED
    argv = popenargs[0]
    cwd = kwargs.get("cwd")
    timeout = kwargs.get("timeout")
    if kwargs.get("shell"):
        return _NOT_INTERCEPTED
    if timeout is not None:
        try:
            if float(timeout) < SAFETY_TIMEOUT_FLOOR:
                return _NOT_INTERCEPTED
        except (TypeError, ValueError):
            return _NOT_INTERCEPTED
    allowed = {
        "cwd", "env", "input", "stdin", "stdout", "stderr", "capture_output",
        "text", "universal_newlines", "encoding", "errors", "check", "timeout",
    }
    if set(kwargs) - allowed:
        return _NOT_INTERCEPTED
    if not _is_repo_of_call(argv, cwd):
        return _NOT_INTERCEPTED
    verb = _command_verb(argv)
    if verb in _REAL_COMMANDS and not (verb == "spawn" and "--dry-run" in argv):
        return _NOT_INTERCEPTED
    target_env = kwargs.get("env")
    if target_env is None:
        with _ENV_LOCK:
            target_env = dict(os.environ)
    if target_env.get(REAL_ENV) == "1":
        return _NOT_INTERCEPTED
    if target_env.get("OF_CHILD") or target_env.get("OF_HANDOFF_CHILD"):
        return _NOT_INTERCEPTED  # child-forge probes keep real processes
    capture = bool(kwargs.get("capture_output"))
    stdout = kwargs.get("stdout", subprocess.PIPE if capture else None)
    stderr = kwargs.get("stderr", subprocess.PIPE if capture else None)
    merge = stderr == subprocess.STDOUT
    if stdout != subprocess.PIPE or not (stderr == subprocess.PIPE or merge):
        return _NOT_INTERCEPTED
    if kwargs.get("stdin") not in (None, subprocess.PIPE):
        return _NOT_INTERCEPTED
    text = bool(
        kwargs.get("text", kwargs.get("universal_newlines", False))
        or kwargs.get("encoding") is not None
        or kwargs.get("errors") is not None
    )
    if not _INPROCESS_LOCK.acquire(blocking=False):
        return _NOT_INTERCEPTED  # another thread owns process-global cwd/env/stdio
    try:
        result = inprocess_run(
            list(argv),
            cwd=cwd,
            env=None if kwargs.get("env") is None else dict(kwargs["env"]),
            text=text,
            encoding=kwargs.get("encoding"),
            errors=kwargs.get("errors"),
            input=kwargs.get("input"),
            merge_stderr=merge,
            _locked=True,
        )
    finally:
        _INPROCESS_LOCK.release()
    if kwargs.get("check") and result.returncode:
        raise subprocess.CalledProcessError(
            result.returncode, result.args, result.stdout, result.stderr
        )
    return result


def install_inprocess_shim() -> bool:
    """Patch ``subprocess.run`` once so repo of.py calls run in-process."""
    if not inprocess_enabled():
        return False
    current = subprocess.run
    if getattr(current, _SHIM_ATTR, False):
        return True
    original = getattr(current, "_of_original_run", current)

    def shim(*popenargs, **kwargs):
        if getattr(_DEPTH, "value", 0):
            return original(*popenargs, **kwargs)
        result = _intercept(popenargs, kwargs)
        if result is _NOT_INTERCEPTED:
            return original(*popenargs, **kwargs)
        return result

    shim._of_inprocess_shim = True  # type: ignore[attr-defined]
    shim._of_original_run = original  # type: ignore[attr-defined]
    subprocess.run = shim
    return True


def uninstall_inprocess_shim() -> None:
    current = subprocess.run
    if getattr(current, _SHIM_ATTR, False):
        subprocess.run = getattr(current, "_of_original_run", _ORIGINAL_RUN)


def run_of(cwd: Path, *args: str, env: dict[str, str] | None = None,
           timeout: float | None = 60,
           real_subprocess: bool = False) -> subprocess.CompletedProcess[str]:
    """Run `of <args>` in `cwd`; `env` overlays the hermetic base."""
    argv = [sys.executable, str(OF_PY), *args]
    with _INPROCESS_LOCK:
        full = hermetic_env(env)
        if (
            not real_subprocess
            and inprocess_enabled()
            and full.get(REAL_ENV) != "1"
            and not full.get("OF_CHILD")
            and not full.get("OF_HANDOFF_CHILD")
            and _command_verb(argv) not in _REAL_COMMANDS
        ):
            return inprocess_run(
                argv, cwd=cwd, env=full, text=True, input=None, _locked=True,
            )
    return subprocess.run(
        argv, cwd=str(cwd), capture_output=True,
        text=True, env=full, timeout=timeout,
    )


def popen_of(cwd: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.Popen:
    """Same env as `run_of`, for tests that signal the process mid-command."""
    return subprocess.Popen(
        [sys.executable, str(OF_PY), *args], cwd=str(cwd), stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, env=hermetic_env(env),
    )
