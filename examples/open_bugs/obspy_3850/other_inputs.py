"""What the patch changes in every ALSEP file shipped with obspy: printed as JSON, compared by check_patch.py.

For each file, with the default checks and with ignore_error=True: every trace's id, start time, length and a hash of
its samples. Also the start time of one WTN file moved to the edges of a year.
"""

import hashlib
import json
from io import BytesIO
from pathlib import Path

import obspy
from obspy.io.alsep.core import _read_pse, _read_wth, _read_wtn

READERS = {"pse": _read_pse, "wtn": _read_wtn, "wth": _read_wth}
DATA = Path(obspy.__file__).parent / "io" / "alsep" / "tests" / "data"
result = {}
for path in sorted(DATA.glob("*.mini")):
    for ignore_error in (False, True):
        result[f"{path.name} ignore_error={ignore_error}"] = [
            [t.id, t.stats.starttime.ns, t.stats.npts, hashlib.sha256(t.data.tobytes()).hexdigest()[:16]]
            for t in READERS[path.name[:3]](str(path), ignore_error=ignore_error)]

for name, year, day in (("January 1, day 1", 1976, 1), ("leap day, day 60", 1976, 60), ("December 31, day 366", 1976, 366)):
    raw = bytearray((DATA / "wtn.6.30.mini").read_bytes())
    raw[8:10] = year.to_bytes(2, "big")
    for pos in (16, 112):  # the two frames of this file
        raw[pos:pos + 5] = (day * 86_400_000 << 4 | raw[pos + 4] & 15).to_bytes(5, "big")
    result[name] = str(min(t.stats.starttime for t in _read_wtn(BytesIO(raw))))
print(json.dumps(result))
