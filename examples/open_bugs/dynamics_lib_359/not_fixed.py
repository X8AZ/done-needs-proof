"""What the patch leaves as it was: Convolution's analytical path reads parameter values without their units."""

import warnings

import easydynamics.sample_model as sm
import numpy as np
from easydynamics.convolution import Convolution

warnings.simplefilter('ignore')
x = np.linspace(-5, 5, 101)
for unit in ('meV', 'ueV'):
    sample = sm.ComponentCollection(components=[sm.Lorentzian(area=1.0, width=0.5)])
    resolution = sm.ComponentCollection(components=[sm.Gaussian(area=1.0, width=0.3)])
    sample[0].width.convert_unit(unit)
    peak = Convolution(energy=x, sample_components=sample, resolution_components=resolution).convolution()[50]
    print(f'Lorentzian width in {unit}, convolved with a Gaussian, at x=0: {peak:.6f}')
