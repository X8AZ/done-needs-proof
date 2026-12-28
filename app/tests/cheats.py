"""Try to change the history without it showing, and count.   python -m app.tests.cheats

Every cheat is made at every place where it can be made, in a real database written by the app's own code: 12 days, 3 runs a
day, a stamp every evening that is in a block three hours later, and two newest runs not stamped yet. The stamping service
is tests/fake_calendar.py. Each result is looked at by four checkers:

  plain     a plain local hash chain: number, date, what happened, fingerprint of the row before. No salt, no stamp.
  copy      the sealed history, when a copy of the stamps was kept where the cheat could not reach it.
  nothing   the sealed history, when the cheat controls everything: database, stamps, and new stamps made today for the changed
            rows. Nobody kept anything.
  line      the same, but one person kept the last line of one check (the newest one).

"shown" is a definite CHANGED (exit 1), "fault" is FAULTY (exit 5: a date or a stamp is false, by mistake or on purpose), "doubt"
is LATE (exit 4: no proof, but a rewrite is not ruled out), "missed" is anything else: the checker says no more than it would about an honest history. Writes app/results/history_cheats.json."""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from app import history, stamp, verify
from app.history import Seal, make_row, read_row, sha
from app.store import Store
from app.tests.fake_calendar import FakeCalendar

DAYS, START = 12, 1_798_000_000 // 86400 * 86400
END = START + (DAYS - 1) * 86400 + 22 * 3600                  # the evening of the last day: "now" for every check


def ts(at: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


@contextmanager
def clock(at: float):
    with mock.patch.object(history, "now", lambda: ts(at)), mock.patch.object(stamp.time, "time", lambda: at):
        yield


class World:
    """An honest history, a copy of its folder after every day, and the means to cheat."""

    def __init__(self, folder: Path):
        self.folder, self.calendar = Path(folder), FakeCalendar()
        self.data, self.stamper = self.folder / "honest", stamp.OpenTimestamps([self.calendar.url])
        self.runs, self.headers = 0, stamp.Headers(explorer=self.calendar.url)
        self.live(Store(self.data), 0, DAYS)

    def live(self, store, first: int, last: int, taint: str = "") -> None:
        for day in range(first, last):
            at = START + day * 86400
            for hour in (9, 12, 15):
                self.run(store, at + hour * 3600, taint)
            if day == last - 1:
                break
            with clock(at + 18 * 3600):
                assert stamp.stamp_round(store, self.stamper, store.path.parent / "stamps") == []
            self.calendar.mine(at + 21 * 3600)
            with clock(at + 21 * 3600 + 60):
                stamp.stamp_round(store, self.stamper, store.path.parent / "stamps", every=86400)
            shutil.copytree(store.path.parent, self.folder / f"day{day}{taint}", dirs_exist_ok=True)

    def run(self, store, at: float, taint: str = "") -> None:
        self.runs += 1
        n = self.runs
        store.accept(str(n) + taint, f"{n}{taint}".encode(), [(1, "owner/repo", n)])
        with mock.patch("app.store.time.time", lambda: at):
            job = store.take()
        with clock(at):
            store.started(job, True, head=f"{n:040x}", base="main")
        with clock(at + 60):
            if n % 10 == 7:                         # now and then a try fails, or the app is killed in the middle
                store.done(job, "GitHubError")
            elif n % 10 == 9:
                store.recover()
                store.done(job)
            else:
                store.verdict(job, b"evidence", [], conclusion="failure" if n % 4 == 1 or taint else "success", claims=3, failed=0,
                              unverified=0)
                store.done(job)

    def rows(self, data=None) -> list[bytes]:
        return verify.load(Path(data or self.data), [])[0]["shared"]

    def cheat(self, rows: list[bytes], stamps: list | None = None, start: Path | None = None) -> Path:
        """A data folder with these rows; `stamps` replaces what the folder and the database say about stamps."""
        data = self.folder / "cheat"
        shutil.rmtree(data, ignore_errors=True)
        shutil.copytree(start or self.data, data)
        with sqlite3.connect(data / "done-check.sqlite3") as db:
            db.execute("delete from history")
            db.executemany("insert into history values ('shared', ?, ?)", enumerate(rows, 1))
            if stamps is not None:
                db.execute("delete from stamps")
                db.executemany("insert into stamps (seq, seal, proof) values (?, ?, ?)", [(s.seq, s.written(), p) for s, p in stamps])
        db.close()
        if stamps is not None:
            shutil.rmtree(data / "stamps")
            Store(data).save_stamps(data / "stamps")
        return data

    def look(self, data: Path, copies=(), seen=()) -> verify.Findings:
        books, stamps = verify.load(data, [data / "stamps", *copies] if (data / "stamps").is_dir() and any(
            (data / "stamps").iterdir()) else list(copies))
        return verify.check_history(books, stamps, self.headers, seen, now=END, least_work=0)

    def restamp(self, rows: list[bytes], stamps: list) -> list:
        """Keep the stamps that still fit, stamp everything after them anew, today, for real."""
        fit = [(s, p) for s, p in stamps if s.seq <= len(rows) and
               history.root([history.leaf(r) for r in rows[s.first - 1:s.seq]]).hex() == s.root]
        done = 0                                    # only an unbroken row of stamps from row 1 on is worth keeping
        for k, (s, _) in enumerate(fit):
            if s.first != done + 1:
                fit = fit[:k]
                break
            done = s.seq
        rest = rows[done:]
        if not rest:
            return fit
        seal = Seal(len(rows), ts(END - 3600), history.root([history.leaf(r) for r in rest]).hex(), len(rest))
        with clock(END - 3600):
            proof = self.stamper.stamp(seal)
            self.calendar.mine(END - 1800)
            return fit + [(seal, self.stamper.upgrade(proof))]


def relink(rows: list[bytes], first: int, change=lambda n, row: None, gone=()) -> list[bytes]:
    """Rows from number `first` on written again with new numbers, links and salts; `change` edits, `gone` leaves out."""
    out, moved = rows[:first - 1], {n: n for n in range(first)}
    for n, raw in enumerate(rows[first - 1:], first):
        row = read_row(raw)
        if n in gone:
            continue
        change(n, row)
        if "run" in row["body"]:
            row["body"]["run"] = moved[row["body"]["run"]]
        out.append(make_row(out[-1] if out else None, "shared", row["kind"], row["body"], row["ts"]))
        moved[n] = len(out)
    return out


def flip(row: dict) -> None:
    body = row["body"]
    if "conclusion" in body:
        body["conclusion"] = "success" if body["conclusion"] == "failure" else "failure"
    elif "why" in body:
        body["why"] = "Other"
    else:
        body["note"] = "changed"


# -- the baseline ----------------------------------------------------------------------------------------------------------

def plain(rows: list[bytes]) -> list[dict]:
    """The same rows as an ordinary hash-chained log would hold them."""
    out, before = [], "0" * 64
    for raw in rows:
        row = {k: v for k, v in read_row(raw).items() if k in ("seq", "ts", "kind", "body")}
        row["prev"], before = before, sha(history.canonical({**row, "prev": before})).hex()
        out.append({**row, "hash": before})
    return out


def plain_holds(log: list[dict]) -> bool:
    before = "0" * 64
    for n, row in enumerate(log, 1):
        body = {k: v for k, v in row.items() if k != "hash"}
        if row["seq"] != n or row["prev"] != before or sha(history.canonical(body)).hex() != row["hash"]:
            return False
        before = row["hash"]
    return True


# -- the cheats -----------------------------------------------------------------------------------------------------------------

def cheats(w: World):
    """Yields (cheat, place, plain log after it, rows after it, stamps after it or None for untouched, and the stamps of someone
    who controls everything)."""
    rows, stamps = w.rows(), Store(w.data).stamps()
    log, total = plain(rows), len(rows)
    kinds = [read_row(r) for r in rows]

    def all_in(name, n, new, kept=None):
        """A careful cheat: the plain log is made to fit too."""
        return name, n, plain(new), new, kept, w.restamp(new, stamps)

    for n in range(1, total + 1):
        row = json.loads(rows[n - 1])
        flip(row)
        edited = rows[:n - 1] + [history.canonical(row)] + rows[n:]
        yield "edit one row", n, log[:n - 1] + [{**log[n - 1], "body": row["body"]}] + log[n:], edited, None, w.restamp(edited, stamps)
    for n in range(1, total):
        short = rows[:n - 1] + rows[n:]
        yield "delete one row", n, log[:n - 1] + log[n:], short, None, w.restamp(short, stamps)
    for n in range(1, total):
        yield "cut off the tail", n, log[:n], rows[:n], None, w.restamp(rows[:n], stamps)
    for n in range(1, total + 1):
        yield all_in("rewrite from a row on, re-link, keep the dates", n, relink(rows, n, lambda m, r: flip(r) if m == n else None))
    for n in range(1, total + 1):
        yield all_in("rewrite from a row on, re-link, date it today", n, relink(rows, n, lambda m, r: (
            flip(r) if m == n else None, r.update(ts=ts(END - 7200)))))
    for n in range(1, total + 1):                   # a verdict for a day that has not come yet
        yield all_in("rewrite from a row on, re-link, date it a year ahead", n, relink(rows, n, lambda m, r: (
            flip(r) if m == n else None, r.update(ts=ts(END + 365 * 86400)))))
    for n, row in enumerate(kinds, 1):
        if row["kind"] == "started":                # the run and whatever ended it, as if it had never happened
            gone = {n} | {m for m, r in enumerate(kinds, 1) if r["body"].get("run") == n}
            yield all_in("drop a started run, re-link", n, relink(rows, n, gone=gone))
    for n, row in enumerate(kinds, 1):
        if row["kind"] == "started":                # only the started row: its ending now points at nothing
            new, end = [], next(m for m, r in enumerate(kinds, 1) if r["body"].get("run") == n)
            fixed = relink(rows, n, lambda m, r: r["body"].pop("run") if m == end else None, gone={n})
            yield all_in("drop only the started row, re-link", n, new or fixed)
    for n in range(1, total):
        swapped = rows[:n - 1] + [rows[n], rows[n - 1]] + rows[n + 1:]
        yield "swap two rows", n, log[:n - 1] + [log[n], log[n - 1]] + log[n + 1:], swapped, None, w.restamp(swapped, stamps)
    for k in range(1, len(stamps)):                 # change a row of batch k, and give the batch the proof of the one before it
        seal, _ = stamps[k]
        new = relink(rows, seal.first, lambda m, r: flip(r) if m == seal.first else None)
        false = [(s, p) if j < k else (Seal(s.seq, s.ts, history.root([history.leaf(r) for r in new[s.first - 1:s.seq]]).hex(),
                                            s.leaf_count), stamps[k - 1][1]) for j, (s, p) in enumerate(stamps)]
        yield "replay an old stamp", seal.first, plain(new), new, false, false
    for day in range(DAYS - 1):
        old = w.folder / f"day{day}"
        yield "restore an old database", day + 1, plain(w.rows(old)), w.rows(old), Store(old).stamps(), Store(old).stamps()
    for k in range(len(stamps)):                    # change a row of batch k, and type the calendar's promise ourselves
        seal, _ = stamps[k]
        new = relink(rows, seal.first, lambda m, r: flip(r) if m == seal.first else None)
        false = [(s, p) if j < k else forged(s, new, w.calendar.url) for j, (s, p) in enumerate(stamps)]
        yield "forge a pending stamp", seal.first, plain(new), new, false, false


def forged(seal: Seal, rows: list[bytes], uri: str) -> tuple[Seal, bytes]:
    _, notary, _, _, timestamp = stamp.library()
    seal = Seal(seal.seq, seal.ts, history.root([history.leaf(r) for r in rows[seal.first - 1:seal.seq]]).hex(), seal.leaf_count)
    promise = timestamp.Timestamp(sha(seal.written()))
    promise.attestations.add(notary.PendingAttestation(uri))
    return seal, stamp.write(promise)


def guess(rows: list[bytes], log: list[dict]) -> dict:
    """Someone who sees only a verdict's fingerprint and knows its number, minute and link tries every likely row:
    each second of the minute, each verdict, up to 5 claims and as many failures."""
    result = {"tried_per_row": 0, "plain_found": 0, "sealed_found": 0, "rows": 0}
    for raw, line in list(zip(rows, log)):
        row = read_row(raw)
        if row["kind"] != "verdict" or result["rows"] == 5:
            continue
        result["rows"] += 1
        tried, targets = 0, (line["hash"], sha(raw).hex())
        for second in range(60):
            for conclusion in ("success", "failure", "neutral", "cancelled"):
                for claims in range(6):
                    for failed in range(claims + 1):
                        at = f"{row['ts'][:17]}{second:02d}Z"
                        body = {**{k: v for k, v in row["body"].items() if k not in ("conclusion", "claims", "failed")},
                                "conclusion": conclusion, "claims": claims, "failed": failed}
                        tried += 1
                        fields = {"seq": row["seq"], "ts": at, "kind": "verdict", "body": body}
                        result["plain_found"] += sha(history.canonical({**fields, "prev": line["prev"]})).hex() == targets[0]
                        # the salt is the only thing withheld; the evidence and log fingerprints are given to the guesser
                        result["sealed_found"] += sha(history.canonical({
                            **fields, "v": 1, "book": "shared", "prev": row["prev"], "salt": "0" * 64})).hex() == targets[1]
        result["tried_per_row"] = tried
    return result


def word(code: int) -> str:
    return {1: "shown", 5: "fault", 4: "doubt"}.get(code, "missed")


def measure(folder) -> dict:
    w = World(folder)
    rows = w.rows()
    honest = w.look(w.data)
    last = next(r for r in reversed(rows) if read_row(r)["kind"] == "verdict")
    line = ("shared", read_row(last)["seq"], sha(last).hex())
    trials = []
    for name, n, log, new, kept, own in cheats(w):
        a = w.look(w.cheat(new, kept), [w.data / "stamps"])
        everything = w.cheat(new, own)
        trials.append({"cheat": name, "at": n, "plain": "missed" if plain_holds(log) else "shown", "copy": word(a.code()),
                       "nothing": word(w.look(everything).code()), "line": word(w.look(everything, seen=[line]).code())})
    names = list(dict.fromkeys(t["cheat"] for t in trials))
    count = {name: {"places": sum(t["cheat"] == name for t in trials), **{
        who: {s: n for s in ("shown", "fault", "doubt", "missed") if (n := sum(t["cheat"] == name and t[who] == s for t in trials))}
        for who in ("plain", "copy", "nothing", "line")}} for name in names}
    # A copy of the stamps protects what they cover. Which misses are only rows that were never stamped?
    covered = max(s.seq for s, _ in Store(w.data).stamps())
    return {"honest_history": {"rows": len(rows), "stamped_up_to_row": covered, "exit_code": honest.code(), "changed": honest.changed,
                               "late": honest.late, "plain_holds": plain_holds(plain(rows))},
            "copy_not_shown_at": {name: [t["at"] for t in trials if t["cheat"] == name and t["copy"] not in ("shown", "fault")] for name in names},
            "summary": count, "guess_a_row_from_its_fingerprint": guess(rows, plain(rows)), "trials": trials}


def table(result: dict) -> str:
    """As it stands in README.md."""
    def cell(c):
        return ", ".join(f"{n} {s}" for s, n in c.items())
    return "\n".join(["| Cheat | Places | Plain local chain | Sealed, a copy of the stamps kept | Sealed, nothing kept | Sealed, one check's last line kept |",
                      "|---|---|---|---|---|---|",
                      *(f"| {name} | {c['places']} | {cell(c['plain'])} | {cell(c['copy'])} | {cell(c['nothing'])} | {cell(c['line'])} |"
                        for name, c in result["summary"].items())])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="done-check-cheats-") as folder:
        result = measure(folder)
    out = Path(__file__).resolve().parents[1] / "results/history_cheats.json"
    trials = result.pop("trials")
    out.write_text(json.dumps(result, indent=1)[:-2] + ',\n "trials": [\n  ' + ",\n  ".join(map(json.dumps, trials)) + "\n ]\n}\n")
    print(table(result))
    print(json.dumps({k: v for k, v in result.items() if k != "summary"}, indent=1))
    sys.exit(0)
