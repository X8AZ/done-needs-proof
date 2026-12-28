"""Why the patch leaves get_equiv_class alone: anjana, by the same authors, uses the index labels it returns.

Runs anjana's k_anonymity (k=3) on one table in three row orders, first with pycanon as it is, then with
get_equiv_class changed to return positions, the shorter fix.
"""

import contextlib
import io
from pathlib import Path

import numpy as np
import pandas as pd
import pycanon
from anjana.anonymity import k_anonymity
from pycanon.anonymity.utils import aux_anonymity

rng = np.random.default_rng(0)
table = pd.DataFrame({"age": rng.integers(20, 24, 60), "zip": rng.integers(0, 4, 60)})
hierarchies = {
    "age": {0: [20, 21, 22, 23], 1: ["*"] * 4},
    "zip": {0: [0, 1, 2, 3], 1: ["*"] * 4},
}
shuffled = table.sample(frac=1, random_state=1)
labels = aux_anonymity.get_equiv_class


def positions(data, quasi_ident):
    return labels(data.reset_index(drop=True), quasi_ident)


for title, function in (("labels (as now)", labels), ("positions", positions)):
    aux_anonymity.get_equiv_class = function
    for order, df in (("default", table), ("shuffled", shuffled), ("filtered", shuffled[shuffled.age > 20])):
        with contextlib.redirect_stdout(io.StringIO()):
            out = k_anonymity(df.copy(), [], ["age", "zip"], 3, 50, hierarchies)
        lost = [c for c in ("age", "zip") if (out[c] == "*").all()]
        print(f"{title}, {order}: {len(out)} of {len(df)} rows kept, columns blanked: {', '.join(lost) or 'none'}")

print(f"pycanon from {Path(pycanon.__file__).parent.parent}")
