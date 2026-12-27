"""The box holds, on the local back end; and the test that says so can fail."""

import json
import os
import socket

import pytest

from app import runner, selftest
from app.runner import ContainerRunner, LocalRunner
from app.settings import Settings

pytestmark = pytest.mark.skipif(os.geteuid() != 0, reason="the local back end needs root to set limits")
SMALL = dict(memory_mb=512, disk_mb=128, processes=64)


@pytest.mark.parametrize("copy", [False, True], ids=["overlay", "copy"])
def test_every_probe_is_held(copy, tmp_path):
    (tmp_path / "key.pem").write_text("BEGIN PRIVATE KEY")
    held = selftest.selftest(Settings(), LocalRunner(copy=copy, **SMALL), [str(tmp_path / "key.pem")])
    assert len(held) == 18 and all(held.values()), held


HOLES = {
    "network": ("(0 if network else NEWNET)", "0", {"no_network"}),
    "system writable": ("            read_only(place)", "            pass", {"system_read_only"}),
    "sees the backup": ('name.endswith(".done_check_backup")', "False", {"control_hidden_in_control_run"}),
    "inner boxes": ('write("/proc/sys/user/max_user_namespaces", "0")', "pass", {"no_inner_box"}),
    "same copy": ("{} if mode == \"checker\" else {where: where}", "{}", None),
}


@pytest.mark.parametrize("name", HOLES)
def test_the_selftest_notices_a_hole(name, tmp_path, monkeypatch):
    find, replace, wanted = HOLES[name]
    text = runner.CAGE.read_text()
    assert text.count(find) == 1
    text = text.replace(find, replace)
    if name == "network":           # nobody may, or need, switch on the loopback of a network that is not theirs
        text = text.replace('    if mode != "setup-net":\n        loopback_up()\n', "")
    (tmp_path / "cage.py").write_text(text)
    monkeypatch.setattr(runner, "CAGE", tmp_path / "cage.py")
    held = selftest.selftest(Settings(), LocalRunner(**SMALL))
    missed = {k for k, ok in held.items() if not ok}
    assert missed if wanted is None else missed >= wanted, held


NOT_DOCKER = """#!/bin/sh
# Not a container: only enough of `docker run` to start the same command as the same unprivileged user.
[ "$1" = run ] || exit 0
while [ "$1" != python3 ]; do
  case "$1" in --user) user=${2%:*};; --volume) folder=${2%:/job:ro};; esac; shift
done
shift 5
exec unshare -m sh -c 'mount -t tmpfs t /mnt && mkdir /mnt/job && mount --bind "$1" /mnt/job && u=$2 && shift 2 && \\
  exec setpriv --reuid $u --regid $u --clear-groups python3 -I /mnt/job/cage.py job /mnt/job "$@"' sh "$folder" "$user" "$@"
"""


def test_the_container_back_ends_side_of_the_deal(tmp_path, monkeypatch):
    """The container back end's own code, and the box started without root as it would be in a container. Docker and
    gVisor themselves are NOT here: no limit, no kernel separation, nothing about them is shown by this test."""
    (tmp_path / "docker").write_text(NOT_DOCKER)
    (tmp_path / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    claim = {"id": "a", "claim": "a", "cmd": "python show.py", "expect": "1000 4",
             "control": {"file": "work.py", "find": "4", "replace": "5"}}
    files = {"work.py": "X = 4\n", "show.py": "import os, work\nprint(os.getuid(), work.X)\n"}
    r = selftest.run(ContainerRunner(**SMALL), Settings().checker, files, [claim])
    assert (r.status, r.exit) == ("ran", 0), r
    r = selftest.run(ContainerRunner(**SMALL), Settings().checker, {**files, "work.py": "X = 5\n"}, [claim])
    assert (r.status, r.exit) == ("ran", 1), r


def test_the_network_of_set_up_ends_before_the_claims_start(tmp_path):
    server = socket.create_server(("127.0.0.1", 0))
    call = f"import socket; socket.create_connection(('127.0.0.1', {server.getsockname()[1]}), 3); print('reached')"
    claim = {"id": "a", "claim": "a", "cmd": ["python", "-c", call], "expect": "reached"}
    for network, status, verdict in ((True, "ran", "FAIL"), (False, "broken", None)):
        r = selftest.run(LocalRunner(setup_network=network, **SMALL), Settings().checker, {"a": "a"}, [claim],
                         setup=[["python", "-c", call]])
        assert r.status == status, r
        if verdict:
            assert json.loads(r.stdout)["results"][0]["verdict"] == verdict


def test_limits_leave_nothing_behind(tmp_path):
    groups = runner.make_groups(1 << 26, 10)
    assert all(g.is_dir() for g in groups) and runner.remove_groups(groups) is False
    assert not any(g.exists() for g in groups)
