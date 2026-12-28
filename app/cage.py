"""The box a claim runs in. One file, standard library only, run with `python -I`; it never imports the rest of the app.

    cage.py job <folder> <settings.json text>     the whole run: set-up commands, then the checker (level 1)
    cage.py claim -- <command...>                 one claim (level 2); the checker starts this through its --wrap option
    cage.py setup|setup-net|checker -- <command...>    the other level 2 boxes, started by level 1 itself

Level 1 holds the checker. Level 2, inside it, holds one run of one claim: it cannot see, signal or write to the
checker, has no network at all, and works on its own throw-away copy of the pull request, so nothing a claim writes
survives into its next run (a claim cannot remember "I have run before, so this must be the control").

Both levels are fresh user, mount, process, network, IPC and host-name namespaces with a read-only system, private
/tmp and no privileges. Memory, process-count and time limits are set from outside, by the runner that starts level 1.
"""

import ctypes
import json
import os
import re
import resource
import shlex
import shutil
import signal
import struct
import subprocess
import sys

UID = 1000                                  # who everything is, seen from inside
SETUP_FAILED, CAGE_FAILED = 90, 91          # exit codes of level 1 that are not the checker's own 0, 1 or 2
SYSTEM = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32")
ETC = ("ld.so.cache", "ld.so.conf", "ld.so.conf.d", "alternatives", "ssl/certs", "ca-certificates", "mime.types",
       "localtime", "fonts", "nsswitch.conf")
WORK, BASE, ENV = "/work/change", "/work/base", "/env"

NEWNS, NEWUTS, NEWIPC, NEWUSER, NEWPID, NEWNET = 0x20000, 0x4000000, 0x8000000, 0x10000000, 0x20000000, 0x40000000
NOSUID, NODEV, BIND, REC, PRIVATE = 2, 4, 0x1000, 0x4000, 0x40000
libc = ctypes.CDLL(None, use_errno=True)


def call(name, *args):
    if getattr(libc, name)(*args) != 0:
        raise OSError(ctypes.get_errno(), f"{name}: {os.strerror(ctypes.get_errno())} {args}")


def mount(source, target, kind=None, flags=0, options=None):
    call("mount", *(None if a is None else os.fsencode(a) for a in (source, target, kind)),
         ctypes.c_ulong(flags), None if options is None else options.encode())


def read_only(path):
    """Read-only, no set-uid programs, no devices: for this mount and every mount below it."""
    class Attr(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("set", "clear", "propagation", "userns")]
    attr = Attr(1 | 2 | 4, 0, 0, 0)
    if libc.syscall(442, -100, os.fsencode(path), 0x8000, ctypes.byref(attr), ctypes.sizeof(attr)) != 0:
        # No mount_setattr here (Linux before 5.12, perhaps gVisor): the old call, which covers this one mount only.
        mount(None, path, flags=BIND | 32 | 1 | NOSUID | NODEV)


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def drop_root(uid):
    """Real root exists only here, and only when the local runner started us. Give it up for good."""
    os.setgroups([])
    os.setresgid(uid, uid, uid)
    os.setresuid(uid, uid, uid)
    call("prctl", 4, 1, 0, 0, 0)            # PR_SET_DUMPABLE: we must still be able to write our own uid map
    call("prctl", 1, signal.SIGKILL, 0, 0, 0)       # if the app is killed, nothing it started runs on
    if os.getppid() != int(os.environ.pop("CAGE_APP")):     # and if it was killed before that line, nobody would tell us
        os._exit(CAGE_FAILED)


def enter(show, copies, scratch_mb, network=False, writable=()):
    """Move this process into new namespaces whose root holds only: the system (read-only), `show` (read-only,
    {inside: outside}; those also in `writable` are not), private writable copies of `copies`, and an empty /tmp. Returns in process 1 of the new box;
    the calling process stays outside, waits, and exits with the box's exit code."""
    sources = {**{p: p for p in SYSTEM}, **{f"/etc/{p}": f"/etc/{p}" for p in ETC}, **show}
    links = {p: os.readlink(p) for p in SYSTEM if os.path.islink(p)}
    sources = {to: at for to, at in sources.items() if to not in links and os.path.exists(at)}
    if os.getuid() == 0:
        # The folders may lie under a path only root can walk, so hand them over by mount, not by name.
        os.unshare(NEWNS)
        mount(None, "/", flags=REC | PRIVATE)
        given = {to: os.open(at, os.O_PATH) for to, at in {**show, **copies}.items()}
        mount("tmpfs", "/tmp", "tmpfs", options="mode=755,size=1m")
        for n, (to, fd) in enumerate(given.items()):
            os.mkdir(f"/tmp/{n}")
            mount(f"/proc/self/fd/{fd}", f"/tmp/{n}", flags=BIND)
            os.close(fd)
        spots = {to: f"/tmp/{n}" for n, to in enumerate(given)}
        sources.update({to: spots[to] for to in show})
        copies = {to: spots[to] for to in copies}
        drop_root(int(os.environ.pop("CAGE_UID")))
    outer_uid, outer_gid = os.getuid(), os.getgid()
    os.unshare(NEWUSER | NEWNS | NEWPID | NEWIPC | NEWUTS | (0 if network else NEWNET))
    write("/proc/self/setgroups", "deny")
    write("/proc/self/uid_map", f"{UID} {outer_uid} 1")
    write("/proc/self/gid_map", f"{UID} {outer_gid} 1")
    child = os.fork()
    if child:
        code = os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])
        os._exit(code if code >= 0 else 128 - code)

    call("prctl", 1, signal.SIGKILL, 0, 0, 0)       # PR_SET_PDEATHSIG: if the outside dies, so does the whole box
    call("sethostname", b"claim", 5)
    mount(None, "/", flags=REC | PRIVATE)
    root = "/tmp"
    # Held open by number: the next line hides whatever lies under /tmp by name.
    fds = {to: os.open(at, os.O_PATH) for to, at in sources.items()}
    copy_fds = {to: os.open(at, os.O_PATH) for to, at in copies.items()}
    mount("tmpfs", root, "tmpfs", NOSUID | NODEV, "mode=755,size=4m")
    for to, fd in fds.items():
        place = root + to
        if os.path.isdir(f"/proc/self/fd/{fd}"):
            os.makedirs(place, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(place), exist_ok=True)
            write(place, "")
        mount(f"/proc/self/fd/{fd}", place, flags=BIND | REC)
        if to not in writable:
            read_only(place)
    for path, target in links.items():
        os.symlink(target, root + path)
    os.makedirs(root + "/proc")
    mount("proc", root + "/proc", "proc", NOSUID | NODEV | 8)
    os.makedirs(root + "/dev/shm")
    for name in ("null", "zero", "full", "random", "urandom"):
        write(f"{root}/dev/{name}", "")
        mount(f"/dev/{name}", f"{root}/dev/{name}", flags=BIND)
    for name, target in (("fd", "/proc/self/fd"), ("stdin", "/proc/self/fd/0"), ("stdout", "/proc/self/fd/1"),
                         ("stderr", "/proc/self/fd/2")):
        os.symlink(target, f"{root}/dev/{name}")
    # Everything writable shares one size-limited scratch disk in memory; /tmp and /dev/shm are folders of it.
    os.makedirs(root + "/scratch")
    mount("tmpfs", root + "/scratch", "tmpfs", NOSUID | NODEV, f"mode=755,size={scratch_mb}m")
    for name in ("tmp", "shm", "env"):
        os.mkdir(f"{root}/scratch/{name}")
    os.makedirs(root + "/tmp")
    mount(root + "/scratch/tmp", root + "/tmp", flags=BIND)
    mount(root + "/scratch/shm", root + "/dev/shm", flags=BIND)
    if ENV not in fds:
        os.makedirs(root + ENV)
        mount(root + "/scratch/env", root + ENV, flags=BIND)
    for n, (to, fd) in enumerate(copy_fds.items()):
        os.makedirs(root + to)
        upper, over = f"{root}/scratch/up{n}", f"{root}/scratch/over{n}"
        os.mkdir(upper), os.mkdir(over)
        try:
            if os.environ.get("CAGE_COPY"):
                raise OSError("asked to copy")
            mount("overlay", root + to, "overlay", NOSUID | NODEV,
                  f"userxattr,lowerdir=/proc/self/fd/{fd},upperdir={upper},workdir={over}")
        except OSError:                             # a kernel without this overlay: make a real copy instead
            shutil.copytree(f"/proc/self/fd/{fd}", upper, symlinks=True, dirs_exist_ok=True)
            mount(upper, root + to, flags=BIND)
    write(root + "/etc/passwd", f"claim:x:{UID}:{UID}::/tmp:/bin/sh\nroot:x:0:0::/:/bin/false\n")
    write(root + "/etc/group", f"claim:x:{UID}:\nroot:x:0:\n")
    write(root + "/etc/hosts", "127.0.0.1 localhost claim\n::1 localhost\n")
    if network and os.path.exists("/etc/resolv.conf"):
        shutil.copyfile("/etc/resolv.conf", root + "/etc/resolv.conf")
    # Keep the disk, lose the name: its overlay folders would tell a claim which file the checker has just broken.
    call("umount2", os.fsencode(root + "/scratch"), 2)
    os.rmdir(root + "/scratch")
    for fd in (*fds.values(), *copy_fds.values()):
        os.close(fd)
    os.chdir(root)
    call("pivot_root", b".", b".")
    call("umount2", b".", 2)                        # MNT_DETACH: the old root is gone
    os.chdir("/")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (scratch_mb << 20,) * 2)


def loopback_up():
    """127.0.0.1 inside the box, so a test may start its own server and talk to it."""
    import fcntl
    import socket
    with socket.socket() as s:
        fcntl.ioctl(s, 0x8914, struct.pack("16sH14s", b"lo", 1, b""))       # SIOCSIFFLAGS, IFF_UP


# Kernel doors that no namespace closes. Sockets of any other family are refused: a virtual machine's AF_VSOCK leads
# to its host whatever network the box has. Kernel keyrings outlive a box: a claim could leave a note for the next.
# The rest is there because no claim needs it and it is where kernels have been broken.
SOCKETS = (1, 2, 10, 16)                            # unix, IPv4, IPv6, netlink
#           kernel's name of the machine, socket(), refused: add_key request_key keyctl perf_event_open bpf userfaultfd io_uring*
FILTERS = {"x86_64": (0xC000003E, 41, (248, 249, 250, 298, 321, 323, 425, 426, 427)),
           "aarch64": (0xC00000B7, 198, (217, 218, 219, 241, 280, 282, 425, 426, 427))}


def close_side_doors():
    """A system-call filter, inherited by everything started from here on. No filter for this machine: no run."""
    machine, socket_call, refused = FILTERS[os.uname().machine]
    load, equal, at_least, end = 0x20, 0x15, 0x35, 0x06
    no_such_call, no_such_family, allow = 0x50000 | 38, 0x50000 | 97, 0x7FFF0000
    rules = [(load, 0, 0, 4), (equal, 1, 0, machine), (end, 0, 0, no_such_call),        # 32-bit calls have other numbers
             (load, 0, 0, 0), (at_least, 0, 1, 0x40000000), (end, 0, 0, no_such_call)]  # and so has the x32 set
    for number in refused:
        rules += [(equal, 0, 1, number), (end, 0, 0, no_such_call)]
    rules += [(equal, 1, 0, socket_call), (end, 0, 0, allow), (load, 0, 0, 16)]
    for family in SOCKETS:
        rules += [(equal, 0, 1, family), (end, 0, 0, allow)]
    rules.append((end, 0, 0, no_such_family))
    code = ctypes.create_string_buffer(b"".join(struct.pack("=HBBI", *rule) for rule in rules))
    call("prctl", 22, 2, struct.pack("@HP", len(rules), ctypes.addressof(code)), 0, 0)      # PR_SET_SECCOMP


def no_privileges():
    """Every capability gone, none to be regained: what follows is an ordinary user of an empty box."""
    call("prctl", 38, 1, 0, 0, 0)                   # PR_SET_NO_NEW_PRIVS
    head = (ctypes.c_uint32 * 2)(0x20080522, 0)
    call("capset", head, (ctypes.c_uint32 * 6)())
    close_side_doors()


def supervise(argv, **kwargs):
    """Process 1's job: run one program, collect orphans, and end with its exit code (which ends all the rest)."""
    try:
        p = subprocess.Popen(argv, **kwargs)
    except OSError as exc:
        print(f"cannot start {argv[0]}: {exc}", file=sys.stderr)
        return 126
    while True:
        pid, status = os.wait()
        if pid == p.pid:
            code = os.waitstatus_to_exitcode(status)
            return code if code >= 0 else 128 - code


def environment():
    return {"PATH": ENV + "/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/tmp",
            "TMPDIR": "/tmp", "LANG": "C.UTF-8", "CI": "true", "DONE_CHECK_APP": "1", "PYTHONDONTWRITEBYTECODE": "1"}


def level2(argv, mode):
    """Start one command in a box of its own inside this one, and end with its exit code.

    claim    the pull request's files (a private copy), /env read-only, no network
    setup    the base branch's files (a private copy), /env writable; "setup-net" keeps level 1's network
    checker  nothing but the checker, to ask it its version
    """
    size, env, extra = int(os.environ["CAGE_MB"]), environment(), json.loads(os.environ.get("CAGE_SETUP_ENV", "{}"))
    where = {"claim": WORK, "checker": "/"}.get(mode, BASE)
    setup = mode.startswith("setup")
    enter({ENV: ENV, **({"/job": "/job"} if mode == "checker" else {})}, {} if mode == "checker" else {where: where},
          size, mode == "setup-net", (ENV,) if setup else ())
    if mode != "setup-net":
        loopback_up()
    if mode == "claim":
        # The checker leaves the original beside the file it breaks. Seen from inside a claim, that would say "this
        # is the control run", and a check could fail on purpose; so the claim does not get to see it.
        for folder, _, names in os.walk(where):
            for name in names:
                if name.endswith(".done_check_backup"):
                    os.unlink(os.path.join(folder, name))
    write("/proc/sys/user/max_user_namespaces", "0")    # no boxes inside the box: less kernel within reach
    os.chdir(where)
    no_privileges()
    os._exit(supervise(argv, env={**env, **(extra if setup else {})}, stdin=subprocess.DEVNULL))


def job(folder, settings):
    s, copy = json.loads(settings), os.environ.get("CAGE_COPY")
    if s.get("cgroup_procs"):
        for path in s["cgroup_procs"]:              # joined while still root, before anything of the author's runs
            write(path, str(os.getpid()))
    setup = [c if isinstance(c, list) else shlex.split(c) for c in s["setup"]]
    enter({"/job": folder}, {WORK: folder + "/change", BASE: folder + "/base"}, s["disk_mb"],
          bool(setup) and s["setup_network"])
    os.environ.clear()                              # settings for level 2 travel in the environment from here on
    os.environ.update(environment(), CAGE_MB=str(s["disk_mb"]), CAGE_SETUP_ENV=json.dumps(s["setup_env"]))
    if copy:
        os.environ["CAGE_COPY"] = "1"
    python = sys.executable

    def boxed(*argv, mode="claim"):
        return subprocess.run([python, "-I", "/job/cage.py", mode, "--", *argv], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)

    if setup:                                       # the base branch's commands, on the base branch's files
        for argv in [["python3", "-m", "venv", "--system-site-packages", ENV], *setup]:
            p = boxed(*argv, mode="setup-net" if s["setup_network"] else "setup")
            if p.returncode:
                sys.stderr.write(f"set-up command failed (exit {p.returncode}): {shlex.join(argv)}\n"
                                 + p.stdout.decode("utf-8", "replace")[-3000:])
                os._exit(SETUP_FAILED)
        if s["setup_network"]:
            os.unshare(NEWNET)                      # the network ends here, before any file of the author is read
        if os.path.exists(ENV + "/bin/python"):
            python = ENV + "/bin/python"
    os.chdir("/work")
    probe = boxed("true")                           # a box that cannot be built must not look like a failed claim
    if probe.returncode:
        sys.stderr.write("the inner box could not be built: " + probe.stdout.decode("utf-8", "replace")[-2000:])
        os._exit(CAGE_FAILED)

    # The base branch's checker grades, if it is new enough to understand a baseline; otherwise the app's own copy.
    checker = "/job/checker/app.py"
    if os.path.isfile("/job/checker/base.py"):
        version = boxed(python, "-I", "/job/checker/base.py", "--version", mode="checker").stdout.decode("utf-8", "replace")
        found = re.match(r"done_check (\d+)\.(\d+)", version)
        if found and (int(found[1]), int(found[2])) >= (0, 2):
            checker = "/job/checker/base.py"
    no_privileges()
    wrap = shlex.join([sys.executable, "-I", "/job/cage.py", "claim", "--"])
    os._exit(supervise([python, "-I", checker, "--claims", WORK + "/claims.json", "--baseline", BASE,
                        "--approved-by", ",".join(s["approved_by"]), "--wrap", wrap, "--json",
                        *(["--require-review"] if s["require_review"] else [])], stdin=subprocess.DEVNULL))


def main():
    mode, rest = sys.argv[1], sys.argv[2:]
    try:
        if mode == "job":
            job(*rest)
        level2(rest[1:], mode)
    except BaseException as exc:                    # includes the half-built box of a forked child: never carry on
        print(f"cage failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.stderr.flush()
        os._exit(CAGE_FAILED)


if __name__ == "__main__":
    main()
