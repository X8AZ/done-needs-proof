"""Seen while working on gradunwarp #28, not fixed by patch.diff: with -w every other slice gets the wrong factor.

An image of ones under a linear field: the intensity should be the same in every interior slice.
"""
import contextlib
import io
import math
import os
import tempfile

import nibabel as nib
import numpy as np

from gradunwarp.core.coeffs import Coeffs
from gradunwarp.core.unwarp_resample import Unwarper

arrays = {k: np.zeros((6, 6)) for k in ("alpha_x", "alpha_y", "alpha_z", "beta_x", "beta_y", "beta_z")}
arrays["alpha_x"][1, 1], arrays["beta_y"][1, 1], arrays["alpha_z"][1, 0] = .1 / math.sqrt(.75), .2 / math.sqrt(.75), .3
affine = np.array([[-3., 0, 0, 60], [0, 3, 0, -60], [0, 0, 3, -60], [0, 0, 0, 1]])
vol = np.ones((41, 41, 41), np.float32)
with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    nib.save(nib.Nifti1Image(vol, affine), "in.nii")
    u = Unwarper(vol, affine, "siemens", Coeffs(R0_m=0.25, **arrays), "in.nii")
    u.fovmin, u.fovmax, u.numpoints, u.warp = -.15, .15, 31, True
    with contextlib.redirect_stdout(io.StringIO()):
        u.run()
    os.chdir("/")
print("slices 17 to 22:", *["%.3f" % v for v in u.out[20, 20, 17:23]])
