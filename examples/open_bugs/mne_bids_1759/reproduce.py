"""mne-tools/mne-bids issue 1759: anonymize_dataset stops on a dataset with split FIF files.

Writes a made-up MEG recording and its empty-room recording, each split in two files, then anonymizes the dataset.
Or uses the report's own file: python reproduce.py path/to/MNE-testing-data/MEG/sample/sample_audvis_trunc_raw.fif
Run with any Python that has mne-bids installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import json
import sys
import tempfile
import warnings
from datetime import UTC, datetime
from pathlib import Path

import mne
import mne_bids
import numpy as np
from mne_bids import BIDSPath, anonymize_dataset, read_raw_bids, write_raw_bids

warnings.simplefilter("ignore")
mne.set_log_level("ERROR")
SPLIT = dict(split_size="10MB")


def made_up(tmp, name, seed):
    info = mne.create_info(100, 1000.0, "mag")
    info["line_freq"] = 50
    with info._unlock():
        info["meas_date"] = datetime(2010, 5, 4, tzinfo=UTC)
    data = np.random.default_rng(seed).normal(0, 1e-12, (100, 40000))  # 16 MB as float32
    raw = mne.io.RawArray(data, info)
    raw.set_annotations(mne.Annotations([1, 5, 30], 0, ["a", "b", "a"], orig_time=info["meas_date"]))
    raw.save(tmp / f"{name}_raw.fif")
    return mne.io.read_raw_fif(tmp / f"{name}_raw.fif")


problems = []


def check(what, ok):
    print(f"{'ok  ' if ok else 'FAIL'} {what}")
    if not ok:
        problems.append(what)


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    tmp = Path(tmp)
    if len(sys.argv) > 1:
        raw, room = mne.io.read_raw_fif(sys.argv[1]), None
    else:
        raw, room = made_up(tmp, "task", 1), made_up(tmp, "room", 2)
    path = BIDSPath(subject="01", session="01", task="testing", run="01", datatype="meg", root=tmp / "bids")
    write_raw_bids(raw, path, empty_room=room, extra_params=SPLIT)
    print("input: ", *sorted(p.name for p in path.root.rglob("*_meg.fif")))

    # give the input things that anonymize_dataset is meant to carry over
    sidecar = path.copy().update(suffix="meg", extension=".json").fpath
    sidecar.write_text(json.dumps({**json.loads(sidecar.read_text()), "InstitutionName": "Test Institute"}))
    events = path.copy().update(suffix="events", extension=".tsv").fpath
    if events.exists():
        header, *rows = [line.split("\t") for line in events.read_text(encoding="utf-8-sig").splitlines()]
        column, kinds = header.index("value"), sorted({row[header.index("trial_type")] for row in rows})
        for row in rows:
            row[column] = str(100 + kinds.index(row[header.index("trial_type")]))
        events.write_text("\n".join("\t".join(row) for row in [header, *rows]) + "\n", encoding="utf-8")

    try:
        names = {"01": "1", "emptyroom": "emptyroom"}
        anonymize_dataset(path.root, tmp / "anon", subject_mapping=names, random_state=42)
    except ValueError as err:
        check(f"anonymize_dataset: ValueError: {str(err).split('. ')[0]}", False)
    else:
        out = path.copy().update(subject="1", root=tmp / "anon")
        print("output:", *sorted(p.name for p in out.root.rglob("*_meg.fif")))
        new = read_raw_bids(out)
        check(f"samples in: {raw.n_times}, samples out: {new.n_times}", raw.n_times == new.n_times)
        check("data unchanged", np.allclose(raw.get_data(), new.get_data(), rtol=1e-6, atol=0))
        shifted = (raw.info["meas_date"] - new.info["meas_date"]).days
        check("recording date moved back", shifted > 0)
        meta = json.loads(out.copy().update(suffix="meg", extension=".json").fpath.read_text())
        check("InstitutionName carried over", meta.get("InstitutionName") == "Test Institute")
        if events.exists():
            table = out.copy().update(suffix="events", extension=".tsv").fpath.read_text(encoding="utf-8-sig")
            values = [line.split("\t")[column] for line in table.splitlines()[1:]]
            check("trigger codes carried over", values == [row[column] for row in rows])
        if room is not None:
            named = out.root / meta["AssociatedEmptyRoom"]
            check("the sidecar names an empty-room file that exists", named.is_file())
            whole = named.is_file() and mne.io.read_raw_fif(named).n_times == room.n_times
            check("the empty-room recording is whole", whole)

print(f"mne_bids from {Path(mne_bids.__file__).parent.parent}")
sys.exit(1 if problems else 0)
