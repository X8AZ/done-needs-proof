"""Check commitments that another tool made in a plainer form:

    SHA-256( TAG + a zero byte + JSON of vendor, model_id, cli_version, reasoning_effort, packet_hash, nonce, vote_text )

in UTF-8, with sorted keys and no spaces. TAG is whatever text the people who use that form agreed on; it is not written down here. Nothing is made in this form here, only
checked: it holds neither the ballot nor the judge, so another seat can hand in a copy of a commitment and later open it with the same words. The only sign of that is
the same commitment twice, and both are then set aside until somebody finds out whose it was.
A nonce that two openings share voids both only if both fit their commitments: an opening that does not fit is void alone, whatever nonce it repeats.

The file is one JSON object: {"commitments": [{"seat": ..., "commitment": ...}, ...], "openings": [{"seat": ..., and the seven fields}, ...]}, the commitments in the order in which they came."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from vault.base import VaultError, one_line, read_some
from vault.done import MARK, fits, once, only
from vault.memory import quoted
from vault.votes import MOST, NONCE, weak

FIELDS = ("vendor", "model_id", "cli_version", "reasoning_effort", "packet_hash", "nonce", "vote_text")


def plain_commitments(tag: str, vote: dict) -> set[str]:
    """What the commitment can be. The form says UTF-8; a program that writes letters outside ASCII as \\uXXXX makes another one, and both stand for the same vote."""
    vote = {k: vote[k] for k in FIELDS}
    return {hashlib.sha256(tag.encode() + b"\0" + json.dumps(vote, sort_keys=True, separators=(",", ":"), ensure_ascii=a).encode()).hexdigest() for a in (False, True)}


def check_plain(path: str | Path, tag: str, packet: str = "") -> tuple[str, int]:
    """(the report, exit code: 0 if every commitment has one opening that fits, 1 if something is void or a copy, 3 if some are not opened). `packet`: SHA-256 of the thing judged."""
    if not tag:
        raise VaultError("the tag is missing: it is part of every commitment, and only the people who made them can tell it")
    try:
        f = only(json.loads(read_some(path, MOST), object_pairs_hook=once), {"commitments", "openings"})
        made = [only(x, {"seat", "commitment"}) for x in f["commitments"]]
        opened = [only(x, {"seat", *FIELDS}) for x in f["openings"]]
        good = made and len(made) + len(opened) <= 1000 and all(isinstance(x["seat"], str) and x["seat"] for x in made + opened) and all(fits(MARK, x["commitment"]) for x in made) \
            and all(isinstance(x[k], str) for x in opened for k in FIELDS if k not in ("cli_version", "reasoning_effort")) \
            and all(x[k] is None or type(x[k]) in (str, int) for x in opened for k in ("cli_version", "reasoning_effort"))
        json.dumps(f, ensure_ascii=False).encode()
    except (ValueError, TypeError, KeyError, RecursionError):
        good = False
    if not good:
        raise VaultError(f"{one_line(path, 300)} is not a list of commitments and openings as votes_plain.py describes it")
    # A nonce is known to everybody once its vote is opened. So an opening that does not fit its own commitment says nothing against the vote whose nonce it repeats:
    # whoever has a seat could void any vote with one, after reading it. Only the nonces of openings that fit are held against one that fits.
    lines, bad, waiting, every = [], False, False, [x["nonce"] for x in opened]
    sound = [o["nonce"] for o in opened if any(y["seat"] == o["seat"] and y["commitment"] in plain_commitments(tag, o) for y in made)]
    for i, x in enumerate(made):
        own, twins = [o for o in opened if o["seat"] == x["seat"]], [y["seat"] for j, y in enumerate(made) if j != i and y["commitment"] == x["commitment"]]
        said = []
        if twins:
            said.append(f"COPY: the same commitment stands under {', '.join(quoted(t, 60) for t in twins)} too. This form does not say whose it is, so none of them counts")
        if sum(y["seat"] == x["seat"] for y in made) > 1:
            said.append("VOID: this seat has more than one commitment")
        if len(own) > 1:
            said.append("VOID: opened more than once")
        elif own:
            o = own[0]
            if x["commitment"] not in plain_commitments(tag, o):
                said.append("VOID: what was opened is not what was committed" + (". It has line ends other than LF" if "\r" in o["vote_text"] else ""))
            if not fits(NONCE, o["nonce"]) or weak(o["nonce"]):
                said.append("VOID: its nonce is not at least 128 random bits, written 0-9 and a-f")
            nonces = sound if x["commitment"] in plain_commitments(tag, o) else every
            if nonces.count(o["nonce"]) > 1 and not twins:
                said.append("VOID: its nonce was used more than once")
            if packet and o["packet_hash"] != packet:
                said.append("VOID: it is about something else than the file that you have")
        bad |= bool(said)
        if not own:
            waiting = True
            said.append("NOT OPENED")
        lines.append(f"{quoted(x['seat'], 60)}: " + (". ".join(said) or f"fits: {quoted(own[0]['vote_text'], 4000)}"))
    for o in opened:
        if not any(x["seat"] == o["seat"] for x in made):
            bad = True
            lines.append(f"{quoted(o['seat'], 60)}: VOID: opened, and never committed")
    lines.append("This form holds neither the seat nor the ballot. So this shows which words belong to which commitment, and not who made it, when, or for which question.")
    return "\n".join(lines), 1 if bad else 3 if waiting else 0
