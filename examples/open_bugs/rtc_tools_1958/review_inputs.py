"""Reviewer inputs: 42 more models with awkward variable names, exported and solved by HiGHS. Output in review_inputs.txt.

Run like reproduce.py, with an rtc-tools copy on PYTHONPATH. An argument names a folder to keep the LP files in."""

import sys, logging, tempfile, re, shutil, os
from pathlib import Path

sys.argv = [sys.argv[0]] + sys.argv[1:]
import casadi as ca, numpy as np, highspy
from tests.optimization.test_export_lp import HiGHSLinearModel, HiGHSControlTreeModel

logging.disable(logging.CRITICAL)


def solve(p):
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    if h.readModel(str(p)) == highspy.HighsStatus.kError:
        return None
    h.run()
    return (
        h.getObjectiveValue()
        if h.modelStatusToString(h.getModelStatus()) == "Optimal"
        else h.modelStatusToString(h.getModelStatus())
    )


def mk(names, disc=False, ub=2.0, path=False, base=HiGHSLinearModel, neg=False):
    class M(base):
        S = [ca.MX.sym(n) for n in names]
        if path:

            @property
            def path_variables(self):
                return [*super().path_variables, *self.S]

            def path_constraints(self, m):
                return [
                    *super().path_constraints(m),
                    *((self.state(n), 0.6 + 0.1 * i, np.inf) for i, n in enumerate(names)),
                ]

            def path_objective(self, m):
                return super().path_objective(m) + sum((3.0 + i) * self.state(n) for i, n in enumerate(names))
        else:

            @property
            def extra_variables(self):
                return [*super().extra_variables, *self.S]

            def constraints(self, m):
                return [
                    *super().constraints(m),
                    *((self.extra_variable(n, m), 0.6 + 0.1 * i, np.inf) for i, n in enumerate(names)),
                ]

            def objective(self, m):
                return super().objective(m) + sum((3.0 + i) * self.extra_variable(n, m) for i, n in enumerate(names))

        def bounds(self):
            return {**super().bounds(), **{n: (0.0, ub) for n in names}}

        def variable_is_discrete(self, v):
            return disc if v in names else super().variable_is_discrete(v)

    return M


C = [
    ("binary", mk(["p q", "p+q"], True, 1.0)),
    ("integer", mk(["p q", "p*q"], True, 3.0)),
    ("path", mk(["flow in", "flow-in"], path=True)),
    ("path binary", mk(["on/off", "on off"], True, 1.0, True)),
    ("tree ensemble", mk(["p q"], base=HiGHSControlTreeModel)),
    ("tree ensemble path", mk(["p q", "p-q"], path=True, base=HiGHSControlTreeModel)),
]
for ns in [
    [" max"],
    ["max "],
    [" _zero"],
    ["+"],
    ["   "],
    ["1 2"],
    ["inf low"],
    ["e 5"],
    ["2 x"],
    ["(p q)"],
    ["initial_der(p q)"],
    ["p q", "p_q", "p_q__d1"],
    ["free x", "free"],
    ["a b[0]"],
    ["'p"],
    ["#p"],
    ['"p"'],
    ["p:q"],
    ["p;q"],
    [";p"],
    ["p,q"],
    ["p&q"],
    ["p|q"],
    ["p~q"],
    ["p!q"],
    ["p%q"],
    ["p{q}"],
    ["p@q"],
    ["p$q"],
    ["$p"],
    ["p?q"],
    ["p\xa0q"],
    ["p\vq"],
    ["p\fq"],
    ["pü q"],
    ["very long name " * 20],
]:
    C.append((repr(ns)[:50], mk(ns)))
n = 0
for i, (l, M) in enumerate(C):
    with tempfile.TemporaryDirectory() as d:
        try:
            m = M(output_folder=d)
            m.optimize()
            (p,) = Path(d).glob("*.lp")
            v = solve(p)
            w = m.objective_value
            ok = isinstance(v, float) and abs(v - w) < 1e-4
            n += ok
            if len(sys.argv) > 1:
                os.makedirs(sys.argv[1], exist_ok=True)
                shutil.copy(p, f"{sys.argv[1]}/{i}.lp")
                open(f"{sys.argv[1]}/{i}.w", "w").write(f"{w}\n{l}")
            print("ok  " if ok else "FAIL", l, round(w, 4), v)
        except Exception as e:
            print("EXC ", l, type(e).__name__, str(e)[:90])
print(n, "of", len(C))
