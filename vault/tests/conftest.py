import json
import os
import runpy
import tempfile
from pathlib import Path

import pytest

from vault import age
from vault.sessions import Vault


GUARD, ATTEMPTS = Path(__file__).parent / "no_network", Path(tempfile.mkdtemp()) / "attempts"
runpy.run_path(str(GUARD / "sitecustomize.py"))             # for this program; it acts only while NETWORK_ATTEMPTS is set


@pytest.fixture(autouse=True)
def nothing_outside(tmp_path_factory, monkeypatch):
    """No network, and nothing written to the home folder of whoever runs the tests."""
    monkeypatch.setenv("NETWORK_ATTEMPTS", str(ATTEMPTS))
    monkeypatch.setenv("PYTHONPATH", str(GUARD), prepend=os.pathsep)            # for every program a test starts
    monkeypatch.setenv("COLUMNS", "100000")         # so that a test can look for a whole sentence; the tests of the line breaks set their own
    monkeypatch.setenv("DONE_VAULT_STATE", str(tmp_path_factory.mktemp("state")))
    yield
    used = ATTEMPTS.read_text() if ATTEMPTS.exists() else ""
    ATTEMPTS.unlink(missing_ok=True)
    assert not used, f"vault/ tried to use the network:\n{used}"


def pytest_sessionstart(session):
    for tool in ("age", "age-keygen"):                      # without them nothing can be tested, and that must not look like a pass
        try:
            age.program(tool)
        except age.AgeError as exc:
            pytest.exit(str(exc), 2)


def line(text):
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}) + "\n"


@pytest.fixture
def vault(tmp_path):
    (tmp_path / "usb").mkdir()
    v = Vault(tmp_path / "vault")
    v.init(tmp_path / "usb/recovery.key")
    return v


@pytest.fixture
def log(tmp_path):
    f = tmp_path / "log.jsonl"
    f.write_text("".join(line(f"step {i} of the work, nothing special") for i in range(5)))
    return f


@pytest.fixture
def three(vault, log):
    """A closed session of three pieces."""
    s = vault.start(log)
    vault.add(s)
    for i in range(2):
        with log.open("a") as f:
            f.write(line(f"later part {i}"))
        vault.add(s)
    vault.close(s)
    return s


@pytest.fixture
def calendar(monkeypatch):
    """The stand-in for the stamp servers, for Bitcoin and for a block explorer, on 127.0.0.1 and nowhere else."""
    pytest.importorskip("opentimestamps", reason="pip install -r app/requirements-stamp.txt")
    monkeypatch.setenv("NETWORK_LOOPBACK", "1")
    from app import stamp
    from app.tests.fake_calendar import FakeCalendar
    monkeypatch.setattr(stamp, "LEAST_WORK", 0)                 # its blocks have next to no work in them
    c = FakeCalendar()
    yield c
    c.http.shutdown()
