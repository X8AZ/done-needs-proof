"""Inputs tried by the reviewer, who did not write the patch. Run by check_patch.py; exit 0 = none wrong.

Expected values are worked out by hand or from the exact integral, not from pvtrace.
"""

import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
import pvtrace
from pvtrace import Distribution, Luminophore, Ray
from pvtrace.cli.parse import parse
from pvtrace.data import fluro_red, lumogen_f_red_305
from pvtrace.engine.emit import _sample_wavelengths

A = np.array
p = np.random.default_rng(1).uniform(0, 1, 400000)
nm = A([500.0, 510.0, 520.0, 700.0])
flat = np.column_stack((nm, np.ones(4)))


def refined():
    x, y = A([0.0, 1, 4, 10]), A([1.0, 3, 0, 2])
    finer = np.sort(np.r_[x, np.linspace(0.01, 0.99, 50), 6.5])
    return np.abs(Distribution(x, y).lookup(x) - Distribution(finer, np.interp(finer, x, y)).lookup(x)).max()


def truncated():
    x = np.r_[np.linspace(0, 60, 300, endpoint=False), np.linspace(60, 200, 60)]
    d = Distribution(x, np.exp(-(((x - 50) / 20) ** 2)))
    return d.sample(d.lookup(40.0) + p * (d.lookup(80.0) - d.lookup(40.0))).mean()


def truncated_exact():
    q = np.linspace(40, 80, 100001)
    w = np.exp(-(((q - 50) / 20) ** 2))
    return (q * w).sum() / w.sum()


def redshift():
    dye = Luminophore(flat, emission=flat, quantum_yield=1.0)
    ray = Ray(position=(0.0, 0.0, 0.0), direction=(0.0, 0.0, 1.0), wavelength=505.0)
    np.random.seed(0)
    return np.mean([dye.emit(ray, method="redshift").wavelength for _ in range(20000)])


def lamp(vectorised):
    """A light whose spectrum comes from a CSV file named in a YAML scene."""
    with tempfile.TemporaryDirectory() as tmp:
        pd.DataFrame(flat, columns=["x", "y"]).to_csv(Path(tmp) / "lamp.csv")
        (Path(tmp) / "scene.yml").write_text(
            'version: "1.0"\nnodes:\n'
            "  world: {sphere: {radius: 10.0, material: {refractive-index: 1.0}}}\n"
            f"  lamp: {{light: {{mask: {{wavelength: {{spectrum: {{file: {tmp}/lamp.csv}}}}}}}}}}\n"
        )
        light = parse(str(Path(tmp) / "scene.yml")).light_nodes[0].light
    np.random.seed(0)
    return _sample_wavelengths(light.wavelength, 20000).mean() if vectorised else np.mean([light.wavelength() for _ in range(20000)])


def bundled(spectrum):
    """The same dye tabulated every 1 nm and at even steps of energy: the mean should not depend on it."""
    means = [Distribution(x, np.maximum(spectrum(x), 0)).sample(p).mean() for x in (np.arange(400.0, 801.0), 1240 / np.linspace(3.1, 1.55, 2000))]
    return means[1] - means[0]


log_x = np.logspace(-3, 3, 20001)
two_bands = Distribution(A([0.0, 1, 1.1, 9.9, 10, 10.5]), A([1.0, 1, 0, 0, 2, 2]))
dark_ends = Distribution(A([0.0, 5, 6, 10, 30]), A([0.0, 0, 1, 0, 0]))
ones = np.ones(3)
hist = Distribution(A([0.0, 1, 5]), A([1.0, 2, 3]), hist=True)

# name, value, expected, tolerance
checks = [
    ("two bands with a dark gap: lookup(1)", two_bands.lookup(1.0), 1 / 2.15, 1e-9),
    ("two bands with a dark gap: samples inside the gap", np.sum((two_bands.sample(p) > 1.1) & (two_bands.sample(p) < 9.9)), 0, 0),
    ("dark at both ends: lookup(6)", dark_ends.lookup(6.0), 0.2, 1e-9),
    ("1/x over six decades, log grid: lookup(1)", Distribution(log_x, 1 / log_x).lookup(1.0), 0.5, 1e-6),
    ("extra points on the same straight lines: change in lookup", refined(), 0, 1e-9),
    ("lookup docstring's truncated draw, uneven grid: mean", truncated(), truncated_exact(), 0.1),
    ("from_functions with a list x: lookup(1)", Distribution.from_functions([0, 1, 5], [np.ones_like]).lookup(1.0), 0.2, 1e-9),
    ("x as uint8: sample(0.5)", Distribution(A([0, 1, 250], dtype=np.uint8), ones).sample(0.5), 125, 1e-9),
    ("x as float32: sample(0.5)", Distribution(A([0, 1, 5], dtype=np.float32), ones).sample(0.5), 2.5, 1e-6),
    ("x as pandas Series: sample(0.5)", Distribution(pd.Series([0.0, 1, 5]), ones).sample(0.5), 2.5, 1e-9),
    ("Luminophore.emit, redshift from 505 nm: mean", redshift(), 602.5, 2),
    ("lamp file in a YAML scene, one ray at a time: mean", lamp(False), 600, 2),
    ("lamp file in a YAML scene, compiled engine's bulk emission: mean", lamp(True), 600, 2),
    ("bundled Lumogen F Red 305, nm grid against energy grid: difference in mean", bundled(lumogen_f_red_305.emission), 0, 0.05),
    ("bundled Fluorescent Red, nm grid against energy grid: difference in mean", bundled(fluro_red.emission), 0, 0.05),
    ("two points only: sample(0.25)", Distribution(A([2.0, 12.0]), A([1.0, 3.0])).sample(0.25), 4.5, 1e-9),
    ("hist=True, uneven grid: lookup(1)", hist.lookup(1.0), 0.5, 1e-9),
    ("constant (x=None): value", Distribution(None, 2.0)(5.0), 2, 0),
]

wrong = 0
for name, value, expected, tol in checks:
    good = bool(abs(value - expected) <= tol)
    wrong += not good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {value:.4g}, expected {expected:.4g} within {tol:g}")
print(f"{wrong} of {len(checks)} wrong")

# Not judged: y as a pandas Series. pandas lines the two slices up by label, so sampling never worked with one.
series = pd.Series([1.0, 2, 4])
for name, use in (("value at 3", lambda d: d(3.0)), ("sample(0.5)", lambda d: d.sample(0.5))):
    try:
        print(f"y as pandas Series, {name}: {use(Distribution(A([0.0, 1, 5]), series))}")
    except ValueError:
        print(f"y as pandas Series, {name}: ValueError")

print("pvtrace from", pvtrace.__file__)
sys.exit(0 if wrong == 0 else 1)
