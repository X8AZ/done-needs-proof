"""Python loads this at its start. conftest.py puts this folder on PYTHONPATH, so the guard is in every Python program that a test starts, not
only in pytest itself. Pipes between processes on this machine are fine. Every attempt is also written to a file, because the program could
catch the error; conftest.py looks into that file after each test."""
import os
import socket
import sys


def guard(event, args):
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.sendto") or event in ("socket.connect", "socket.bind") and \
            getattr(args[0], "family", None) != socket.AF_UNIX:
        if not (attempts := os.environ.get("NETWORK_ATTEMPTS")):
            return                              # another part of this repository is being tested
        fd = os.open(attempts, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.write(fd, f"{event} {args[1:]} by {sys.argv}\n".encode())
        os.close(fd)
        raise OSError(f"the tests of vault/ allow no network: {event}")


sys.addaudithook(guard)
