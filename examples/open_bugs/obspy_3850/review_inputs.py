"""Second check: inputs that NOTE.md and the other scripts did not use. Prints what the installed obspy gives.

Real tape files shipped with obspy with the year, the tape type or the frame counters overwritten; no real tape has
these exact values. Run it on obspy without and with patch.diff; the two outputs are in result.json under "review".
"""

import warnings
from io import BytesIO
from pathlib import Path

import obspy
from obspy.io.alsep.core import _is_pse, _read_pse, _read_wth, _read_wtn
from obspy.io.alsep.pse.tape import PseTape
from obspy.io.alsep.util import check_date, get_utc
from obspy.io.alsep.wt.tape import WthTape, WtnTape

warnings.simplefilter("ignore")
DATA = Path(obspy.__file__).parent / "io" / "alsep" / "tests" / "data"
KINDS = {"pse": (_read_pse, PseTape), "wtn": (_read_wtn, WtnTape), "wth": (_read_wth, WthTape)}
DAY = 86_400_000


def moved(name, year, first, tape_type=None, station=None):
    """The tape with this year and with all counters shifted so that the first frame reads `first` ms."""
    raw = bytearray((DATA / name).read_bytes())
    with KINDS[name[:3]][1]().open(BytesIO(bytes(raw))) as records:
        frames = [frame for record in records for frame in record]
    shift, pos = int(first) - int(frames[0].msec_of_year), 0
    for frame in frames:
        old = bytes(frame.data[:5].astype("u1"))
        pos = raw.index(old, pos)
        value = max(int(frame.msec_of_year) + shift, 0)
        raw[pos:pos + 5] = (old[0] >> 7 << 39 | value << 4 | old[4] & 15).to_bytes(5, "big")
        pos += 5
    if raw[:16] == raw[16:32]:  # work tapes may repeat the header
        raw[24:26] = year.to_bytes(2, "big")
    raw[8:10] = year.to_bytes(2, "big")
    if station:
        raw[2:4] = station.to_bytes(2, "big")
    if tape_type:
        raw[:2] = tape_type.to_bytes(2, "big")
    return bytes(raw)


def show(label, reader, raw, **kwargs):
    stream = reader(BytesIO(raw), **kwargs)
    dates = f"{min(t.stats.starttime for t in stream)}" if stream else "no traces"
    stations = ",".join(sorted({t.stats.station for t in stream}))
    print(f"{label}: {len(stream)} traces {stations} {dates}")


for path in sorted(DATA.glob("*.mini")):
    reader, tape = KINDS[path.name[:3]]
    with tape().open(str(path)) as records:
        frames = [(int(r.year), int(f.msec_of_year) / DAY) for r in records for f in r]
    stream = reader(str(path))
    print(f"file {path.name}: year {frames[0][0]}, first counter {frames[0][1]:.5f} days, "
          f"earliest trace that passes the checks {min(t.stats.starttime for t in stream)}")

P14, WTN, WTH = "pse.a14.4.171.mini", "wtn.6.30.mini", "wth.1.5.mini"
show("1 PSE S14 first instant of 1974", _read_pse, moved(P14, 1974, DAY))
show("2 PSE S14 last day of 1973, day 365.5", _read_pse, moved(P14, 1973, 365.5 * DAY))
show("3 PSE S14 last day of leap 1976, day 366.5", _read_pse, moved(P14, 1976, 366.5 * DAY))
show("4 PSE S15 on its first allowed day, 212.5 of 1971", _read_pse, moved(P14, 1971, 212.5 * DAY, station=15))
show("5 PSE S15 the day before, 211.5 of 1971", _read_pse, moved(P14, 1971, 211.5 * DAY, station=15))
show("6 PSE S14 year= overrides a wrong year", _read_pse, moved(P14, 1999, 100.5 * DAY), year=1975)
show("7 PSE S14 counter 0 (bad frame), ignore_error", _read_pse, moved(P14, 1973, 0), ignore_error=True)
event = moved(P14, 1973, 100.5 * DAY, tape_type=2)
print("8 Event tape (type 2) goes to the PSE reader:", _is_pse(BytesIO(event)))
show("8 Event tape, day 100.5 of 1973", _read_pse, event)
show("9 PSE S14 headonly", _read_pse, moved(P14, 1973, 100.5 * DAY), headonly=True)
show("10 WTN day 274.5 of 1977 (October 1)", _read_wtn, moved(WTN, 1977, 274.5 * DAY))
show("11 WTN last millisecond of September 30, 1977", _read_wtn, moved(WTN, 1977, 274 * DAY - 1))
show("12 WTH day 273.5 of 1977", _read_wth, moved(WTH, 1977, 273.5 * DAY))
print("13 get_utc called with two arguments:", get_utc(1976, DAY))

two = moved(P14, 1973, 365.5 * DAY)
two = two + moved(P14, 1974, 1.5 * DAY)
stream = _read_pse(BytesIO(two))
print("14 PSE S14 two records, December 31, 1973 and January 1, 1974:",
      sorted({str(t.stats.starttime.date) for t in stream}))
first = {"first_day": 1} if "first_day" in get_utc.__code__.co_varnames else {}
for day in (61.5, 272.5, 273.5):  # the call the WTN reader makes
    year = 1976 if day < 100 else 1977
    print(f"15 S17 WTN day {day} of {year} accepted:", check_date(17, get_utc(year, day * DAY, **first)))
