"""matchms/matchms issue 1081: retention times in minutes are read as if they were seconds.

Writes one scan three times: as mzML in minutes (5.9905, the value in the report), as mzML in seconds and as mzXML.
The three files say the same time, so retention_time must be 359.43 s for each. Exit 0 = the bug is gone, 1 = it is there.
"""

import base64
import contextlib
import io
import struct
import sys
import tempfile
import warnings
from pathlib import Path

import matchms
import numpy as np
from matchms import Spectrum
from matchms.cli.main import main
from matchms.exporting import save_as_mzml
from matchms.filtering import add_retention_time, require_retention_time
from matchms.importing import load_ms2_dataset, load_spectra

warnings.simplefilter("ignore")
MINUTES, SECONDS = 5.9905, 359.43
MZXML = """<?xml version="1.0" encoding="ISO-8859-1"?>
<mzXML xmlns="http://sashimi.sourceforge.net/schema_revision/mzXML_3.2"><msRun scanCount="1">
<scan num="1" msLevel="2" peaksCount="2" polarity="+" retentionTime="PT359.43S">
<precursorMz precursorIntensity="1">445.34</precursorMz>
<peaks precision="32" byteOrder="network" contentType="m/z-int">{}</peaks></scan></msRun></mzXML>
"""

ok = True


def check(name, value, expected=SECONDS):
    global ok
    good = value is not None and abs(value - expected) < 1e-6
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {value if value is None else round(value, 6)}, expected {expected}")


with tempfile.TemporaryDirectory() as tmp:
    minutes, seconds, mzxml, out = (Path(tmp) / name for name in ("minutes.mzML", "seconds.mzML", "scan.mzXML", "out.mgf"))
    for file, unit, time in ((minutes, "minute", MINUTES), (seconds, "second", SECONDS)):
        metadata = {"precursor_mz": 445.34, "charge": 1, "ionmode": "positive", "retention_time": time}
        scan = Spectrum(np.array([100.0, 200.0]), np.array([1.0, 0.5]), metadata)
        save_as_mzml(scan, file, retention_time_unit=unit)
    mzxml.write_text(MZXML.format(base64.b64encode(struct.pack(">4f", 100, 1, 200, 0.5)).decode()))

    for label, file in (("mzML in minutes", minutes), ("mzML in seconds", seconds), ("mzXML", mzxml)):
        spectrum = next(iter(load_spectra(str(file))))
        collection = add_retention_time(load_ms2_dataset(str(file)))
        check(f"{label}, single spectrum", add_retention_time(spectrum).get("retention_time"))
        check(f"{label}, collection", collection[0].get("retention_time"))
        if file == minutes:
            stored = spectrum.get("scan_start_time")
            check("mzML in minutes, scan_start_time of the loaded spectrum is left as stored", float(stored), MINUTES)

    kept = require_retention_time(add_retention_time(next(iter(load_spectra(str(minutes))))), minimum_rt=300)
    ok &= kept is not None
    print(f"{'ok  ' if kept else 'FAIL'} require_retention_time(minimum_rt=300) keeps the scan in minutes: {kept is not None}")

    # The command line with its default filters, which include add_retention_time.
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        main(["filter", "run", str(minutes), str(out), "--quiet"])
    check("matchms filter run on the file in minutes, written to mgf", next(iter(load_spectra(str(out)))).get("retention_time"))

print("matchms from", matchms.__file__)
sys.exit(0 if ok else 1)
