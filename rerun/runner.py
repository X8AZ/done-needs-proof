"""Runs inside the sandbox, as the throwaway user, with the package's own environment and no network.

usage: python -P -s runner.py EXAMPLES.json     (records are written as JSON lines to the original stdout)

EXAMPLES.json: {"own_modules": [...], "sources": [{"source": str, "examples": [{"i", "code", "style", "skip"}]}],
                "example_secs": 30, "source_secs": 120, "deadline_secs": 600}
One child process per source and per pass, one namespace per source (as doctest does per file).
  pass 1   the transcript as published
  blocks   only when pass 1 left an example failing or not matching and the page also has python code blocks
           without prompts: the whole page again, with those blocks executed in their place. That is the page
           as a reader would follow it, so the rig accepts this pass as the published example.
  prelude  only when names are still undefined and a statement defining them is known: the page again with
           those statements first. 'stated': the statement is written in the same source (an import in prose).
           'guessed': it is written in another source of the package, or is a conventional alias (ALIASES), a
           module of that name, an attribute of the package, or a class or function defined in one of its
           modules. A pass that needed a guess is only a 'repair'.
Records also say when an example tried to use the network ('net', seen by an audit hook, so a library that
swallows the error is still noticed), when a Python 2 print statement was rewritten to run at all ('py2_print'),
and which failed or skipped statement an example depends on ('cascade_of').
Standard library only; works on Python 3.9+.
"""
import ast
import builtins
import ctypes
import io
import json
import os
import re
import select
import signal
import sys
import time
import traceback
import warnings

ALIASES = {
    "np": "import numpy as np", "numpy": "import numpy", "pd": "import pandas as pd", "plt": "import matplotlib.pyplot as plt",
    "mpl": "import matplotlib as mpl", "sp": "import scipy as sp", "nx": "import networkx as nx", "xr": "import xarray as xr",
    "tf": "import tensorflow as tf", "jnp": "import jax.numpy as jnp", "sns": "import seaborn as sns",
    "da": "import dask.array as da", "dd": "import dask.dataframe as dd", "pl": "import polars as pl",
    "sm": "import statsmodels.api as sm", "u": "import astropy.units as u", "ak": "import awkward as ak",
    "nn": "import torch.nn as nn", "F": "import torch.nn.functional as F", "gpd": "import geopandas as gpd",
    "pa": "import pyarrow as pa", "sym": "import sympy as sym", "cp": "import cupy as cp", "ma": "import numpy.ma as ma",
    "pprint": "from pprint import pprint", "Path": "from pathlib import Path", "datetime": "import datetime",
    "Decimal": "from decimal import Decimal", "Fraction": "from fractions import Fraction",
}
MAX_OUT = 20000
NET = [False]


def _audit(event, args):
    """Notes attempts to reach another machine; there is no network here, and some libraries hide the failure."""
    try:
        if event in ("socket.getaddrinfo", "socket.gethostbyname"):
            host = args[0]
        elif event == "socket.connect":
            host = args[1][0] if isinstance(args[1], tuple) else "localhost"
        else:
            return
        host = host.decode() if isinstance(host, bytes) else str(host or "localhost")
        if not (host.startswith("127.") or host in ("localhost", "::1", "0.0.0.0", "::", os.uname().nodename)):
            NET[0] = True
    except Exception:  # noqa: BLE001
        pass


class Capture:
    """Standard output of an example, taken at file-descriptor level so that prints from C code, child
    processes and code that asks sys.stdout for its fileno() behave as they do at a terminal."""

    def __init__(self):
        self.fd = os.memfd_create("out") if hasattr(os, "memfd_create") else os.open("/tmp/out", os.O_RDWR | os.O_CREAT)
        os.dup2(self.fd, 1)
        self.libc = ctypes.CDLL(None)

    def start(self):
        os.dup2(self.fd, 1)
        os.ftruncate(self.fd, 0)
        os.lseek(self.fd, 0, os.SEEK_SET)
        sys.stdout = sys.__stdout__ = io.TextIOWrapper(io.FileIO(1, "w", closefd=False), encoding="utf-8",
                                                       errors="backslashreplace", write_through=True)

    def stop(self):
        try:
            sys.stdout.flush()
        except Exception:  # noqa: BLE001
            pass
        self.libc.fflush(None)
        size = os.fstat(self.fd).st_size
        return os.pread(self.fd, MAX_OUT * 4, 0).decode("utf-8", "replace").replace("\r\n", "\n"), size


def fix_print(code):
    """'print x, y' -> 'print(x, y)', line by line; None when nothing changed or it still does not compile."""
    new = re.sub(r"^((?:.*[:;])?[ \t]*)print[ \t]+(?![=(])(.+?)[ \t]*$", r"\1print(\2)", code, flags=re.M)
    new = re.sub(r"^((?:.*[:;])?[ \t]*)print[ \t]+(\(.+\).*?[^)\s].*|\(.+\)[ \t]*[%.,\[].*)$", r"\1print(\2)", new, flags=re.M)
    if new == code:
        return None
    try:
        ast.parse(new)
        return new
    except SyntaxError:
        return None


class ExampleTimeout(BaseException):
    pass


def _alarm(signum, frame):
    raise ExampleTimeout("example time limit")


def defined_names(code):
    """Names a statement would have bound at top level, used to tell a cascade from a missing import."""
    names = set()
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return names
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                names.add((a.asname or a.name).split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        else:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                    names.add(sub.id)
    return names


def loaded_names(code):
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set()
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def acted_on(code):
    """'client.connect()' -> {'client'}: what a failed call was meant to change. Also 'with store:' and the calls
    inside its block: when the block failed, the object was not brought into the state the page goes on from."""
    try:
        todo = list(ast.parse(code).body)
    except SyntaxError:
        return set()
    out = set()
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.If, ast.Try, ast.While)):
            todo += n.body
            for item in getattr(n, "items", []):
                if isinstance(item.context_expr, ast.Name):
                    out.add(item.context_expr.id)
            continue
        n = n.value if isinstance(n, ast.Expr) else None
        while isinstance(n, (ast.Call, ast.Attribute)):
            n = n.func if isinstance(n, ast.Call) else n.value
        if isinstance(n, ast.Name) and not hasattr(builtins, n.id):
            out.add(n.id)
    return out


FILE_NAME = re.compile(r"""['"]([\w./~-]+\.(?:h5|hdf5?|csv|tsv|txt|fits?|png|jpe?g|gif|tiff?|nc|json|ya?ml|npy|npz|xlsx?|parquet|"""
                       r"""zip|gz|mp4|avi|wav|las|dat|pdf|xml|cif|pdb|db|sqlite|mat|pkl|root|nii|bam|fa|fasta|shp|geojson|reg))['"]""")
SHOWS_ERROR = re.compile(r"Traceback \(|^\s*(?:\w+\.)*\w*(?:Error|Exception|Interrupt|Exit)\b", re.M)


def strip_magic(code):
    """'%timeit x = f()' and 'timeit x = f()' still tell which names the line would have bound."""
    out = []
    for ln in code.split("\n"):
        t = ln.lstrip()
        for pre in ("%%timeit", "%timeit", "%time", "timeit", "time"):
            if t.startswith(pre + " "):
                t = t[len(pre) + 1:]
                while t.startswith("-"):          # options such as -n 10 -r 3
                    parts = t.split(None, 2)
                    t = parts[2] if len(parts) > 2 and parts[1].isdigit() else (parts[1] if len(parts) > 1 else "")
                break
        out.append(t)
    return "\n".join(out)


def run_cell(code, style, ns, fname):
    """Execute one example the way the prompt it was written at would."""
    if style == "doctest":
        try:
            exec(compile(code + "\n", fname, "single"), ns)
            return
        except SyntaxError:
            tree = ast.parse(code)  # several statements after one prompt: fall through to cell semantics
    else:
        tree = ast.parse(code)
    last = tree.body[-1] if tree.body else None
    show = style == "ipython" and isinstance(last, ast.Expr) and not code.rstrip().endswith(";")
    if show:
        body = ast.Module(body=tree.body[:-1], type_ignores=[])
        exec(compile(body, fname, "exec"), ns)
        value = eval(compile(ast.Expression(last.value), fname, "eval"), ns)
        if value is not None:
            ns["_"] = value
            print(repr(value))
    else:
        exec(compile(tree, fname, "exec"), ns)


def where_defined(name, own_modules, limit=4, max_files=4000):
    """['from maggma.stores import MongoStore', ...]: imports to try for a class or function that the package
    defines at the top level of one of its modules. Reads source text only; outer packages come first."""
    if len(name) < 3 or not name.isidentifier():
        return []
    pat = re.compile(r"^(?:class|(?:async )?def) %s\b" % re.escape(name), re.M)
    found, seen = [], 0
    for top in own_modules:
        if not top.isidentifier():
            continue
        base = next((d for d in (os.path.join(p, top) for p in sys.path if p) if os.path.isdir(d)), None)
        for folder, dirs, files in os.walk(base) if base else ():
            dirs[:] = sorted(d for d in dirs if d.isidentifier() and d not in ("tests", "test", "testing", "__pycache__"))
            for f in sorted(files):
                if not f.endswith(".py") or f.startswith("test_") or f in ("conftest.py", "setup.py", "__main__.py"):
                    continue
                seen += 1
                if seen > max_files:
                    break
                try:
                    with open(os.path.join(folder, f), encoding="utf-8", errors="replace") as fh:
                        if not pat.search(fh.read()):
                            continue
                except OSError:
                    continue
                parts = [top] + [p for p in os.path.relpath(folder, base).split(os.sep) if p != "."]
                parts += [] if f == "__init__.py" else [f[:-3]]
                found += [".".join(parts[:k]) for k in range(2, len(parts) + 1)]
    mods = sorted(dict.fromkeys(found), key=lambda m: ("._" in m, m.count("."), m))
    return ["from %s import %s" % (m, name) for m in mods[:limit]]


def undefined_builtin(code, ns, exc, src, spec):
    """'ascii.write(...)' with no import of ascii fails on the builtin function of that name, not with NameError."""
    if not isinstance(exc, (AttributeError, TypeError)):
        return None
    for nm in sorted(loaded_names(code)):
        if nm not in ns and hasattr(builtins, nm) and (nm in src.get("stated", {}) or nm in spec.get("elsewhere", {})) \
                and re.search(r"\b%s\." % re.escape(nm), code):
            return nm
    return None


def child(src, spec, out_fd, prelude_names, pass_no, blocks):
    os.setsid()
    sys.addaudithook(_audit)
    try:   # under memory pressure this process goes first, not the driver that reports what happened
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write("1000")
    except OSError:
        pass
    signal.signal(signal.SIGALRM, _alarm)
    emit = lambda rec: os.write(out_fd, (json.dumps(rec) + "\n").encode())  # noqa: E731
    ns = {"__name__": "__main__", "__builtins__": __builtins__}
    cap = Capture()
    cap.start()
    prelude = []
    for name in prelude_names:
        cands = [(st, "stated") for st in src.get("stated", {}).get(name, [])]      # written in this source
        cands += [(st, "guessed") for st in spec.get("elsewhere", {}).get(name, [])]  # written in another source
        if name in ALIASES:
            cands.append((ALIASES[name], "guessed"))
        cands += [(st, "stated") for st in src.get("stated", {}).get("*", [])]
        cands.append(("import " + name, "guessed"))
        cands += [("from %s import %s" % (m, name), "guessed") for m in spec.get("own_modules", [])]
        cands += [(st, "guessed") for st in where_defined(name, spec.get("own_modules", []))]
        for stmt, how in cands:
            try:
                signal.alarm(spec["example_secs"])
                cap.start()
                exec(stmt, ns)
                if name not in ns:
                    continue
                prelude.append({"name": name, "stmt": stmt, "how": how})
                break
            except BaseException:  # noqa: BLE001
                continue
            finally:
                signal.alarm(0)
    emit({"event": "start", "source": src["source"], "pass": pass_no, "prelude": prelude, "blocks": blocks})
    # name -> index of the statement that failed (or was not run) and would have bound it. A name stays
    # 'lost' even if an older value is still bound: what follows would be computed from the wrong object.
    lost = {}
    for ex in src["examples"]:
        if ex["style"] == "block" and not blocks:
            continue
        if ex.get("skip"):
            for nm in defined_names(strip_magic(ex["code"])):
                lost[nm] = ex["i"]
            continue
        stale = [lost[n] for n in sorted(loaded_names(ex["code"])) if n in lost]
        exc = None
        code, py2 = ex["code"], False
        NET[0] = False
        emit({"event": "begin", "source": src["source"], "pass": pass_no, "i": ex["i"]})
        t0 = time.time()
        caught = []
        cap.start()
        try:
            signal.alarm(spec["example_secs"])
            with warnings.catch_warnings(record=bool(ex.get("warn"))) as caught:
                if ex.get("warn"):
                    warnings.simplefilter("always")
                try:
                    run_cell(code, ex["style"], ns, "<example %d>" % ex["i"])
                except SyntaxError as e:
                    fixed = fix_print(code) if "print" in (e.msg or "") else None
                    if not fixed:
                        raise
                    code, py2 = fixed, True
                    run_cell(code, ex["style"], ns, "<example %d>" % ex["i"])
        except BaseException as e:  # noqa: BLE001  (SystemExit and KeyboardInterrupt in examples are results too)
            exc = e
        finally:
            signal.alarm(0)
        text, size = cap.stop()
        rec = {"source": src["source"], "pass": pass_no, "i": ex["i"], "secs": round(time.time() - t0, 3)}
        for w in caught or []:
            text += "%s%s: %s\n" % ("" if not text or text.endswith("\n") else "\n", w.category.__name__, w.message)
        rec["out"] = text[:MAX_OUT]
        if len(text) > MAX_OUT:
            rec["out_truncated"] = size
        if NET[0]:
            rec["net"] = True
        if py2:
            rec["py2_print"] = True
        if exc is not None:
            absent = [f for f in FILE_NAME.findall(ex["code"]) if not os.path.exists(os.path.expanduser(f))]
            if absent:
                rec["absent_files"] = absent[:5]
            try:
                msg = str(exc)
            except Exception:  # noqa: BLE001
                msg = "<unprintable>"
            if isinstance(exc, SyntaxError):
                msg = exc.msg or msg
            rec["exc"] = {"type": type(exc).__name__, "module": type(exc).__module__, "msg": msg[:2000],
                          "name": getattr(exc, "name", None) if isinstance(getattr(exc, "name", None), str) else None,
                          "errno": getattr(exc, "errno", None) if isinstance(getattr(exc, "errno", None), int) else None,
                          "bases": [c.__name__ for c in type(exc).__mro__[1:4]]}
            try:
                cause = "".join(traceback.format_exception_only(type(exc.__cause__ or exc.__context__),
                                                                exc.__cause__ or exc.__context__)) if (exc.__cause__ or exc.__context__) else ""
                rec["exc"]["msg_chain"] = cause[:500]
            except Exception:  # noqa: BLE001
                pass
            missing = rec["exc"]["name"] if isinstance(exc, NameError) else undefined_builtin(code, ns, exc, src, spec)
            if missing and missing not in lost:
                rec["missing_name"] = missing
            if isinstance(exc, NameError) and rec["exc"]["name"] in lost:
                rec["cascade_of"] = lost[rec["exc"]["name"]]
            elif stale:
                rec["cascade_of"] = min(stale)
            # an error the page shows on purpose leaves the object as it was; any other may not
            for nm in defined_names(code) | (set() if SHOWS_ERROR.search(ex.get("want") or "") else acted_on(code)):
                lost[nm] = rec.get("cascade_of", ex["i"])
        elif stale:
            rec["cascade_of"] = min(stale)          # ran, but on something an earlier failure left stale
            for nm in defined_names(code):
                lost[nm] = rec["cascade_of"]
        elif NET[0] and not re.match(r"\s*(?:import|from)\s", code):
            for nm in defined_names(code):      # ran, but whatever it fetched is missing
                lost[nm] = ex["i"]
        else:
            for nm in defined_names(code):
                lost.pop(nm, None)
        emit(rec)
    emit({"event": "end", "source": src["source"], "pass": pass_no})
    os._exit(0)


def bare(s):
    return re.sub(r"\s+", "", s or "")


def main():
    spec = json.load(open(sys.argv[1], encoding="utf-8"))
    out_fd = os.dup(1)
    devnull = os.open(os.devnull, os.O_RDWR)
    os.dup2(devnull, 1)
    os.dup2(devnull, 0)
    emit = lambda rec: os.write(out_fd, (json.dumps(rec) + "\n").encode())  # noqa: E731
    deadline = time.time() + spec["deadline_secs"]
    for src in spec["sources"]:
        prelude_names, blocks = [], False
        has_blocks = any(ex["style"] == "block" for ex in src["examples"])
        wants = {ex["i"]: ex.get("want", "") for ex in src["examples"] if not ex.get("skip")}
        for pass_no in (1, 2, 3, 4):
            if time.time() > deadline - 2:
                emit({"event": "deadline", "source": src["source"], "pass": pass_no})
                break
            r, w = os.pipe()
            pid = os.fork()
            if pid == 0:
                os.close(r)
                try:
                    child(src, spec, w, prelude_names, pass_no, blocks)
                finally:
                    os._exit(1)
            os.close(w)
            limit = min(spec["source_secs"], deadline - time.time())
            t0 = time.time()
            missing, buf, status, eof, off = [], b"", None, False, False
            while True:
                left = limit - (time.time() - t0)
                if left <= 0:
                    break
                ready, _, _ = select.select([r], [], [], min(left, 1.0))
                if ready:
                    chunk = os.read(r, 65536)
                    if not chunk:
                        eof = True
                        break
                    buf += chunk
                    *full, buf = buf.split(b"\n")
                    for line in full:
                        os.write(out_fd, line + b"\n")
                        try:
                            rec = json.loads(line)
                        except ValueError:
                            continue
                        if "i" in rec and "event" not in rec and (rec.get("exc") or wants.get(rec["i"])
                                                                  and bare(rec.get("out")) != bare(wants[rec["i"]])):
                            off = True
                        nm = rec.get("missing_name")
                        if nm and nm not in prelude_names and nm not in missing:
                            missing.append(nm)
            os.close(r)
            done, st = os.waitpid(pid, os.WNOHANG)
            t1 = time.time()
            while done == 0 and eof and time.time() - t1 < 5:   # the pipe closed: the child is exiting
                time.sleep(0.02)
                done, st = os.waitpid(pid, os.WNOHANG)
            if done == 0:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    pass
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
                _, st = os.waitpid(pid, 0)
                status = "source_time_limit" if time.time() < deadline - 2 else "package_time_limit"
            elif os.WIFSIGNALED(st):
                status = "signal_%d" % os.WTERMSIG(st)
            elif os.WEXITSTATUS(st) != 0:
                status = "exit_%d" % os.WEXITSTATUS(st)
            try:
                os.killpg(pid, signal.SIGKILL)  # anything the source left running
            except OSError:
                pass
            if status:
                emit({"event": "stopped", "source": src["source"], "pass": pass_no, "why": status})
            if status:
                break
            if off and has_blocks and not blocks:
                blocks = True
                continue
            if not missing:
                break
            prelude_names = prelude_names + missing
    emit({"event": "all_done"})


if __name__ == "__main__":
    main()
