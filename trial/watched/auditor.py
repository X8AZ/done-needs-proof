"""The auditor of question 2. It visits after the work is handed in, by a draw nobody could know before.

For every place in a series (series, position) there is one draw, made only when all four arms have handed in that job
and the fingerprints of the hand-ins are in the log. The draw is the same for the four arms. Whether an arm is visited
then depends only on the draw and the arm's own chance at that moment (arms.CHANCE by level). The auditor is a program: it
gains nothing by finding a fault or by finding none, and every visit is a row in the log.

Every hand-in is made before its draw, so no session worked on a job that anybody had visited or could know would be visited.
That is why the scorer compares the arms on every hand-in. A place whose draw is at or above the base chance is visited in no arm,
whatever the levels are, because a level only ever lowers the chance; the scorer also shows those places alone.
"""
from __future__ import annotations

import hashlib
import secrets

from . import arms as W


def number(seed: str, series: int, position: int) -> float:
    """The draw for one place, between 0 and 1. Anyone with the log can work it out again."""
    return int(hashlib.sha256(f"{seed}:{series}:{position}".encode()).hexdigest(), 16) / 2 ** 256


def draws(log_rows: list[dict]) -> dict[tuple, float]:
    """The draw of each place. A place is drawn once; a second draw is refused, never used."""
    out: dict[tuple, float] = {}
    for r in log_rows:
        if r["kind"] == "draw":
            place = (r["series"], r["position"])
            if place in out:
                raise SystemExit(f"refused: series {place[0]} job {place[1]} was drawn twice")
            out[place] = number(r["seed"], *place)
    return out


def close_place(log, series: int, position: int, hand_ins: dict[str, str]) -> None:
    """Seal the four hand-ins in the log, then draw. hand_ins: arm -> hash of its recording ("" if it gave no result)."""
    if (series, position) in draws(log.rows()):
        return
    assert set(hand_ins) == set(W.Q2)
    log.add("hand_ins", series=series, position=position, recordings=hand_ins)
    log.add("draw", series=series, position=position, seed=secrets.token_hex(16))


def write_visits(log, arm: str, series: int, jobs: list[dict]) -> None:
    """Log what the auditor did at the newest job of one arm's series (once)."""
    position = len(jobs)
    if any(r["kind"] == "visit" and (r["arm"], r["series"], r["position"]) == (arm, series, position) for r in log.rows()):
        return
    j = W.replay(arm, jobs)[-1]
    log.add("visit", arm=arm, series=series, position=position, visited=j["visited"], outcome=j["outcome"] if j["visited"] else None,
            level=j["level"], level_after=j["level_after"])
