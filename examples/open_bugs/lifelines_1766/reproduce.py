"""lifelines issue 1766: AalenAdditiveFitter.predict_median is wrong when a survival curve goes back up.

Run with any Python that has lifelines. Exit 0 = the bug is gone, exit 1 = the bug is there.
The first part is the report's example: lifelines' own recidivism data, every person's median against the first time
that person's own predicted curve is at or under 0.5. The second part is two curves small enough to check by eye.
"""

import sys

import numpy as np
import pandas as pd

import lifelines
from lifelines import AalenAdditiveFitter
from lifelines.datasets import load_rossi
from lifelines.utils import qth_survival_time

rossi = load_rossi()
aaf = AalenAdditiveFitter(coef_penalizer=1.0).fit(rossi, "week", "arrest")
curves, median = aaf.predict_survival_function(rossi), np.ravel(aaf.predict_median(rossi))

wrong = 0
for person, (_, curve) in enumerate(curves.items()):
    under = [week for week, value in curve.items() if value <= 0.5]
    first = under[0] if under else np.inf
    if median[person] != first:
        wrong += 1
        print(f"FAIL person {person}: predict_median {median[person]}, first week at or under 0.5: {first}")
print(f"{'FAIL' if wrong else 'ok  '} report: {wrong} of {len(median)} medians wrong")

for values, first in (([1.0, 0.4, 0.6], 1), ([1.0, 0.4, 0.6, 0.3], 1)):
    got = qth_survival_time(0.5, pd.Series(values))
    wrong += got != first
    print(f"{'ok  ' if got == first else 'FAIL'} curve {values}: {got}, first position at or under 0.5: {first}")

print("lifelines from", lifelines.__file__, "with numpy", np.__version__, file=sys.stderr)
sys.exit(1 if wrong else 0)
