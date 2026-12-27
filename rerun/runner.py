"""Runs inside the sandbox, as the throwaway user, with the package's own environment and no network.

usage: python -I runner.py EXAMPLES.json     (records are written as JSON lines to the original stdout)

EXAMPLES.json: {"own_modules": [...], "sources": [{"source": str, "examples": [{"i", "code", "style", "skip"}]}],
                "example_secs": 30, "source_secs": 120, "deadline_secs": 600}
One child process per source and per pass, one namespace per source (as doctest does per file). Pass 1 runs
the transcript as published. If statements failed with NameError for names the transcript never defines and
a statement defining the name is known, a second pass runs the same source again with those statements
first. 'stated': the statement is written in the same source outside the transcript (a plain code block,
an import in prose). 'guessed': it is written in another source of the package, or is a conventional alias
(ALIASES), a module of that name, or an attribute of the package. The rig treats a pass that needed only
stated statements as the published example, and one that needed a guess only as a 'repair'.
Standard library only; works on Python 3.9+.
"""
import ast
import io
import json
import os
import select
import signal
import sys
import time
import traceback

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


def child(src, spec, out_fd, prelude_names, pass_no):
    os.setsid()
    try:   # under memory pressure this process goes first, not the driver that reports what happened
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write("1000")
    except OSError:
        pass
    signal.signal(signal.SIGALRM, _alarm)
    emit = lambda rec: os.write(out_fd, (json.dumps(rec) + "\n").encode())  # noqa: E731
    ns = {"__name__": "__main__", "__builtins__": __builtins__}
    real_out = sys.stdout
    prelude = []
    for name in prelude_names:
        cands = [(st, "stated") for st in src.get("stated", {}).get(name, [])]      # written in this source
        cands += [(st, "guessed") for st in spec.get("elsewhere", {}).get(name, [])]  # written in another source
        if name in ALIASES:
            cands.append((ALIASES[name], "guessed"))
        cands.append(("import " + name, "guessed"))
        cands += [("from %s import %s" % (m, name), "guessed") for m in spec.get("own_modules", [])]
        for stmt, how in cands:
            try:
                signal.alarm(spec["example_secs"])
                sys.stdout = io.StringIO()
                exec(stmt, ns)
                if name not in ns:
                    continue
                prelude.append({"name": name, "stmt": stmt, "how": how})
                break
            except BaseException:  # noqa: BLE001
                continue
            finally:
                signal.alarm(0)
                sys.stdout = real_out
    emit({"event": "start", "source": src["source"], "pass": pass_no, "prelude": prelude})
    lost = {}  # name -> index of the failed statement that would have defined it
    for ex in src["examples"]:
        if ex.get("skip"):
            continue
        buf = io.StringIO()
        exc = None
        emit({"event": "begin", "source": src["source"], "pass": pass_no, "i": ex["i"]})
        t0 = time.time()
        sys.stdout = buf
        try:
            signal.alarm(spec["example_secs"])
            run_cell(ex["code"], ex["style"], ns, "<example %d>" % ex["i"])
        except BaseException as e:  # noqa: BLE001  (SystemExit and KeyboardInterrupt in examples are results too)
            exc = e
        finally:
            signal.alarm(0)
            sys.stdout = real_out
        rec = {"source": src["source"], "pass": pass_no, "i": ex["i"], "secs": round(time.time() - t0, 3)}
        try:
            text = buf.getvalue()
        except Exception:  # noqa: BLE001
            text = ""
        rec["out"] = text[:MAX_OUT]
        if len(text) > MAX_OUT:
            rec["out_truncated"] = len(text)
        if exc is not None:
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
            if isinstance(exc, NameError) and rec["exc"]["name"] in lost:
                rec["cascade_of"] = lost[rec["exc"]["name"]]
            for nm in defined_names(ex["code"]):
                if nm not in ns:
                    lost.setdefault(nm, rec.get("cascade_of", ex["i"]))
        emit(rec)
    emit({"event": "end", "source": src["source"], "pass": pass_no})
    os._exit(0)


def main():
    spec = json.load(open(sys.argv[1], encoding="utf-8"))
    out_fd = os.dup(1)
    devnull = os.open(os.devnull, os.O_RDWR)
    os.dup2(devnull, 1)
    os.dup2(devnull, 0)
    emit = lambda rec: os.write(out_fd, (json.dumps(rec) + "\n").encode())  # noqa: E731
    deadline = time.time() + spec["deadline_secs"]
    for src in spec["sources"]:
        prelude_names = []
        for pass_no in (1, 2, 3):
            if time.time() > deadline - 2:
                emit({"event": "deadline", "source": src["source"], "pass": pass_no})
                break
            r, w = os.pipe()
            pid = os.fork()
            if pid == 0:
                os.close(r)
                try:
                    child(src, spec, w, prelude_names, pass_no)
                finally:
                    os._exit(1)
            os.close(w)
            limit = min(spec["source_secs"], deadline - time.time())
            t0 = time.time()
            missing, buf, status, eof = [], b"", None, False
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
                        e = rec.get("exc")
                        if e and e["type"] == "NameError" and e.get("name") and "cascade_of" not in rec \
                                and e["name"] not in prelude_names and e["name"] not in missing:
                            missing.append(e["name"])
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
            if not missing or status:
                break
            prelude_names = prelude_names + missing
    emit({"event": "all_done"})


if __name__ == "__main__":
    main()
