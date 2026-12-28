"""Inputs tried on review that the fix's own report did not mention. Prints one JSON object: input name -> what happened.

Run it with an unpatched and with a patched pynwb and compare. Needs only pynwb. Writes to a temporary folder.
"""

import json
import os
import sys
import tempfile
import warnings
from datetime import datetime, timezone

import h5py
import numpy as np
import pynwb
from pynwb import NWBHDF5IO, NWBFile, validate
from pynwb.misc import Units

OLD = "the third dimension shows the response from different electrodes"
NEW = "(num_spikes, num_electrodes, num_samples)"


def which_text(text):
    return "old wording" if OLD in " ".join(text.split()) else "new wording" if NEW in " ".join(text.split()) else "other"


def block(spikes, electrodes, samples):
    """Shape (spikes, electrodes, samples); every value is its electrode number."""
    out = np.empty((spikes, electrodes, samples))
    out[:] = np.arange(electrodes)[:, None]
    return out


def layout(units):
    index_index = units["waveforms"]
    index = index_index.target
    return {"index_index": [int(i) for i in index_index.data[:]], "index": [int(i) for i in index.data[:]],
            "shape": list(np.shape(index.target.data)),
            "one electrode per row": bool(all(np.ptp(row) == 0 for row in np.asarray(index.target.data)))}


def make_file(electrodes=5):
    nwbfile = NWBFile("session", "id", datetime(2020, 1, 1, tzinfo=timezone.utc))
    device = nwbfile.create_device(name="probe")
    group = nwbfile.create_electrode_group(name="g", description="d", location="l", device=device)
    for _ in range(electrodes):
        nwbfile.add_electrode(group=group, location="CA1")
    return nwbfile


def nested_lists():
    units = Units(name="units")
    units.add_unit(spike_times=[0.1, 0.2], waveforms=block(2, 4, 7).tolist())
    return layout(units)


def units_with_different_electrode_counts():
    units = Units(name="units")
    units.add_unit(spike_times=[0.1, 0.2], waveforms=block(2, 4, 7))
    units.add_unit(spike_times=[0.1, 0.2, 0.3], waveforms=block(3, 1, 7))
    return layout(units)


def as_many_electrodes_as_samples():
    units = Units(name="units")
    units.add_unit(spike_times=[0.1, 0.2], waveforms=block(2, 4, 4))
    return layout(units)


def unit_without_spikes():
    units = Units(name="units")
    units.add_unit(spike_times=[0.1], waveforms=block(1, 4, 7))
    units.add_unit(spike_times=[], waveforms=block(0, 4, 7))
    return layout(units)


def units_with_different_sample_counts():
    nwbfile = make_file()
    nwbfile.add_unit(spike_times=[0.1], waveforms=block(1, 4, 7))
    nwbfile.add_unit(spike_times=[0.1], waveforms=block(1, 4, 6))  # accepted here; the question is what a write does
    with NWBHDF5IO("c.nwb", "w") as io:
        io.write(nwbfile)
    return "written"


def two_dimensional():
    units = Units(name="units")
    units.add_unit(spike_times=[0.1] * 5, waveforms=np.arange(35.0).reshape(5, 7))
    index_index = units["waveforms"]
    return {"index_index": [int(i) for i in index_index.data], "index": [int(i) for i in index_index.target.data],
            "shape": list(np.shape(index_index.target.target.data))}


def whole_file_with_electrodes_column():
    """Write, validate and read a file; the first spike's rows must line up with the unit's `electrodes`."""
    nwbfile = make_file()
    nwbfile.add_unit(spike_times=[0.1, 0.2], electrodes=[1, 3, 4], waveforms=block(2, 3, 7))
    with NWBHDF5IO("a.nwb", "w") as io:
        io.write(nwbfile)
    errors = [str(e) for e in validate(path="a.nwb")]
    with NWBHDF5IO("a.nwb", "r") as io:
        units = io.read().units
        first_spike = np.asarray(units["waveforms"][0][0])
        out = {**layout(units), "electrodes of the unit": len(units["electrodes"][0]),
               "rows of the first spike": int(first_spike.shape[0]), "validation errors": errors,
               "dataframe cell": [len(units.to_dataframe()["waveforms"][0]), len(units.to_dataframe()["waveforms"][0][0])]}
    with h5py.File("a.nwb") as f:
        out["description in the file"] = which_text(f["units/waveforms"].attrs["description"])
    return out


def append_to_a_file_with_the_old_text():
    """A file already written keeps its text when units are appended; nothing complains about the difference."""
    current = Units.waveforms_desc
    nwbfile = make_file()
    nwbfile.add_unit(spike_times=[0.1], waveforms=block(1, 4, 7))
    with NWBHDF5IO("b.nwb", "w") as io:
        io.write(nwbfile)
    with h5py.File("b.nwb", "a") as f:
        f["units/waveforms"].attrs["description"] = "If the dataset is three-dimensional, " + OLD
    with NWBHDF5IO("b.nwb", "a") as io:
        nwbfile = io.read()
        nwbfile.add_unit(spike_times=[0.1, 0.2], waveforms=block(2, 4, 7))
        io.write(nwbfile)
    with NWBHDF5IO("b.nwb", "r") as io:
        units = io.read().units
        return {**layout(units), "description": which_text(units["waveforms"].target.target.description),
                "validation errors": [str(e) for e in validate(path="b.nwb")], "class text": which_text(current)}


def column_declared_by_hand_with_the_old_text():
    """A caller that declares the predefined column itself, with a copy of the old text."""
    nwbfile = make_file()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        nwbfile.add_unit_column(name="waveforms", description=OLD, index=2)
        nwbfile.add_unit(spike_times=[0.1], waveforms=block(1, 4, 7))
    return {**layout(nwbfile.units), "description": which_text(nwbfile.units["waveforms"].target.target.description),
            "warnings": [str(w.message)[:160] for w in caught]}


def help_text():
    """What a user sees in help(Units.add_unit) and help(NWBFile.add_unit), and that the joined strings read well."""
    text = Units.waveforms_desc
    return {"Units.add_unit": which_text(Units.add_unit.__doc__), "NWBFile.add_unit": which_text(NWBFile.add_unit.__doc__),
            "double spaces or missing spaces": "  " in text or "inthe" in text or "three-dimensional,its" in text}


CASES = [nested_lists, units_with_different_electrode_counts, as_many_electrodes_as_samples, unit_without_spikes,
         units_with_different_sample_counts, two_dimensional, whole_file_with_electrodes_column,
         append_to_a_file_with_the_old_text, column_declared_by_hand_with_the_old_text, help_text]

if __name__ == "__main__":
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        for case in CASES:
            try:
                results[case.__name__] = case()
            except Exception as e:
                results[case.__name__] = f"{type(e).__name__}: {str(e)[:200]}"
        os.chdir("/")
    print("pynwb from", pynwb.__file__, file=sys.stderr)
    print(json.dumps(results, indent=1))
