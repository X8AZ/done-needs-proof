"""The reviewer's extra inputs for mne-bids #1759: split recordings the report does not describe.

Run with `python check_patch.py review_inputs.py`, or alone with any Python that has mne-bids installed.
Exit 0 = every input anonymized as expected. The lines starting with "note" show behaviour and do not decide the exit.
"""

import json
import shutil
import sys
import tempfile
import warnings
from datetime import UTC, datetime
from pathlib import Path

import mne
import mne_bids
import numpy as np
from mne_bids import BIDSPath, anonymize_dataset, read_raw_bids, write_raw_bids

mne.set_log_level("ERROR")
SPLIT = dict(split_size="10MB")
failures = 0


def make(tmp, seed, n=40000, onsets=(1, 5, 30)):
    info = mne.create_info([f"MEG{i:03}" for i in range(100)], 1000.0, "mag")
    info["line_freq"] = 50
    info["bads"] = ["MEG007"]
    with info._unlock():
        info["meas_date"] = datetime(2010, 5, 4, tzinfo=UTC)
        info["subject_info"] = dict(id=1, his_id="SECRET", first_name="SECRET")
    raw = mne.io.RawArray(np.random.default_rng(seed).normal(0, 1e-12, (100, n)), info)
    raw.set_annotations(mne.Annotations(onsets, 0, ["a", "b", "a"], orig_time=info["meas_date"]))
    raw.save(tmp / f"s{seed}_raw.fif")
    return mne.io.read_raw_fif(tmp / f"s{seed}_raw.fif")


def bids(tmp, **entities):
    return BIDSPath(**{**dict(subject="01", task="rest", datatype="meg", root=tmp / "bids"), **entities})


def anon(tmp, **kwargs):
    kwargs = {**dict(subject_mapping=None, random_state=1), **kwargs}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        anonymize_dataset(tmp / "bids", tmp / "anon", **kwargs)
    return [str(w.message) for w in caught]


def same(raw, path, tmp):
    new = read_raw_bids(path.copy().update(root=tmp / "anon", split=None, extension=None, suffix="meg"))
    assert new.n_times == raw.n_times, (new.n_times, raw.n_times)
    np.testing.assert_allclose(new.get_data(), raw.get_data(), rtol=1e-6)
    assert new.info["bads"] == ["MEG007"], new.info["bads"]
    assert list(new.annotations.description) == ["a", "b", "a"], new.annotations.description
    assert new.info["meas_date"] < raw.info["meas_date"]
    assert "SECRET" not in str(new.info["subject_info"])


def files(root):
    return sorted(p.name for p in root.rglob("*_meg.fif"))


def scans_match(root):
    for tsv in root.rglob("*_scans.tsv"):
        listed = [line.split("\t")[0] for line in tsv.read_text(encoding="utf-8-sig").splitlines()[1:]]
        assert len(listed) == len(set(listed)) and all((tsv.parent / name).exists() for name in listed), listed


def four_parts(tmp):
    raw = make(tmp, 1, 90000)
    write_raw_bids(raw, bids(tmp), extra_params=SPLIT)
    assert len(files(tmp / "bids")) == 4, files(tmp / "bids")
    anon(tmp)
    same(raw, bids(tmp), tmp)
    scans_match(tmp / "anon")


def only_recording_split(tmp):
    raw, room = make(tmp, 1), make(tmp, 2, 5000)
    write_raw_bids(raw, bids(tmp), empty_room=room, extra_params=SPLIT)
    assert len(files(tmp / "bids")) == 3
    anon(tmp)
    same(raw, bids(tmp), tmp)
    assert read_raw_bids(bids(tmp, root=tmp / "anon").find_empty_room()).n_times == 5000


def only_room_split(tmp):
    raw, room = make(tmp, 1, 35000), make(tmp, 2)
    write_raw_bids(room, bids(tmp, subject="emptyroom", task="noise", session="20100504"), extra_params=SPLIT)
    room_path = bids(tmp, subject="emptyroom", task="noise", session="20100504")
    write_raw_bids(raw, bids(tmp), empty_room=room_path)
    assert len(files(tmp / "bids")) == 3
    anon(tmp)
    same(raw, bids(tmp), tmp)
    assert read_raw_bids(bids(tmp, root=tmp / "anon").find_empty_room()).n_times == room.n_times


def mixed_dataset(tmp):
    """Two subjects, sessions and runs, some split and some not, with one shared split empty-room recording."""
    room = bids(tmp, subject="emptyroom", task="noise", session="20100504")
    write_raw_bids(make(tmp, 9), room, extra_params=SPLIT)
    made = []
    for i, (subject, session, run, split) in enumerate(
        [("01", "a", 1, True), ("01", "a", 2, False), ("01", "b", 10, True), ("02", "a", 1, True)]
    ):
        path, raw = bids(tmp, subject=subject, session=session, run=run), make(tmp, i, 36000 + i)
        write_raw_bids(raw, path, empty_room=room, extra_params=SPLIT if split else None)
        made.append((path, raw))
    anon(tmp, daysback=20000, subject_mapping={"01": "7", "02": "8", "emptyroom": "emptyroom"}, datatypes="meg")
    assert len(files(tmp / "anon")) == 5, files(tmp / "anon")
    for path, raw in made:
        same(raw, path.copy().update(subject={"01": "7", "02": "8"}[path.subject]), tmp)
    scans_match(tmp / "anon")


def other_entities(tmp):
    raw = make(tmp, 1)
    path = bids(tmp, session="x", acquisition="q", processing="sss", run=3)
    write_raw_bids(raw, path, extra_params=SPLIT)
    anon(tmp)
    same(raw, path, tmp)


def linked_files(tmp):
    """Every part is a symbolic link into a store, as in a DataLad or git-annex dataset."""
    raw = make(tmp, 1)
    write_raw_bids(raw, bids(tmp), extra_params=SPLIT)
    (tmp / "store").mkdir()
    for i, fif in enumerate(sorted((tmp / "bids").rglob("*_meg.fif"))):
        shutil.move(fif, tmp / "store" / f"KEY{i}.fif")
        fif.symlink_to(tmp / "store" / f"KEY{i}.fif")
    anon(tmp)
    same(raw, bids(tmp), tmp)


def sidecars_named_split(tmp):
    """The sidecars themselves are called ..._split-01_meg.json and ..._split-01_events.tsv."""
    raw = make(tmp, 1)
    write_raw_bids(raw, bids(tmp), extra_params=SPLIT)
    sidecar = next((tmp / "bids").rglob("*_meg.json"))
    sidecar.write_text(json.dumps({**json.loads(sidecar.read_text()), "InstitutionName": "I"}))
    events = next((tmp / "bids").rglob("*_events.tsv"))
    lines = [line.split("\t") for line in events.read_text(encoding="utf-8-sig").splitlines()]
    column = lines[0].index("value")
    for line in lines[1:]:
        line[column] = str(100 + int(line[column]))
    events.write_text("\n".join("\t".join(line) for line in lines) + "\n")
    for old in (sidecar, events):
        old.rename(old.with_name(old.name.replace("task-rest_", "task-rest_split-01_")))
    anon(tmp)
    same(raw, bids(tmp), tmp)
    kept = json.loads(next((tmp / "anon").rglob("*_meg.json")).read_text()).get("InstitutionName")
    table = next((tmp / "anon").rglob("*_events.tsv")).read_text(encoding="utf-8-sig").splitlines()[1:]
    print("note   InstitutionName:", kept, "| trigger codes:", [r.split("\t")[column] for r in table])


def missing(part, onsets):
    def run(tmp):
        write_raw_bids(make(tmp, 1, 60000, onsets), bids(tmp), extra_params=SPLIT)
        write_raw_bids(make(tmp, 2, 1000), bids(tmp, subject="02"))
        gone = next((tmp / "bids").rglob(f"*split-{part}*"))
        gone.unlink()
        messages = anon(tmp)
        out = [f"{p.name}: {mne.io.read_raw_fif(p).n_times} samples" for p in (tmp / "anon").rglob("sub-01*_meg.fif")]
        print(f"note   60000 samples in 3 parts, part {part} deleted, events at {onsets} s: copy = {out}, warnings = {messages}")

    run.__name__ = f"part_{part}_missing"
    return run


inputs = [four_parts, only_recording_split, only_room_split, mixed_dataset, other_entities, linked_files]
notes = [sidecars_named_split, missing("01", (1, 5, 30)), missing("02", (1, 5, 30)), missing("02", (1, 2, 3))]
for case in inputs + notes:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            case(Path(tmp))
        except Exception as err:
            failures += case in inputs
            print(f"{'FAIL' if case in inputs else 'note'} {case.__name__}: {type(err).__name__}: {str(err)[:110]!r}")
        else:
            print(f"ok   {case.__name__}")

print(f"mne_bids from {Path(mne_bids.__file__).parent.parent}")
sys.exit(1 if failures else 0)
