"""mne-tools/mne-bids issue 1762: MiscChannelCount in the sidecar does not match the MISC rows in channels.tsv.

Writes one recording to BIDS and compares the two files. The recording is made here (3 EEG, 1 bio, 2 misc channels of
zeros), or it is the report's own file: python reproduce.py path/to/NihonKohden/MB0400FU.EEG
Run with any Python that has mne-bids and pybv installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import json
import sys
import tempfile
import warnings
from collections import Counter

import mne
import mne_bids
import numpy as np
from mne_bids import BIDSPath, write_raw_bids

warnings.simplefilter("ignore")
mne.set_log_level("ERROR")

if len(sys.argv) > 1:
    raw = mne.io.read_raw_nihon(sys.argv[1])
else:
    types = ["eeg", "eeg", "eeg", "bio", "misc", "misc"]
    info = mne.create_info([f"{kind}{n}" for n, kind in enumerate(types)], 200.0, types)
    raw = mne.io.RawArray(np.zeros((len(types), 400)), info)
print("channels in MNE:", dict(Counter(raw.get_channel_types())))

with tempfile.TemporaryDirectory() as root:
    path = write_raw_bids(
        raw,
        BIDSPath(subject="01", task="rest", datatype="eeg", root=root),
        format="BrainVision",
        allow_preload=True,
    )
    sidecar = json.loads(path.copy().update(extension=".json").fpath.read_text(encoding="utf-8"))
    table = path.copy().update(suffix="channels", extension=".tsv").fpath.read_text(encoding="utf-8-sig")

header, *rows = [line.split("\t") for line in table.splitlines()]
in_table = [row[header.index("type")] for row in rows].count("MISC")
in_sidecar = sidecar["MiscChannelCount"]
ok = in_sidecar == in_table
print(f"{'ok  ' if ok else 'FAIL'} MiscChannelCount: {in_sidecar}, MISC rows in channels.tsv: {in_table}")
print("mne_bids from", mne_bids.__file__)
sys.exit(0 if ok else 1)
