"""biosigio #175: is a channel labelled like the format's annotations signal refused, not written unreadable?

Exit 0 if every case is right, 1 if not. Needs biosigio; check_patch.py runs it with and without patch.diff.
A case is right if export raises a ValueError naming the channel, or writes a file pyedflib reads with both channels.
"""

import contextlib
import io
import os
import sys
import tempfile
import warnings
import zlib

import numpy as np
import pyedflib

import biosigio
from biosigio import EDFExporter, Recording

warnings.simplefilter("ignore")
wrong = 0


def export(labels, fmt, folder):
    rec = Recording()
    for seed, label in enumerate(labels):  # the report's data: 2000 samples at 1000 Hz
        rec.add_channel(label, np.random.default_rng(seed).uniform(-1, 1, 2000), 1000, "uV", "EEG")
    with contextlib.redirect_stdout(io.StringIO()):
        return EDFExporter.export(rec, os.path.join(folder, "out"), format=fmt, bypass_analysis=True,
                                  create_channels_tsv=False)


def case(name, label, fmt, must_refuse):
    global wrong
    with tempfile.TemporaryDirectory() as folder:
        try:
            path = export([label, "Cz"], fmt, folder)
        except ValueError as err:
            ok, text = must_refuse and repr(label) in str(err) and not os.listdir(folder), f"refused: {err}"
        else:
            try:
                with pyedflib.EdfReader(path) as reader:
                    got = reader.getSignalLabels()
                ok, text = not must_refuse and got == [label[:16].strip(), "Cz"], f"reads back as {got}"
            except OSError as err:
                ok, text = False, "written, but cannot be read: " + str(err).split(": ", 1)[-1]
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}, {label!r} in {fmt.upper()}: {text}")


case("report", "BDF Annotations", "bdf", True)
case("report", "BDF Annotations", "edf", False)
case("report, mirror case", "EDF Annotations", "edf", True)
case("report, mirror case", "EDF Annotations", "bdf", False)
case("cut to 16 characters", "EDF Annotations extra", "edf", True)
case("leading space, dropped by the writer", " BDF Annotations", "bdf", True)
case("near miss", "EDF Annotation", "edf", False)
case("near miss", "BDF annotations", "bdf", False)

# Must not change: files with other labels.
for fmt in ("edf", "bdf"):
    for labels in (["Fz", "Cz"], ["Mini sensor 10: ACC.X 10", "Mini sensor 10: ACC.Y 10"],
                   ["EDF Annotations A", "EDF Annotations B"], ["BDF Annotations A", "BDF Annotations B"]):
        with tempfile.TemporaryDirectory() as folder:
            with open(export(labels, fmt, folder), "rb") as fh:
                print(f"checksum {zlib.crc32(fh.read()[256:]):08x} {fmt.upper()}: {', '.join(labels)}")

print("biosigio from", os.path.dirname(biosigio.__file__))
sys.exit(1 if wrong else 0)
