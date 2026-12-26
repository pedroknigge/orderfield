"""Read operating-system process identity and activity for field provenance."""
from __future__ import annotations

import errno
import os
import sys
import time
from functools import lru_cache
from pathlib import Path

_DARWIN_CTL_KERN = 1
_DARWIN_KERN_PROCARGS2 = 49
_DARWIN_LIBC: Any = None
_DARWIN_LIBPROC: Any = None
_DARWIN_PROC_BSD_INFO: Any = None
_LSTART_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_LSTART_WDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _darwin_libc() -> Any:
    global _DARWIN_LIBC
    if _DARWIN_LIBC is False:
        return None
    if _DARWIN_LIBC is not None:
        return _DARWIN_LIBC
    try:
        import ctypes
        import ctypes.util

        libname = ctypes.util.find_library("c")
        if not libname:
            _DARWIN_LIBC = False
            return None
        libc = ctypes.CDLL(libname, use_errno=True)
        libc.sysctl.argtypes = [
            ctypes.POINTER(ctypes.c_int),
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_size_t),
            ctypes.c_void_p,
            ctypes.c_size_t,
        ]
        libc.sysctl.restype = ctypes.c_int
    except (ImportError, OSError):
        _DARWIN_LIBC = False
        return None
    _DARWIN_LIBC = libc
    return libc


class _DarwinProcBsdInfo:
    """Lazy ctypes view over macOS ``struct proc_bsdinfo``."""

    @classmethod
    def get(cls) -> Any:
        global _DARWIN_PROC_BSD_INFO
        if _DARWIN_PROC_BSD_INFO is not None:
            return _DARWIN_PROC_BSD_INFO or None
        try:
            import ctypes

            class ProcBsdInfo(ctypes.Structure):
                _fields_ = [
                    ("pbi_flags", ctypes.c_uint32),
                    ("pbi_status", ctypes.c_uint32),
                    ("pbi_xstatus", ctypes.c_uint32),
                    ("pbi_pid", ctypes.c_uint32),
                    ("pbi_ppid", ctypes.c_uint32),
                    ("pbi_uid", ctypes.c_uint32),
                    ("pbi_gid", ctypes.c_uint32),
                    ("pbi_ruid", ctypes.c_uint32),
                    ("pbi_rgid", ctypes.c_uint32),
                    ("pbi_svuid", ctypes.c_uint32),
                    ("pbi_svgid", ctypes.c_uint32),
                    ("rfu_1", ctypes.c_uint32),
                    ("pbi_comm", ctypes.c_char * 16),
                    ("pbi_name", ctypes.c_char * 32),
                    ("pbi_nfiles", ctypes.c_uint32),
                    ("pbi_pgid", ctypes.c_uint32),
                    ("pbi_pjobc", ctypes.c_uint32),
                    ("e_tdev", ctypes.c_uint32),
                    ("e_tpgid", ctypes.c_uint32),
                    ("pbi_nice", ctypes.c_int32),
                    ("pbi_start_tvsec", ctypes.c_uint64),
                    ("pbi_start_tvusec", ctypes.c_uint64),
                ]
        except ImportError:
            _DARWIN_PROC_BSD_INFO = False
            return None
        _DARWIN_PROC_BSD_INFO = ProcBsdInfo
        return ProcBsdInfo


def _darwin_libproc() -> Any:
    global _DARWIN_LIBPROC
    if _DARWIN_LIBPROC is False:
        return None
    if _DARWIN_LIBPROC is not None:
        return _DARWIN_LIBPROC
    if sys.platform != "darwin" or _DarwinProcBsdInfo.get() is None:
        _DARWIN_LIBPROC = False
        return None
    try:
        import ctypes

        lib = ctypes.CDLL("/usr/lib/libproc.dylib")
        lib.proc_pidinfo.restype = ctypes.c_int
        lib.proc_pidinfo.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint64,
            ctypes.c_void_p,
            ctypes.c_int,
        ]
    except (ImportError, OSError, AttributeError):
        _DARWIN_LIBPROC = False
        return None
    _DARWIN_LIBPROC = lib
    return lib


def _darwin_proc_info(pid: int) -> tuple[int, str, int] | None:
    """(ppid, process name, start epoch seconds) via libproc; None on failure."""
    lib = _darwin_libproc()
    info_cls = _DarwinProcBsdInfo.get()
    if lib is None or info_cls is None:
        return None
    import ctypes

    buf = info_cls()
    got = lib.proc_pidinfo(int(pid), 3, 0, ctypes.byref(buf), ctypes.sizeof(buf))
    if got <= 0:
        return None
    raw_name = (buf.pbi_name or b"").split(b"\0", 1)[0] or (buf.pbi_comm or b"").split(b"\0", 1)[0]
    try:
        name = raw_name.decode("utf-8", "replace")
    except Exception:
        name = ""
    return int(buf.pbi_ppid), name, int(buf.pbi_start_tvsec)


def _lstart_utc(sec: int) -> str:
    tm = time.gmtime(int(sec))
    day = str(tm.tm_mday)
    return (
        f"{_LSTART_WDAYS[tm.tm_wday]} {_LSTART_MONTHS[tm.tm_mon - 1]} "
        f"{day if len(day) == 2 else ' ' + day} "
        f"{tm.tm_hour:02d}:{tm.tm_min:02d}:{tm.tm_sec:02d} {tm.tm_year:04d}"
    )


def _nul_env_map(data: bytes) -> dict[str, str]:
    env: dict[str, str] = {}
    for entry in data.split(b"\0"):
        if not entry or b"=" not in entry:
            continue
        key, _, value = entry.partition(b"=")
        try:
            env[key.decode("utf-8")] = value.decode("utf-8", "replace")
        except UnicodeDecodeError:
            continue
    return env


def _linux_exec_environ(pid: int) -> dict[str, str] | None:
    path = Path(f"/proc/{int(pid)}/environ")
    if not path.is_file():
        return None
    try:
        return _nul_env_map(path.read_bytes())
    except OSError:
        return None


def _darwin_exec_environ(pid: int) -> dict[str, str] | None:
    """KERN_PROCARGS2 env block at exec (not ps -E command-line text)."""
    try:
        import ctypes
    except ImportError:
        return None
    libc = _darwin_libc()
    if libc is None:
        return None
    mib = (ctypes.c_int * 3)(_DARWIN_CTL_KERN, _DARWIN_KERN_PROCARGS2, int(pid))
    size = ctypes.c_size_t(0)
    if libc.sysctl(mib, 3, None, ctypes.byref(size), None, 0) != 0 or size.value < 4:
        return None
    raw = b""
    for _ in range(3):
        buf = ctypes.create_string_buffer(size.value + 256)
        got = ctypes.c_size_t(len(buf))
        if libc.sysctl(mib, 3, buf, ctypes.byref(got), None, 0) == 0:
            raw = buf.raw[: got.value]
            break
        if ctypes.get_errno() != errno.ENOMEM:
            return None
        size = ctypes.c_size_t(max(size.value * 2, len(buf) * 2))
    else:
        return None
    if len(raw) < 4:
        return None
    argc = int.from_bytes(raw[:4], sys.byteorder, signed=True)
    if argc < 0 or argc > 4096:
        return None
    rest = raw[4:]
    path_end = rest.find(b"\0")
    if path_end < 0:
        return None
    i = path_end + 1
    while i < len(rest) and rest[i] == 0:
        i += 1
    parts = rest[i:].split(b"\0")
    if len(parts) < argc:
        return None
    env_blob = b"\0".join(parts[argc:])
    return _nul_env_map(env_blob)


def _proc_exec_environ(pid: int) -> dict[str, str] | None:
    """Environment at exec. Live os.environ can drop OF_CHILD (env -u)."""
    if pid <= 1:
        return None
    linux = _linux_exec_environ(pid)
    if linux is not None:
        return linux
    if sys.platform == "darwin":
        return _darwin_exec_environ(pid)
    return None


def _proc_stat_fields(pid: int) -> list[str] | None:
    stat = Path(f"/proc/{int(pid)}/stat")
    if not stat.is_file():
        return None
    try:
        text = stat.read_text(encoding="utf-8", errors="replace")
        return text[text.rfind(")") + 1 :].split()
    except OSError:
        return None



def _read_linux_process_table() -> dict[int, tuple[int, str | None]] | None:
    """One /proc pass: pid -> (ppid, starttime token). None when no /proc."""
    proc = Path("/proc")
    if not proc.is_dir():
        return None
    table: dict[int, tuple[int, str | None]] = {}
    try:
        entries = list(proc.iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        fields = _proc_stat_fields(pid)
        if fields is None:
            continue
        try:
            table[pid] = (int(fields[1]), str(fields[19]))
        except (IndexError, ValueError):
            continue
    return table


def _read_ps_process_table() -> dict[int, tuple[int, str | None]]:
    """One batch ps for every process: pid -> (ppid, C-locale UTC lstart)."""
    import subprocess

    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC"})
    try:
        proc = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,lstart="],
            capture_output=True,
            text=True,
            timeout=2,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    table: dict[int, tuple[int, str | None]] = {}
    for line in (proc.stdout or "").splitlines():
        parts = line.split()
        if len(parts) < 7:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
        except ValueError:
            continue
        table[pid] = (ppid, " ".join(parts[2:7]))
    return table


def process_table() -> dict[int, tuple[int, str | None]]:
    """Whole-process ancestry snapshot, cached per command invocation.

    Linux reads /proc in one pass; other hosts run one batch ``ps``.
    Cached in the WAL read cache when a command scope is active so child-forge
    checks do not spawn one probe per ancestor or per guard call.
    """
    if _read_scope_active_local():
        from of.wal import read_cache_get, read_cache_set

        cached = read_cache_get(("process_table",), _TABLE_MISSING)
        if cached is not _TABLE_MISSING:
            return cached
    table = _read_linux_process_table()
    if table is None:
        table = _read_ps_process_table()
    if _read_scope_active_local():
        from of.wal import read_cache_set

        read_cache_set(("process_table",), table)
    return table


_TABLE_MISSING = object()


def _read_scope_active_local() -> bool:
    try:
        from of.wal import read_scope_active

        return bool(read_scope_active())
    except Exception:
        return False


def foreign_process(pid: int) -> bool:
    """macOS: libproc reads this process but not ``pid``, so another user owns it."""
    return (
        sys.platform == "darwin"
        and _darwin_proc_info(pid) is None
        and _darwin_proc_info(os.getpid()) is not None
    )


def _proc_comm(pid: int) -> str | None:
    """Executable name for ancestry identity; no shell-out on Linux/macOS."""
    info = None
    if sys.platform == "darwin":
        info = _darwin_proc_info(pid)
    if info is not None:
        return info[1] or None
    comm = Path(f"/proc/{int(pid)}/comm")
    try:
        text = comm.read_text(encoding="utf-8", errors="replace").strip()
        if text:
            return text
    except OSError:
        pass
    import subprocess

    try:
        proc = subprocess.run(
            ["ps", "-p", str(int(pid)), "-o", "comm="],
            capture_output=True,
            text=True,
            timeout=1,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (proc.stdout or "").strip() or None


def _proc_ppid(pid: int) -> int:
    info = None
    if sys.platform == "darwin":
        info = _darwin_proc_info(pid)
    if info is not None:
        return info[0]
    fields = _proc_stat_fields(pid)
    if fields is not None:
        try:
            return int(fields[1])
        except (IndexError, ValueError):
            return 0
    import subprocess

    try:
        proc = subprocess.run(
            ["ps", "-p", str(int(pid)), "-o", "ppid="],
            capture_output=True,
            text=True,
            timeout=1,
        )
        return int(proc.stdout.strip().split()[-1])
    except (OSError, IndexError, ValueError, subprocess.TimeoutExpired):
        return 0


def _proc_lstart(pid: int) -> str | None:
    """``ps -o lstart=`` under LC_ALL=C TZ=UTC: the same text in any harness."""
    if sys.platform == "darwin":
        info = _darwin_proc_info(pid)
        if info is not None:
            return _lstart_utc(info[2])
    import subprocess

    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC"})
    try:
        proc = subprocess.run(
            ["ps", "-p", str(int(pid)), "-o", "lstart="],
            capture_output=True,
            text=True,
            timeout=1,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return " ".join(proc.stdout.split()) or None


def _proc_starttime(pid: int) -> str | None:
    """Process starttime token. Survives exec; pid reuse without it is not a match.

    Linux: /proc stat ticks. Elsewhere: lstart in C locale and UTC, so two
    harnesses with a different TZ or LANG read the same string.
    """
    fields = _proc_stat_fields(pid)
    if fields is not None:
        try:
            return str(fields[19])
        except IndexError:
            return None
    return _proc_lstart(pid)


def parse_lstart(text: Any, *, utc: bool) -> int | None:
    """Epoch of a C-locale ``Thu Oct  8 11:28:27 2026``; None for other locales.

    utc=False reads a v0.8.34 record (local time of whoever wrote it).
    """
    parts = str(text or "").split()
    if len(parts) != 5 or parts[1] not in _LSTART_MONTHS:
        return None
    try:
        from datetime import datetime, timezone

        hh, mm, ss = (int(x) for x in parts[3].split(":"))
        fields = (int(parts[4]), _LSTART_MONTHS.index(parts[1]) + 1, int(parts[2]), hh, mm, ss)
        if utc:
            return int(datetime(*fields, tzinfo=timezone.utc).timestamp())
        return int(time.mktime((*fields, 0, 0, -1)))
    except (ValueError, OverflowError):
        return None


@lru_cache(maxsize=1)
def _boot_epoch() -> int | None:
    try:
        for line in Path("/proc/stat").read_text(encoding="utf-8").splitlines():
            if line.startswith("btime "):
                return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return None


def proc_start_epoch(pid: int) -> int | None:
    """Process start as a UTC epoch second. TZ/locale-free on every host."""
    if sys.platform == "darwin":
        info = _darwin_proc_info(pid)
        if info is not None:
            return int(info[2])
    fields = _proc_stat_fields(pid)
    boot = _boot_epoch()
    if fields is not None and boot is not None:
        try:
            return boot + int(fields[19]) // int(os.sysconf("SC_CLK_TCK"))
        except (IndexError, ValueError, OSError):
            return None
    return parse_lstart(_proc_lstart(pid), utc=True)


@lru_cache(maxsize=1)
def host_id() -> str:
    """Stable id of this machine's pid namespace. A pid means nothing elsewhere."""
    import hashlib
    import socket

    seed = socket.gethostname()
    try:
        seed += "|" + Path("/etc/machine-id").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def proc_pcpu(pid: int) -> str | None:
    """One ``ps`` %CPU sample. Not a supervisor; not a load average."""
    try:
        pid_n = int(pid)
    except (TypeError, ValueError):
        return None
    if pid_n <= 1:
        return None
    import subprocess

    try:
        proc = subprocess.run(
            ["ps", "-p", str(pid_n), "-o", "pcpu="],
            capture_output=True,
            text=True,
            timeout=1,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    raw = (proc.stdout or "").strip()
    if not raw:
        return None
    try:
        return f"{float(raw)}%"
    except ValueError:
        return None


def _proc_sid(pid: int) -> int:
    if not hasattr(os, "getsid"):
        return 0
    try:
        return int(os.getsid(int(pid)))
    except OSError:
        return 0
