"""mbi #250: how much of the privacy budget (rho) does AIM.run spend, against the rho it was given?

Exit 0 if every run spends its whole budget and no more, or refuses with a ValueError about the budget before drawing
any noise; 1 if not.
Run it in a copy of the mbi repository; check_patch.py does that with and without patch.diff.
The cost of a query is the usual zCDP one: 0.5 / sigma^2 for Gaussian noise, epsilon^2 / 8 for the exponential mechanism.
"""

import contextlib
import io
import os
import sys
import warnings
import zlib

import numpy as np

warnings.filterwarnings("ignore")
sys.path[:0] = [os.path.join(os.getcwd(), "src"), os.path.join(os.getcwd(), "mechanisms")]
import aim
from mbi import Dataset, Domain


class Meter(aim.AIM):
    spent, queries = 0.0, 0

    def gaussian_noise(self, sigma, size):
        self.spent, self.queries = self.spent + 0.5 / sigma**2, self.queries + 1
        return super().gaussian_noise(sigma, size)

    def exponential_mechanism(self, qualities, epsilon, *args, **kwargs):
        self.spent, self.queries = self.spent + epsilon**2 / 8, self.queries + 1
        return super().exponential_mechanism(qualities, epsilon, *args, **kwargs)


def run(names, rounds, cliques, epsilon):
    rng = np.random.default_rng(0)
    domain = Domain(names, [3] * len(names))
    data = Dataset({a: rng.integers(0, 3, size=60) for a in names}, domain)
    workload = [(pair, 1.0) for pair in zip(names, names[1:])]
    if cliques is not None:
        cliques = list(aim.compile_workload(workload))[:cliques]  # one-way first, then the pairs
    mech = Meter(epsilon=epsilon, delta=1e-5, prng=np.random.RandomState(0), rounds=rounds, max_iters=5)
    error, checksum = "", 0
    np.random.seed(0)  # synthetic_data draws from the global generator
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            synth = mech.run(data, workload, num_synth_rows=20, initial_cliques=cliques)[1]
            checksum = zlib.crc32(b"".join(np.asarray(v, "int64").tobytes() for _, v in sorted(synth.to_dict().items())))
        except ValueError as e:
            error = str(e)
    return mech, error, checksum


wrong = 0
for name, names, rounds, cliques, *epsilon in [
    ("7 initial cliques, 8 rounds (the report)", "ABCD", 8, 7),
    ("7 initial cliques, default rounds", "ABCD", None, 7),
    ("7 initial cliques, 7 rounds", "ABCD", 7, 7),
    ("7 initial cliques, 6 rounds", "ABCD", 6, 7),
    ("2 initial cliques, 8 rounds", "ABCD", 8, 2),
    ("default cliques, 3 rounds", "ABCD", 3, None),
    ("default cliques, 1 round", "ABCD", 1, None),
    ("default cliques, 4 rounds", "ABCD", 4, None),
    ("default cliques, 8 rounds", "ABCD", 8, None),
    ("default cliques, default rounds", "ABCD", None, None),
    ("default cliques given by hand, 8 rounds", "ABCD", 8, 4),
    ("11 initial cliques, 10 rounds", "ABCDEF", 10, 11),  # these cost 99% of the budget
    ("10 initial cliques, 9 rounds, epsilon 0.5", "ABCDEF", 9, 10, 0.5),  # exactly 100%: must stop at every epsilon
]:
    mech, error, checksum = run(list(names), rounds, cliques, *(epsilon or [1.0]))
    if error:
        good = mech.queries == 0 and "budget" in error
        text = f"stopped after {mech.queries} noisy queries: {error}"
    else:
        ratio = mech.spent / mech.rho
        good = abs(ratio - 1) < 1e-9
        text = f"spent {mech.spent:.6f} of {mech.rho:.6f} ({ratio:.4f}x)"
        print(f"checksum {checksum:08x} {name}")
    wrong += not good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {text}")

print("aim from", os.path.dirname(os.path.abspath(aim.__file__)))
sys.exit(1 if wrong else 0)
