import json
import socket
import sys

import pytest

from vault import age
from vault.sessions import Vault


def no_network(event, args):
    """For the whole test run: nothing in vault/ may open a connection. Local pipes between processes are fine."""
    if event in ("socket.getaddrinfo", "socket.gethostbyname") or event == "socket.connect" and getattr(args[0], "family", None) != socket.AF_UNIX:
        raise AssertionError(f"vault/ tried to use the network: {event} {args[1:]}")


sys.addaudithook(no_network)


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
