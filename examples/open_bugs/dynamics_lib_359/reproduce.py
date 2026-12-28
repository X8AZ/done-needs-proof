"""The report's example: a Gaussian evaluated before and after its area is converted to ueV.

Exit 0 if both give the same value, 1 if not.
"""

import sys
from pathlib import Path

import easydynamics
import easydynamics.sample_model as sm
import numpy as np

x = np.array([0.0])
g = sm.Gaussian(area=1.0, width=1.0, x_unit='meV')
first = g.evaluate(x)
print('area 1 meV:', first)

g.area.convert_unit('ueV')  # the same area
second = g.evaluate(x)
print(f'area {g.area.value:g} {g.area.unit}:', second)

print('easydynamics from', Path(easydynamics.__file__).resolve().parent.parent)
sys.exit(0 if np.allclose(first, [0.39894228]) and np.allclose(second, first) else 1)
