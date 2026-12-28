"""The queue, the replay guard, the run log and the sealed history: one SQLite file, so a restart loses nothing."""

from __future__ import annotations

import fcntl
import hashlib
import os
import secrets
import shutil
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from app import history

MAX_TRIES = 3
SCHEMA = """
create table if not exists seen (mark text primary key, at real);
create table if not exists jobs (id integer primary key, installation int, repo text, pr int, state text default 'waiting',
                                 tries int default 0, not_before real default 0, check_id int, head text);
create unique index if not exists one_waiting on jobs (repo, pr) where state = 'waiting';
create table if not exists runs (at real, repo text, pr int, head text, base text, conclusion text, seconds real,
                                 claims int, failed int, unverified int, review text, review_vendor text,
                                 review_model text);
create table if not exists history (book text, seq int, row blob, primary key (book, seq)) without rowid;
create table if not exists open_runs (job int primary key, book text, seq int);
create table if not exists stamps (seq int primary key, seal blob, proof blob, sent real);
"""


class InUse(Exception):
    """Another app is running on this data folder."""


class Store:
    lock = None

    def __init__(self, folder):
        self.path = Path(folder) / "done-check.sqlite3"
        self.work = Path(folder) / "work"           # one folder per running job, deleted when it ends
        self.work.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("begin immediate")
            yield db
            db.execute("commit") if db.in_transaction else None
        except BaseException:
            db.execute("rollback") if db.in_transaction else None
            raise
        finally:
            db.close()

    def accept(self, delivery: str, body: bytes, jobs: list) -> bool:
        """Queue the jobs of one delivery, once. The signature covers only the body, so the body itself is remembered:
        a captured delivery sent again under a new delivery number is still a replay. Kept for good (about 100 bytes
        each). Seen-mark and jobs are one transaction: a crash cannot remember a delivery and lose its jobs."""
        with self.db() as db:
            marks = {f"body {hashlib.sha256(body).hexdigest()}", f"id {delivery}"}
            if any(db.execute("select 1 from seen where mark = ?", (m,)).fetchone() for m in marks):
                return False
            db.executemany("insert into seen values (?, ?)", [(m, time.time()) for m in marks])
            # A burst of pushes to one pull request is one job: the worker looks up the newest state itself.
            db.executemany("insert or ignore into jobs (installation, repo, pr) values (?, ?, ?)", jobs)
            return True

    def own(self) -> None:
        """Take the folder for this process until it ends, however it ends; InUse if another process has it."""
        if self.lock is None:
            lock = open(self.path.parent / "app.lock", "ab")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lock.close()
                raise InUse(f"another app is running on {self.path.parent}") from None
            self.lock = lock

    def recover(self) -> None:
        """At start-up: jobs a previous process was killed in the middle of go back in the queue. Only the one app that holds
        the folder's lock may do this: a second one would take the first one's running jobs for abandoned."""
        self.own()
        shutil.rmtree(self.work, ignore_errors=True)
        self.work.mkdir()
        with self.db() as db:
            for run in db.execute("select job from open_runs").fetchall():
                self._end(db, {"id": run["job"]}, "interrupted")
            db.execute("update or ignore jobs set state = 'waiting' where state = 'running'")
            db.execute("delete from jobs where state = 'running'")

    def take(self) -> dict | None:
        with self.db() as db:
            row = db.execute("select * from jobs j where state = 'waiting' and not_before <= ? and not exists (select 1 "
                             "from jobs r where r.repo = j.repo and r.pr = j.pr and r.state = 'running') "
                             "order by id limit 1", (time.time(),)).fetchone()
            if row is None:
                return None
            db.execute("update jobs set state = 'running', tries = tries + 1 where id = ?", (row["id"],))
            return {**dict(row), "tries": row["tries"] + 1}

    def note_check(self, job: dict, check_id: int, head: str) -> None:
        with self.db() as db:
            db.execute("update jobs set check_id = ?, head = ? where id = ?", (check_id, head, job["id"]))
        job.update(check_id=check_id, head=head)

    def done(self, job: dict, why: str = "") -> None:
        with self.db() as db:
            self._end(db, job, "failed try", why=why)
            db.execute("delete from jobs where id = ?", (job["id"],))

    def retry(self, job: dict, wait: float, why: str = "") -> None:
        with self.db() as db:
            self._end(db, job, "failed try", why=why)
            n = db.execute("update or ignore jobs set state = 'waiting', not_before = ? where id = ?",
                           (time.time() + wait, job["id"])).rowcount
            if not n:                               # a newer job for the same pull request is already waiting
                db.execute("delete from jobs where id = ?", (job["id"],))

    def record(self, **row) -> None:
        with self.db() as db:
            db.execute(f"insert into runs ({', '.join(row)}) values ({', '.join('?' * len(row))})", tuple(row.values()))

    def pulls_with(self, repo: str, head: str) -> list[int]:
        with self.db() as db:
            return [r["pr"] for r in db.execute("select distinct pr from runs where repo = ? and head = ?", (repo, head))]

    def waiting(self) -> int:
        with self.db() as db:
            return db.execute("select count(*) from jobs").fetchone()[0]

    def stats(self) -> dict:
        with self.db() as db:
            return dict(db.execute(
                "select count(*) runs, count(distinct repo) repositories, count(distinct repo || '#' || pr) pull_requests,"
                " coalesce(sum(claims), 0) claims_rerun, coalesce(sum(failed), 0) claims_red,"
                " coalesce(sum(conclusion = 'failure'), 0) checks_failed, round(coalesce(sum(seconds), 0), 1) seconds,"
                " round(coalesce(avg(seconds), 0), 1) seconds_per_run from runs").fetchone())

    # -- the sealed history: rows are only ever added ---------------------------------------------------------------------

    def _add(self, db, book: str, kind: str, body: dict, salt: str = "") -> tuple[dict, str]:
        last = db.execute("select row from history where book = ? order by seq desc limit 1", (book,)).fetchone()
        raw = history.make_row(last["row"] if last else None, book, kind, body, salt=salt)
        row = history.read_row(raw)
        db.execute("insert into history values (?, ?, ?)", (book, row["seq"], raw))
        return row, history.sha(raw).hex()

    def _end(self, db, job: dict, kind: str, salt: str = "", **body):
        """Close the job's open run, if it has one. Every way out of the queue comes through here in the same
        transaction, so a run that was started cannot leave it without a word. A worker that has started a run (`run` in the
        job) can only end that one, never one that somebody else has started since."""
        run = db.execute("select * from open_runs where job = ?", (job["id"],)).fetchone()
        if run is None or job.get("run", (run["book"], run["seq"])) != (run["book"], run["seq"]):
            return None
        db.execute("delete from open_runs where job = ?", (job["id"],))
        began = history.read_row(db.execute("select row from history where book = ? and seq = ?", (run["book"], run["seq"])).fetchone()["row"])
        about = {k: v for k, v in began["body"].items() if k in ("repo", "pr", "head")}     # so that this row can be handed out alone
        return self._add(db, run["book"], kind, {"run": run["seq"], **about, **body}, salt)

    def started(self, job: dict, may_stamp: bool, **body) -> tuple[dict, str]:
        """Write the "started" row. It is on the disk when this returns, and only then may the check begin. `may_stamp`: whether
        the repository lets its rows be covered by the outside stamp."""
        with self.db() as db:
            book = "shared" if may_stamp else "private"
            self._end(db, {"id": job["id"]}, "interrupted")
            row, mark = self._add(db, book, "started", {"repo": job["repo"], "pr": job["pr"], "try": job["tries"], **body})
            db.execute("insert into open_runs values (?, ?, ?)", (job["id"], book, row["seq"]))
        job["run"] = book, row["seq"]
        return row, mark

    def verdict(self, job: dict, evidence: bytes, logs: list[str], **body) -> tuple[dict, str] | None:
        """Write the verdict row, before the verdict is posted. `logs` are the team's own fingerprints of its session logs. None:
        no row was written, because this run is not open. If it was started, its verdict must then not be posted."""
        salt = secrets.token_hex(32)
        with self.db() as db:
            return self._end(db, job, "verdict", salt, evidence=history.salted(salt, "evidence", evidence),
                             logs=[history.salted(salt, "log", bytes.fromhex(f)) for f in logs], **body)

    def seal(self, fingerprint: str, of: str, after: int = 0) -> bytes:
        """A row for a record that is kept elsewhere, as in vault/: its fingerprint and that of the chain it belongs to. The row as stored. Asked
        twice, by two programs or after a stop, it gives the row that is there: one record never has two. `after`: the caller knows the rows up to this one, and it is in none of them."""
        with self.db() as db:
            for old in db.execute("select row from history where book = 'shared' and seq > ? and instr(row, ?) order by seq", (after, fingerprint.encode())):
                row = history.read_row(old["row"])
                if row["kind"] == "sealed" and row["body"] == {"fingerprint": fingerprint, "history": of}:
                    return old["row"]
            return history.canonical(self._add(db, "shared", "sealed", {"fingerprint": fingerprint, "history": of})[0])

    def not_posted(self, verdict: dict) -> None:
        with self.db() as db:
            self._add(db, verdict["book"], "not posted", {"run": verdict["body"]["run"]})

    def rows(self, book: str, first: int = 1, last: int = 1 << 62) -> list[bytes]:
        with self.db() as db:
            return [r["row"] for r in db.execute("select row from history where book = ? and seq between ? and ? order by seq",
                                                 (book, first, last))]

    def stamps(self) -> list[tuple[history.Seal, bytes]]:
        with self.db() as db:
            return [(history.Seal.read(r["seal"]), r["proof"]) for r in db.execute("select * from stamps order by seq")]

    def keep_stamp(self, seal: history.Seal, proof: bytes, sent_now: bool = True) -> None:
        with self.db() as db:
            db.execute("insert into stamps (seq, seal, proof, sent) values (?, ?, ?, ?) on conflict (seq) do update set "
                       "proof = excluded.proof, sent = iif(?, excluded.sent, sent) where seal = excluded.seal",
                       (seal.seq, seal.written(), proof, time.time(), sent_now))

    def sent(self) -> dict[int, float]:
        """When each stamp was last given to the calendars, by the number of its last row."""
        with self.db() as db:
            return {r["seq"]: r["sent"] or 0 for r in db.execute("select seq, sent from stamps")}

    def save_stamps(self, folder) -> list[str]:
        """Copy the stamps out to files that can be kept elsewhere: they hold the four fields and the proof, nothing about
        any repository. No file is ever replaced by one about something else. Returns the names of stamps this database does
        not know: they were written from another one, for example from a newer one than a backup that was put back."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        strange = {str(f) for f in folder.glob("rows-to-*.json")}
        for seal, proof in self.stamps():
            base = folder / f"rows-to-{seal.seq:08d}.json"
            if base.exists() and base.read_bytes() != seal.written():
                continue
            strange.discard(str(base))
            for path, data in ((base, seal.written()), (Path(f"{base}.ots"), proof)):
                if not path.exists() or path.read_bytes() != data:
                    part = Path(f"{path}.part")
                    part.write_bytes(data)
                    os.replace(part, path)
        return sorted(strange)
