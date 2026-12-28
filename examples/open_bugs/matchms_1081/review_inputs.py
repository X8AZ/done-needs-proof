"""Inputs tried by the reviewing agent, which did not write the patch. None of them is in reproduce.py.

"must" lines have to be right; "limit" lines only show what still happens. Exit 0 = every must line is ok.
With patch.diff the exit code is 1 (inputs 9 and 13), which is why the patch was rejected. With first_version.diff it is 0.
"""

import base64
import pickle
import struct
import sys
import tempfile
import warnings
from pathlib import Path

import matchms
import numpy as np
from matchms import SpectraCollection, SpectraProcessor, Spectrum
from matchms.exporting import save_as_json, save_as_mgf, save_as_msp, save_as_mzml
from matchms.filtering import add_retention_time
from matchms.importing import load_spectra

warnings.simplefilter("ignore")
matchms.set_matchms_logger_level("ERROR")
MZXML = """<?xml version="1.0" encoding="ISO-8859-1"?>
<mzXML xmlns="http://sashimi.sourceforge.net/schema_revision/mzXML_3.2"><msRun scanCount="1">
<scan num="1" msLevel="2" peaksCount="2" polarity="+" {}>
<precursorMz precursorIntensity="1">445.34</precursorMz>
<peaks precision="32" byteOrder="network" contentType="m/z-int">{}</peaks></scan></msRun></mzXML>
"""
PEAKS = base64.b64encode(struct.pack(">4f", 100, 1, 200, 0.5)).decode()
ok = True


def show(kind, name, value, expected):
    global ok
    good = value is expected if expected is None else value is not None and abs(value - expected) < 1e-6
    if kind == "must":
        ok &= good
    shown = value if value is None else round(float(value), 6)
    print(f"{kind} {'ok   ' if good else 'WRONG'} {name}: {shown}, right value {expected}")


def both(kind, name, spectrum, expected):
    show(kind, f"{name}, spectrum", add_retention_time(spectrum).get("retention_time"), expected)
    show(kind, f"{name}, collection", add_retention_time(SpectraCollection([spectrum]))[0].get("retention_time"), expected)


def load(file, **options):
    return next(iter(load_spectra(str(file), **options)))


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)

    def mzxml(attribute):
        file = tmp / "scan.mzXML"
        file.write_text(MZXML.format(attribute, PEAKS))
        return load(file)

    def mzml(time, unit="minute", edit=None):
        file = tmp / "scan.mzML"
        metadata = {"precursor_mz": 445.34, "charge": 1, "ionmode": "positive", "retention_time": time}
        save_as_mzml(Spectrum(np.array([100.0, 200.0]), np.array([1.0, 0.5]), metadata), file, retention_time_unit=unit)
        if edit:
            text = file.read_text()
            assert edit[0] in text, text
            file.write_text(text.replace(*edit))
        return load(file)

    both("must", "1 mzXML time with minutes and seconds, PT5M59.43S", mzxml('retentionTime="PT5M59.43S"'), 359.43)
    both("must", "2 mzXML time with hours, PT1H1S", mzxml('retentionTime="PT1H1S"'), 3601)
    both("must", "3 mzXML without a time", mzxml(""), None)
    both("must", "4 mzML at 0 minutes", mzml(0.0), 0)

    minutes, seconds = mzml(5.9905), mzml(359.43, "second")
    stored = float(minutes.get("scan_start_time"))
    mixed = add_retention_time(SpectraCollection([minutes, seconds, mzxml('retentionTime="PT359.43S"')]))
    for i, name in enumerate(("mzML in minutes", "mzML in seconds", "mzXML")):
        show("must", f"5 one collection of three files, {name}", mixed[i].get("retention_time"), 359.43)
    show("must", "6 building a collection leaves the caller's spectrum alone", minutes.get("scan_start_time"), stored)

    twice = add_retention_time(add_retention_time(minutes))
    show("must", "7 filter run twice, spectrum", twice.get("retention_time"), 359.43)
    again = add_retention_time(SpectraCollection(list(add_retention_time(SpectraCollection([twice])))))
    show("must", "7 filter run twice, then through two collections", again[0].get("retention_time"), 359.43)
    both("must", "8 pickled, clone()d and harmonized again", Spectrum(
        minutes.mz, minutes.intensities, pickle.loads(pickle.dumps(minutes.clone())).metadata), 359.43)

    for save, name in ((save_as_mgf, "again.mgf"), (save_as_json, "again.json"), (save_as_msp, "again.msp")):
        save([add_retention_time(minutes)], str(tmp / name))
        both("must", f"9 filtered as a single spectrum, then written and read as {name[6:]}", load(tmp / name), 359.43)
    save_as_mzml(list(add_retention_time(SpectraCollection([minutes]))), tmp / "again.mzML")
    both("must", "9 filtered as a collection, then written and read as mzML", load(tmp / "again.mzML"), 359.43)
    processed = SpectraProcessor([add_retention_time]).process_spectrum(minutes)
    show("must", "10 SpectraProcessor on one spectrum", processed.get("retention_time"), 359.43)
    both("must", "11 mzML unit given by accession only", mzml(5.9905, edit=(' unitName="minute"', "")), 359.43)

    hour = mzml(0.5, edit=('unitAccession="UO:0000031" unitName="minute"', 'unitAccession="UO:0000032" unitName="hour"'))
    both("limit", "12 mzML in hours (outside the standard, which allows minutes and seconds)", hour, 1800)

    # save_as_mzml also writes the loaded scan_start_time, 5.9905 without a unit, and the loader prefers that entry.
    save_as_mzml(add_retention_time(minutes), tmp / "again.mzML")
    both("must", "13 filtered as a single spectrum, then written and read as mzML", load(tmp / "again.mzML"), 359.43)

print("matchms from", matchms.__file__)
sys.exit(0 if ok else 1)
