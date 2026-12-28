"""Inputs the first agent did not report, tried by a second agent: a collection against the same spectra one by one.

python check_patch.py review_inputs.py runs it without, then with patch.diff. Its output is in review_inputs.txt.
"ok" and "FAIL" are judged: a collection must do what the spectra do one by one. "note" lines are not judged.
Exit 0 = no FAIL, 1 = at least one.
"""

import contextlib
import io
import json
import sys
import tempfile
import warnings
from pathlib import Path

import matchms
import numpy as np
import yaml
from matchms import SpectraCollection, SpectraProcessor, Spectrum
from matchms.cli.main import main
from matchms.filtering import reduce_to_number_of_peaks

warnings.simplefilter("ignore")
failed = 0


def spectrum(n):
    mz = np.arange(1, n + 1) * 100.0
    return Spectrum(mz=mz, intensities=np.roll(np.arange(1.0, n + 1), 1), metadata={"parent_mass": 300.0})


def attempt(function, *args, **kwargs):
    """Return the result, or the error as text."""
    try:
        return function(*args, **kwargs)
    except Exception as error:
        return f"{type(error).__name__}: {str(error)[:60]}"


def together(spectra, *args, **kwargs):
    result = reduce_to_number_of_peaks(SpectraCollection(spectra), *args, **kwargs)
    return None if result is None else [s.peaks.mz.tolist() for s in result]


def singly(spectra, *args, **kwargs):
    kept = [reduce_to_number_of_peaks(s, *args, **kwargs) for s in spectra]
    return [s.peaks.mz.tolist() for s in kept if s is not None] or None


def counts(result):
    return [len(mz) for mz in result] if isinstance(result, list) else result


def compare(name, spectra, *args, judged=True, **kwargs):
    global failed
    a, b = attempt(together, spectra, *args, **kwargs), attempt(singly, spectra, *args, **kwargs)
    label = "note" if not judged else "ok  " if a == b else "FAIL"
    failed += label == "FAIL"
    print(f"{label} {name}: collection {counts(a)} | one by one {counts(b)}")


unequal = [spectrum(1), spectrum(3), spectrum(6)]
no_peaks = Spectrum(mz=np.array([]), intensities=np.array([]), metadata={"parent_mass": 300.0})

# Judged on the m/z values kept, printed as peak counts.
compare("n_max=False", unequal, n_max=False)
compare("n_max=True", unequal, n_max=True)
compare("n_max=0.5", unequal, n_max=0.5)
compare("n_max=numpy.int64(0)", unequal, n_max=np.int64(0))
compare("n_max=numpy.int64(2)", unequal, n_max=np.int64(2))
compare("n_max=-inf", unequal, n_max=-np.inf)
compare("n_max=4", unequal, n_max=4)
compare("positional (2, 4)", unequal, 2, 4)
compare("positional (0, 0)", unequal, 0, 0)
compare("n_required=-1, n_max=0", unequal, n_required=-1, n_max=0)
compare("n_required=5, n_max=2", unequal, n_required=5, n_max=2)
compare("n_required=7, more than any has", unequal, n_required=7)
compare("n_required=2, ratio_desired=0.01", unequal, n_required=2, ratio_desired=0.01)
compare("n_max=0, clone=None", unequal, n_max=0, clone=None)
compare("one spectrum without peaks, n_max=0", [no_peaks, spectrum(3)], n_max=0)
compare("n_max=None", unequal, n_max=None)
compare("n_required=None", unequal, n_required=None)

# Values the documentation does not allow.
compare("n_max=2.7", unequal, judged=False, n_max=2.7)
compare("n_max=nan", unequal, judged=False, n_max=np.nan)
compare("one n_max per spectrum, array [1, 2, 3]", unequal, judged=False, n_max=np.array([1, 2, 3]))
compare("one n_required per spectrum, array [0, 4, 4]", unequal, judged=False, n_required=np.array([0, 4, 4]))

# A workflow file can hold a number that PyYAML reads as text.
value = yaml.safe_load("n_max: 1e3")["n_max"]
step = ("reduce_to_number_of_peaks", {"n_max": value})
result = attempt(SpectraProcessor([step]).process_collection, SpectraCollection(unequal))
result = result if isinstance(result, str) else [len(s.peaks) for s in result]
print(f"note 'n_max: 1e3' in YAML is {value!r}; process_collection: {result}")

# The command line filters a collection.
MGF = "BEGIN IONS\nPEPMASS=300.0\nCHARGE=1+\nIONMODE=positive\n100.0 1.0\n200.0 5.0\n250.0 3.0\nEND IONS\n"


def command_line(name, *params):
    with tempfile.TemporaryDirectory() as tmp:
        source, target = Path(tmp, "in.mgf"), Path(tmp, "out.mgf")
        source.write_text(MGF)
        argv = ["filter", "run", str(source), str(target), "--filter", name, "--json", "--quiet"]
        for param in params:
            argv += ["--param", f"{name}.{param}"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = main(argv)
        error = json.loads(out.getvalue()).get("error")
        peaks = sum(line[:1].isdigit() for line in target.read_text().splitlines()) if target.exists() else None
    return code, peaks, error and error["message"]


for name, *params in (
    ("reduce_to_number_of_peaks", "n_max=0"),
    ("reduce_to_number_of_peaks", "n_max=2"),
    ("reduce_to_number_of_peaks", "n_max=1e3"),
    ("select_by_mz", "mz_from=500", "mz_to=10"),
):
    code, peaks, message = command_line(name, *params)
    written = "no file" if peaks is None else f"a file with {peaks} peaks"
    print(f"note matchms filter run, {name} {' '.join(params)}: exit {code}, {written}, error: {message}")

print("matchms from", matchms.__file__)
sys.exit(1 if failed else 0)
