"""The queue, the replay guard and the run log: one SQLite file, so a restart loses nothing."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

MAX_TRIES = 3
SCHEMA = """
create table if not exists seen (mark text primary key, at real);
create table if not exists jobs (id integer primary key, installation int, repo text, pr int, state text default 'waiting',
                                 tries int default 0, not_before real default 0, check_id int, head text);
create unique index if not exists one_waiting on jobs (repo, pr) where state = 'waiting';
create table if not exists runs (at real, repo text, pr int, head text, base text, conclusion text, seconds real,
                                 claims int, failed int, unverified int, review text, review_vendor text,
                                 review_model text);
"""


class Store:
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

    def recover(self) -> None:
        """At start-up: jobs a previous process was killed in the middle of go back in the queue. One app per data
        folder, please: a second one would take the first one's running jobs for abandoned."""
        shutil.rmtree(self.work, ignore_errors=True)
        self.work.mkdir()
        with self.db() as db:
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

    def done(self, job: dict) -> None:
        with self.db() as db:
            db.execute("delete from jobs where id = ?", (job["id"],))

    def retry(self, job: dict, wait: float) -> None:
        with self.db() as db:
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
