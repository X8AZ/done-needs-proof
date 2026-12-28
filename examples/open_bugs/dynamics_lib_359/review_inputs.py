"""The reviewer's inputs: none is in the report or in other_inputs.py. Written after the patch, by another agent.

Each line compares a curve with the same model written in other units. Exit 0 if every check passes, 1 if not.
Checks marked [guard] passed before the patch and must still pass.
"""

import copy
import sys
import warnings
from pathlib import Path

import easydynamics
import easydynamics.sample_model as sm
import numpy as np
import scipp as sc
from easydynamics.convolution import Convolution
from easyscience.fitting import Fitter

warnings.simplefilter('ignore')
x = np.linspace(-6.0, 6.0, 601)
checked = failed = 0


def check(label, got, expected, rtol=1e-9):
    global checked, failed
    ok = np.allclose(got, expected, rtol=rtol, atol=1e-13)
    checked += 1
    failed += not ok
    print('ok  ' if ok else 'FAIL', label)


def gaussian(**kwargs):
    return sm.Gaussian(**{'area': 2.0, 'center': 0.3, 'width': 0.5, **kwargs})


reference = gaussian().evaluate(x)

# 1-5: evaluate
check('mixed scales, nothing converted: x_unit meV, y_unit 1/ueV', gaussian(y_unit='1/ueV').evaluate(x), reference)

g = gaussian()
g.width.convert_unit('ueV')
check('x as a list', g.evaluate([0.0, 0.5]), gaussian().evaluate([0.0, 0.5]))
data = sc.DataArray(sc.zeros(dims=['e'], shape=[601]), coords={'e': sc.array(dims=['e'], values=x, unit='meV')})
check('x as a DataArray, output scipp', g.evaluate(data, output='scipp').values, reference)

g.convert_x_unit('ueV')
check('convert_x_unit on the component after one width was converted', g.evaluate(x * 1000), reference)

first, second = gaussian(name='a'), gaussian(name='b', width=1.0)
second.width.make_dependent_on('2*w', {'w': first.width})
expected = second.evaluate(x)
first.width.convert_unit('ueV')
check('a width that depends on a converted width', second.evaluate(x), expected)

# 6-7: a copy, and a fit
g = gaussian()
g.width.convert_unit('ueV')
check('a copy of a converted component', copy.copy(g).evaluate(x), reference)

g = gaussian(area=1.5, width=0.7)
g.width.convert_unit('ueV')
Fitter(fit_object=g, fit_function=g.evaluate).fit(x=x, y=reference, weights=np.ones_like(x))
check('a fit with the width in ueV finds 500 ueV', g.width.value, 500.0, rtol=1e-4)

# 8: diffusion model, whose widths depend on D
diffusion = sm.BrownianTranslationalDiffusion(diffusion_coefficient=2e-9, scale=1.0, Q=[0.5, 1.0])
collection = diffusion.create_component_collections()[1]
expected = collection.evaluate(x)
diffusion.diffusion_coefficient.convert_unit('angstrom**2/ps')
check('[guard] a diffusion model with D in angstrom**2/ps', collection.evaluate(x), expected)


# 9 on: Convolution
def convolve(sample, resolution, convert=None, y_unit='dimensionless', **kwargs):
    units = {'x_unit': 'meV', 'y_unit': y_unit}
    parts = [
        sm.ComponentCollection(components=[cls(**arguments, **units) for cls, arguments in side], **units)
        for side in (sample, resolution)
    ]
    if convert:
        for component in (*parts[0], *parts[1]):
            for name in ('area', 'center', 'width', 'gaussian_width', 'lorentzian_width'):
                if name in convert and hasattr(component, name):
                    getattr(component, name).convert_unit('ueV')
    return Convolution(
        energy=x, sample_components=parts[0], resolution_components=parts[1], **units, **kwargs
    ).convolution()


delta = (sm.DeltaFunction, {'area': 1.0, 'center': 0.4})
gauss = (sm.Gaussian, {'area': 1.0, 'center': 0.2, 'width': 0.3})
lorentz = (sm.Lorentzian, {'area': 1.0, 'center': 0.2, 'width': 0.4})
voigt = (sm.Voigt, {'area': 1.0, 'center': 0.2, 'gaussian_width': 0.3, 'lorentzian_width': 0.4})
dho = (sm.DampedHarmonicOscillator, {'area': 1.0, 'center': 3.0, 'width': 0.4})
every = ('area', 'center', 'width', 'gaussian_width', 'lorentzian_width')

for a in (delta, gauss, lorentz, voigt, dho):
    for b in (gauss, lorentz, voigt):
        label = f'Convolution of {a[0].__name__} and {b[0].__name__}, all parameters in ueV'
        check(label, convolve([a], [b], every), convolve([a], [b]))

expected = convolve([lorentz, dho], [gauss])
ratio = expected[450] / expected[310]
for label, got in (
    ('y_unit 1/ueV, nothing converted', convolve([lorentz, dho], [gauss], y_unit='1/ueV')),
    ('every area in ueV', convolve([lorentz, dho], [gauss], ('area',))),
):
    height = got[450] / got[310]
    check(f'[guard] Convolution, DHO height / Lorentzian height {height:.4f}, {label}', height, ratio)
check(
    'Convolution at 100 K (detailed balance), all parameters in ueV',
    convolve([lorentz, dho], [gauss], every, temperature=100.0),
    convolve([lorentz, dho], [gauss], temperature=100.0),
)

print(f'checks failed: {failed} of {checked}')
print('easydynamics from', Path(easydynamics.__file__).resolve().parent.parent)
sys.exit(1 if failed else 0)
