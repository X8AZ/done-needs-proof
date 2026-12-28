"""NeurodataWithoutBorders/pynwb issue 2220: the documented order of 3-D `waveforms` in Units.add_unit is wrong.

Builds one unit in the order the documentation gives, then looks at what pynwb stored.
Run with any Python that has pynwb installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import numpy as np
import pynwb
from pynwb.misc import Units

SPIKES, ELECTRODES, SAMPLES = 2, 4, 7

doc = Units.waveforms_desc  # the text add_unit shows for `waveforms`; also written to every file as the description
if "the third dimension shows the response from different electrodes" in doc:
    order, electrode_axis = "(spikes, samples, electrodes)", 2
elif "(num_spikes, num_electrodes, num_samples)" in doc:
    order, electrode_axis = "(spikes, electrodes, samples)", 1
else:
    sys.exit("the documentation has other words now; read it: " + doc)

# every value is the number of the electrode it was recorded on
waveforms = np.empty((SPIKES, ELECTRODES, SAMPLES), dtype=int)
waveforms[:] = np.arange(ELECTRODES)[:, None]
if electrode_axis == 2:
    waveforms = waveforms.transpose(0, 2, 1)

units = Units(name="units")
units.add_unit(spike_times=[0.1, 0.2], waveforms=waveforms)
per_spike = units["waveforms"].target
stored = np.asarray(per_spike.target.data)

print(f"documented order: {order}; input shape {waveforms.shape}")
shape_ok = stored.shape == (SPIKES * ELECTRODES, SAMPLES) and list(per_spike.data) == [ELECTRODES, 2 * ELECTRODES]
print(f"{'ok  ' if shape_ok else 'FAIL'} stored {stored.shape[0]} waveforms of {stored.shape[1]} samples, "
      f"expected {SPIKES * ELECTRODES} of {SAMPLES}")
pure = all(len(set(row)) == 1 for row in stored)
print(f"{'ok  ' if pure else 'FAIL'} first stored waveform holds values from electrodes "
      f"{sorted(set(stored[0].tolist()))}, expected one electrode")
print("pynwb from", pynwb.__file__)
sys.exit(0 if shape_ok and pure else 1)
