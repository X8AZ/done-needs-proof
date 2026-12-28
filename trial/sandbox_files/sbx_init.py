#!/usr/bin/python3.13 -IS
"""First process inside a sandbox. Started as root by trial/sandbox.py, already in new mount and pid namespaces
(and a new network namespace when the sandbox has no network). It

1. hides every other run: the public work folder is replaced by an empty one holding only this run's folder;
   likewise the shared environments: only the environment this run uses stays visible (another codebase's
   environment can hold a released, already fixed copy of the library under test),
2. gives the run its own /tmp (a folder on disk inside the run's folder), which also hides the scratch area, and its
   own /dev/shm,
3. covers the folders in spec["mask"] (/home, /root, /mnt, ...) with empty read-only tmpfs mounts,
4. brings the private loopback up when the sandbox has no network,
5. drops to the unprivileged user with no capabilities and no_new_privs, then runs the command.

Usage: sbx_init.py '<json spec>'
"""
import fcntl
import json
import os
import socket
import struct
import subprocess
import sys

spec = json.loads(sys.argv[1])
work, public = spec["work"], spec["public"]


def mount(*args):
    subprocess.run(["/usr/bin/mount", *args], check=True)


stage, area = os.path.join(public, "stage"), os.path.join(public, "work")
mount("--bind", work, stage)
mount("-t", "tmpfs", "-o", "mode=755,size=1m", "tmpfs", area)
os.makedirs(work)
mount("--move", stage, work)
if "envs" in spec:
    staged = []
    for n, env_path in enumerate(spec["envs"], 1):
        mount("--bind", env_path, f"{stage}{n}")
        staged.append((f"{stage}{n}", env_path))
    mount("-t", "tmpfs", "-o", "mode=755,size=1m", "tmpfs", os.path.join(public, "envs"))
    for staged_at, env_path in staged:
        os.makedirs(env_path)
        mount("--move", staged_at, env_path)
mount("--bind", os.path.join(work, "tmp"), "/tmp")
mount("-t", "tmpfs", "-o", "mode=1777,size=2g", "tmpfs", "/dev/shm")     # shared memory of its own, not the machine's
for path in spec["mask"]:
    if os.path.isdir(path):
        mount("-t", "tmpfs", "-o", "ro,mode=755,size=1m", "tmpfs", path)
if not spec["net"]:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    flags = struct.unpack("16sH", fcntl.ioctl(s, 0x8913, struct.pack("16sH", b"lo", 0)))[1]
    fcntl.ioctl(s, 0x8914, struct.pack("16sH", b"lo", flags | 1))
    s.close()
os.chdir(spec["cwd"])
os.execve("/usr/bin/setpriv", [
    "setpriv", f"--reuid={spec['uid']}", f"--regid={spec['gid']}", "--clear-groups", "--no-new-privs",
    "--inh-caps=-all", "--bounding-set=-all", "--pdeathsig", "KILL",      # again: changing user clears the first one
    "--", *spec["cmd"]], spec["env"])
