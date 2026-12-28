"""mbi #250: inputs the reviewer tried that the report does not mention. check_patch.py --review runs this.

Run in a copy of the mbi repository. Prints, for each input, the share of the budget spent, how many noisy queries were
made and how the run ended. Gaussian noise is read from the scale handed to the random generator itself.
"""

import contextlib
import io
import os
import sys
import warnings

import numpy as np

warnings.filterwarnings("ignore")
sys.path[:0] = [os.path.join(os.getcwd(), "src"), os.path.join(os.getcwd(), "mechanisms")]
import aim
from mbi import Dataset, Domain


class Recorder:
    def __init__(self):
        self.rng, self.sigmas = np.random.RandomState(0), []

    def normal(self, loc, sigma, size):
        self.sigmas.append(float(sigma))
        return self.rng.normal(loc, sigma, size)

    def choice(self, n, p):
        return self.rng.choice(n, p=p)


class Meter(aim.AIM):
    epsilons = ()

    def exponential_mechanism(self, qualities, epsilon, *args, **kwargs):
        self.epsilons += (epsilon,)
        return super().exponential_mechanism(qualities, epsilon, *args, **kwargs)


ONE = [("a",), ("b",), ("c",), ("d",)]
TWO = [("a", "b"), ("b", "c"), ("c", "d")]
SEVEN = ONE + TWO
PAIRS = [(cl, 1.0) for cl in TWO]

for name, cliques, rounds, workload, options in [
    ("10 cliques, 9 rounds, epsilon 1", SEVEN + ONE[:3], 9, PAIRS, {}),
    ("10 cliques, 9 rounds, epsilon 0.5", SEVEN + ONE[:3], 9, PAIRS, {"epsilon": 0.5}),
    ("11 cliques, 10 rounds", SEVEN + ONE, 10, PAIRS, {}),
    ("80 cliques, default rounds", ONE * 20, None, PAIRS, {}),
    ("the same clique three times", ONE[:1] * 3, 8, PAIRS, {}),
    ("cliques as a tuple", tuple(SEVEN), 8, PAIRS, {}),
    ("cliques as a set", set(SEVEN), 8, PAIRS, {}),
    ("cliques as dict keys", dict.fromkeys(SEVEN).keys(), 8, PAIRS, {}),
    ("cliques as a generator", (cl for cl in SEVEN), 8, PAIRS, {}),
    ("cliques as an empty list", [], 8, PAIRS, {}),
    ("a clique outside the workload", [("a", "c")], 8, PAIRS, {}),
    ("one three-way clique", [("a", "b", "c")], 8, PAIRS, {}),
    ("two-way cliques only", TWO, 8, PAIRS, {}),
    ("a workload of one-way cliques", None, 8, [(cl, 1.0) for cl in ONE], {}),
    ("a workload without c and d", SEVEN, 8, PAIRS[:1], {}),
    ("rounds 4.5", None, 4.5, PAIRS, {}),
    ("rounds 0", None, 0, PAIRS, {}),
    ("rounds -1", None, -1, PAIRS, {}),
    ("epsilon 10", SEVEN, 8, PAIRS, {"epsilon": 10.0}),
    ("epsilon 0.01", SEVEN, 8, PAIRS, {"epsilon": 0.01}),
    ("a very small max_model_size", SEVEN, 8, PAIRS, {"max_model_size": 1e-4}),
    ("delta 0", None, 8, PAIRS, {"delta": 0}),
]:
    rng = np.random.default_rng(0)
    data = Dataset({a: rng.integers(0, 3, size=60) for a in "abcd"}, Domain(list("abcd"), [3] * 4))
    recorder = Recorder()
    mech = Meter(**{"epsilon": 1.0, "delta": 1e-5, **options}, prng=recorder, rounds=rounds, max_iters=5)
    np.random.seed(0)
    end = "finished"
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            mech.run(data, workload, 20, cliques)
        except Exception as e:
            end = f"{type(e).__name__}: {e}"
    queries = len(recorder.sigmas) + len(mech.epsilons)
    spent = sum(0.5 / s**2 for s in recorder.sigmas) + sum(e**2 / 8 for e in mech.epsilons)
    share = f"spent {spent / mech.rho:.4f}x in {queries} noisy queries" if queries else "no noisy query"
    last = f", last sigma {recorder.sigmas[-1]:.3g}" if queries else ""
    print(f"{name}: {share}{last}; {end}")

print("aim from", os.path.dirname(os.path.abspath(aim.__file__)))
