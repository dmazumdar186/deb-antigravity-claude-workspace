"""DPA guards for GreenJobs member data (DPA clauses 1.2, 1.4, 8.2-8.4, Schedule 3), enforced in code.

description: Four promises the signed DPA makes, so a script cannot break them by accident:
  1. Where member data may be written: only the Controller's Cloudflare storage (R2/D1, the scripts' existing upload
     paths) or ONE temporary working folder per run, made by tempfile.mkdtemp(prefix="gj_run_") (mode 0700) under the
     system temp dir. require_run_path() refuses any other local path (repo, .tmp/, Downloads, a fixed folder).
  2. That folder is deleted at the end of every run, failed runs, exceptions and Ctrl-C/SIGTERM included (RunDir:
     try/finally + atexit + signal handlers). Each run appends one line with no personal data to the deletion log
     (.tmp/gj_deletion_log.jsonl): run_id, ISO timestamp, files, bytes, deleted=true.
  3. What AI tools and logs see: mask_email() (a***@d***.ie) and scrub() (every email in a string masked) are the one
     masking helper; scripts route printed and logged text through scrub().
  4. No live download without a recorded go-ahead: require_dpa_signed() needs .tmp/greenjobs_dpa_signed.json holding
     either the operator's go-ahead {"authorised_on": "YYYY-MM-DD", "authorised_by": "operator"} (ruling 25 Nov 2026:
     the switch date is fixed, signatures follow) or
     {"signed_on": "YYYY-MM-DD", "signed_by": "<role>"} (a role, never a name or email).
inputs: CLI `run -- CMD ...`: makes one run folder, exports it as GJ_RUN_DIR to CMD (e.g. an export, import and
  `wrangler d1 execute` chain in `sh -c`), deletes it afterwards whatever CMD did, logs the deletion.
outputs: the deletion log line; the child's exit code.
exit codes: the child's, or 2 on usage.

Directive: directives/gtm_client_workflows/greenjobs_redesign.md ("DPA guards").
"""

from __future__ import annotations

import atexit
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _find_repo_root() -> Path:
    for p in [HERE, *HERE.parents]:
        if (p / ".git").exists():
            return p
    return HERE.parents[2]


REPO_ROOT = _find_repo_root()
RUN_PREFIX = "gj_run_"
DELETION_LOG = REPO_ROOT / ".tmp" / "gj_deletion_log.jsonl"
DPA_MARKER = REPO_ROOT / ".tmp" / "greenjobs_dpa_signed.json"
# Test seam only (Python-level, unreachable from any CLI): pytest's own temp root holds synthetic fixture rows.
TEST_ROOTS: list[Path] = []

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-']+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")


class DpaRefusal(Exception):
    """A DPA guard refused the operation (callers exit non-zero)."""


# --------------------------------------------------------------------------- promise 3: masking


def mask_email(s: str) -> str:
    """jane.doe@greenjobs.ie -> j***@g***.ie. Not an email -> first char + length only."""
    s = (s or "").strip()
    if "@" not in s:
        return f"{s[:1]}*** len={len(s)}"[:40]
    local, _, domain = s.rpartition("@")
    host, dot, tld = domain.rpartition(".")
    masked_domain = f"{host[:1]}***.{tld}" if dot else f"{domain[:1]}***"
    return f"{local[:1]}***@{masked_domain}"[:40]


def scrub(text: str) -> str:
    """Mask every email address inside free text (log lines, JSON summaries, error messages)."""
    return EMAIL_RE.sub(lambda m: mask_email(m.group(0)), text)


# --------------------------------------------------------------------------- promise 1: where member data goes


def _within(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False


def run_root_of(path: Path) -> Path | None:
    """The gj_run_ folder (direct child of the system temp dir, 0700, ours) that holds path, else None."""
    tmp = Path(tempfile.gettempdir()).resolve()
    p = path.expanduser().resolve()
    if not _within(p, tmp) or p == tmp:
        return None
    root = tmp / p.relative_to(tmp).parts[0]
    if not root.name.startswith(RUN_PREFIX) or not root.is_dir():
        return None
    st = root.stat()
    if stat.S_IMODE(st.st_mode) & 0o077 or (
        hasattr(os, "getuid") and st.st_uid != os.getuid()
    ):
        return None
    return root


def require_run_path(raw: str | Path, what: str = "member data") -> Path:
    """Refuse a local write of member data anywhere but this run's gj_run_ temp folder."""
    p = Path(raw).expanduser().resolve()
    if run_root_of(p) is not None or any(_within(p, r.resolve()) for r in TEST_ROOTS):
        return p
    raise DpaRefusal(
        f"refused: {what} may only be read from or written to the Controller's R2/D1 or this run's temporary folder "
        f"({tempfile.gettempdir()}/{RUN_PREFIX}*, deleted at the end of the run; see `dpa_guard.py run`), "
        f"not {p.name!r} (DPA 8.2, Schedule 3)"
    )


def is_synthetic_fixture(raw: str | Path) -> bool:
    """An in-repo tests/**/fixtures/ path: synthetic rows, never member data."""
    p = Path(raw).expanduser().resolve()
    if not _within(p, REPO_ROOT):
        return False
    parts = p.relative_to(REPO_ROOT).parts
    return bool(parts) and parts[0] == "tests" and "fixtures" in parts[1:]


def require_member_input(raw: str | Path, what: str = "member data input") -> Path:
    """Member data is read only from this run's gj_run_ folder (fetched there from R2) or a synthetic fixture."""
    p = Path(raw).expanduser().resolve()
    if is_synthetic_fixture(p):
        return p
    return require_run_path(p, what)


# --------------------------------------------------------------------------- promise 2: the run folder


def _tree_size(root: Path) -> tuple[int, int]:
    files = size = 0
    for dirpath, _dirs, names in os.walk(root):
        for n in names:
            if n == OWNER_FILE and dirpath == str(root):
                continue  # the run folder's own pid marker, not data
            files += 1
            try:
                size += os.lstat(os.path.join(dirpath, n)).st_size
            except OSError:  # vanished mid-walk: it is being deleted anyway
                continue
    return files, size


OWNER_FILE = ".gj_owner_pid"
STALE_AFTER_S = 24 * 3600  # a folder whose owner looks alive is still swept after a day (DPA 8.2: "the same day")


UNOWNED_GRACE_S = 600  # no owner file (an older build's folder, or killed within ms of mkdtemp): 10 minutes' grace
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259


def _win_pid_alive(pid: int) -> bool:
    """Windows: os.kill(pid, 0) would send CTRL_C_EVENT, so ask the kernel instead (no new dependency)."""
    import ctypes  # noqa: PLC0415  (Windows only)

    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return False  # no such process (or not ours to query: then not our run folder's owner either)
    try:
        code = ctypes.c_ulong(0)
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
            return True  # cannot tell: keep it; the 24 h rule still applies
        return code.value == STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def _win_start_time(pid: int) -> str | None:
    """Windows process creation time (FILETIME ticks) via GetProcessTimes; None when it cannot be read."""
    import ctypes  # noqa: PLC0415  (Windows only)

    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        t = [ctypes.c_ulonglong(0) for _ in range(4)]  # creation, exit, kernel, user
        if not k32.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
            return None
        return str(t[0].value)
    finally:
        k32.CloseHandle(h)


def proc_start(pid: int) -> str | None:
    """A token that changes when a pid is reused: Linux /proc/<pid>/stat starttime (field 22), Windows creation time.
    None where neither exists (then the pid check and the 24 h rule decide)."""
    if os.name == "nt":
        return _win_start_time(pid)
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    fields = raw[raw.rfind(")") + 2:].split()  # after "pid (comm) ": field 3 is fields[0]
    return fields[19] if len(fields) > 19 else None


def owner_marker() -> str:
    return f"{os.getpid()} {proc_start(os.getpid()) or ''}".strip()


def _owner_alive(root: Path) -> bool | None:
    """True / False for a recorded owner; None when no readable owner is recorded. A live pid whose start time differs
    from the recorded one is a reused pid: the run that owned the folder is gone (False)."""
    try:
        parts = (root / OWNER_FILE).read_text(encoding="ascii").split()
        pid = int(parts[0])
        started = parts[1] if len(parts) > 1 else None
    except (OSError, ValueError, IndexError):
        return None
    if started is not None:
        now_start = proc_start(pid)
        if now_start is not None and now_start != started:
            return False  # pid reused by another process
    if pid == os.getpid():
        return True
    if os.name == "nt":
        return _win_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # alive, another user's process (not ours anyway)
        return True
    except OSError:  # a platform without signal 0: fall back on the 24 h age rule
        return True
    return True


def sweep_stale(keep: Path | None = None, now: float | None = None) -> int:
    """Delete every gj_run_* folder of ours left by a run that was killed outright (SIGKILL, power cut): its owner
    process is gone, or it is older than STALE_AFTER_S. Each deletion is logged like a normal run's. Returns the count."""
    now = time.time() if now is None else now
    tmp = Path(tempfile.gettempdir())
    n = 0
    for d in tmp.glob(RUN_PREFIX + "*"):
        try:
            if keep is not None and d.resolve() == keep.resolve():
                continue
            st = d.lstat()
            if not stat.S_ISDIR(st.st_mode) or (hasattr(os, "getuid") and st.st_uid != os.getuid()):
                continue
            age, alive = now - st.st_mtime, _owner_alive(d)
            if age < STALE_AFTER_S and (alive or (alive is None and age < UNOWNED_GRACE_S)):
                continue
            files, size = _tree_size(d)
            shutil.rmtree(d, ignore_errors=True)
            log_deletion(f"stale:{d.name[len(RUN_PREFIX):]}", files, size, not d.exists())
            n += 1
        except OSError:  # raced with its own cleanup: nothing left to sweep
            continue
    return n


def log_deletion(run_id: str, files: int, size: int, deleted: bool) -> None:
    line = {
        "run_id": run_id,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": files,
        "bytes": size,
        "deleted": deleted,
    }
    DELETION_LOG.parent.mkdir(parents=True, exist_ok=True)
    with DELETION_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, sort_keys=True) + "\n")


class RunDir:
    """`with RunDir() as d:` one mkdtemp(prefix="gj_run_") folder, 0700, deleted on every exit path and logged."""

    def __init__(self) -> None:
        self.run_id = (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-")
            + uuid.uuid4().hex[:8]
        )
        self.path: Path | None = None
        self._old: dict[int, object] = {}

    def __enter__(self) -> Path:
        self.path = Path(tempfile.mkdtemp(prefix=RUN_PREFIX))
        os.chmod(self.path, 0o700)
        (self.path / OWNER_FILE).write_text(owner_marker(), encoding="ascii")  # "pid start-time"
        sweep_stale(keep=self.path)  # folders of runs killed outright (no finally/atexit ran) go now
        atexit.register(self.cleanup)
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                self._old[sig] = signal.signal(sig, self._on_signal)
            except (
                ValueError
            ):  # not the main thread: atexit + finally still delete the folder
                continue
        return self.path

    def _on_signal(self, signum, frame) -> None:
        self.cleanup()
        old = self._old.get(signum)
        if callable(old):
            old(signum, frame)
        raise SystemExit(128 + signum)

    def cleanup(self) -> None:
        if self.path is None:
            return
        p, self.path = self.path, None
        files, size = _tree_size(p) if p.exists() else (0, 0)
        shutil.rmtree(p, ignore_errors=True)
        log_deletion(self.run_id, files, size, not p.exists())
        for sig, old in self._old.items():
            try:
                signal.signal(sig, old)
            except (
                ValueError,
                TypeError,
            ):  # restoring from a non-main thread: nothing to restore there
                continue
        self._old = {}

    def __exit__(self, *exc) -> None:
        self.cleanup()
        atexit.unregister(self.cleanup)


# --------------------------------------------------------------------------- promise 4: DPA signed before live


ROLE_RE = re.compile(r"^[A-Za-z][A-Za-z &/\-]{1,40}$")


def require_dpa_signed(marker: Path | None = None) -> dict:
    m = marker or DPA_MARKER
    try:
        obj = json.loads(m.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise DpaRefusal(
            f"refused: no live download until the DPA is signed; write {m.name} under <repo>/.tmp/ as "
            '{"signed_on": "YYYY-MM-DD", "signed_by": "<role>"} (DPA 1.4) ['
            + type(e).__name__
            + "]"
        ) from None
    if isinstance(obj, dict) and set(obj) == {"authorised_on", "authorised_by"}:
        # Operator ruling 2026-11-25: the switch date is fixed and work does not wait for signatures.
        # The operator's go-ahead unblocks live runs; every other guard (run folder, masking, R2) still applies.
        try:
            auth_on = date.fromisoformat(str(obj.get("authorised_on")))
        except ValueError:
            raise DpaRefusal(f"refused: {m.name}: authorised_on must be YYYY-MM-DD") from None
        if str(obj.get("authorised_by")) != "operator":
            raise DpaRefusal(f"refused: {m.name}: authorised_by must be \"operator\"")
        if auth_on > datetime.now(timezone.utc).date():
            raise DpaRefusal(f"refused: {m.name}: authorised_on is in the future")
        return obj
    try:
        signed_on = date.fromisoformat(str(obj.get("signed_on")))
    except ValueError:
        raise DpaRefusal(f"refused: {m.name}: signed_on must be YYYY-MM-DD") from None
    role = str(obj.get("signed_by", ""))
    if (
        not ROLE_RE.match(role)
        or EMAIL_RE.search(role)
        or set(obj) - {"signed_on", "signed_by"}
    ):
        raise DpaRefusal(
            f"refused: {m.name}: signed_by must be a role (no name or email) and nothing else"
        )
    if signed_on > datetime.now(timezone.utc).date():
        raise DpaRefusal(f"refused: {m.name}: signed_on is in the future")
    return obj


# --------------------------------------------------------------------------- CLI: one run folder around a command


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 3 or args[:2] != ["run", "--"]:
        print(
            "usage: dpa_guard.py run -- CMD [ARGS...]  (CMD sees the run folder as $GJ_RUN_DIR)",
            file=sys.stderr,
        )
        return 2
    with RunDir() as d:
        env = dict(os.environ, GJ_RUN_DIR=str(d))
        print(
            f"[dpa] run folder ready (GJ_RUN_DIR); it is deleted when the command ends",
            flush=True,
        )
        r = subprocess.run(args[2:], env=env, check=False)
    print(f"[dpa] run folder deleted; command exit {r.returncode}", flush=True)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
