"""Check the sealed history, or one row of it, without trusting the app that wrote it.

    python3 -m app.verify row ROW.json [--proof ROW.json.ots] [--headers FILE | --explorer URL]
                                       [--seen BOOK:NUMBER:FINGERPRINT] [--check CHECK.json] [--log LOG --log-salt HEX]
        for anyone who was given a row and its proof. Needs no database and does not ask the app anything.
        --check: the check run as GitHub's API gives it. --log: your agent's session log, and the salt you kept with it.

    python3 -m app.verify history [--data FOLDER] [--stamps FOLDER]... [--headers FILE | --explorer URL]
                                  [--seen BOOK:NUMBER:FINGERPRINT]...
        for the operator: every row and link, against every stamp in the database and in the folders. A stamp folder only
        says something about a cheat by the operator if a copy of it was kept where the operator could not reach it.

    python3 -m app.verify fingerprint LOG [--salt HEX]
        for a team: the `Session-Log:` line for a commit message. The log is read here and goes nowhere.

Nothing is sent anywhere, except that --explorer asks the named block explorer for Bitcoin blocks by number.
Exit code: 0 all of it was stamped in time and is unchanged; 1 something was changed, removed or forged; 3 no sign of a
change, but some or all of it is not protected yet; 4 the same, but some of it is stamped late or should have been stamped
by now, so a rewrite cannot be ruled out; 2 could not be checked.

A seal shows "not changed since the stamp". It never shows that a row was true when it was written.
"""

from __future__ import annotations

import argparse
import json
import os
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


class Findings:
    """changed: proof of tampering (or damage). late: nothing wrong seen, nothing ruled out. open: too new to be protected."""

    def __init__(self):
        self.changed, self.late, self.open, self.notes = [], [], [], []

    def code(self) -> int:
        return 1 if self.changed else 4 if self.late else 3 if self.open else 0

    def text(self) -> str:
        lines = []
        for word, found in (("CHANGED", self.changed), ("LATE", self.late), ("NOT YET", self.open), ("note", self.notes)):
            lines += [f"{word:<8} {f}" for f in found[:20]]
            lines += [f"{word:<8} ... and {len(found) - 20} more"] if len(found) > 20 else []
        lines.append({0: "HOLDS    Stamped in time, and unchanged since.", 1: "RESULT   This is not the history that was written or stamped.",
                      3: "RESULT   No sign of a change, but not all of it is protected yet (see NOT YET).",
                      4: "RESULT   No proof of a change, but a rewrite cannot be ruled out for the rows marked LATE."}[self.code()])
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

def check_chain(found: Findings, book: str, raws: list[bytes]) -> list[dict | None]:
    """Numbers, links, and that every run which was started also ended, and the other way round."""
    rows, before, open_runs, verdicts = [], history.FIRST, {}, set()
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
            found.notes.append(f"{name} is dated before the row above it: a clock was set back, or a date is made up")
        run = row["body"].get("run")
        run = run if type(run) is int else 0
        if row["kind"] == "started":
            open_runs[n] = row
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
            found.changed.append(what + ", though the app went on for more than a day")
        else:
            found.notes.append(what + ": it is running now, or was cut short and the app has not been started since")
    return rows


def check_stamps(found: Findings, raws: list[bytes], rows: list, stamps: list, headers, now: float, least_work=None) -> None:
    """`stamps`: [(where it was found, Seal, proof)]. Fills in which rows of the shared history are protected."""
    in_block, says = {}, {}                         # last row covered: time of the block, and its name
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
            found.changed.append(f"{name}: {s.says}")
        elif s.kind == "final" and s.time < moment(seal.ts) - DRIFT:
            found.changed.append(f"{name}: dated {seal.ts}, but already in a block of {day(s.time)}; the date is false")
        elif s.kind == "final":
            if good:
                in_block[seal.seq], says[seal.seq] = min(s.time, in_block.get(seal.seq, s.time)), s.says
        else:
            found.notes.append(f"{name}: {s.kind}, {s.says}")
    if in_block:
        n = max(in_block)
        found.notes.append(f"{len(in_block)} stamps are final and fit the rows; the newest covers rows up to {n}: {says[n]}, "
                           f"{day(in_block[n])}")
    # Rows are linked, so a stamp also covers every row before its own batch: from its later date on.
    late, never, new, best = [], [], [], None
    for n in range(len(raws), 0, -1):
        if n in in_block:
            best = min(in_block[n], best) if best else in_block[n]
        row = rows[n - 1]
        if row is None:
            continue
        if best and best - moment(row["ts"]) > LATE:
            late.append((n, best))
        elif best is None:
            (never if now - moment(row["ts"]) > LATE else new).append(n)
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
    found = Findings()
    for book in history.BOOKS:
        raws = books.get(book, [])
        rows = check_chain(found, book, raws)
        if book == "shared":
            check_stamps(found, raws, rows, stamps, headers, time.time() if now is None else now, least_work)
        elif raws:
            found.notes.append(f"private rows 1 to {len(raws)} are never stamped: only their links were checked, and whoever holds "
                               "the database could have rewritten them")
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
    books = {b: [bytes(r) for book, _, r in rows if book == b] for b in {book for book, _, _ in rows}}
    if strange := set(books) - set(history.BOOKS):
        raise ValueError(f"unknown history {', '.join(map(str, strange))}")
    stamps = [("database", Seal.read(bytes(seal)), bytes(proof)) for seal, proof in kept]
    return books, stamps + [s for folder in folders for s in load_stamps(folder)]


def load_stamps(folder: Path) -> list:
    files = sorted(folder.glob("rows-to-*.json"))
    if not files:
        raise OSError(f"no stamps in {folder}")
    ots = [Path(f"{f}.ots") for f in files]
    return [(str(f), Seal.read(f.read_bytes()), o.read_bytes() if o.exists() else b"") for f, o in zip(files, ots)]


# -- one row ----------------------------------------------------------------------------------------------------------------

def check_row(raw: bytes, proof: bytes, headers, seen=(), check: dict | None = None, log=None, log_salt="",
              least_work=None) -> tuple[Findings, dict]:
    found, row = Findings(), read_row(raw)
    if not proof:
        found.open.append("there is no proof with this row, so nothing shows that it was not changed")
    else:
        seal, rest = stamp.read_row_proof(raw, row["seq"], proof)
        s = stamp.standing(rest, headers, least_work)
        batch = f"row {row['seq']} is one of the {seal.leaf_count} rows sealed on {seal.ts}"
        if s.kind == "wrong":
            found.changed.append(f"{batch}, but {s.says}")
        elif s.kind != "final":
            found.open.append(f"{batch}, but the stamp is not final: {s.says}")
        elif s.time < moment(seal.ts) - DRIFT:
            found.changed.append(f"{batch}, but it is in a block of {day(s.time)}: the date is false")
        elif s.time - moment(row["ts"]) > LATE:
            found.late.append(f"{batch}; it says {row['ts']} but was in no block before {day(s.time)}. It has not changed since; "
                              "before that, nothing is shown")
        else:
            found.notes.append(f"{batch}; {s.says}, {day(s.time)}")
    for book, n, mark in seen:
        if (book, n, mark) == (row["book"], row["seq"], sha(raw).hex()):
            found.notes.append("it is the row that was seen")
        else:
            found.changed.append(f"it is not the row that was seen ({book} row {n})")
    if check is not None:
        out = check.get("output") or {}
        text = history.evidence(str(check.get("conclusion")), out.get("title") or "",
                                (out.get("summary") or "").rpartition(history.NOTE)[0], out.get("text") or "")
        if salted(row["salt"], "evidence", text) == row["body"].get("evidence"):
            found.notes.append("the given check is, word for word, the evidence this row was made from")
        else:
            found.changed.append("the given check is not the evidence this row was made from")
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
    one.add_argument("row")
    one.add_argument("--proof", help="default: the row's file name with .ots at the end, if there is one")
    one.add_argument("--check"), one.add_argument("--log"), one.add_argument("--log-salt")
    all_.add_argument("--data", default=os.environ.get("DONE_CHECK_DATA_DIR") or "/var/lib/done-check")
    all_.add_argument("--stamps", action="append", default=[], help="a folder with copies of the stamps")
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
            raw, proof = Path(a.row).read_bytes(), Path(a.proof or a.row + ".ots")
            proof = proof.read_bytes() if a.proof or proof.exists() else b""
            log = open(a.log, "rb") if a.log else None
            check = json.loads(Path(a.check).read_text()) if a.check else None
            try:
                found, row = check_row(raw, proof, headers, seen, check, log, a.log_salt)
            except ValueError as exc:               # not a row, or a proof that belongs to another one
                found, row = Findings(), None
                found.changed.append(str(exc))
            if row:
                print(json.dumps({k: row[k] for k in ("book", "seq", "ts", "kind", "body")}, indent=1))
        else:
            data = Path(a.data)
            usual = Path(os.environ.get("DONE_CHECK_STAMP_DIR") or data / "stamps")
            folders = [usual] * usual.is_dir() + [Path(f) for f in a.stamps]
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
        print(f"could not check: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
