"""Second agent's inputs for mne-tools/mne-bids issue 1762, none of them in reproduce.py or other_inputs.py.

Each line compares MiscChannelCount in the sidecar with the MISC rows in channels.tsv, for recordings made here.
Two more lines check that nothing else in the sidecar moves. Exit 0 = every line agrees, exit 1 = at least one does not.
"""

import json
import sys
import tempfile
import warnings
from pathlib import Path

import mne
import mne_bids
import numpy as np
from mne_bids import BIDSPath, anonymize_dataset, mark_channels, read_raw_bids, write_raw_bids

warnings.simplefilter("ignore")
mne.set_log_level("ERROR")
FAILED = []


def make(types, names=None, n=600):
    raw = mne.io.RawArray(
        np.random.default_rng(0).normal(0, 1e-5, (len(types), n)),
        mne.create_info(names or [f"{kind}{i}" for i, kind in enumerate(types)], 200.0, types),
    )
    raw.info["line_freq"] = 50
    return raw


def where(root, datatype="eeg", subject="01"):
    return BIDSPath(subject=subject, task="rest", datatype=datatype, root=root)


def read(root, datatype="eeg", subject="01"):
    folder = Path(root, f"sub-{subject}", datatype)
    sidecar = json.loads(next(folder.glob(f"*_{datatype}.json")).read_text(encoding="utf-8"))
    header, *rows = [
        line.split("\t") for line in next(folder.glob("*_channels.tsv")).read_text(encoding="utf-8-sig").splitlines()
    ]
    return sidecar, [row[header.index("type")] for row in rows]


def check(label, root, datatype="eeg", subject="01"):
    sidecar, types = read(root, datatype, subject)
    count, rows = sidecar["MiscChannelCount"], types.count("MISC")
    report(label, count == rows, f"count {count}, rows {rows}")
    return sidecar


def report(label, good, detail):
    if not good:
        FAILED.append(label)
    print("ok  " if good else "FAIL", f"{label}: {detail}")


def case(label, raw, datatype="eeg", fmt="BrainVision", **kwargs):
    with tempfile.TemporaryDirectory() as root:
        preload = {} if raw.filenames[0] else {"allow_preload": True}
        write_raw_bids(raw, where(root, datatype), format=fmt, **preload, **kwargs)
        return check(label, root, datatype)


with tempfile.TemporaryDirectory() as tmp:
    fif = Path(tmp, "neuromag_raw.fif")
    make(["mag", "grad", "grad", "bio", "bio", "bio", "misc", "stim"]).save(fif)
    case("1 MEG file from disk, copied and not converted", mne.io.read_raw_fif(fif), "meg", "auto")
    edf = Path(tmp, "plain.edf")
    make(["eeg", "eeg", "eeg"]).export(edf)
    raw = mne.io.read_raw_edf(edf)
    raw.set_channel_types({raw.ch_names[2]: "bio"})
    case("2 EDF file from disk, copied, one channel set to bio by the user", raw, fmt="auto")

case("3 EEG written as EDF", make(["eeg", "eeg", "bio", "misc"]), fmt="EDF")
case("4 only bio channels beside one ECoG channel", make(["ecog", "bio", "bio", "bio", "bio"]), "ieeg")

raw = make(["eeg", "bio", "bio"])
raw.info["bads"] = ["bio1", "bio2"]
case("5 every bio channel marked bad", raw)

raw = make(["eeg", "bio", "misc", "misc"])
raw.set_channel_types({"misc2": "bio", "bio1": "eog"})
case("6 types changed after the recording was made", raw)

case(
    "7 ignored trigger channel STI 014 beside bio channels",
    make(["eeg", "eeg", "bio", "bio", "stim"], ["Cz", "Pz", "Resp", "Belt", "STI 014"]),
)

raw = make(["hbo", "hbr", "hbo", "hbr", "bio", "misc"], ["S1_D1 hbo", "S1_D1 hbr", "S2_D1 hbo", "S2_D1 hbr", "belt", "aux"])
with tempfile.TemporaryDirectory() as root:
    # Not a whole write: the recording is made here and is only described, with the two functions write_raw_bids uses.
    from mne_bids.write import _channels_tsv, _sidecar_json

    folder = Path(root, "sub-01", "nirs")
    folder.mkdir(parents=True)
    _sidecar_json(raw, "rest", "n/a", folder / "sub-01_task-rest_nirs.json", "nirs")
    _channels_tsv(raw, folder / "sub-01_task-rest_channels.tsv", convert_fmt=None)
    check("8 NIRS, hbo and hbr (the two describing functions called directly)", root, "nirs")

with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as again, tempfile.TemporaryDirectory() as tmp:
    first = make(["eeg", "eeg", "bio", "misc", "ecg"])
    first.set_meas_date(1577836800)
    write_raw_bids(first, where(root), format="BrainVision", allow_preload=True)
    a = check("9 first write", root)
    back = read_raw_bids(where(root))
    write_raw_bids(back, where(again))
    b = check("10 read back and written again (bio comes back as misc)", again)
    report(
        "11 same count in both generations", a["MiscChannelCount"] == b["MiscChannelCount"],
        f"{a['MiscChannelCount']} then {b['MiscChannelCount']}",
    )
    anon = Path(tmp, "anonymized")
    anonymize_dataset(root, anon, daysback=3000, random_state=1)
    subject = next(anon.glob("sub-*")).name.removeprefix("sub-")
    check("12 after anonymize_dataset", anon, subject=subject)
    mark_channels(where(root), ch_names=["bio2"], status="bad")
    check("13 after mark_channels", root)

rng = np.random.default_rng(1762)
kinds = ["eeg", "bio", "misc", "stim", "eog", "ecg", "emg", "resp", "gsr", "temperature", "seeg", "ecog", "dbs"]
wrong = 0
with tempfile.TemporaryDirectory() as root:
    for n in range(100):
        types = ["eeg", *rng.choice(kinds, rng.integers(0, 40))]
        write_raw_bids(
            make(types, n=20), where(root), format="BrainVision", allow_preload=True, overwrite=True
        )
        sidecar, table = read(root)
        wrong += sidecar["MiscChannelCount"] != table.count("MISC")
report("14 100 random channel mixes", wrong == 0, f"{wrong} wrong")

# controls: these must be the same before and after
sidecar = case("15 no bio and no misc channel", make(["eeg", "resp", "gsr", "stim"]))
report("16 resp and gsr stay out of the count", sidecar["MiscChannelCount"] == 0, sidecar["MiscChannelCount"])
print("mne_bids from", mne_bids.__file__)
sys.exit(1 if FAILED else 0)
