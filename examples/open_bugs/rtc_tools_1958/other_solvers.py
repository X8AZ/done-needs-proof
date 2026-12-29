"""Open the LP files kept by `reproduce.py --more --save FOLDER` with Gurobi and CPLEX (pip versions, size-limited licence)."""

import sys

folder = sys.argv[1]
for eng in ("gurobi", "cplex"):
    ok = []
    out = []
    for i in range(24):
        p = f"{folder}/case{i}.lp"
        want = 9.6614863 if i > 20 else 3.2614863
        try:
            if eng == "gurobi":
                import gurobipy as g

                env = g.Env(params={"OutputFlag": 0})
                m = g.read(p, env)
                m.optimize()
                v = m.ObjVal
            else:
                import cplex

                m = cplex.Cplex()
                for f in (m.set_log_stream, m.set_error_stream, m.set_warning_stream, m.set_results_stream):
                    f(None)
                m.read(p)
                m.solve()
                v = m.solution.get_objective_value()
        except Exception as e:
            v = type(e).__name__ + ": " + str(e)[:50]
        good = not isinstance(v, str) and abs(v - want) < 1e-4
        ok.append(good)
        if not good:
            out.append((i, v))
    print(eng, sum(ok), "of 24 right; not:", out)
import gurobipy, cplex

print(gurobipy.gurobi.version(), cplex.__version__)
