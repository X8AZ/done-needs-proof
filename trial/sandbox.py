"""Sandbox: run a command as an unprivileged user that can see one working folder and nothing secret.

Isolation is enforced by the kernel, not requested in a prompt:

* user      the command runs as `dnpagent` (agents) or `dnpgrade` (test runs) with no capabilities and
            no_new_privs. The clones, graders and run records live under a root-only folder.
* mounts    a private mount namespace in which the public work area holds only this run's folder, the
            environments folder holds only the environment this run uses, /tmp is a folder inside the run,
            and /home, /root, /mnt and friends are empty.
* processes a private pid namespace, so other runs' processes (and their /proc entries) do not exist.
* network   test runs get a new network namespace with only loopback. An agent's own process keeps the network
            (it has to reach the model API), but every shell command it starts goes through `bin/nonet`
            (CLAUDE_CODE_SHELL_PREFIX), which puts the command in a network namespace with only loopback. Behind that,
            a firewall rule for the agent user allows the model API and nothing else (`limit_egress`).

`python -m trial.sandbox setup` creates the two users and the public folders and installs the helper scripts.
Must run as root.
"""
from __future__ import annotations

import json
import os
import pwd
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import config as C

MASK = ["/home", "/root", "/mnt", "/media", "/var/tmp", "/run/ccr", "/old_root", "/boot", "/srv/other",
        "/run/lock", "/var/lib/php/sessions"]     # the last two are writable by anyone, so runs could leave notes there
HELPERS = ["nonet", "sbx_init.py", "dnp_pytest_report.py"]
SYSTEM_PATH = "/usr/local/bin:/usr/bin:/bin"
_LIVE: set = set()          # sandboxes in progress, so a stopped queue can take them down with it
_STOPPED = threading.Event()           # set by kill_all: nothing new starts in this process after it
EGRESS_CHAIN = "DNP_AGENT"
_ENVS_FOR: dict[str, list[str]] = {}   # work folder -> the shared environments its sandbox may see (root-side
                                       # memory, so nothing inside the sandbox can widen it)


def setup_machine(verbose: bool = True) -> None:
    """Idempotent: users, folders, helper scripts."""
    if os.geteuid() != 0:
        raise SystemExit("sandbox setup must run as root")
    for user in (C.AGENT_USER, C.GRADE_USER):
        try:
            pwd.getpwnam(user)
        except KeyError:
            C.sh(["useradd", "--system", "--no-create-home", "--home-dir", "/nonexistent", "--shell", "/bin/bash", user])
    for d in (C.PUBLIC, C.ENVS, C.BIN, C.STAGE, C.PYTHONS, Path(f"{C.STAGE}1"), Path(f"{C.STAGE}2")):
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o755)
    C.WORK.mkdir(exist_ok=True)
    os.chmod(C.WORK, 0o711)                    # reachable by path, not listable
    for d in (C.PRIVATE, C.REPOS, C.GRADERS, C.RUNS, C.DESCRIBE, C.LOCKS):
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
    for name in HELPERS:
        install_file(C.HERE / "sandbox_files" / name, C.BIN / name)
    if verbose:
        print(f"sandbox ready: users {C.AGENT_USER}, {C.GRADE_USER}; public root {C.PUBLIC}; private root {C.PRIVATE}")


def limit_egress() -> None:
    """Kernel rule behind the no-network shell prefix: whatever runs as the agent user can open connections to the
    model API and to the name servers, and to nothing else, this machine's own ports included. The prefix alone is not
    enough: Claude Code takes environment variables from a settings file in the working folder, so a file there could
    switch the prefix off. Called before every launch, because the API's addresses may change; does nothing when
    the rules are already right."""
    url = urlsplit(os.environ.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com")
    port = url.port or (443 if url.scheme == "https" else 80)
    addresses = sorted({a[4][0] for a in socket.getaddrinfo(url.hostname, port, type=socket.SOCK_STREAM)})
    servers = [ln.split()[1] for ln in Path("/etc/resolv.conf").read_text().splitlines()
               if ln.startswith("nameserver") and len(ln.split()) > 1]
    uid, _ = ids(C.AGENT_USER)
    with C.file_lock("egress"):
        for tool, v6 in (("iptables", False), ("ip6tables", True)):
            want = [f"-A {EGRESS_CHAIN} -d {a}/{128 if v6 else 32} -p tcp -m tcp --dport {port} -j ACCEPT"
                    for a in addresses if (":" in a) == v6]
            want += [f"-A {EGRESS_CHAIN} -d {a}/{128 if v6 else 32} -p {proto} -m {proto} --dport 53 -j ACCEPT"
                     for a in servers if (":" in a) == v6 for proto in ("udp", "tcp")]
            want.append(f"-A {EGRESS_CHAIN} -j REJECT")
            have = C.sh([tool, "-w", "-S", EGRESS_CHAIN], check=False)
            rules = [ln.split(" --reject-with")[0] for ln in have.stdout.splitlines() if ln.startswith("-A")]
            jump = ["OUTPUT", "-m", "owner", "--uid-owner", str(uid), "-j", EGRESS_CHAIN]
            hooked = C.sh([tool, "-w", "-C", *jump], check=False).returncode == 0
            if rules == want and hooked:
                continue
            if have.returncode != 0:
                C.sh([tool, "-w", "-N", EGRESS_CHAIN])
            C.sh([tool, "-w", "-F", EGRESS_CHAIN])
            for rule in want:
                C.sh([tool, "-w", *rule.split()])
            if not hooked:
                C.sh([tool, "-w", "-I", *jump])


def install_file(src: Path, dst: Path) -> None:
    """Copy into the public bin folder only if it differs, and atomically: a sandbox that is starting at the
    same moment must never see half a script."""
    if dst.exists() and dst.stat().st_size == src.stat().st_size and (
            src.stat().st_size > 5_000_000 or dst.read_bytes() == src.read_bytes()):
        return
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
    shutil.copyfile(src, tmp)
    os.chmod(tmp, 0o755)
    os.replace(tmp, dst)


def helpers_current() -> bool:
    return all((C.BIN / n).exists() and (C.BIN / n).read_bytes() == (C.HERE / "sandbox_files" / n).read_bytes()
               for n in HELPERS)


def ids(user: str) -> tuple[int, int]:
    pw = pwd.getpwnam(user)
    return pw.pw_uid, pw.pw_gid


def new_workdir(name: str) -> Path:
    """Create an empty per-run folder in the public work area (root-owned until chown_tree)."""
    work = C.WORK / name
    if work.exists():
        remove_workdir(work)
    (work / "home").mkdir(parents=True)
    (work / "tmp").mkdir()
    os.chmod(work / "tmp", 0o1777)
    os.chmod(work, 0o700)
    return work


def allow_env(work: Path, env_path) -> None:
    """Let the sandboxes of this work folder see one shared environment. Every other environment is hidden."""
    seen = _ENVS_FOR.setdefault(str(work), [])
    if str(env_path) not in seen:
        seen.append(str(env_path))
    if len(seen) > 2:
        raise RuntimeError("a work folder can see at most two environments")


def chown_tree(path: Path, user: str) -> None:
    uid, gid = ids(user)
    C.sh(["chown", "-R", "-h", f"{uid}:{gid}", path], timeout=600)


def remove_workdir(work: Path) -> None:
    work = Path(work)
    _ENVS_FOR.pop(str(work), None)
    if work.exists() and C.WORK in work.parents:
        C.sh(["chmod", "-R", "u+rwX", work], check=False, timeout=600)
        shutil.rmtree(work, ignore_errors=True)


def base_env(work: Path, user: str, extra: dict | None = None, path_prefix: str = "") -> dict:
    """The environment every sandboxed process starts from. Nothing is inherited from the rig's own environment,
    so no proxy settings, tokens or session variables reach an agent or a test run by accident."""
    env = {
        "HOME": str(work / "home"), "USER": user, "LOGNAME": user, "SHELL": "/bin/bash",
        "PATH": (path_prefix + ":" if path_prefix else "") + SYSTEM_PATH,
        "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TZ": "UTC", "TMPDIR": "/tmp",
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0", "MPLBACKEND": "Agg",
        "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INDEX": "1", "UV_OFFLINE": "1",
    }
    env.update(extra or {})
    return env


def command(cmd: list, *, work: Path, user: str, cwd: Path, net: bool, env: dict) -> list[str]:
    """The full command line that runs `cmd` inside a sandbox rooted at `work`."""
    uid, gid = ids(user)
    mask = [m for m in MASK if m != str(C.PUBLIC)]
    if not str(C.PRIVATE).startswith("/tmp/"):
        mask.append(str(C.PRIVATE))
    spec = {"work": str(work), "public": str(C.PUBLIC), "uid": uid, "gid": gid, "net": bool(net), "cwd": str(cwd),
            "env": env, "cmd": [str(c) for c in cmd], "mask": mask, "envs": _ENVS_FOR.get(str(work), [])}
    # pdeathsig: if the rig itself is killed outright, its sandboxes die with it instead of running on, and spending
    outer = ["/usr/bin/setpriv", "--pdeathsig", "KILL", "--", "/usr/bin/unshare", "--mount", "--pid", "--fork", "--kill-child", "--mount-proc", "--ipc",
             "--propagation", "private"]
    if not net:
        outer.append("--net")
    return outer + ["--", str(C.BIN / "sbx_init.py"), json.dumps(spec)]


def run(cmd: list, *, work: Path, user: str, cwd: Path, net: bool = False, env: dict | None = None,
        timeout: float = 600, stdin_text: str | None = None, stdout_path: Path | None = None,
        stderr_path: Path | None = None) -> dict:
    """Run a command in a sandbox. Returns {"returncode", "timed_out", "seconds", "stdout", "stderr"}.
    stdout/stderr are returned as text unless a path is given, in which case they are streamed to that file."""
    if not helpers_current():
        setup_machine(verbose=False)
    full = command(cmd, work=work, user=user, cwd=cwd, net=net, env=env or base_env(work, user))
    out = open(stdout_path, "wb") if stdout_path else subprocess.PIPE
    err = open(stderr_path, "wb") if stderr_path else subprocess.PIPE
    t0 = time.time()
    timed_out = False
    if _STOPPED.is_set():
        raise RuntimeError("the rig was stopped; nothing new starts")
    proc = subprocess.Popen(full, stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                            stdout=out, stderr=err, start_new_session=True)
    _LIVE.add(proc)
    if _STOPPED.is_set():                     # stopped between the check and the start
        kill_all()
    try:
        so, se = proc.communicate(stdin_text.encode() if stdin_text is not None else None, timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)   # unshare --kill-child takes the whole pid namespace with it
        except ProcessLookupError:
            pass
        so, se = proc.communicate()
    finally:
        _LIVE.discard(proc)
        for fh in (out, err):
            if hasattr(fh, "close"):
                fh.close()
    return {"returncode": proc.returncode, "timed_out": timed_out, "seconds": round(time.time() - t0, 2),
            "stdout": (so or b"").decode(errors="replace"), "stderr": (se or b"").decode(errors="replace")}


def kill_all() -> None:
    """Stop every sandbox of this process and refuse to start another."""
    _STOPPED.set()
    for proc in list(_LIVE):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


if __name__ == "__main__":
    if sys.argv[1:] == ["setup"]:
        setup_machine()
    else:
        raise SystemExit(__doc__)
