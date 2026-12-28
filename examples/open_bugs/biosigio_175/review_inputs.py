"""biosigio #175: inputs chosen by the reviewer, none of them in reproduce.py.

Run by `check_patch.py review_inputs.py`. Exit 0 if every case is right, 1 if not. A case is right if the export
is refused exactly when it should be, leaves no file behind when refused, and is read by pyedflib when not.
Lines starting "open" are shown and not counted: what the patch leaves as it was.
"""

import contextlib
import io
import logging
import os
import sys
import tempfile
import warnings

import numpy as np
import pyedflib

import biosigio
from biosigio import Recording
from biosigio.cli import main

warnings.simplefilter("ignore")
logging.disable(logging.CRITICAL)
E, B = "EDF Annotations", "BDF Annotations"
wrong = 0


def record(labels):
    rec = Recording()
    for seed, label in enumerate(labels):
        rec.add_channel(label, np.random.default_rng(seed).uniform(-1, 1, 2000), 1000, "uV", "EEG")
    rec.add_event(0.5, 0.1, "stim")
    return rec


def read(path):
    try:
        with pyedflib.EdfReader(path) as reader:
            return reader.getSignalLabels()
    except OSError:
        return None


def show(name, refuse, refused, left, got, counted=True):
    global wrong
    ok = refused and not left if refuse else got is not None
    text = f"refused, files left: {left}" if refused else "cannot be read" if got is None else f"reads back as {got}"
    wrong += counted and not ok
    print(f"{('ok  ' if ok else 'FAIL') if counted else 'open'} {name}: {text}")


def case(name, labels, fmt, refuse, counted=True):
    with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
        try:
            record(labels).to_edf(os.path.join(folder, "out"), format=fmt)  # with its channels.tsv
            refused = False
        except ValueError:
            refused = True
        left = sorted(os.listdir(folder))
        path = next((os.path.join(folder, f) for f in left if f.endswith(("edf", "bdf"))), None)
        got = read(path) if path else None
    show(f"{name}, {labels} in {fmt}", refuse, refused, left, got, counted)


case("last channel", ["Cz", E], "edf", True)
case("only channel", [B], "bdf", True)
case("format chosen by the exporter (EDF)", [E, "Cz"], "auto", True)
case("format chosen by the exporter (EDF)", [B, "Cz"], "auto", False)
case("beside a longer label with the same start", [E, E + " extra"], "edf", True)
case("both reserved labels", [E, B], "bdf", True)
case("tab at the end", [E + "\t", "Cz"], "edf", True)
case("long run of spaces, then text", [E + " " * 19 + "x", "Cz"], "edf", True)
case("three labels that collide and are numbered", [E + " a", E + " b", E + " c"], "edf", False)
case("two leading spaces, so the cut drops the last letter", ["  " + E, "Cz"], "edf", False)
case("a 16th character", [E + "-0", "Cz"], "edf", False)
case("accent, which the writer spells out", ["EDF \u00c0nnotations", "Cz"], "edf", False)

# An EDF file holding a channel 'BDF Annotations' is fine; the two commands turn it into BDF.
for command in (["convert", "--format", "bdf"], ["lowres", "--bits", "24", "--rate", "500"]):
    with tempfile.TemporaryDirectory() as folder:
        src, dst = os.path.join(folder, "in.edf"), os.path.join(folder, "out.bdf")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            record([B, "Cz"]).to_edf(src, format="edf", create_channels_tsv=False)
            code = main([command[0], src, dst, *command[1:]])
        left = sorted(f for f in os.listdir(folder) if f.startswith("out"))
        show(f"command line, {command[0]} to BDF, exit {code}", True, code != 0, left,
             read(dst) if os.path.exists(dst) else None)

case("NUL at the end", [E + "\x00", "Cz"], "edf", True, counted=False)
case("tab at the start", ["\t" + E, "Cz"], "edf", False, counted=False)
case("no-break space at the end", [E + "\u00a0", "Cz"], "edf", False, counted=False)

print("wrong:", wrong)
print("biosigio from", os.path.dirname(biosigio.__file__))
sys.exit(1 if wrong else 0)
