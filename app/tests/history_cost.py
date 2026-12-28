"""What the sealed history adds to a check, and write app/results/history_cost.json.   python -m app.tests.history_cost

"rows": the two rows of a run, written by the app's own code with every commit forced to the disk, 300 runs each into an empty
history and into one of 100,000 rows. "log lines": reading the commit messages for Session-Log lines, one git call, 50 times.
"the repository's choice": the one more question to GitHub before the first row, here to a stand-in on the same machine, 50 times;
the way to the real GitHub and back comes on top. "stamping" and "checking" are not part of a check: a thread of its own and a command of its own do them."""

import json
import os
import statistics
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from app import history, stamp, verify
from app.github import GitHub
from app.settings import Settings
from app.store import Store
from app.tests.fake_calendar import FakeCalendar
from app.tests.fake_github import APP_ID, INSTALLATION, FakeGitHub
from app.worker import may_stamp, session_logs


def ms(seconds: list[float]) -> dict:
    seconds = sorted(seconds)
    return {"times": len(seconds), "median_ms": round(1000 * statistics.median(seconds), 2),
            "p95_ms": round(1000 * seconds[int(len(seconds) * .95)], 2), "worst_ms": round(1000 * seconds[-1], 2)}


def timed(do) -> float:
    t0 = time.perf_counter()
    do()
    return time.perf_counter() - t0


def runs(store, n: int) -> dict:
    times, report = [], os.urandom(30_000)
    for k in range(n):
        store.accept(f"{store.path}{k}", f"{store.path}{k}".encode(), [(1, "owner/repo", k)])
        job = store.take()
        first = timed(lambda: store.started(job, True, head="0" * 40, base="main"))
        times.append(first + timed(lambda: store.verdict(job, report, ["0" * 64], conclusion="success", claims=3, failed=0, unverified=0,
                                                         base_commit="0" * 40, tree="0" * 40)))
        store.done(job)
    return ms(times)


class Repo:                                         # the one thing session_logs needs of a Checkout: `git`, as github.py runs it
    def __init__(self, folder):
        from app.github import Checkout
        self.dir, self.env = folder, lambda network: {"PATH": os.environ["PATH"], "HOME": "/nonexistent"}
        self.git = lambda *a, **k: Checkout.git(self, *a, **k)


with tempfile.TemporaryDirectory(prefix="done-check-cost-") as folder:
    folder = Path(folder)
    small, large = Store(folder / "small"), Store(folder / "large")
    rows = [None]
    for n in range(50_000):
        rows.append(history.make_row(rows[-1], "shared", "started", {"repo": "owner/repo", "pr": n, "try": 1, "head": "0" * 40, "base": "main"}))
        rows.append(history.make_row(rows[-1], "shared", "verdict", {"run": 2 * n + 1, "repo": "owner/repo", "pr": n, "head": "0" * 40,
                                                                     "conclusion": "success", "evidence": "0" * 64, "logs": []}))
    with large.db() as db:
        db.executemany("insert into history values ('shared', ?, ?)", enumerate(rows[1:], 1))
    size = large.path.stat().st_size
    result = {"rows, empty history": runs(small, 300), "rows, 100,000 rows before": runs(large, 300)}

    git = ["git", "-C", str(folder), "-c", "user.name=a", "-c", "user.email=a@example.invalid"]
    subprocess.run([*git, "init", "-q", "-b", "main", "repo.git"], check=True)
    for n in range(20):
        subprocess.run([*git[:2], str(folder / "repo.git"), *git[3:], "commit", "-q", "--allow-empty", "-m", f"c{n}\n\nSession-Log: {n:064x}"],
                       check=True)
    repo = Repo(folder / "repo.git/.git")
    result["log lines, 20 commits"] = ms([timed(lambda: session_logs(repo, "main~19", "main")) for _ in range(50)])

    (folder / "github").mkdir()
    fake = FakeGitHub(folder / "github")
    fake.pull("owner/repo", {".done-check.json": '{"stamp_history": true}'}, {"n": "1"})
    github = GitHub(Settings(app_id=APP_ID, private_key_file=str(fake.key), api_url=fake.url), INSTALLATION, "owner/repo")
    assert github.pull(1) and may_stamp(github, False)
    result["the repository's choice, stand-in for GitHub"] = ms([timed(lambda: may_stamp(github, False)) for _ in range(50)])

    calendar = FakeCalendar()
    stamper = stamp.OpenTimestamps([calendar.url])
    result["not part of a check"] = {
        "seal and stamp 100,600 rows, one round, seconds": round(timed(lambda: stamp.stamp_round(large, stamper, folder / "s")), 2),
        "check a history of 100,600 rows, seconds": round(timed(lambda: verify.check_history(
            *verify.load(folder / "large", [folder / "s"]), stamp.Headers())), 2),
        "database bytes per run (two rows)": round(size / 50_000), "bytes of one stamp": len(large.stamps()[0][1])}
result = {"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **result, "load_average": os.getloadavg(),
          "cpus": os.cpu_count(), "note": "shared machine, busy with other jobs; the calendar is a stand-in on the same machine"}
(Path(__file__).resolve().parents[1] / "results/history_cost.json").write_text(json.dumps(result, indent=1) + "\n")
print(json.dumps(result, indent=1))
