"""The report's example: a model with an extra variable named "p q" or "p+q", exported to LP and solved by HiGHS.

Run it with rtc-tools' src and its root folder on PYTHONPATH (check_patch.py does this). The model is the one in the
project's own tests, as in the report. Exit 0 if HiGHS finds the optimum RTC-Tools found for every name, 1 if not.
--more tries every character the project lists as rejected by LP readers, and two names that end up equal.
--save FOLDER keeps the LP files, to give to another solver.
"""

import logging
import shutil
import sys
import tempfile
from pathlib import Path

import casadi as ca
import highspy
import numpy as np
from tests.optimization.test_export_lp import HiGHSLinearModel

logging.disable(logging.CRITICAL)


def export(names, folder):
    """Solve the model with one extra variable for each name; return the optimum and the LP file."""

    class Model(HiGHSLinearModel):
        symbols = [ca.MX.sym(name) for name in names]

        @property
        def extra_variables(self):
            return [*super().extra_variables, *self.symbols]

        def bounds(self):
            return {**super().bounds(), **{name: (1.0, 2.0) for name in names}}

        def constraints(self, ensemble_member):
            return [(self.extra_variable(n, ensemble_member), 1.5 + 0.1 * i, np.inf) for i, n in enumerate(names)]

        def objective(self, ensemble_member):
            extra = [(3.0 + i) * self.extra_variable(n, ensemble_member) for i, n in enumerate(names)]
            return super().objective(ensemble_member) + sum(extra)

    problem = Model(output_folder=folder)
    problem.optimize()
    (path,) = Path(folder).glob("*.lp")
    return problem.objective_value, path


def solve(path):
    highs = highspy.Highs()
    highs.setOptionValue("output_flag", False)
    if highs.readModel(str(path)) == highspy.HighsStatus.kError:
        return None, "HiGHS cannot read the file"
    highs.run()
    value = highs.getObjectiveValue()
    return value, f"HiGHS {highs.modelStatusToString(highs.getModelStatus())} {value:.4f}"


cases = [["p q"], ["p+q"]]
if "--more" in sys.argv:
    cases = [[f"p{c}q"] for c in " \t\r\n\\:+-*/^<>=()[]'\"#"] + [["p q", "p_q"], ["p_q", "p q"], ["p+q", "p-q"]]
bad = 0
for number, names in enumerate(cases):
    with tempfile.TemporaryDirectory() as folder:
        expected, path = export(names, folder)
        value, text = solve(path)
        written = path.read_text().split("Subject To")[0].split("x__t8 + 3 ")[1].strip()
        if "--save" in sys.argv:
            shutil.copy(path, Path(sys.argv[sys.argv.index("--save") + 1]) / f"case{number}.lp")
    good = value is not None and abs(value - expected) < 1e-5
    bad += not good
    label = ", ".join(map(repr, names))
    print(f"{'ok  ' if good else 'FAIL'} {label}: RTC-Tools {expected:.4f}, {text}; written as {written!r}")
print(f"{len(cases) - bad} of {len(cases)} right")
sys.exit(1 if bad else 0)
