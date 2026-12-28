"""Where claims run. A back end takes one prepared folder and gives back what the checker printed; nothing else.

Both back ends start the same `cage.py`. They differ in what surrounds it:

    LocalRunner      this machine, limits set with control groups. Needs root to set the limits, then gives root up.
    ContainerRunner  a new container per pull request (gVisor by default), deleted afterwards. WRITTEN, NEVER RUN:
                     the machine this was built on has no container daemon. `python -m app selftest` proves or
                     disproves it on yours, and must pass before you let strangers in.

No secret is handed over by either: the environment is built from nothing, and the folder holds only the two trees,
the checker and the cage.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

CAGE = Path(__file__).with_name("cage.py")
MAX_OUTPUT = 8 << 20          # bytes the checker may print; a report is far smaller


@dataclass
class Job:
    """One run. `folder` holds base/, change/ and checker/app.py (and checker/base.py if the base branch has one)."""
    folder: Path
    approved_by: list = field(default_factory=list)
    require_review: bool = False
    setup: list = field(default_factory=list)      # commands from the BASE branch's configuration
    minutes: float = 30


@dataclass
class Ran:
    """status: 'ran' (the checker finished), 'limit' (stopped: time, memory or output), 'broken' (not the author's doing)."""
    status: str
    exit: int | None = None
    stdout: str = ""
    problem: str = ""
    seconds: float = 0.0


class LocalRunner:
    """copy=True makes real copies of the trees instead of overlays: slower, for kernels that refuse overlays."""
    name = "local"
    uid = 61234                # who the cage becomes; owns nothing else on this machine

    def __init__(self, memory_mb=2048, disk_mb=1024, processes=256, setup_network=False, setup_env=None,
                 copy=False):
        self.memory_mb, self.disk_mb, self.processes = memory_mb, disk_mb, processes
        self.setup_network, self.setup_env, self.copy = setup_network, setup_env or {}, copy

    def describe(self) -> str:
        return (f"{self.name}: new unprivileged namespaces, no network for claims, {self.memory_mb} MB memory, "
                f"{self.disk_mb} MB scratch disk, {self.processes} processes")

    def cage_env(self) -> dict:
        return {"CAGE_COPY": "1"} if self.copy else {}

    # -- the two things a back end decides -----------------------------------------------------------------------
    def start(self, job: Job, settings: dict, out, err):
        if os.geteuid() != 0:
            raise RuntimeError("the local back end needs root to set memory and process limits (it then drops root)")
        groups = make_groups(self.memory_mb << 20, self.processes)
        settings["cgroup_procs"] = [str(g / "cgroup.procs") for g in groups]
        p = subprocess.Popen([sys.executable, "-I", str(CAGE), "job", str(job.folder), json.dumps(settings)],
                             env={"CAGE_UID": str(self.uid), "CAGE_APP": str(os.getpid()), **self.cage_env()},
                             stdin=subprocess.DEVNULL, stdout=out, stderr=err, cwd="/", start_new_session=True)
        p.groups = groups
        return p

    def finish(self, p) -> bool:
        """Kill whatever is left and remove the limits. True if the memory limit was hit."""
        p.kill()
        p.wait()
        return remove_groups(p.groups)

    # -- the same for every back end -----------------------------------------------------------------------------
    def run(self, job: Job) -> Ran:
        shutil.copyfile(CAGE, job.folder / "cage.py")
        settings = {"approved_by": job.approved_by, "require_review": job.require_review, "setup": job.setup,
                    "setup_network": self.setup_network, "setup_env": self.setup_env, "disk_mb": self.disk_mb}
        if os.geteuid() == 0:                       # the cage's user must own the trees to be able to break a file
            for folder, dirs, files in os.walk(job.folder):
                for name in (".", *dirs, *files):
                    os.chown(os.path.join(folder, name), self.uid, self.uid, follow_symlinks=False)
        t0, stopped = time.monotonic(), ""
        out_file, err_file = job.folder.with_name("stdout"), job.folder.with_name("stderr")
        with open(out_file, "wb") as out, open(err_file, "wb") as err:
            p = self.start(job, settings, out, err)
            try:
                while p.poll() is None and not stopped:
                    time.sleep(0.05)
                    if time.monotonic() - t0 > job.minutes * 60:
                        stopped = f"the run took longer than {job.minutes:g} minutes and was stopped"
                    elif max(out_file.stat().st_size, err_file.stat().st_size) > MAX_OUTPUT:
                        stopped = "the run printed too much and was stopped"
            finally:
                code = p.poll()
                out_of_memory = self.finish(p)
        seconds = round(time.monotonic() - t0, 1)
        text = out_file.read_bytes()[:MAX_OUTPUT].decode("utf-8", "replace")
        notes = err_file.read_bytes()[-3000:].decode("utf-8", "replace").strip()
        if not stopped and code in (0, 1, 2):
            return Ran("ran", code, text, "memory limit hit during the run" if out_of_memory else "", seconds)
        if not stopped and out_of_memory:
            stopped = f"the run used more than {self.memory_mb} MB of memory and was stopped"
        if stopped:
            return Ran("limit", code, "", stopped, seconds)
        return Ran("broken", code, "", notes or f"the runner ended with exit code {code}", seconds)


class ContainerRunner(LocalRunner):
    name = "container"
    uid = 65532

    def __init__(self, image="done-check-runner", runtime="runsc", setup_docker_network="", cpus=2, **kwargs):
        super().__init__(setup_network=bool(setup_docker_network), **kwargs)
        self.image, self.runtime, self.docker_network, self.cpus = image, runtime, setup_docker_network, cpus

    def describe(self) -> str:
        return f"{super().describe()}; container runtime {self.runtime}, image {self.image}"

    def command(self, job: Job, settings: dict, name: str) -> list[str]:
        network = self.docker_network if job.setup and self.setup_network else "none"
        user = f"{self.uid}:{self.uid}" if os.geteuid() == 0 else f"{os.getuid()}:{os.getgid()}"
        # The unconfined lines let an unprivileged user build the inner boxes (new user namespaces, its own /proc).
        # Under runsc they widen what reaches gVisor's own kernel, not the machine's. Under plain runc they widen
        # what reaches the machine's kernel: do not use runc for strangers' code.
        return ["docker", "run", "--rm", "--name", name, "--runtime", self.runtime, "--network", network,
                "--read-only", "--user", user, "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--security-opt", "seccomp=unconfined", "--security-opt", "apparmor=unconfined",
                "--security-opt", "systempaths=unconfined",
                "--memory", f"{self.memory_mb}m", "--memory-swap", f"{self.memory_mb}m",
                "--pids-limit", str(self.processes), "--cpus", str(self.cpus), "--log-driver", "none",
                "--tmpfs", "/tmp:rw,mode=1777,size=16m", "--volume", f"{job.folder}:/job:ro",
                *(f"--env={k}={v}" for k, v in self.cage_env().items()), self.image,
                "python3", "-I", "/job/cage.py", "job", "/job", json.dumps(settings)]

    def start(self, job, settings, out, err):
        name = f"done-check-{uuid.uuid4().hex[:12]}"
        p = subprocess.Popen(self.command(job, settings, name), env=docker_env(), stdin=subprocess.DEVNULL, stdout=out,
                             stderr=err, start_new_session=True)
        p.container = name
        return p

    def finish(self, p) -> bool:
        subprocess.run(["docker", "kill", p.container], env=docker_env(), capture_output=True, timeout=60)
        p.kill()
        p.wait()
        return p.returncode == 137


def docker_env() -> dict:
    return {k: os.environ[k] for k in ("PATH", "HOME", "DOCKER_HOST") if k in os.environ}


# -- control groups ------------------------------------------------------------------------------------------------

def make_groups(memory: int, processes: int) -> list[Path]:
    """One new group per limit (version 1) or one for both (version 2). Fails rather than run without limits."""
    root, name = Path("/sys/fs/cgroup"), f"done-check-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    if (root / "cgroup.controllers").exists():
        (root / "cgroup.subtree_control").write_text("+memory +pids")
        group = root / name
        group.mkdir()
        (group / "memory.max").write_text(str(memory))
        if (group / "memory.swap.max").exists():
            (group / "memory.swap.max").write_text("0")
        (group / "pids.max").write_text(str(processes))
        return [group]
    mine = dict(line.split(":", 2)[1:] for line in Path("/proc/self/cgroup").read_text().splitlines())
    groups = []
    for kind, limit, value in (("memory", "memory.limit_in_bytes", memory), ("pids", "pids.max", processes)):
        group = root / kind / mine.get(kind, "/").strip("/") / name
        for old in group.parent.glob("done-check-*"):       # left by an app that was killed
            if not Path("/proc", old.name.split("-")[2]).exists():
                remove_groups([old])
        group.mkdir()
        (group / limit).write_text(str(value))
        groups.append(group)
    return groups


def remove_groups(groups: list[Path]) -> bool:
    out_of_memory = False
    for group in groups:
        for _ in range(200):
            pids = (group / "cgroup.procs").read_text().split()
            for pid in pids:
                try:
                    os.kill(int(pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if not pids:
                break
            time.sleep(0.05)
        for events in ("memory.oom_control", "memory.events"):
            if (group / events).exists():
                counts = dict(ln.split()[:2] for ln in (group / events).read_text().splitlines())
                out_of_memory |= int(counts.get("oom_kill", 0)) > 0
        group.rmdir()
    return out_of_memory
