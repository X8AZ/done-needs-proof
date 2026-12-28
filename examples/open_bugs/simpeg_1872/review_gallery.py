"""SimPEG's gallery example plot_inv_mag_nonLinear_Amplitude.py, which sets M to unit vectors, run from a checkout.

    MPLBACKEND=Agg python review_gallery.py CHECKOUT          forward part only: peak of the data before noise
    MPLBACKEND=Agg python review_gallery.py CHECKOUT all      the whole example, noise seeded; about a minute

Run it on a checkout without and with patch.diff applied, with that checkout first in PYTHONPATH.
"""

import sys
from pathlib import Path

import numpy as np

path = Path(sys.argv[1], "examples/03-magnetics/plot_inv_mag_nonLinear_Amplitude.py")
forward, rest = path.read_text().split("# Split the data in components")
scope = {"__name__": "gallery"}
np.random.seed(0)
exec(compile(forward, str(path), "exec"), scope)
data, true = scope["synthetic_data"], scope["model"]
print(f"{data.size} data, {true.size} cells: largest size {np.abs(data).max():.4g} nT; the example then adds 5 nT noise")
if sys.argv[2:] == ["all"]:
    exec(compile(rest, str(path), "exec"), scope)
    found = scope["mrec_Amp"]
    print(f"finished; correlation of the recovered model with the true block: {np.corrcoef(found, true)[0, 1]:.2f}")
