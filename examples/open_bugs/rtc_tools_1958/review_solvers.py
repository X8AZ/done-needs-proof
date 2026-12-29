"""Open the LP files kept by `review_inputs.py FOLDER` with Gurobi and CPLEX. Prints Gurobi, then CPLEX, for each name."""

import sys, glob, os

d = sys.argv[1]
import gurobipy as g, cplex

env = g.Env(params={"OutputFlag": 0})
for i in range(len(glob.glob(d + "/*.w"))):
    w, l = open(f"{d}/{i}.w").read().split("\n", 1)
    w = float(w)
    r = []
    try:
        m = g.read(f"{d}/{i}.lp", env)
        m.optimize()
        v = m.ObjVal
    except Exception as e:
        v = str(e)[:30]
    r.append(v)
    try:
        c = cplex.Cplex()
        for f in (c.set_log_stream, c.set_error_stream, c.set_warning_stream, c.set_results_stream):
            f(None)
        c.read(f"{d}/{i}.lp")
        c.solve()
        v = c.solution.get_objective_value()
    except Exception as e:
        v = str(e)[:45]
    r.append(v)
    print(l, *("ok" if isinstance(v, float) and abs(v - w) < 1e-4 else f"BAD({v})" for v in r))
