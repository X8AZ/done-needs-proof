"""gradunwarp #28: the Jacobian intensity correction mixes up the x and y derivatives.

Needs an importable gradunwarp (for example PYTHONPATH=<clone>). Exit 0 if every line is right, 1 if any is wrong.
Coefficients here are made up; the arithmetic they lead to is exact.
"""
import contextlib
import io
import math
import os
import sys
import tempfile

import nibabel as nib
import numpy as np

from gradunwarp.core.coeffs import Coeffs
from gradunwarp.core.unwarp_resample import Unwarper, eval_siemens_jacobian_mult
from gradunwarp.core.utils import CoordsVector as CV

bad = 0


def check(what, got, right, tol):
    global bad
    ok = all(abs(g - right) <= tol for g in got)
    bad += not ok
    print("%s %s: %s, right answer %.3f" % ("ok   " if ok else "WRONG", what, " to ".join("%.3f" % g for g in got), right))


def coeffs(entries):
    arrays = {k: np.zeros((6, 6)) for k in ("alpha_x", "alpha_y", "alpha_z", "beta_x", "beta_y", "beta_z")}
    for name, n, m, value in entries:
        arrays[name][n, m] = value
    return Coeffs(R0_m=0.25, **arrays)


def unwarp(vol, affine, cf, **options):
    """Unwarper.run() as the command line calls it, on a 5 mm grid of +-150 mm."""
    here = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        try:
            nib.save(nib.Nifti1Image(vol, affine), "in.nii")
            u = Unwarper(vol, affine, "siemens", cf, "in.nii")
            u.fovmin, u.fovmax, u.numpoints = -.15, .15, 61
            for name, value in options.items():
                setattr(u, name, value)
            with contextlib.redirect_stdout(io.StringIO()):
                u.run()
        finally:
            os.chdir(here)
    return u.out


# 1. The report's call: x, y, z displacements of 0.1x, 0.2y, 0.3z.
x, y, z = np.meshgrid(np.arange(5.), np.arange(5.), np.arange(5.))
J = eval_siemens_jacobian_mult(CV(.1 * x, .2 * y, .3 * z), CV(1, 1, 1))
check("report's call, min to max", (J.min(), J.max()), 1.1 * 1.2 * 1.3, 1e-9)

# 2. The same displacements through Unwarper.run(), on an image that is 1 everywhere.
k = 1 / math.sqrt(.75)  # undoes the Siemens normalisation of the (1, 1) terms
stretch = coeffs([("alpha_x", 1, 1, .1 * k), ("beta_y", 1, 1, .2 * k), ("alpha_z", 1, 0, .3)])
las = np.array([[-2., 0, 0, 80], [0, 2, 0, -80], [0, 0, 2, -80], [0, 0, 0, 1]])
out = unwarp(np.ones((81, 81, 81), np.float32), las, stretch)[25:56, 25:56, 25:56]
check("image of ones, interior, min to max", (out.min(), out.max()), 1.1 * 1.2 * 1.3, 1e-4)

# 3. The correction exists to keep total intensity when the image is stretched or squeezed. A smooth blob off centre:
i, j, l = np.meshgrid(*[np.arange(81)] * 3, indexing="ij")
curved = coeffs([("alpha_x", 3, 1, .5), ("beta_y", 3, 1, .5), ("alpha_z", 3, 0, -.5)])
swapped = las[:, [1, 0, 2, 3]]  # first image axis along y, second along x
for name, cf, affine in (("linear field", stretch, las), ("curved field", curved, las),
                         ("curved field, x and y image axes swapped", curved, swapped)):
    px, py, pz = np.moveaxis(np.stack([i, j, l], -1) @ affine[:3, :3].T + affine[:3, 3], -1, 0)
    blob = np.exp(-((px - 45) ** 2 + (py + 15) ** 2 + (pz - 12) ** 2) / (2 * 7. ** 2)).astype(np.float32)
    check("total intensity after / before, " + name, (unwarp(blob, affine, cf).sum() / blob.sum(),), 1., .005)

sys.exit(1 if bad else 0)
