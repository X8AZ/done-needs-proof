"""Every component: convert one parameter to an equivalent unit and evaluate again. The curve must not change.

Each parameter is tried with x as a plain array, as scipp in x_unit (meV) and as scipp in ueV.
Exit 0 if every check passes, 1 if not.
"""

import sys
import warnings
from pathlib import Path

import easydynamics
import easydynamics.sample_model as sm
import numpy as np
import scipp as sc

warnings.simplefilter('ignore')
x = np.linspace(-2.0, 2.0, 81)
inputs = {
    'plain': x,
    'scipp meV': sc.array(dims=['x'], values=x, unit='meV'),
    'scipp ueV': sc.array(dims=['x'], values=x * 1000, unit='ueV'),
}
# y_unit 1/meV, so that an amplitude or an area has a unit to convert as well
units = {'x_unit': 'meV', 'y_unit': '1/meV'}
x_based = {'center': 'ueV', 'width': 'ueV', 'area': 'percent'}
cases = [
    (sm.Gaussian, {'area': 2.0, 'center': 0.3, 'width': 0.5}, x_based),
    (sm.Lorentzian, {'area': 2.0, 'center': 0.3, 'width': 0.5}, x_based),
    (sm.DampedHarmonicOscillator, {'area': 2.0, 'center': 0.7, 'width': 0.5}, x_based),
    (
        sm.Voigt,
        {'area': 2.0, 'center': 0.3, 'gaussian_width': 0.4, 'lorentzian_width': 0.5},
        {'center': 'ueV', 'gaussian_width': 'ueV', 'lorentzian_width': 'ueV', 'area': 'percent'},
    ),
    (sm.DeltaFunction, {'area': 2.0, 'center': 0.3}, {'center': 'ueV', 'area': 'percent'}),
    (
        sm.Exponential,
        {'amplitude': 2.0, 'center': 0.3, 'rate': 0.5},
        {'center': 'ueV', 'rate': '1/ueV', 'amplitude': '1/ueV'},
    ),
    (
        sm.StretchedExponential,
        {'area': 2.0, 'center': 0.3, 'relaxation_time': 2.0, 'beta': 0.6},
        {'center': 'ueV', 'relaxation_time': 'ns', 'area': 'percent'},
    ),
    (
        sm.DiffusionDampedMittagLeffler,
        {'scale': 2.0, 'width': 0.5, 'damping': 0.2, 'alpha': 0.7},
        {'width': 'ueV', 'damping': 'ueV', 'scale': 'percent'},
    ),
]

checked = failed = 0


def check(label, build, expected, convert):
    """Evaluate a fresh component after convert(component) on every kind of x."""
    global checked, failed
    wrong = []
    for kind, values in inputs.items():
        component = build()
        convert(component)
        checked += 1
        if not np.allclose(component.evaluate(values), expected[kind], rtol=1e-9, atol=1e-14):
            failed += 1
            wrong.append(kind)
    print(f'{"FAIL" if wrong else "ok  "} {label}', f'({", ".join(wrong)})' if wrong else '')


for cls, arguments, conversions in cases:

    def build(cls=cls, arguments=arguments):
        return cls(**arguments, **units)

    expected = {kind: build().evaluate(values) for kind, values in inputs.items()}
    for name, unit in conversions.items():
        check(
            f'{cls.__name__}.{name} in {unit}',
            build,
            expected,
            lambda c, name=name, unit=unit: getattr(c, name).convert_unit(unit),
        )


def collection():
    """Build a Gaussian on an exponential background."""
    return sm.ComponentCollection(
        components=[
            sm.Gaussian(area=2.0, width=0.5, **units),
            sm.Exponential(amplitude=0.1, rate=0.5, **units),
        ],
        **units,
    )


expected = {kind: collection().evaluate(values) for kind, values in inputs.items()}
check(
    'ComponentCollection, a width, a center and a rate',
    collection,
    expected,
    lambda c: (
        c[0].width.convert_unit('ueV'),
        c[1].rate.convert_unit('1/ueV'),
        c[1].center.convert_unit('ueV'),
    ),
)
print(f'checks failed: {failed} of {checked}')
print('easydynamics from', Path(easydynamics.__file__).resolve().parent.parent)
sys.exit(1 if failed else 0)
