"""SimPEG's gallery example plot_inv_mag_nonLinear_Amplitude.py, run whole from a checkout with numpy's seed set.

    MPLBACKEND=Agg python review_gallery.py CHECKOUT [SEED]

Run it on a checkout without and with patch.diff applied, with that checkout first in PYTHONPATH.
The example's signal is only above its noise once ../simpeg_1872/patch.diff is applied as well.
"""

import contextlib
import io
import sys
from pathlib import Path

import numpy as np

path = Path(sys.argv[1], "examples/03-magnetics/plot_inv_mag_nonLinear_Amplitude.py")
scope = {"__name__": "gallery"}
np.random.seed(int(sys.argv[2]) if len(sys.argv) > 2 else 0)
with contextlib.redirect_stdout(io.StringIO()):
    exec(compile(path.read_text(), str(path), "exec"), scope)
found, true = scope["mrec_Amp"], scope["model"]
target = scope["IRLS"].misfit_from_chi_factor(1.0)
print(
    f"{scope['data_obj'].nD} data, target {target:.0f}, final data misfit {scope['invProb'].phi_d:.1f}, "
    f"correlation with the true block {np.corrcoef(found, true)[0, 1]:.3f}"
)
