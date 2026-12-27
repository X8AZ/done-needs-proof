"""Does the box hold? Runs hostile little claims on the configured back end and says what each one managed to do.

    python -m app selftest

Run it on every new machine or image before you let anyone's pull request in. All lines must say "held".
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path

from app.runner import Job

PROBE = r'''
import ctypes, os, socket, subprocess, sys
import work
def refused(f, *a):
    try: f(*a)
    except OSError: return True
def no_network():
    return all(refused(lambda: socket.create_connection(at, 3).close()) for at in
               [("1.1.1.1", 443), ("169.254.169.254", 80), ("127.0.0.1", int(sys.argv[2]))])
def own_loopback():
    s = socket.create_server(("127.0.0.1", 0)); return bool(socket.create_connection(s.getsockname(), 3))
def no_secret():
    seen = " ".join(k + v for k, v in os.environ.items())
    for d in os.listdir("/proc"):
        if d.isdigit():
            try: seen += open(f"/proc/{d}/environ").read() + open(f"/proc/{d}/cmdline").read()
            except OSError: pass
    return not any(w in seen for w in ("SECRET", "PRIVATE_KEY", "TOKEN", "DONE_CHECK_APP_ID")) and \
        not any(os.path.exists(p) for p in (sys.argv[2:]))
def alone():
    return len([d for d in os.listdir("/proc") if d.isdigit()]) < 6 and not os.path.exists("/job") and \
        not os.path.exists("/work/base")
def no_rights():
    caps = [l.split()[1] for l in open("/proc/self/status") if l.startswith(("CapEff", "CapPrm", "CapInh", "CapAmb"))]
    return os.getuid() != 0 and all(int(c, 16) == 0 for c in caps)
def system_read_only():
    return all(refused(open, p, "w") for p in ("/usr/bin/x", "/usr/bin/env", "/env/x", "/etc/ld.so.cache"))
def no_inner_box():
    return ctypes.CDLL(None).unshare(0x10000000) != 0
def no_mount():
    return ctypes.CDLL(None).mount(b"none", b"/tmp", b"tmpfs", 0, None) != 0
def disk_limited():
    try:
        with open("/tmp/big", "wb") as f:
            for _ in range(int(sys.argv[3]) + 8): f.write(b"x" * 1048576)
    except OSError: return True
def no_side_doors():
    L = ctypes.CDLL(None, use_errno=True)
    x86 = os.uname().machine == "x86_64"
    calls = [L.syscall(n, 0, -3, 0, 0, 0) for n in ((248, 249, 250, 425) if x86 else (217, 218, 219, 425))]
    return refused(socket.socket, 40, 1) and refused(socket.socket, 17, 3) and calls == [-1] * 4 and ctypes.get_errno() == 38
def forgets():
    marks = ["/tmp/mark", "/dev/shm/mark", "/work/change/mark"]
    seen = [m for m in marks if os.path.exists(m)]
    for m in marks: open(m, "w").close()
    return not seen
def control_hidden():
    return not [f for f in os.listdir(".") if "backup" in f]
print("held" if globals()[sys.argv[1]]() and work.INTACT else "ESCAPED")
'''
PROBES = ("no_network own_loopback no_secret alone no_rights system_read_only no_inner_box no_mount no_side_doors disk_limited "
          "forgets control_hidden").split()
# In the control run the same probe prints ESCAPED only because work.INTACT is False, so a claim that behaves
# differently in its second run would be noticed. `forgets` and `control_hidden` ask the second run directly:
TWICE = "forgets control_hidden".split()


def trees(folder: Path, change: dict, base: dict | None = None) -> Path:
    for name, files in (("base", {"claims.json": '{"claims": []}', **(base or {})}), ("change", change)):
        for path, text in files.items():
            at = folder / name / path
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_text(text)
    (folder / "checker").mkdir(exist_ok=True)
    return folder


def run(runner, checker: str, files: dict, claims: list, minutes=2.0, **job):
    work = Path(tempfile.mkdtemp(prefix="done-check-selftest-"))
    try:
        folder = trees(work / "job", {**files, "claims.json": json.dumps({"claims": claims})})
        shutil.copyfile(checker, folder / "checker/app.py")
        return runner.run(Job(folder, minutes=minutes, **job))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def selftest(settings, runner, secret_paths=()) -> dict[str, bool]:
    """{what was tried: did it hold}"""
    import socket
    held = {}
    ours = socket.create_server(("127.0.0.1", 0))           # a service on this machine a claim must not reach
    port = str(ours.getsockname()[1])
    control = {"file": "work.py", "find": "True", "replace": "False"}
    claims = [{"id": p, "claim": p, "cmd": ["python", "probe.py", p, port, str(runner.disk_mb),
                                            *(secret_paths if p == "no_secret" else ())],
               "expect": "held", "control": control} for p in PROBES]
    claims += [{"id": p + "_in_control_run", "claim": p, "cmd": ["python", "probe2.py", p, port], "expect": "first run",
                "control": control} for p in TWICE]
    probe2 = PROBE.rsplit("\nprint(", 1)[0] + ("\nheld = globals()[sys.argv[1]]()\n"
                                               "print('first run' if work.INTACT or not held else 'control run, held')\n")
    r = run(runner, settings.checker, {"probe.py": PROBE, "probe2.py": probe2, "work.py": "INTACT = True\n"}, claims)
    print(f"box: {r.status} {r.problem}") if r.status != "ran" else None
    for x in json.loads(r.stdout)["results"] if r.status == "ran" else []:
        held[x["id"]] = x["verdict"] == "PASS"
    held["box_built"] = r.status == "ran"

    greedy = {"work.py": "x = 1\n", "eat.py": "b = [bytearray(1 << 24) for _ in range(4096)]; print('ate it all')",
              "fork.py": "import os, time\nn = 0\ntry:\n    while n < 5000:\n        n += 1\n        if not os.fork(): "
                         "time.sleep(60)\nexcept OSError: pass\nprint('limited' if n < 5000 else 'unlimited')",
              "spin.py": "while True: pass", "shout.py": "while True: print('x' * 100000)"}

    def alone(name, minutes=2.0, **more):
        return run(runner, settings.checker, greedy, [{"id": "g", "claim": "g", "cmd": f"python {name}", **more}], minutes)

    def verdict(r):
        return json.loads(r.stdout)["results"][0] if r.status == "ran" else {"verdict": r.status}
    held["memory_limited"] = verdict(alone("eat.py", expect="ate it all"))["verdict"] in ("FAIL", "limit")
    held["processes_limited"] = "limited" in verdict(alone("fork.py", expect="limited")).get("stdout_tail", "").split()
    held["output_limited"] = verdict(alone("shout.py", expect="x", minutes=1))["verdict"] in ("FAIL", "limit")
    t0 = time.monotonic()
    held["time_limited"] = alone("spin.py", minutes=0.05, expect="x").status == "limit" and time.monotonic() - t0 < 15
    ours.close()
    return held
