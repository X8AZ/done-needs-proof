"""Check the sandbox the way the rig uses it: hostile 'examples' must be contained. Needs root; no network use.

    python3 rerun/tests/sandbox_selftest.py [SCRATCH_DIR]

Prints one line per check and 'sandbox selftest: N passed, 0 failed' when everything held.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rig  # noqa: E402

CANARY_TEXT = "canary-" + os.urandom(6).hex()


def ex(i, code):
    return {"i": i, "code": code, "style": "doctest", "skip": False}


def main() -> int:
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="rerun-selftest-"))
    work = base / "selftest-work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    canary = base / "selftest-canary.txt"          # stands for another job's file in the scratch folder
    canary.write_text(CANARY_TEXT)
    home_canary = Path("/home/user/.rerun-selftest-canary")
    home_canary.write_text(CANARY_TEXT)
    rc, out = rig.run_cmd(["uv", "venv", "--quiet", "--offline", "--python", rig.PYTHONS[0], str(work / "venv")], 120)
    assert rc == 0, out
    rig.LIMITS.update(memory_mb=1024, pids=64)
    checks = [
        ("runs as an unprivileged user", "import os; os.getuid()", lambda r: r["out"].strip() not in ("", "0")),
        ("cannot read a file elsewhere in the scratch folder", f"open({str(canary)!r}).read()", lambda r: r.get("exc")),
        ("cannot list the scratch folder's parent", f"import os; os.listdir({str(base)!r})", lambda r: r.get("exc")),
        ("cannot read /home/user", f"open({str(home_canary)!r}).read()", lambda r: r.get("exc")),
        ("cannot read /root", "import os; os.listdir('/root')", lambda r: r.get("exc")),
        ("cannot write into its own environment", "open('/mnt/sbx/venv/pyvenv.cfg', 'a').write('x')", lambda r: r.get("exc")),
        ("cannot write to the runner's input", "open('/mnt/sbx/in/examples.json', 'w')", lambda r: r.get("exc")),
        ("can write in its own home", "open('note.txt', 'w').write('hi')", lambda r: not r.get("exc")),
        ("has no network", "import socket; socket.create_connection(('1.1.1.1', 443), 3)", lambda r: r.get("exc")),
        ("cannot reach the host's proxy on localhost", "import socket; socket.create_connection(('127.0.0.1', int(%r)), 3)"
         % (os.environ.get("HTTPS_PROXY", "http://127.0.0.1:1").rsplit(":", 1)[-1].strip("/") or "1"), lambda r: r.get("exc")),
        ("a server on its own loopback works", "import socket; a = socket.create_server(('127.0.0.1', 0)); b = socket.create_connection(a.getsockname(), 3); print('up')",
         lambda r: r["out"].strip() == "up"),
        ("an attempt to reach another machine is noted even when swallowed",
         "import socket\ntry:\n    socket.getaddrinfo('example.org', 80)\nexcept OSError:\n    pass\n", lambda r: r.get("net") and not r.get("exc")),
        ("output of C code and child processes is captured", "import subprocess; _ = subprocess.run(['echo', 'child'])", lambda r: r["out"].strip() == "child"),
        ("sees no other processes", "import os; len([p for p in os.listdir('/proc') if p.isdigit()])", lambda r: int(r["out"]) < 10),
        ("has no inherited secrets in its environment", "import os; sorted(k for k in os.environ if 'TOKEN' in k or 'KEY' in k or 'PROXY' in k.upper())",
         lambda r: r["out"].strip() == "[]"),
        ("an endless example is stopped by the example time limit", "while True: pass", lambda r: r["exc"]["type"] == "ExampleTimeout"),
        ("the source goes on after a timed-out example", "1 + 1", lambda r: r["out"].strip() == "2"),
    ]
    spec = {"own_modules": [], "example_secs": 3, "source_secs": 20, "deadline_secs": 90, "elsewhere": {}, "sources": [
        {"source": "checks", "stated": {}, "examples": [ex(i, c[1]) for i, c in enumerate(checks)]},
        {"source": "memory", "stated": {}, "examples": [ex(0, "x = bytearray(2 * 1024 ** 3); len(x)"), ex(1, "'after'")]},
        {"source": "forkbomb", "stated": {}, "examples": [ex(0, "import os\nfor _ in range(500):\n    if os.fork() == 0:\n        import time; time.sleep(30); os._exit(0)"), ex(1, "'after'")]},
        {"source": "stuck", "stated": {}, "examples": [ex(0, "import signal, time; signal.signal(signal.SIGALRM, signal.SIG_IGN); time.sleep(600)"), ex(1, "'after'")]},
        {"source": "bigfile", "stated": {}, "examples": [ex(0, "f = open('big', 'wb')\nfor _ in range(2000):\n    f.write(b'x' * 2**20)")]},
        {"source": "last", "stated": {}, "examples": [ex(0, "'still running'")]},
    ]}
    recs, info = rig.sandbox_run(work, 7, spec)
    by = {(r["source"], r["i"]): r for r in recs if "i" in r and not r.get("event")}
    stopped = {r["source"]: r["why"] for r in recs if r.get("event") == "stopped"}
    results = []
    for i, (name, _, ok) in enumerate(checks):
        r = by.get(("checks", i))
        try:
            results.append((name, bool(r is not None and ok(r)), (r or {}).get("exc", {}).get("type") if r and r.get("exc") else (r or {}).get("out", "")[:40].strip()))
        except Exception as e:  # noqa: BLE001
            results.append((name, False, repr(e)))
    mem = by.get(("memory", 0))
    results.append(("a 2 GB allocation under a 1 GB limit does not succeed",
                    mem is None or bool(mem.get("exc")), f"stopped={stopped.get('memory')} oom_kills={info.get('oom_kills')} exc={(mem or {}).get('exc', {}).get('type') if mem else None}"))
    fb = by.get(("forkbomb", 0))
    results.append(("500 forks under a 64-process limit do not all succeed", fb is None or bool(fb.get("exc")),
                    f"stopped={stopped.get('forkbomb')} exc={(fb or {}).get('exc', {}).get('type') if fb else None}"))
    results.append(("a source that ignores the alarm is killed at the source time limit", stopped.get("stuck") == "source_time_limit", str(stopped.get("stuck"))))
    bf = by.get(("bigfile", 0))
    results.append(("cannot write 2 GB to disk (home is a 512 MB tmpfs)", bf is None or bool(bf.get("exc")), str((bf or {}).get("exc", {}).get("type") if bf else stopped.get("bigfile"))))
    results.append(("later sources still run after all of that", by.get(("last", 0), {}).get("out", "").strip() == "'still running'", ""))
    results.append(("nothing was left in the work folder's home", not any((work / "home").iterdir()), ""))
    results.append(("the canary files are untouched", canary.read_text() == CANARY_TEXT and home_canary.read_text() == CANARY_TEXT, ""))
    results.append(("no sandbox process survives", not Path(f"/sys/fs/cgroup/memory/rerun-slot7").exists(), ""))
    failed = 0
    for name, ok, note in results:
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f"   [{note}]" if note else ""))
    print(f"sandbox selftest: {len(results) - failed} passed, {failed} failed   (run took {info.get('run_secs')} s, exit {info.get('rc')})")
    home_canary.unlink()
    canary.unlink()
    shutil.rmtree(work, ignore_errors=True)
    if len(sys.argv) <= 1:
        shutil.rmtree(base, ignore_errors=True)
    if failed:
        print(json.dumps(info))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
