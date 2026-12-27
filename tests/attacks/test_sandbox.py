"""--wrap really puts the runner's sandbox in front of a claim's command (THREAT_MODEL.md N2): with `unshare -n`
the command has no network. Skipped where `unshare -n` is not permitted (it needs root or user namespaces), which is
why claims.json allows one skipped test for the attack suite."""

from __future__ import annotations

import shutil
import socket
import subprocess
import threading

import pytest

import kit
from kit import PY, build, check


@pytest.mark.skipif(kit.OLD, reason="--wrap does not exist in v0.1")
def test_wrap_with_unshare_cuts_the_network(tmp_path):
    if not shutil.which("unshare") or subprocess.run(["unshare", "-n", "true"], capture_output=True).returncode != 0:
        pytest.skip("`unshare -n` is not available or not permitted here")
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    threading.Thread(target=lambda: [server.accept() for _ in range(4)], daemon=True).start()
    dial = ("import socket\ntry:\n    socket.create_connection(('127.0.0.1', %d), timeout=3)\n    print('connected')\n"
            "except OSError:\n    print('no network')\n" % server.getsockname()[1])
    tree = build(tmp_path, {"notes.md": "x\n"}, [{"id": "N", "claim": "The service answers", "cmd": [PY, "-c", dial],
                                                  "expect": "connected", "control": {"file": "notes.md"}}])
    assert "missing evidence" not in check(tree).details                     # not wrapped: it reaches the listener
    wrapped = check(tree, "--wrap", "unshare -n")
    assert wrapped.rc == 1 and "missing evidence line 'connected'" in wrapped.details, wrapped
