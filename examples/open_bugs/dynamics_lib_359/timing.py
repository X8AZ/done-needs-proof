"""Time of one evaluate() on 200 plain x values, best of 20 rounds of 2000 calls, in microseconds."""

import timeit

import easydynamics.sample_model as sm
import numpy as np

x = np.linspace(-2, 2, 200)
for cls in (sm.Gaussian, sm.Lorentzian, sm.DampedHarmonicOscillator, sm.Voigt, sm.Exponential):
    component = cls()
    best = min(timeit.repeat(lambda c=component: c.evaluate(x), number=2000, repeat=20)) / 2000
    print(f'{cls.__name__}: {best * 1e6:.1f}')
