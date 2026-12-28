"""Six channel counts in the sidecar against the matching rows of channels.tsv, for recordings made here.

Exit 0 = every count agrees in every recording, exit 1 = at least one does not.
"""

import json
import sys
import tempfile
import warnings
from collections import Counter
from pathlib import Path

import mne
import mne_bids
import numpy as np
from mne_bids import BIDSPath, write_raw_bids
from mne_bids.utils import _get_ch_type_mapping

warnings.simplefilter("ignore")
mne.set_log_level("ERROR")

COUNTS = {"EEGChannelCount": "EEG", "EOGChannelCount": "EOG", "ECGChannelCount": "ECG",
          "EMGChannelCount": "EMG", "MiscChannelCount": "MISC", "TriggerChannelCount": "TRIG"}
FORMATS = {"eeg": "BrainVision", "ieeg": "BrainVision", "meg": "FIF", "emg": "BDF"}
EXTRA = ["bio", "bio", "misc", "stim", "eog", "ecg", "emg", "resp", "gsr", "temperature"]
CASES = [
    ("eeg", "bio, no misc", ["eeg", "bio"]),
    ("eeg", "misc, no bio", ["eeg", "misc"]),
    ("eeg", "neither", ["eeg", "eog"]),
    ("eeg", "ten extra channels", ["eeg", "eeg", *EXTRA]),
    ("ieeg", "ten extra channels", ["seeg", "ecog", "dbs", *EXTRA]),
    ("meg", "ten extra channels", ["mag", "grad", *EXTRA]),
    ("emg", "ten extra channels", ["emg", "emg", *EXTRA]),
]

print("MNE types written as MISC:", [mne_type for mne_type, bids in _get_ch_type_mapping().items() if bids == "MISC"])
bad = 0
for datatype, label, types in CASES:
    info = mne.create_info([f"{kind}{n}" for n, kind in enumerate(types)], 200.0, types)
    raw = mne.io.RawArray(np.zeros((len(types), 600)), info)
    with tempfile.TemporaryDirectory() as root:
        write_raw_bids(
            raw,
            BIDSPath(subject="01", task="rest", datatype=datatype, root=root),
            format=FORMATS[datatype],
            allow_preload=True,
            emg_placement="Other" if datatype == "emg" else None,
        )
        sidecar = json.loads(next(Path(root).rglob(f"*_{datatype}.json")).read_text(encoding="utf-8"))
        header, *rows = [
            line.split("\t")
            for line in next(Path(root).rglob("*_channels.tsv")).read_text(encoding="utf-8-sig").splitlines()
        ]
    in_table = Counter(row[header.index("type")] for row in rows)
    wrong = [f"{key} {sidecar[key]}, rows {in_table[kind]}" for key, kind in COUNTS.items()
             if sidecar[key] != in_table[kind]]
    bad += bool(wrong)
    print("FAIL" if wrong else "ok  ", f"{datatype}, {label}:", "; ".join(wrong) or "all six counts agree")
print("mne_bids from", mne_bids.__file__)
sys.exit(1 if bad else 0)
