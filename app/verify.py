"""Check the sealed history, or one row of it, without trusting the app that wrote it.

    python3 -m app.verify row ROW.json [--proof ROW.json.ots] [--headers FILE | --explorer URL]
                                       [--seen BOOK:NUMBER:FINGERPRINT] [--stamps FOLDER]...
                                       [--check CHECK.json] [--log LOG --log-salt HEX]
        for anyone who was given a row and its proof. Needs no database and does not ask the app anything.
        --stamps: a copy of the app's stamps that you or somebody else kept. Without it, or --seen, a row of a second history
        that was stamped beside the real one looks just as good.
        --check: the check run as GitHub's API gives it. --log: your agent's session log, and the salt you kept with it.

    python3 -m app.verify history [--data FOLDER] [--stamps FOLDER]... [--headers FILE | --explorer URL]
                                  [--seen BOOK:NUMBER:FINGERPRINT]...
        for the operator: every row and link, against every stamp in the database and in the folders. A stamp folder only
        says something about a cheat by the operator if a copy of it was kept where the operator could not reach it.

    python3 -m app.verify fingerprint LOG [--salt HEX]
        for a team: the `Session-Log:` line for a commit message. The log is read here and goes nowhere.

Nothing is sent anywhere, except that --explorer asks the named block explorer for Bitcoin blocks by number.
Exit code, the first that fits: 1 CHANGED, rows were changed, removed or do not belong together; 5 FAULTY, a date is false or a
stamp proves nothing, by a wrong clock, a bad calendar, a damaged file or a cheat; 4 LATE, rows were stamped late or should have
been stamped by now, so a rewrite cannot be ruled out; 3 NOT YET or NO PROOF, rows are still waiting for their stamp, or never get
one, as those of private repositories; 0 HOLDS, every row looked at was stamped in time and is unchanged. 2: could not be checked.

A seal shows "not changed since the stamp". It never shows that a row was true when it was written.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sqlite3
import sys
import time
from pathlib import Path

from app import history, stamp
from app.history import Seal, moment, read_row, root, salted, sha

LATE = 2 * 86400            # a stamp is normally in a block within a day; one that took longer proves too little
DRIFT = 2 * 3600            # Bitcoin's own clock may be this far off
MEANING = "A seal shows that a row has not changed since the stamp. It never shows that the row was true."


def day(seconds: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(seconds))


def clean(text) -> str:
    """Text that may come from a row, a proof or a server, fit to be shown: one line, nothing that a terminal would obey, not endless."""
    text = "".join(c if c.isprintable() else " " for c in str(text)[:2001])
    return text if len(text) <= 2000 else text[:1997] + "..."


class Findings:
    """changed: these are not the rows that were written or stamped. faulty: a date or a stamp is false, which says nothing about
    the rows. late: nothing wrong seen, nothing ruled out. open: too new to be protected. bare: will never be protected."""

    def __init__(self):
        self.changed, self.faulty, self.late, self.open, self.bare, self.notes = [], [], [], [], [], []

    def code(self) -> int:
        return 1 if self.changed else 5 if self.faulty else 4 if self.late else 3 if self.open or self.bare else 0

    def text(self) -> str:
        lines = []
        for word, found in (("CHANGED", self.changed), ("FAULTY", self.faulty), ("LATE", self.late), ("NOT YET", self.open),
                            ("NO PROOF", self.bare), ("note", self.notes)):
            lines += [f"{word:<8} {clean(f)}" for f in found[:20]]
            lines += [f"{word:<8} ... and {len(found) - 20} more"] if len(found) > 20 else []
        lines.append({0: "HOLDS    Every row looked at was stamped in time, and is unchanged since.",
                      1: "RESULT   Something here is not what was written or stamped (see CHANGED).",
                      3: "RESULT   No sign of a change, but not all of it is protected (see NOT YET and NO PROOF).",
                      4: "RESULT   No proof of a change, but a rewrite cannot be ruled out for the rows marked LATE.",
                      5: "RESULT   No proof of a change to a row, but a date or a stamp is false (see FAULTY). A wrong clock, a bad calendar or "
                         "a damaged file can cause that, and so can a cheat."}[self.code()])
        return "\n".join([*lines, MEANING])


def spans(numbers: list[int]) -> str:
    """1, 2, 3, 7 as "1 to 3, 7"."""
    parts = []
    for n in numbers:
        if parts and parts[-1][1] == n - 1:
            parts[-1][1] = n
        else:
            parts.append([n, n])
    return ", ".join(f"{a} to {b}" if a < b else str(a) for a, b in parts)


# -- the whole history ------------------------------------------------------------------------------------------------------

def check_chain(found: Findings, book: str, raws: list[bytes], now: float) -> list[dict | None]:
    """Numbers, links, and that every run which was started also ended, and the other way round."""
    rows, before, open_runs, verdicts, set_back = [], history.FIRST, {}, set(), False
    for n, raw in enumerate(raws, 1):
        name = f"{book} row {n}"
        try:
            row = read_row(raw)
        except ValueError as exc:
            found.changed.append(f"{name}: {exc}")
            rows.append(None)
            before = sha(raw).hex()
            continue
        if row["seq"] != n or row["book"] != book:
            found.changed.append(f"{name}: here stands row {row['seq']} of the {row['book']} history")
        if row["prev"] != before:
            found.changed.append(f"{name}: does not follow from the row before it")
        if rows and rows[-1] and row["ts"] < rows[-1]["ts"]:
            set_back = True
            found.notes.append(f"{name} is dated before the row above it: a clock was set back, or a date is made up")
        run = row["body"].get("run")
        run = run if type(run) is int else 0
        if row["kind"] == "started":
            open_runs[n] = row
        elif row["kind"] == "sealed" and set(row["body"]) == {"fingerprint", "history"}:
            pass                                    # a record that is kept elsewhere (vault/): it is no run and needs no ending
        elif row["kind"] in history.ENDS and run in open_runs:
            began = open_runs.pop(run)["body"]
            verdicts |= {run} if row["kind"] == "verdict" else set()
            if any(row["body"].get(k) != began.get(k) for k in ("repo", "pr", "head")):
                found.changed.append(f"{name}: ends the run of row {run}, but is about something else")
        elif not (row["kind"] == "not posted" and run in verdicts):
            found.changed.append(f"{name}: a \"{row['kind']}\" for a run that was not open (row {run})")
        rows.append(row)
        before = sha(raw).hex()
    newest = max((moment(r["ts"]) for r in rows if r), default=0)
    for n, row in open_runs.items():
        what = f"{book} row {n}: a run was started for {row['body'].get('repo')}#{row['body'].get('pr')} and has no ending"
        if newest - moment(row["ts"]) > 86400:
            # With dates that jump about, a day in the rows need not have been a day.
            (found.faulty if set_back or newest > now + DRIFT else found.changed).append(what + ", though the app went on for more than a day")
        else:
            found.notes.append(what + ": it is running now, or was cut short and the app has not been started since")
    return rows


def check_stamps(found: Findings, raws: list[bytes], rows: list, stamps: list, headers, now: float, least_work=None) -> None:
    """`stamps`: [(where it was found, Seal, proof)]. Fills in which rows of the shared history are protected."""
    in_block, says = {}, {}                         # last row covered: time of the block, and its name
    dates, useless = {}, []                         # seals with a false date; stamps that prove nothing
    for where, seal, proof in sorted(stamps, key=lambda s: s[1].seq):
        name = f"stamp for rows {seal.first} to {seal.seq} ({where})"
        good = True
        if seal.seq > len(raws):
            found.changed.append(f"{name}: the history ends at row {len(raws)}, so later rows were cut off, or this is an old copy")
            good = False
        elif root([history.leaf(r) for r in raws[seal.first - 1:seal.seq]]).hex() != seal.root:
            found.changed.append(f"{name}: these are not the rows that were stamped")
            good = False
        if not proof:
            found.notes.append(f"{name}: has no proof beside it")
            continue
        try:
            s = stamp.standing(stamp.read(proof, seal.written()), headers, least_work)
        except ValueError as exc:
            s = stamp.Standing("wrong", str(exc))
        if s.kind == "wrong":
            useless.append((seal, f"{name} proves nothing: {s.says}"))
        elif s.kind == "final":                     # it shows that the rows were there when the block was made, whatever date it has
            if s.time < moment(seal.ts) - DRIFT:
                dates[seal] = f"{name}: dated {seal.ts}, but already in a block of {day(s.time)}; the date is false"
            if good:
                in_block[seal.seq], says[seal.seq] = min(s.time, in_block.get(seal.seq, s.time)), s.says
        else:
            found.notes.append(f"{name}: {s.kind}, {s.says}")
    if in_block:
        n = max(in_block)
        found.notes.append(f"{len(in_block)} stamps are final and fit the rows; the newest covers rows up to {n}: {says[n]}, "
                           f"{day(in_block[n])}")
    # Rows are linked, so a stamp also covers every row before its own batch: from its later date on.
    late, never, new, ahead, best = [], [], [], [], None
    for n in range(len(raws), 0, -1):
        if n in in_block:
            best = min(in_block[n], best) if best else in_block[n]
        row = rows[n - 1]
        if row is None:
            continue
        if moment(row["ts"]) > (best or now) + DRIFT:
            ahead.append((n, best or now))
        if best and best - moment(row["ts"]) > LATE:
            late.append((n, best))
        elif best is None:
            (never if now - moment(row["ts"]) > LATE else new).append(n)
    found.faulty += dates.values()
    if ahead:
        found.faulty.append(f"rows {spans([n for n, _ in ahead][::-1])} are dated later than they were seen to be there (first: row {ahead[-1][0]}, "
                            f"dated {rows[ahead[-1][0] - 1]['ts']}, was there on {day(ahead[-1][1])}); their dates are false")
    # Rows that are shown to be in time by other stamps lose nothing by a useless one.
    weak = {n for n, _ in late} | {*never, *new}
    for seal, text in useless:
        (found.faulty if weak.intersection(range(seal.first, seal.seq + 1)) else found.notes).append(text)
    if late:
        found.late.append(f"rows {spans([n for n, _ in late][::-1])} were in no block within {LATE // 86400} days of their own dates (first: "
                          f"{day(min(b for _, b in late))}). They have not changed since; before that, nothing is shown")
    if never:
        found.late.append(f"rows {spans(never[::-1])} are older than {LATE // 86400} days and have no final stamp. Whoever holds the database "
                          "could have rewritten them")
    if new:
        found.open.append(f"rows {spans(new[::-1])} have no final stamp yet, so they are not protected yet")


def parse_seen(text: str) -> tuple[str, int, str]:
    book, n, mark = text.strip().strip("`").split(":")
    if book not in history.BOOKS or len(bytes.fromhex(mark)) != 32:
        raise ValueError
    return book, int(n), mark.lower()


def check_history(books: dict, stamps: list, headers, seen=(), now: float | None = None, least_work=None) -> Findings:
    """books: {name: [row bytes in order of number]}."""
    found, now = Findings(), time.time() if now is None else now
    for book in history.BOOKS:
        raws = books.get(book, [])
        rows = check_chain(found, book, raws, now)
        if book == "shared":
            check_stamps(found, raws, rows, stamps, headers, now, least_work)
        elif raws:
            found.bare.append(f"private rows 1 to {len(raws)} are never stamped: only their links were checked, and whoever holds "
                              "the database could have rewritten them")
        else:
            found.notes.append("there are no private rows here. If there were any once, nothing but a line kept from a check (--seen) shows it")
        for _, n, mark in [s for s in seen if s[0] == book]:
            if n > len(raws):
                found.changed.append(f"{book} row {n} was seen, but the history ends at row {len(raws)}")
            elif n < 1 or sha(raws[n - 1]).hex() != mark:
                found.changed.append(f"{book} row {n} is not the row that was seen")
        if raws:
            found.notes.append(f"{book} history: {len(raws)} rows, the newest from {(rows[-1] or {}).get('ts')}")
    if not any(books.values()):
        found.open.append("there are no rows")
    return found


def load(data: Path, folders: list[Path]) -> tuple[dict, list]:
    """Rows and stamps as they are stored. Opened for reading only."""
    file = data / "done-check.sqlite3"
    if not file.exists():
        raise OSError(f"no database at {file}")
    db = sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
    try:
        db.execute("begin")
        rows = db.execute("select book, seq, row from history order by book, seq").fetchall()
        kept = db.execute("select seal, proof from stamps").fetchall()
    finally:
        db.close()
    def raw(cell) -> bytes:                         # someone who edits the database by hand may leave text or a number
        return cell if isinstance(cell, bytes) else str(cell).encode()
    books = {b: [raw(r) for book, _, r in rows if book == b] for b in {book for book, _, _ in rows}}
    if strange := set(books) - set(history.BOOKS):
        raise ValueError(f"unknown history {', '.join(map(str, strange))}")
    stamps = [("database", Seal.read(raw(seal)), raw(proof)) for seal, proof in kept]
    return books, stamps + [s for folder in folders for s in load_stamps(folder)]


def small(path, most: int = 16 << 20) -> bytes:
    """A file that somebody else may have made: never read further than any honest one goes."""
    with open(path, "rb") as f:
        data = f.read(most + 1)
    if len(data) > most:
        raise ValueError(f"{path} is too big: more than {most:,} bytes")
    return data


def load_stamps(folder: Path) -> list:
    files = sorted(folder.glob("rows-to-*.json"))
    if not files:
        raise OSError(f"no stamps in {folder}")
    ots = [Path(f"{f}.ots") for f in files]
    if big := [f for f in [*files, *ots] if f.exists() and f.stat().st_size > stamp.MAX_PROOF]:
        raise OSError(f"{big[0]} is too big to be a stamp")
    return [(str(f), Seal.read(f.read_bytes()), o.read_bytes() if o.exists() else b"") for f, o in zip(files, ots)]


# -- one row ----------------------------------------------------------------------------------------------------------------

def same_history(found: Findings, row: dict, seal: Seal, kept: list) -> None:
    """Is the row's batch the one that the kept stamps know? If not, somebody stamped two histories."""
    beside = [(where, k) for where, k, _ in kept if k.first <= seal.seq and seal.first <= k.seq]
    for where in [where for where, k in beside if k != seal]:
        found.changed.append(f"it is not from the history whose stamps were kept: {where} seals other rows under the same numbers")
    if not beside:
        found.bare.append(f"the kept stamps do not reach row {row['seq']}, so nothing shows that it is from the same history")
    elif all(k == seal for _, k in beside):
        found.notes.append("its batch is one of those in the kept stamps")


def check_of(check: dict) -> tuple[str, str]:
    """(repository, commit) a check run belongs to, as GitHub's API says it; "" for what is not there."""
    where = re.search(r"/repos/([^/]+/[^/]+)/check-runs/", str(check.get("url")))
    return where[1] if where else "", str(check.get("head_sha") or "")


def check_row(raw: bytes, proof: bytes, headers, seen=(), check: dict | None = None, log=None, log_salt="",
              least_work=None, kept: list | None = None, now: float | None = None) -> tuple[Findings, dict]:
    """`kept`: stamps that were kept apart from the app, as load_stamps gives them."""
    found, row = Findings(), read_row(raw)
    known = time.time() if now is None else now     # the row was there by then
    if not proof:
        found.bare.append("there is no proof with this row, so nothing shows that it was not changed")
    else:
        seal, rest = stamp.read_row_proof(raw, row["seq"], proof)
        s = stamp.standing(rest, headers, least_work)
        batch = f"row {row['seq']} is one of the {seal.leaf_count} rows sealed on {seal.ts} (rows {seal.first} to {seal.seq}, root {seal.root})"
        if s.kind == "final":
            known = min(known, s.time)
            if s.time < moment(seal.ts) - DRIFT:
                found.faulty.append(f"the seal is dated {seal.ts}, but it was already in a block of {day(s.time)}: its date is false")
        if s.kind == "wrong":
            found.faulty.append(f"{batch}, but the stamp proves nothing: {s.says}")
        elif s.kind != "final":
            found.open.append(f"{batch}, but the stamp is not final: {s.says}")
        elif s.time - moment(row["ts"]) > LATE:
            found.late.append(f"{batch}; it says {row['ts']} but was in no block before {day(s.time)}. It has not changed since; "
                              "before that, nothing is shown")
        else:
            found.notes.append(f"{batch}; {s.says}, {day(s.time)}")
        if kept is not None:
            same_history(found, row, seal, kept)
        elif not seen:
            found.notes.append("nothing given here shows that the app kept only one history: compare with a copy of its stamps (--stamps), or "
                               "with the last line of the check (--seen)")
    if moment(row["ts"]) > known + DRIFT:
        found.faulty.append(f"the row is dated {row['ts']}, but was already there on {day(known)}: its date is false")
    for book, n, mark in seen:
        if (book, n, mark) == (row["book"], row["seq"], sha(raw).hex()):
            found.notes.append("it is the row that was seen")
        else:
            found.changed.append(f"it is not the row that was seen ({book} row {n})")
    if check is not None:
        out = check.get("output") or {}
        for what, its, ours in zip(("repository", "commit"), check_of(check), (row["body"].get("repo"), row["body"].get("head"))):
            if not its:
                found.bare.append(f"the given check does not say which {what} it belongs to, so that was not compared")
            elif its.lower() != str(ours).lower():
                found.changed.append(f"the given check belongs to the {what} {its}, and the row to {ours}"
                                     + " (a repository renamed since looks like this too)" * (what == "repository"))
        text = history.evidence(str(check.get("conclusion")), out.get("title") or "",
                                (out.get("summary") or "").rpartition(history.NOTE)[0], out.get("text") or "")
        if salted(row["salt"], "evidence", text) == row["body"].get("evidence"):
            found.notes.append("the report in the given check is, word for word, the evidence this row was made from")
        else:
            found.changed.append("the report in the given check is not the evidence this row was made from")
    if log is not None:
        if salted(row["salt"], "log", bytes.fromhex(history.log_fingerprint(log, log_salt))) in (row["body"].get("logs") or []):
            found.notes.append("the given session log is one that was named when this row was made")
        else:
            found.changed.append("the given session log, with that salt, is not one this row names")
    return found, row


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m app.verify", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    one, all_, mark = sub.add_parser("row"), sub.add_parser("history"), sub.add_parser("fingerprint")
    for p in (one, all_):
        p.add_argument("--headers", default="", help="a file with Bitcoin block headers, 160 hex digits each")
        p.add_argument("--explorer", default="", help="an Esplora block explorer, for example https://blockstream.info/api")
        p.add_argument("--seen", action="append", default=[], help="a fingerprint copied from a check: BOOK:NUMBER:FINGERPRINT")
        p.add_argument("--stamps", action="append", default=[], help="a folder with a copy of the stamps")
    one.add_argument("row")
    one.add_argument("--proof", help="default: the row's file name with .ots at the end, if there is one")
    one.add_argument("--check"), one.add_argument("--log"), one.add_argument("--log-salt")
    all_.add_argument("--data", default=os.environ.get("DONE_CHECK_DATA_DIR") or "/var/lib/done-check")
    mark.add_argument("log"), mark.add_argument("--salt")
    a = ap.parse_args(argv)
    try:
        if a.what == "fingerprint":
            salt = a.salt or secrets.token_hex(32)
            with open(a.log, "rb") as log:
                print(f"Session-Log: {history.log_fingerprint(log, salt)}")
            print(f"Put that line at the end of the commit message. Keep the log and this salt, together: {salt}", file=sys.stderr)
            return 0
        try:
            seen = [parse_seen(s) for s in a.seen]
        except ValueError:
            raise ValueError("--seen wants BOOK:NUMBER:FINGERPRINT, as in the last line of a check") from None
        headers = stamp.Headers(a.headers, a.explorer)
        if a.what == "row":
            if a.log and not a.log_salt:
                raise ValueError("--log needs --log-salt, the salt that was printed with its fingerprint")
            raw, proof = small(a.row), Path(a.proof or a.row + ".ots")
            proof = small(proof) if a.proof or proof.exists() else b""
            log = open(a.log, "rb") if a.log else None
            check = json.loads(small(a.check)) if a.check else None
            if check is not None and (not isinstance(check, dict) or not isinstance(check.get("output") or {}, dict)):
                raise ValueError("--check wants one check run, as GitHub's API gives it")
            kept = [s for folder in a.stamps for s in load_stamps(Path(folder))] if a.stamps else None
            try:
                found, row = check_row(raw, proof, headers, seen, check, log, a.log_salt, kept=kept)
            except ValueError as exc:               # not a row, or a proof that belongs to another one
                found, row = Findings(), None
                found.changed.append(str(exc))
            if row:
                print(json.dumps({k: row[k] for k in ("book", "seq", "ts", "kind", "body")}, indent=1))
        else:
            data = Path(a.data)
            usual = Path(os.environ.get("DONE_CHECK_STAMP_DIR") or data / "stamps")
            folders = [usual] * any(usual.glob("rows-to-*.json")) + [Path(f) for f in a.stamps]
            try:
                books, stamps = load(data, folders)
            except ValueError as exc:
                found = Findings()
                found.changed.append(str(exc))
            else:
                found = check_history(books, stamps, headers, seen)
        print(found.text())
        return found.code()
    except (OSError, ValueError, sqlite3.Error, stamp.StampError) as exc:
        print(f"could not check: {clean(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
