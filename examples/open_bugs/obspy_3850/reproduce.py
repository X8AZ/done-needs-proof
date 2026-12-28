"""obspy/obspy issue 3850: ALSEP PSE and WTN times are one day late, and September 30, 1977 is dropped.

The reporter's excerpts sit on a JAXA server that could not be reached here, so this takes two small real tape files
shipped with obspy and writes other times into their frames: the reporter's counter value into the PSE file, and noon
of September 30, 1977 (day 273 of that year, the last day the reader's own date check allows) into the WTN file.
Run with any Python that has obspy installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys
from io import BytesIO
from pathlib import Path

import obspy
from obspy import UTCDateTime, read
from obspy.io.alsep.pse.tape import PseTape
from obspy.io.alsep.wt.tape import WtnTape

DATA = Path(obspy.__file__).parent / "io" / "alsep" / "tests" / "data"
DAY = 86_400_000


def with_first_time(name, tape, msec):
    """The bytes of a tape file, all frame counters shifted so that the first frame has the counter value msec."""
    raw = bytearray((DATA / name).read_bytes())
    with tape().open(str(DATA / name)) as records:
        frames = [frame for record in records for frame in record]
    shift, pos = msec - int(frames[0].msec_of_year), 0
    for frame in frames:
        old = bytes(frame.data[:5].astype("u1"))
        pos = raw.index(old, pos)
        value = int(frame.msec_of_year) + shift
        raw[pos:pos + 5] = (old[0] >> 7 << 39 | value << 4 | old[4] & 15).to_bytes(5, "big")
        pos += 5
    return raw


def first_time(raw, station, **kwargs):
    try:
        return min(trace.stats.starttime for trace in read(BytesIO(raw), **kwargs).select(station=station))
    except Exception as error:
        return f"no data ({type(error).__name__}: {str(error)[:40]})"


ok = True
pse = with_first_time("pse.a14.4.171.mini", PseTape, 18_219_235_580)
wtn = with_first_time("wtn.6.30.mini", WtnTape, 273 * DAY + DAY // 2)
wtn[8:10] = (1977).to_bytes(2, "big")
for what, got, want in (
    ("PSE, the reporter's 18,219,235,580 ms in 1971", first_time(pse, "S14", year=1971),
     UTCDateTime(1971, 7, 29, 20, 53, 55, 580000)),
    ("WTN, noon of day 273 of 1977", first_time(wtn, "S12"), UTCDateTime(1977, 9, 30, 12)),
):
    ok &= got == want
    print(f"{'ok  ' if got == want else 'FAIL'} {what}: got {got}, expected {want}")
print("obspy from", obspy.__file__)
sys.exit(0 if ok else 1)
