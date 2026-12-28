"""Time of one Convolution.convolution() on 200 points, best of 20 rounds of 200 calls, in microseconds."""

import timeit
import warnings

import easydynamics.sample_model as sm
import numpy as np
from easydynamics.convolution import Convolution

warnings.simplefilter('ignore')
x = np.linspace(-2, 2, 200)
for cls in (sm.DeltaFunction, sm.Gaussian, sm.Lorentzian, sm.Voigt, sm.DampedHarmonicOscillator):
    convolver = Convolution(energy=x, sample_components=cls(), resolution_components=sm.Gaussian(width=0.3))
    best = min(timeit.repeat(convolver.convolution, number=200, repeat=20)) / 200
    print(f'{cls.__name__}: {best * 1e6:.0f}')
