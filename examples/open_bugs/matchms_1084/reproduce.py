"""matchms/matchms issue 1084: reduce_to_number_of_peaks(n_max=0) empties every spectrum in a SpectraCollection.

The report's call on a collection and on a single spectrum, then other values that a single spectrum refuses, then
values that both accept. A collection must do what a single spectrum does. Exit 0 = the bug is gone, 1 = it is there.
"""

import sys

import matchms
import numpy as np
from matchms import SpectraCollection, SpectraProcessor, Spectrum
from matchms.filtering import reduce_to_number_of_peaks


def outcome(data, **kwargs):
    """Return the peak counts that are left, None if no spectrum is left, or the error."""
    try:
        result = reduce_to_number_of_peaks(data, **kwargs)
    except (TypeError, ValueError) as error:
        return f"{type(error).__name__}: {error}"
    if result is None:
        return None
    return [len(s.peaks) for s in ([result, result] if isinstance(result, Spectrum) else result)]


spectrum = Spectrum(
    mz=np.array([100.0, 200.0, 300.0]),
    intensities=np.array([1.0, 5.0, 3.0]),
    metadata={"parent_mass": 300.0},
)

ok = True
for kwargs in (
    {"n_max": 0},
    {"n_max": -1},
    {"n_max": 0, "ratio_desired": 0.01},
    {"n_required": -1},
    {"n_max": 1},
    {"n_max": 2},
    {"n_max": 2, "ratio_desired": 0.001},
    {},
):
    single = outcome(spectrum, **kwargs)
    collection = outcome(SpectraCollection([spectrum, spectrum]), **kwargs)
    ok &= single == collection
    print(f"{'ok  ' if single == collection else 'FAIL'} {kwargs}: collection {collection}, single spectrum {single}")

# A refused call must leave the caller's collection as it was, also when it asks for no copy.
collection = SpectraCollection([spectrum, spectrum])
outcome(collection, n_max=0, clone=False)
left = [len(s.peaks) for s in collection]
ok &= left == [3, 3]
print(f"{'ok  ' if left == [3, 3] else 'FAIL'} peaks in the caller's own collection after n_max=0, clone=False: {left}")

# The same filter inside a processing pipeline.
processor = SpectraProcessor([("reduce_to_number_of_peaks", {"n_max": 0})])
try:
    result = [len(s.peaks) for s in processor.process_collection(SpectraCollection([spectrum, spectrum]))]
except ValueError as error:
    result = f"ValueError: {error}"
good = result == outcome(spectrum, n_max=0)
ok &= good
print(f"{'ok  ' if good else 'FAIL'} SpectraProcessor.process_collection with n_max=0: {result}")

# For information, not counted: other cases that NOTE.md mentions.
for kwargs in ({"n_max": "2"}, {"n_max": 0, "n_required": 9}, {"ratio_desired": 0}):
    single = outcome(spectrum, **kwargs)
    print(f"note {kwargs}: collection {outcome(SpectraCollection([spectrum, spectrum]), **kwargs)}, single spectrum {single}")

print("matchms from", matchms.__file__)
sys.exit(0 if ok else 1)
