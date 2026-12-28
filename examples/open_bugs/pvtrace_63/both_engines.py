"""A whole simulation with an uneven emission table, in the Python tracer and in the compiled engine.

A dye absorbs at 450 nm and emits evenly from 500 to 700 nm, so the light that leaves should average 600 nm.
The compiled engine has to be built first: python -m pvtrace.engine.build. Output, before and after the patch, is in
both_engines.txt.
"""

import warnings

import numpy as np

warnings.simplefilter("ignore")
import pvtrace.engine as engine
from pvtrace import Box, Light, Luminophore, Material, Node, Scene, Sphere
from pvtrace.algorithm import photon_tracer
from pvtrace.light.event import Event

absorption = np.array([[400.0, 100.0], [460.0, 100.0], [470.0, 0.0], [800.0, 0.0]])
emission = np.column_stack(([500.0, 510.0, 520.0, 700.0], np.ones(4)))
dye = Luminophore(absorption, emission=emission, quantum_yield=1.0)
world = Node(name="world", geometry=Sphere(radius=10.0, material=Material(refractive_index=1.0)))
Node(name="slab", geometry=Box((2.0, 2.0, 2.0), material=Material(refractive_index=1.0, components=[dye])), parent=world)
light = Node(name="light", light=Light(wavelength=lambda: 450.0), parent=world)
light.location = (0.0, 0.0, -3.0)
scene = Scene(world)


def leaving(histories):
    """Wavelength of every ray that reaches the edge of the world."""
    return np.array([h[-1][0].wavelength for h in histories if h[-1][1] == Event.EXIT])


np.random.seed(0)
python = leaving([photon_tracer.follow(scene, ray, emit_method="full") for ray in scene.emit(3000)])
compiled = leaving(engine.simulate(scene, 3000, seed=1, emit_method="full", max_events=256).histories())
for name, nm in (("Python tracer", python), ("compiled engine", compiled)):
    print(f"{name}: {nm.size} rays left, mean {nm.mean():.1f} nm (expected 600), {np.mean(nm < 520):.1%} below 520 nm (expected 10%)")
