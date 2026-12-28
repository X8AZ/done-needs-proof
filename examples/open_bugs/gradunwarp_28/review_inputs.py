"""gradunwarp #28: inputs tried by the second agent, through the code the command line runs. Exit 0 if all are right.

Most cases use gradunwarp's own output as the judge. fullWarp_abs.nii.gz says where every voxel is read from, so the
volume a voxel covers can be measured from it; the factor applied to an image of ones must be that volume divided by
the voxel's own. No derivative along a named axis is involved. Coefficients are made up.
"""
import contextlib
import io
import os
import sys
import tempfile
from types import SimpleNamespace

import nibabel as nib
import numpy as np

from gradunwarp.core.gradient_unwarp import GradientUnwarpRunner
from gradunwarp.core.unwarp_resample import eval_siemens_jacobian_mult
from gradunwarp.core.utils import CoordsVector as CV

tried = wrong = 0


def report(what, err, tol):
    global tried, wrong
    tried += 1
    wrong += err > tol
    print("%s %s: largest error %.1f %%" % ("ok   " if err <= tol else "WRONG", what, 100 * err))


CURVED = [("A", 3, 0, -.08, "z"), ("A", 3, 1, -.12, "x"), ("B", 3, 1, -.05, "y"), ("A", 3, 3, .04, "x"),
          ("B", 3, 3, -.03, "y"), ("A", 5, 1, .05, "x"), ("B", 5, 1, .07, "y"), ("A", 5, 0, .05, "z"),
          ("A", 2, 2, .04, "y"), ("B", 2, 1, .03, "z")]
GRID = dict(fovmin="-.15", fovmax=".15", numpoints="61")  # strings, as argparse passes them; 5 mm steps


def run(terms, affine, shape, out="out.nii.gz", **options):
    """Returns the output for an image of ones, and where each voxel was read from (mm)."""
    with open("made_up.grad", "w") as f:
        f.write("0.25 m = R0, lnorm = 4? A(1,0) = B(1,1) = A(1,1) = 0;\n\n")
        for i, (ab, n, m, value, axis) in enumerate(terms):
            f.write("%3d %s(%2d,%2d)   %.7f   %s\n" % (i + 1, ab, n, m, value, axis))
    nib.save(nib.Nifti1Image(np.ones(shape, np.float32), affine), "in.nii.gz")
    args = SimpleNamespace(infile="in.nii.gz", outfile=out, vendor="siemens", gradfile="made_up.grad", **options)
    with contextlib.redirect_stdout(io.StringIO()):
        runner = GradientUnwarpRunner(args)
        runner.run()
        runner.write()
    return np.asarray(nib.load(out).dataobj), np.asarray(nib.load("fullWarp_abs.nii.gz").dataobj, np.float64)


def volume_ratio(pos, voxel, s=2):
    """Volume covered by each voxel / its own volume, from positions s voxels to either side."""
    n = pos.shape[:3]
    mid = [slice(s, k - s) for k in n]
    d = []
    for a in range(3):
        up, down = list(mid), list(mid)
        up[a], down[a] = slice(2 * s, n[a]), slice(0, n[a] - 2 * s)
        d.append((pos[tuple(up)] - pos[tuple(down)]) / (2 * s * voxel[a]))
    return np.abs(np.linalg.det(np.stack(d, -1))), tuple(mid)


def through_runner(what, axes, voxel=(2.5, 2.5, 2.5), shape=(49, 45, 41), centre=(6., -9., 11.), **options):
    affine = np.eye(4)
    affine[:3, :3] = np.asarray(axes, float) * voxel
    affine[:3, 3] = centre - affine[:3, :3] @ ((np.array(shape) - 1) / 2)
    img, pos = run(CURVED, affine, shape, **options)
    ratio, mid = volume_ratio(pos, voxel)
    # Leave out voxels read from outside the image, where the output is not the factor.
    inside = np.ones(shape, bool)
    fsl = pos / voxel
    for a in range(3):
        inside &= (fsl[..., a] > 0) & (fsl[..., a] < shape[a] - 1)
    ok = inside[mid]
    assert ok.mean() > .7
    report("%s (factor %.2f to %.2f)" % (what, ratio[ok].min(), ratio[ok].max()),
           np.abs(img[mid] / ratio - 1)[ok].max(), .01)


def linear(what, dF, right):
    x, y, z = np.meshgrid(np.arange(4) * 2., np.arange(6) * 3., np.arange(5) * 4.)
    F = CV(*[a * x + b * y + c * z for a, b, c in dF])
    report(what, np.abs(eval_siemens_jacobian_mult(F, CV(2., 3., 4.)) / right - 1).max(), 1e-9)


c, s = np.cos(.5), np.sin(.5)
tilt = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
start = os.getcwd()
with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    through_runner("axial, x flipped", np.diag([-1, 1, 1]), **GRID)
    through_runner("axial, x not flipped, .mgz output", np.eye(3), out="out.mgz", **GRID)
    through_runner("sagittal slices", [[0, 0, 1], [1, 0, 0], [0, 1, 0]], **GRID)
    through_runner("coronal slices, z flipped", [[1, 0, 0], [0, 0, 1], [0, -1, 0]], **GRID)
    through_runner("tilted about two axes, unequal voxels", tilt * [-1, 1, 1], voxel=(2., 2.5, 3.), **GRID)
    through_runner("cubic interpolation", np.diag([-1, 1, 1]), order="3", **GRID)
    through_runner("off-centre field of view", np.diag([-1, 1, 1]), fovmin="-.1", fovmax=".14", numpoints="49")
    through_runner("default grid", np.diag([-1, 1, 1]), voxel=(5., 5., 5.), shape=(31, 29, 27))
    os.chdir(start)

linear("turn about z by displacement", [[0, -.3, 0], [.3, 0, 0], [0, 0, 0]], 1.09)
linear("x moved by y only", [[0, .4, 0], [0, 0, 0], [0, 0, 0]], 1.)
linear("folded over, sign dropped", [[-2.5, .2, 0], [.1, .3, 0], [0, 0, .1]], abs((-1.5 * 1.3 - .02) * 1.1))
linear("above the cap of 10", [[2., 0, 0], [0, 1.5, 0], [0, 0, 1.]], 10.)
linear("control: only z stretched", [[0, 0, 0], [0, 0, 0], [0, 0, .2]], 1.2)
linear("control: no displacement", np.zeros((3, 3)), 1.)
print("%d of %d inputs wrong" % (wrong, tried))
sys.exit(1 if wrong else 0)
