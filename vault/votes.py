"""Sealed blind votes: several judges look at the same thing, each locks its vote before it can see another, and then all are opened.

One numbered chain for each ballot, votes/NNNNNN/records.jsonl:
    ballot    the question, the fingerprint of the thing judged, the allowed answers, the invited judges with a public key each, the closing rule
    shown     a receipt: this judge's own tool was about to show it the question and the thing. Signed by the judge
    lock      one judge's vote, or its choice to abstain, hidden: a commitment with a fresh random nonce, and the vote itself in an envelope that only
              that judge's own key opens. Signed by the judge, together with the fingerprint of everything before it
    closed    no vote after this one counts. Written when all judges are in, or at the deadline
    opening   the vote and its nonce, so that anybody can compare them with the lock. Signed by the judge
    incident  a vote is void, and why. Anybody can work it out again from the records before it
    missed    after the closing: "I was never shown this ballot". Signed by the judge

The commitment is SHA-256 over canonical JSON (see commitment()). It holds the ballot, the thing judged, the judge's name and its key, so a lock that was copied
from another judge can never be opened. Signing is ssh-keygen, the envelope is age: nothing here is cryptography of our own.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from app import history
from app.review import vendors_named
from app.verify import DRIFT, day
from vault import age
from vault.base import Busy, Changed, VaultError, alone, call, canonical, now, one_line, quoted, read_some, sha, still, write
from vault.chain import DATE, Chain, Findings, Record, pins, read
from vault.done import MARK, WHOLE, fits, named, number, once, only, text_of, trusted_key
from vault.memory import NAME, Memory, bare_words, person, public_key, same_person, signed_with, ssh_keygen, tidy
from vault.seals import SealError, Standing
from vault.sessions import Vault, named_secrets

MOST_JUDGES, MOST_ANSWERS, MOST_LOCKS, MOST_REASONS = 20, 20, 5, 4000       # MOST_LOCKS: of one judge in one ballot
ROOM = 20480                                        # bytes in every envelope: a short vote and a long one look the same from outside
ENVELOPE = 27592                                    # characters of an envelope with that much in it
MOST_SIG = 1000                                     # characters of a signature. One with an ed25519 key has about 300
MOST_RECORDS = 2 + (2 + 3 * MOST_LOCKS) * MOST_JUDGES      # that one ballot can have
MOST_THING = 200_000                                # bytes of a text that the connector shows to a judge
MOST = 16 << 20                                     # bytes of a ballot file from somebody else
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._:@/+()-]{0,79}")        # a model as a judge names it: plain letters, so that two that look the same are the same
SAID = ("answer", "reasons", "vendor", "model", "version")
ED25519 = b"\0\0\0\x0bssh-ed25519\0\0\0\x20"
KEPT = "Give this line to somebody who is not the organiser. With it (--seen) they can see later whether anything up to here was changed or taken out:"
KEEP = "KEEP THIS LINE, whoever has just opened a vote. A copy of the ballot can be made that leaves an opening out, and nothing in that copy shows it. This line does:"
DOMAIN = "done-needs-proof/sealed-vote/v1"          # so that this fingerprint can never be taken for one of anything else
NONCE = re.compile(r"[0-9a-f]{0,128}")
LEAST_NONCE = 32                                    # hex digits: 128 bits. The tool's own nonces have 256
ABSTAIN = "abstain"
UNNAMED = "vendor not said"
DRILL_ONLY = "DRILL ONLY, NOT FOR A REAL DECISION: "
DRILL = DRILL_ONLY + "nothing outside the organiser's machine fixed these votes before they were opened. "
NO_PROOF = "Sealing proves votes were fixed before reveal. It does not prove independence of judgment or correctness."
VOTED, ABSTAINED, UNCOUNTED, UNREACHED = "VOTED", "ABSTAINED", "NO COUNTED VOTE IN THIS COPY", "NOT REACHED"
VOID = {"copied": "it repeats a vote that another record had locked before",
        "no match": "what was opened is not what was locked",
        "weak nonce": "its nonce has less than 128 bits, or is plainly not random, so the vote could have been guessed while it was locked",
        "reused nonce": "its nonce was used before in this ballot",
        "answer": "its answer is not one of those allowed",
        "timeout": "it was opened after the time that the ballot gave for it"}
ASK = "Ask that judge. If it has a line from its opening, or from locking its vote, look whether that record is here: python3 -m vault vote check FILE --seen LINE"
OPEN_WITHIN = 60                                    # minutes from the closing, if nothing else is said
MOST_MINUTES = 366 * 24 * 60


# -- keys and envelopes ----------------------------------------------------------------------------------------------------------------

def good_key(key) -> bool:
    """One ed25519 public key, written in the one way there is, so that the same key can be recognised."""
    try:
        data = base64.b64decode(key, validate=True)
    except (ValueError, TypeError, binascii.Error):
        return False
    return data[:len(ED25519)] == ED25519 and len(data) == len(ED25519) + 32         # 51 bytes, which base64 can write in one way only


def judge_key(path: str | Path) -> str:
    kind, key = public_key(path)
    if kind != "ssh-ed25519" or not good_key(key):
        raise VaultError(f"{one_line(path, 300)} is not an ed25519 key, and only those can both sign a vote and lock it. Make one with: ssh-keygen -t ed25519 -f FILE")
    return key


def public_of(private: str | Path, ask: bool = True) -> str:
    """`ask`: a person is there to type the key's passphrase, if it has one."""
    p = call([ssh_keygen(), "-y", *([] if ask else ["-P", ""]), "-f", str(private)], 120, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
             stdin=None if ask else subprocess.DEVNULL, text=True)
    key = (p.stdout.split() + ["", ""])[1]
    if p.returncode or not good_key(key):
        raise VaultError(f"{one_line(private, 300)} cannot be used as a judge's private key: {one_line(p.stderr, 200) or 'it is not an ed25519 key'}")
    return key


def hash_of(thing: dict) -> str:
    return thing.get("sha256") or thing["commit"]


def weak(nonce: str) -> bool:
    return len(nonce) < LEAST_NONCE or len(nonce) % 2 == 1 or len(set(bytes.fromhex(nonce))) < 5        # so few different bytes in 16 random ones: never


def commitment(nonce: str, ballot: str, thing: str, judge: dict, vote: dict) -> str:
    """SHA-256 over JSON with sorted keys, no spaces and only ASCII. `ballot`: the SHA-256 of the ballot's record; `thing`: that of the file judged, or the commit id.
    A worked example that other programs can compare with is in VOTES.md."""
    return sha(canonical({"domain": DOMAIN, "ballot": ballot, "thing": thing, "judge": judge["name"], "key": judge["key"], "nonce": nonce, "vote": {k: vote[k] for k in SAID}})).hex()


def into_envelope(key: str, nonce: str, vote: dict) -> str:
    inside = json.dumps({"nonce": nonce, "vote": vote}, ensure_ascii=False).encode()        # not in ASCII, where some alphabets take six times the room
    envelope = base64.b64encode(age.run([age.program("age"), "--encrypt", "-r", f"ssh-ed25519 {key}"], inside.ljust(ROOM))).decode()
    if len(envelope) != ENVELOPE:
        raise VaultError("nothing was locked: the envelope has not the size of all others, and that could tell something about the vote")
    return envelope


def out_of_envelope(envelope: str, private: str | Path) -> tuple[str, dict]:
    try:
        inside = only(json.loads(age.run([age.program("age"), "--decrypt", "-i", str(private)], base64.b64decode(envelope))), {"nonce", "vote"})
        return inside["nonce"], inside["vote"]
    except (ValueError, age.AgeError) as exc:
        raise VaultError(f"the envelope of this vote cannot be opened with {one_line(private, 300)}: {one_line(exc, 200)}") from None


def thing_of(file: str | Path = "", commit: str = "") -> dict:
    if bool(file) == bool(commit):
        raise VaultError("say what is judged: one file (--thing FILE) or one commit (--commit ID)")
    if commit:
        if not WHOLE.fullmatch(commit):
            raise VaultError("the commit is written as its id in full, 40 or 64 characters 0-9 and a-f. For a short one, another commit can be made that fits")
        return {"commit": commit}
    with open(file, "rb") as f:
        return {"name": one_line(Path(file).name, 100), "sha256": hashlib.file_digest(f, "sha256").hexdigest()}


def alphabets(text: str) -> set[str]:
    """Which alphabets the letters are from. The three that are written together in Japanese, and Korean, count as one."""
    kinds = {unicodedata.name(c, "UNNAMED").split()[0] for c in text if c.isalpha()}
    return {"EAST ASIAN" if k in ("CJK", "HIRAGANA", "KATAKANA", "KATAKANA-HIRAGANA", "HANGUL") else k for k in kinds}


def answers_apart(answers: list[str]) -> bool:
    """Can a person tell them apart on a screen? Letters of two alphabets can look the same."""
    looks = {" ".join(unicodedata.normalize("NFKC", one_line(a, 1000)).casefold().split()) for a in answers}
    return len(looks) == len(answers) and all(a == one_line(a, 1000) for a in answers) and len(alphabets(" ".join(answers))) <= 1


def when(text: str) -> str:
    """A deadline: a date as this tool writes it, or a time from now such as 30m, 2h or 1d."""
    if m := re.fullmatch(r"([0-9]{1,5})([mhd])", text):
        return (datetime.now(timezone.utc) + timedelta(**{{"m": "minutes", "h": "hours", "d": "days"}[m[2]]: int(m[1])})).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not a_date(text) or text <= now():
        raise VaultError("a deadline is a time from now such as 30m, 2h or 1d, or a date still to come, written 2030-01-31T18:00:00Z")
    return text


def minutes(text: str) -> int:
    """A length of time such as 60m, 2h or 1d."""
    m = re.fullmatch(r"([0-9]{1,6})([mhd])", text)
    if not m or not 1 <= (n := int(m[1]) * {"m": 1, "h": 60, "d": 1440}[m[2]]) <= MOST_MINUTES:
        raise VaultError("how long the votes can be opened after the closing is written 60m, 2h or 1d, and is at most a year")
    return n


def a_date(text) -> bool:
    try:
        return fits(DATE, text) and text < "9000" and history.moment(text) > 0            # with room for a year after it
    except ValueError:
        return False


# -- what a ballot's records say: the same reading for the owner with the vault and for a reader with one file --------------------------------
# Every word of a record may have been chosen by a cheat. Each field must have the form this tool writes it in, and free text is shown in quotation marks.

@dataclass
class Lock:
    record: Record
    late: str = ""                      # why it came too late, or nothing
    first: int = 0                      # the number of the vote of this judge that counts, if it is not this one
    opening: Record | None = None
    void: str = ""                      # one of VOID, or nothing
    due: int = 0                        # the record that an incident about this vote names
    incident: Record | None = None

    @property
    def judge(self) -> str:
        return self.record.body["judge"]

    @property
    def counts(self) -> bool:
        return not self.late and not self.first

    @property
    def vote(self) -> dict | None:
        """What this judge locked, once it is opened and fits."""
        return self.opening.body["vote"] if self.opening and not self.void else None

    @property
    def waits(self) -> bool:
        return not self.opening and not self.void

    def spoil(self, why: str, r: Record) -> None:
        self.void, self.due = why, r.n


@dataclass
class Ballot:
    record: Record
    locks: list[Lock] = field(default_factory=list)
    closed: Record | None = None
    shown: dict[str, Record] = field(default_factory=dict)          # the receipts, by judge
    missed: dict[str, Record] = field(default_factory=dict)
    early: list[str] = field(default_factory=list)                  # what speaks for a closing before the deadline
    hasty: list[tuple[Record, Lock]] = field(default_factory=list)  # incidents that call a vote too late while, by this machine's clock, it can still be opened
    ahead: list[tuple[Record, Lock]] = field(default_factory=list)  # the same, where this machine's clock is before the closing too: a reader cannot tell, a judge's tool does not go on

    @property
    def body(self) -> dict:
        return self.record.body

    @property
    def judges(self) -> list[dict]:
        return self.body["judges"]

    def judge(self, name: str) -> dict | None:
        return next((j for j in self.judges if j["name"] == name), None)

    def of(self, name: str) -> Lock | None:
        """The vote of this judge that counts."""
        return next((x for x in self.locks if x.judge == name and x.counts), None)

    def reached(self, name: str) -> Record | None:
        """The judge's own signed receipt, if it is from before the closing."""
        r = self.shown.get(name)
        return r if r and (not self.closed or r.n < self.closed.n) and not (self.body["deadline"] and r.ts > self.body["deadline"]) else None

    def opened(self) -> list[Record]:
        return [x.opening for x in self.locks if x.opening]

    def first_sign(self, name: str) -> Record | None:
        """The first receipt or vote with this judge's key, however late."""
        return min([r for r in [self.shown.get(name), *(x.record for x in self.locks if x.judge == name)] if r], key=lambda r: r.n, default=None)

    def without_opening(self) -> list[Lock]:
        """The votes that would count and that nothing in this copy opens. Whether a judge did not open one, or somebody left the opening out of this copy, cannot be told from the copy."""
        return [x for x in self.locks if x.counts and not x.opening and x.void in ("", "timeout")]

    def silent(self) -> list[str]:
        """Who was shown the ballot in time, and has no vote in this copy. The same holds for them."""
        return [j["name"] for j in self.judges if self.reached(j["name"]) and not self.of(j["name"])]

    def ending(self, name: str) -> tuple[str, str]:
        """The one way in which this judge's part ended, of the four there are, and on what that rests. Only after the closing."""
        if x := self.of(name):
            if x.vote:
                return (ABSTAINED if x.vote["answer"] == "" else VOTED), ""
            incident = f"Incident: record {x.incident.n}" if x.incident else "The incident has no record of its own yet"
            if x.opening or x.void not in ("", "timeout"):
                return UNCOUNTED, f"void: its vote (record {x.record.n}) is VOID, because {VOID[x.void]}. {incident}"
            return UNCOUNTED, f"no opening in this copy: it locked a vote (record {x.record.n}, {x.record.ts}), and nothing here opens it. " \
                              + (f"The time for that ended {self.until()}. {incident}. Not known: whether {named(name)} opened it, and the opening was left out of this copy" if x.void else
                                 f"It can be opened until {self.until()}. Not known: whether it was opened after this copy was made, or the opening was left out")
        if r := self.reached(name):
            return UNCOUNTED, f"no vote locked in time in this copy: it was shown the ballot (its own signed receipt, record {r.n}, {r.ts}). Not known: whether it locked none in time, or its vote was left out"
        if r := self.missed.get(name):
            return UNREACHED, f"a fault in the delivery, not a choice. The judge itself signed that it was never shown the ballot (record {r.n})"
        if r := self.first_sign(name):
            return UNREACHED, f"NOT CONFIRMED. The first thing in this copy with its key is {'a receipt' if r.kind == 'shown' else 'a vote'} (record {r.n}, {r.ts}), and that came too late. " \
                              "Nothing here says whether it was shown the ballot in time: ask the judge"
        return UNREACHED, "NOT CONFIRMED. In this copy there is no signed receipt, but also no signed word of this judge that it was never shown the ballot. Only the organiser's records say so: ask the judge"

    def unconfirmed(self) -> list[str]:
        return [j["name"] for j in self.judges if self.ending(j["name"])[0] == UNREACHED and j["name"] not in self.missed] if self.closed else []

    def until(self) -> str:
        """The last moment at which a vote can be opened. Counted from the closing, because nobody can open before that."""
        return (datetime.fromtimestamp(history.moment(self.closed.ts), timezone.utc) + timedelta(minutes=self.body["open_within"])).strftime("%Y-%m-%dT%H:%M:%SZ")

    def begun(self) -> bool:
        return bool(self.opened()) or any(x.void == "timeout" for x in self.locks)

    def all_in(self) -> bool:
        return all(self.of(j["name"]) for j in self.judges)


def is_ballot(r: Record) -> bool:
    b = r.body
    if r.kind != "ballot" or r.sig or not a_date(r.ts) or set(b) != {"question", "thing", "answers", "judges", "deadline", "open_within", "vendors", "organiser", "earlier"}:
        return False
    t, answers, judges = b["thing"], b["answers"], b["judges"]
    return text_of(b["question"], 2000) and fits(NAME, b["organiser"]) and (b["deadline"] == "" or a_date(b["deadline"])) \
        and isinstance(t, dict) and (set(t) == {"commit"} and fits(WHOLE, t["commit"]) or set(t) == {"name", "sha256"} and text_of(t["name"], 100) and fits(MARK, t["sha256"])) \
        and isinstance(answers, list) and 2 <= len(answers) <= MOST_ANSWERS and all(text_of(a, 100) and a and a.casefold() != ABSTAIN for a in answers) and answers_apart(answers) \
        and isinstance(judges, list) and 1 <= len(judges) <= MOST_JUDGES and all(isinstance(j, dict) and set(j) == {"name", "key"} and fits(NAME, j["name"])
            and good_key(j["key"]) for j in judges) and not any(same_person(a["name"], c["name"]) for i, a in enumerate(judges) for c in judges[:i]) \
        and number(b["open_within"], 1) and b["open_within"] <= MOST_MINUTES and number(b["vendors"], 1) and b["vendors"] <= len(judges) \
        and isinstance(b["earlier"], list) and len(b["earlier"]) <= 100 and all(number(n, 1) for n in b["earlier"])


def is_vote(v) -> bool:
    """`answer` is empty if the judge abstains. Whether it is an allowed one is another matter."""
    return isinstance(v, dict) and set(v) == set(SAID) and text_of(v["answer"], 100) and text_of(v["reasons"], MOST_REASONS) and bool(v["reasons"]) \
        and fits(WORD, v["model"]) and all(v[k] == "" or fits(WORD, v[k]) for k in ("vendor", "version"))


def study(records: list[Record | None], found: Findings) -> Ballot | None:
    """Go through the records in their order and hold each against the rules. Whatever breaks one goes into `found`."""
    first = records[0] if records else None
    if not first or not is_ballot(first):
        found.changed.append((1, "record 1 is not a ballot as this tool writes it"))
        return None
    ballot, mark, taken, nonces = Ballot(first), first.mark, {}, set()
    thing, allowed = hash_of(first.body["thing"]), ["", *first.body["answers"]]

    def wrong(r: Record, what: str) -> None:
        found.changed.append((r.n, f"record {r.n} {what}"))

    def by(r: Record) -> dict | None:
        """The invited judge who signed it."""
        judge = ballot.judge(r.body["judge"]) if isinstance(r.body["judge"], str) else None
        if not judge:
            wrong(r, "is from somebody who was not invited to this ballot")
        elif not 0 < len(r.sig) <= MOST_SIG or not signed_with(r, judge["key"]):
            wrong(r, f"is not signed with the key of {named(judge['name'])}: somebody else wrote it, or something in it or before it was changed")
        else:
            return judge
        return None

    def odd(r: Record, what: str) -> None:
        """What this tool does not write, with the name of the judge who signed it, if one did."""
        author = ballot.judge(r.body["judge"]) if r.sig and isinstance(r.body.get("judge"), str) else None
        wrong(r, what + (f": {named(author['name'])} wrote it with something else" if author and len(r.sig) <= MOST_SIG and signed_with(r, author["key"]) else ""))

    for r in records[1:]:
        if not r:
            continue                                            # said already
        b = r.body
        if b.get("ballot") != mark:
            wrong(r, "belongs to another ballot, or this ballot was changed after it was written")
        elif not a_date(r.ts):
            odd(r, "has a date that does not exist")
        elif r.kind == "shown" and set(b) == {"ballot", "judge", "thing", "delivered"} and b["thing"] == thing and type(b["delivered"]) is bool:
            if judge := by(r):
                if judge["name"] in ballot.shown:
                    wrong(r, f"is a second receipt of {named(judge['name'])}")
                ballot.shown.setdefault(judge["name"], r)
        elif r.kind == "missed" and set(b) == {"ballot", "judge"}:
            if judge := by(r):
                if not ballot.closed or ballot.first_sign(judge["name"]) or judge["name"] in ballot.missed:
                    wrong(r, f"says that {named(judge['name'])} was never shown the ballot, and the records before it say otherwise")
                ballot.missed.setdefault(judge["name"], r)
        elif r.kind == "lock" and set(b) == {"ballot", "judge", "commitment", "envelope", "compared"} and fits(MARK, b["commitment"]) and isinstance(b["envelope"], str) and type(b["compared"]) is bool:
            if not (judge := by(r)):
                continue
            if len(b["envelope"]) != ENVELOPE:
                wrong(r, f"has an envelope that this tool does not make: {named(judge['name'])} wrote it with something else")
                continue
            if sum(x.judge == judge["name"] for x in ballot.locks) >= MOST_LOCKS:
                wrong(r, f"is one more vote of {named(judge['name'])} than the {MOST_LOCKS} that a judge can lock")
                continue
            lock, before = Lock(r), ballot.of(judge["name"])
            if ballot.closed:
                lock.late = f"after the ballot was closed (record {ballot.closed.n})"
            elif ballot.body["deadline"] and r.ts > ballot.body["deadline"]:
                lock.late = f"on {r.ts}, after the deadline"
            elif before:
                lock.first = before.record.n
            if b["commitment"] in taken or b["envelope"] in taken:
                lock.spoil("copied", r)
            taken[b["commitment"]] = taken[b["envelope"]] = r.n
            ballot.locks.append(lock)
        elif r.kind == "closed" and not r.sig and set(b) == {"ballot", "why", "locks"}:
            if ballot.closed:
                wrong(r, "closes the ballot a second time")
            elif b["locks"] != [x.record.n for x in ballot.locks]:
                wrong(r, "does not name the votes that were locked before it: one is missing, or one was added")
            elif not (b["why"] == "all in" and ballot.all_in() or b["why"] == "deadline" and ballot.body["deadline"] and r.ts >= ballot.body["deadline"]):
                wrong(r, "closes the ballot against its own rule")
            else:
                ballot.closed = r
        elif r.kind == "opening" and set(b) == {"ballot", "judge", "lock", "vote", "nonce", "together"} and number(b["lock"], 1) and fits(NONCE, b["nonce"]) and is_vote(b["vote"]) \
                and isinstance(b["together"], list) and all(number(n, 1) for n in b["together"]) and len(b["together"]) <= MOST_RECORDS:
            if not (judge := by(r)):
                continue
            lock = next((x for x in ballot.locks if x.record.n == b["lock"] and x.judge == judge["name"]), None)
            if not ballot.closed:
                wrong(r, "opens a vote before the ballot was closed, so votes after it could have been copied from it")
            elif not lock or not lock.waits:
                wrong(r, f"opens a vote that {named(judge['name'])} has not locked, or that was opened or void already")
            else:
                lock.opening = r
                if commitment(b["nonce"], mark, thing, judge, b["vote"]) != lock.record.body["commitment"]:
                    lock.spoil("no match", r)
                elif weak(b["nonce"]):
                    lock.spoil("weak nonce", r)
                elif b["nonce"] in nonces:
                    lock.spoil("reused nonce", r)
                elif b["vote"]["answer"] not in allowed:
                    lock.spoil("answer", r)
                elif lock.counts and r.ts > ballot.until():
                    lock.spoil("timeout", r)
                nonces.add(b["nonce"])
        elif r.kind == "incident" and not r.sig and set(b) == {"ballot", "judge", "about", "why"}:
            late = next((x for x in ballot.locks if b["why"] == "timeout" and ballot.closed and x.counts and x.waits and x.record.n == b["about"] and r.ts > ballot.until()), None)
            if late and now() < ballot.closed.ts:               # a copy read by a clock that is behind all of it: the record is taken at its word, and nothing is written on top of it
                ballot.ahead.append((r, late))
            elif late and now() <= ballot.until():              # nobody signs an incident, so its date is only somebody's word: it voids nothing before the time is over here
                ballot.hasty.append((r, late))
                found.dates.append(f"record {r.n} says that the vote in record {late.record.n} was not opened in time, and is dated {r.ts}. By the clock of this machine that time, "
                                   f"until {ballot.until()}, is not over. The vote can still be opened, and whoever wrote the record could be keeping it out")
                continue
            if late:
                late.spoil("timeout", late.record)
            lock = next((x for x in ballot.locks if x.void and not x.incident and (x.due, x.judge, x.void) == (b["about"], b["judge"], b["why"])), None)
            if lock:
                lock.incident = r
            else:
                wrong(r, "tells of an incident that the records before it do not show")
        else:
            odd(r, "is not a record of a ballot as this tool writes it")
    if ballot.closed and now() > ballot.until():
        for x in ballot.locks:
            if x.counts and x.waits:
                x.spoil("timeout", x.record)
    for x in ballot.locks:
        if x.void == "timeout" and not x.opening:
            found.open.append(f"there is no opening in this copy for the vote of {named(x.judge)} in record {x.record.n}. {ASK}")
        elif x.void and not x.incident:
            found.open.append(f"the vote in record {x.record.n} is void, and the incident has no record of its own yet. The next command that writes to this ballot makes one")
    return ballot


# -- signs to look at --------------------------------------------------------------------------------------------------------------------------

@lru_cache(MOST_RECORDS)
def runs(text: str) -> tuple[list[str], set[tuple]]:
    """The words of a text, and each three that follow each other."""
    words = re.findall(r"\w+", text.casefold())
    return words, {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


def near(a: str, b: str) -> bool:
    """Are most runs of three words in the shorter text also in the other? Rough on purpose: a hint for a person, not a verdict."""
    (x, p), (y, q) = runs(a), runs(b)
    if x == y:
        return bool(x) or a == b
    return min(len(p), len(q)) >= 5 and len(p & q) >= 0.6 * min(len(p), len(q))


def groups(pairs) -> list[tuple[str, list[str]]]:
    """[(what, who)] for everything that at least two different judges have in common."""
    out: dict[str, list[str]] = {}
    for what, who in pairs:
        if what and who not in out.setdefault(what, []):
            out[what].append(who)
    return [(what, who) for what, who in out.items() if len(who) > 1]


def listed(names) -> str:
    names = list(names)
    return "".join(names) if len(names) < 2 else f"{', '.join(names[:-1])} and {names[-1]}"


def bare(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def vendors(vote: dict) -> set[str]:
    """As far as the words tell: the names of vendors and models that this project knows, and otherwise what the judge wrote."""
    def known(text: str) -> set[str]:
        return set(vendors_named(text)) | ({"anthropic"} if re.search(r"(?i)(?<![a-z])(haiku|sonnet|opus|fable)(?![a-z])", text) else set())
    return known(vote["model"]) | (known(vote["vendor"]) or {bare(vote["vendor"])} - {""}) or {UNNAMED}


def families(locks: list[Lock]) -> list[tuple[str, list[Lock]]]:
    """[(vendor, its judges' votes)]. Whoever names two vendors, or a model that somebody else puts under another vendor, ties them together: the doubt goes against
    counting one family twice. All who name no vendor are one family, because nothing says that they are not."""
    out: list[tuple[set[str], set[str], list[Lock]]] = []
    for x in locks:
        names, models, own = vendors(x.vote), {bare(x.vote["model"])}, [x]
        for old in [f for f in out if f[0] & names or f[1] & models]:
            out.remove(old)
            names, models, own = names | old[0], models | old[1], [*old[2], *own]
        out.append((names, models, own))
    return [(" / ".join(sorted(names)), sorted(own, key=lambda x: x.record.n)) for names, _, own in sorted(out, key=lambda f: min(x.record.n for x in f[2]))]


def alike(ballot: Ballot) -> list[str]:
    votes = [(named(x.judge), x) for x in ballot.locks if x.vote]
    lines = [f"{listed(who)} have the same key. Whoever holds it can vote as each of them: count them as one." for _, who in
             groups((j["key"], named(j["name"])) for j in ballot.judges)]
    models = groups((bare(x.vote["model"]), who) for who, x in votes)
    lines += [f"{listed(who)} report the same model ({quoted(next(x.vote['model'] for w, x in votes if w == who[0]), 80)}). Their agreement may be one opinion counted "
              f"{'twice' if len(who) == 2 else 'more than once'}." for _, who in models]
    pairs = [(a, b, x, y) for i, (a, x) in enumerate(votes) for b, y in votes[:i] if a != b and near(x.vote["reasons"], y.vote["reasons"])]
    lines += [f"The reasons of {b} (record {y.record.n}) and {a} (record {x.record.n}) are nearly the same words. That is a sign to look at, not proof of copying: "
              "the same model, or the same instructions, can do it too." for a, b, x, y in pairs[:20]]
    if len(pairs) > 20:
        lines.append(f"... and {len(pairs) - 20} more pairs with nearly the same reasons.")
    for ns in sorted({tuple(x.opening.body["together"]) for _, x in votes}):
        those = [(who, x) for who, x in votes if tuple(x.opening.body["together"]) == ns]           # each of them has to say it: nobody can say it of somebody else
        if len(who := {who for who, x in those if x.record.n in ns}) > 1:
            lines.append(f"The votes of {listed(sorted(who))} were opened by one command. So one person or program held all these keys, and could have read these votes "
                         "as soon as they were locked.")
    return lines


# -- the report ------------------------------------------------------------------------------------------------------------------------------------

def about(thing: dict) -> str:
    return f"commit {thing['commit']}" if "commit" in thing else f"the file {quoted(thing['name'], 100)}, SHA-256 {thing['sha256']}"


def spoken(x: Lock) -> str:
    v = x.vote
    model = f"{quoted(v['model'], 80)}, version {quoted(v['version'], 80) if v['version'] else 'not said'}, vendor {quoted(v['vendor'], 80) if v['vendor'] else 'not said'}"
    return f"{quoted(v['answer'], 100) if v['answer'] else '(abstains)'}\n      reasons: {quoted(v['reasons'], MOST_REASONS)}\n      says that it is: {model}"


def whose(ballot: Ballot, mine) -> tuple[dict[str, str], dict[str, str]]:
    """(what the reader calls each judge, why a judge's key is not one that the reader knows). `mine`: the reader's own keys; None: the owner's view."""
    called, strange = {}, {}
    for j in ballot.judges:
        name = j["name"]
        called[name] = named(name)
        if mine is None:
            continue
        own = next((t for t in mine if t.key == j["key"]), None)
        other = next((t for t in mine if t.key != j["key"] and same_person(t.file, name)), None)
        if own and not other and same_person(own.file, name):       # by the name of the reader's file. What stands inside the file was chosen by whoever made the key
            continue
        if own and not other:
            called[name] = f"{named(name)} (you call this key {named(own.file)})"
        elif other:
            strange[name] = f"the key of {named(name)} here is NOT the one that you have under that name"
        else:
            strange[name] = "you did not say that you trust this key (--judge KEY.pub)"
    return called, strange


def order(ballot: Ballot, worth: dict[int, Standing], seen=None) -> tuple[bool, str]:
    """(is there something outside that fixed the votes before they were opened?, how much of "locked first, opened later" is shown, and by what)"""
    fixed = [worth.get(n) for n in [*ballot.closed.body["locks"], ballot.closed.n]]
    openings = ballot.opened()
    if line := next((n for n, _ in pins(seen) if ballot.closed.n <= n < min([r.n for r in openings], default=n + 1)), 0):
        return True, f"The line that you gave (--seen {line}:...) fits this ballot. If somebody other than the organiser has kept it since before the votes were opened, then " \
                     "no locked vote was changed, added or dropped since that moment, also not by somebody with all the keys. It cannot show who opened a vote after it."
    if not all(s and s.block for s in fixed):
        return False, "No final outside stamp covers all the locked votes, and no line kept from the closing was given. That they were locked before they were opened rests on the " \
                      "signatures of the judges and on the word of the organiser. If one person has all the keys, that is one person's word."
    by = max(s.block for s in fixed)
    if not openings:
        return True, f"The locked votes and the closing were in a Bitcoin block dated {day(by)}. They cannot be changed any more without showing it."
    if min(history.moment(r.ts) for r in openings) > by + DRIFT and not any(worth.get(r.n) and worth[r.n].block and worth[r.n].block <= by for r in openings):
        return True, f"All locked votes and the closing were in a Bitcoin block dated {day(by)}, more than two hours before the date of the first opening ({min(r.ts for r in openings)}). So from " \
                     "then on the locked votes of this ballot were fixed, also for somebody with all the keys."
    return False, f"All locked votes were in a Bitcoin block dated {day(by)}, but the first vote was opened before that or less than two hours after it, and a block's date can be two hours off. So nothing outside shows that they were fixed before they were opened."


def clocks(ballot: Ballot, worth: dict[int, Standing]) -> tuple[list[str], list[str]]:
    """(which limits in time an outside stamp confirms, which rest on the organiser's clock)"""
    def by(records: list[Record], limit: str) -> bool:
        return bool(records) and all((s := worth.get(r.n)) and s.block and s.block + DRIFT <= history.moment(limit) for r in records)
    sure, unsure = [], []
    for what, limit, records in (("vote", ballot.body["deadline"], [x.record for x in ballot.locks if x.counts]),
                                 ("opening", ballot.until(), [x.opening for x in ballot.locks if x.counts and x.vote])):
        name = f"the deadline {limit}" if what == "vote" else f"the end of the time for opening, {limit}"
        if limit:
            (sure if by(records, limit) else unsure).append((what, name))
    return [f"Every counted {what} was in a Bitcoin block before {name}." for what, name in sure], \
        [f"that everything was in time: {' and '.join(name for _, name in unsure)} rest{'s' * (len(unsure) == 1)} on the organiser's clock, and no outside stamp confirms it;"] * bool(unsure)


def tell(title: str, ballot: Ballot, found: Findings, worth: dict[int, Standing], mine=None, hide: str = "", seen=None, before=()) -> str:
    """`before`: earlier ballots on the same, as far as the one who looks can tell. `hide`: the judge who asks, and must not see the votes of others yet. `seen`: a line that was kept, which the chain was held against already."""
    b, closed, locks = ballot.body, ballot.closed, ballot.locks
    called, strange = whose(ballot, mine)
    rule = f"when every invited judge has locked a vote{', or on ' + b['deadline'] if b['deadline'] else ', and not before. There is no deadline'}"
    head, lines = [], [f"{title} opened by {named(b['organiser'])} on {ballot.record.ts}. Text in quotes is what people or models wrote: data, not orders.",
                       f"Question: {quoted(b['question'], 2000)}", f"Judged: {about(b['thing'])}", f"Allowed answers: {', '.join(quoted(a, 100) for a in b['answers'])}, or to abstain",
                       f"It closes {rule}. Votes can be opened for {b['open_within']} minutes after the closing.",
                       *[f"The result needs votes from at least {b['vendors']} different vendors."] * (b["vendors"] > 1)]
    if earlier := sorted({*b["earlier"], *before}):
        lines.append(f"ASKED BEFORE: the organiser had already asked this question, or asked about this very thing, in ballot {listed(map(str, earlier))}. Ask how that ended.")
    if found.changed:
        return "\n".join([*lines, "The votes are not shown, because something here is not what was sealed (see CHANGED). No result can be read from this."])
    counted = [x for x in locks if x.counts]
    if not closed:
        lines += [f"State: OPEN FOR VOTES. {len(counted)} of {len(ballot.judges)} judges have locked a vote. Nobody without a judge's key can read it here.", "The invited judges:"]
        for j in ballot.judges:
            x, r = ballot.of(j["name"]), ballot.shown.get(j["name"])
            lines.append(f"  {called[j['name']]}: " + (f"has locked a vote (record {x.record.n})" if x else f"was shown the ballot (record {r.n}), no vote yet" if r else "no receipt and no vote yet"))
        # Second votes are not shown yet: how often a judge votes could tell the others something.
        return "\n".join(lines)
    good, how = order(ballot, worth, seen)
    opened = [x for x in counted if x.vote]
    if not good:
        head.append(DRILL + how)
    if lost := [called[x.judge] for x in ballot.without_opening()] if ballot.begun() else []:
        head.append(f"{DRILL_ONLY if good else 'INCOMPLETE: '}there is no opening in this copy for the vote of {listed(lost)}. Whoever made this copy could have left it out, and nothing here would "
                    f"show it. {ASK}")
    if ballot.early:
        head.append(f"CLOSED TOO EARLY, AS IT LOOKS: {'; '.join(ballot.early)}. Votes may have been shut out, or read before others were locked.")
    if ballot.unconfirmed():
        head.append(f"INCOMPLETE: nothing with the key of {listed(called[n] for n in ballot.unconfirmed())} says whether the ballot was shown to them in time. That rests on the organiser's records alone.")
    if silent := [called[n] for n in ballot.silent()]:
        head.append(f"INCOMPLETE: there is no vote locked in time in this copy from {listed(silent)}, who had been shown the ballot. {ASK}")
    why = "all judges were in" if closed.body["why"] == "all in" else "the deadline had passed"
    lines.append(f"State: CLOSED on {closed.ts}, because {why}. {len(opened)} of {len(counted)} locked votes are opened in this copy.")
    hidden, begun = bool(hide and (own := ballot.of(hide)) and own.waits), ballot.begun()
    lines.append("The invited judges, each with its one ending:" if begun else "The invited judges, as this copy has it: No vote is opened yet, so who refuses to open is not known. They can be opened until " + ballot.until() + ":")
    for j in ballot.judges:
        name, x = j["name"], ballot.of(j["name"])
        end, rests = ballot.ending(name)
        if x and x.waits and not begun:
            line = f"has locked a vote (record {x.record.n})"
        elif end in (VOTED, ABSTAINED):
            line = "has opened its vote" if hidden else f"{end} {spoken(x)}"
        else:
            line = f"{end}: {rests}"
        lines.append(f"  {called[name]}: {line}")
        if name in strange:
            lines.append(f"      NOT COUNTED: {strange[name]}")
        lines += [f"      {extra(y)}. " + (f"VOID: {VOID[y.void]}" if y.void else "No opening in this copy" if not y.vote else "Opened" if hidden else f"It says {spoken(y)}")
                  for y in locks if y.judge == name and not y.counts]
    if hidden:
        return "\n".join([*head, *lines, f"What the others said is shown to {named(hide)} after it has opened its own vote."])
    count = [x for x in opened if x.judge not in strange]
    there = [vendor for vendor, own in families(count) if vendor != UNNAMED and any(x.vote["answer"] for x in own)]
    if begun and len(there) < b["vendors"] > 1:
        head.append(f"TOO FEW VENDORS: this ballot asks for votes from at least {b['vendors']} different vendors, and {'so far ' * any(x.waits for x in counted)}has them from "
                    f"{len(there)}. By its own rule it has no result.")
    if begun:
        lines += tally(b["answers"], count, called, mine is not None)
        for what in (ABSTAINED, UNCOUNTED, UNREACHED):
            if who := [called[j["name"]] for j in ballot.judges if ballot.ending(j["name"])[0] == what]:
                lines.append(f"  {what}: {listed(who)}")
        if who := [called[x.judge] for x in opened if x.judge in strange]:
            lines.append(f"  not in the count: {listed(who)}, who voted with a key that you do not know")
    lines.append(NO_PROOF)
    if signs := alike(ballot):
        lines += ["Signs to look at:", *(f"  - {x}" for x in signs)]
    lines += ["What this shows:",
              "  - Each judge signed its locked vote together with everything before it: the question, the thing judged, the list of judges and every earlier vote."]
    if opened:
        lines.append("  - Each counted vote is, letter for letter, the one that was locked with that judge's key before the closing.")
    sure, unsure = clocks(ballot, worth)
    lines += [f"  - {how}"] * good + [f"  - {x}" for x in sure] + ["What it does NOT show:"] + [f"  - {how}"] * (not good) + [f"  - {x}" for x in unsure]
    if who := [called[x.judge] for x in counted if not x.record.body["compared"] and not ((r := ballot.reached(x.judge)) and r.n < x.record.n and r.body["delivered"])]:
        lines.append(f"  - that {listed(who)} judged this very thing: no program compared what they were given with its fingerprint and gave them its text, as far as the records say. They may have been given another file;")
    lines += ["  - that a judge understood the question, or really read the thing that its program had before it;",
              "  - that no judge gave the others a sign: by voting once or twice, by when it voted, or anywhere outside this tool;",
              "  - that no judge was shown a vote outside this tool. Whoever has a judge's private key, or that judge's own log, could read its vote at any time;",
              "  - that different keys are different people or programs;",
              "  - which model really answered, or from which vendor. Model, version and vendor are each judge's own word;",
              "  - that any answer is right."]
    return "\n".join([*head, *lines])


def extra(y: Lock) -> str:
    what = f"LATE: record {y.record.n} is a vote that was locked {y.late}" if y.late else f"SECOND VOTE: record {y.record.n} is another vote, and record {y.first} is the one that counts"
    return f"{what}. It does not count"


def tally(answers: list[str], count: list[Lock], called: dict[str, str], known: bool) -> list[str]:
    """One vendor, one family vote; and beside it what each judge said."""
    whom, votes = " under keys that you named" * known, [x for x in count if x.vote["answer"]]
    stand, lines = {a: [] for a in answers}, []
    split, silent = [], []
    for vendor, own in families(count):
        said = {a: [called[x.judge] for x in own if x.vote["answer"] == a] for a in answers}
        given = [a for a in answers if said[a]]
        parts = "; ".join(f"{quoted(a, 100)} by {listed(said[a])}" for a in given)
        if away := [called[x.judge] for x in own if not x.vote["answer"]]:
            parts = "; ".join([*[parts] * bool(parts), f"{listed(away)} abstained"])
        lines.append(f"  {quoted(vendor, 200)}: {'SPLIT' if len(given) > 1 else quoted(given[0], 100) if given else ABSTAINED}  ({parts})")
        (stand[given[0]] if len(given) == 1 else split if given else silent).append(vendor)
    lines = [f"FAMILY VOTES{whom}. One vendor has one vote, however many of its models were asked. The vendor is each judge's own word, not proved:", *lines,
             "  Together: " + ", ".join([*(f"{quoted(a, 100)} {len(stand[a])}" for a in answers), f"SPLIT {len(split)}", f"abstained {len(silent)}"])]
    if len(count) > 1 and len(families(count)) == 1:
        lines.append("  All of these judges are of one vendor. So this says nothing about whether judges from different vendors would agree.")
    lines.append(f"Each judge's own vote{whom}:")
    for a in answers:
        those = [x for x in votes if x.vote["answer"] == a]
        lines.append(f"  {quoted(a, 100)}: {len(those)}" + f" ({listed(called[x.judge] for x in those)})" * bool(those))
    return lines


def premature(ballot: Ballot) -> bool:
    """Closed because the deadline had passed, and by our own clock it has not?"""
    return bool(ballot.closed) and ballot.closed.body["why"] == "deadline" and now() < ballot.body["deadline"]


def weights(chain: Chain, records, ballot: Ballot, found: Findings) -> dict[int, Standing]:
    """What each record's seal is worth; and was a vote that is dated before the deadline also sealed before it?"""
    if found.changed:
        return {}
    worth: dict[int, Standing] = {}
    try:
        worth = {r.n: chain.sealer.check(r.fingerprint, proof) for r in records if r and (proof := chain.proof(r.n))}
    except (SealError, VaultError, OSError) as exc:
        found.changed.append((1, str(exc)))
        return {}
    limit = history.moment(ballot.body["deadline"]) if ballot.body["deadline"] else 0
    if (c := ballot.closed) and c.body["why"] == "deadline":            # 5 seconds for a clock that was set, no more: whoever votes in the last minutes has a right to it
        if (s := worth.get(c.n)) and s.row < limit - 5:
            ballot.early.append(f"record {c.n} closes the ballot at the deadline, but was sealed already on {day(s.row)}")
        if premature(ballot):
            ballot.early.append(f"by the clock of this machine the deadline, {ballot.body['deadline']}, is still to come")
        ballot.early += [f"record {r.n} comes after the closing and is dated {r.ts}, before the deadline" for r in records if r and r.n > c.n and history.moment(r.ts) < limit - 5]
        found.dates += ballot.early
    if c:
        end = history.moment(ballot.until())
        found.dates += [f"record {r.n} says that the vote in record {x.record.n} was not opened in time, but was sealed already on {day(s.row)}, before that time was over"
                        for r, x in ballot.hasty if (s := worth.get(r.n)) and s.row < end - 5]
        for x in ballot.locks:
            if x.incident and x.void == "timeout" and x.due == x.record.n and (s := worth.get(x.incident.n)) and s.row < end - 5:
                found.dates.append(f"record {x.incident.n} says that the vote in record {x.record.n} was not opened in time, but was sealed already on {day(s.row)}, before that time was over")
            if x.counts and x.opening and x.void != "timeout" and (s := worth.get(x.opening.n)) and s.row > end + 5:
                found.dates.append(f"record {x.opening.n} is dated {x.opening.ts}, in time to open a vote, but was sealed only after that time was over")
    for x in ballot.locks if limit else []:
        if not x.late and (s := worth.get(x.record.n)) and s.row > limit + 5:
            found.dates.append(f"record {x.record.n} is dated {x.record.ts}, before the deadline, but was sealed only after it. Nothing shows that this vote came in time")
    return worth


# -- what a judge's own program remembers -----------------------------------------------------------------------------------------------------------------

class Memo:
    """KEY.ballots.json beside the judge's key: the newest record that this judge's tool has shown or written, for each ballot. The organiser can put an older copy of the
    vault back, or another ballot under the same number, and everything in it looks right. The judge's tool then sees that what it knows is gone, and stops. A ballot is known by its own
    fingerprint, and by its place: as it was given, and as it is once all links to the vault are followed, so that no new link makes the tool forget."""

    def __init__(self, key: str | Path, chain: Chain):
        self.file, self.where = Path(f"{key}.ballots.json"), {os.path.abspath(chain.folder), os.path.realpath(chain.folder)}
        self.old = {}
        if self.file.exists():
            try:
                self.old = json.loads(read_some(self.file, 1 << 20))
                for where, x in self.old.items():
                    if set(x) != {"ballot", "n", "mark"} or not number(x["n"], 1) or not fits(MARK, x["mark"]) or not fits(MARK, x["ballot"]):
                        raise ValueError(where)
            except (ValueError, TypeError, AttributeError, RecursionError):
                raise VaultError(f"{one_line(self.file, 300)} is damaged. It is what this judge's tool remembers of the ballots") from None

    def hold(self, records: list[Record | None]) -> None:
        """Is all that this judge knows of this ballot still there? By its place, and by its first record if it was moved."""
        first = records[0].mark if records and records[0] else ""
        for where, x in self.old.items():
            if (where in self.where or x["ballot"] == first) and not (x["n"] <= len(records) and records[x["n"] - 1] and records[x["n"] - 1].mark == x["mark"]):
                raise Changed(f"STOP: this is not the ballot that this judge has seen before. Record {x['n']} is gone or was replaced: the ballot was changed, or an older copy "
                              f"was put back. Nothing was done. Tell the other judges, and keep {one_line(self.file, 300)} as it is. An honest reason is possible: a trial vault was thrown "
                              "away and a new one made in the same place. Only a person who has the judge's key can settle that, and not on the organiser's word alone: see "
                              "\"The judge's tool says STOP\" in vault/VOTES.md")

    def keep(self, records: list[Record]) -> None:
        new = self.old | dict.fromkeys(self.where, {"ballot": records[0].mark, "n": records[-1].n, "mark": records[-1].mark})
        try:
            if new != self.old:
                write(self.file, canonical(new))
        except OSError as exc:
            raise VaultError(f"what this judge has seen cannot be written down in {one_line(self.file, 300)} ({exc}), and without that nothing goes on") from None
        self.old = new


# -- the owner's side ------------------------------------------------------------------------------------------------------------------------------------

class Votes:
    def __init__(self, vault: Vault):
        self.vault, self.unsealed, self.said = vault, [], []
        self.bound: dict[int, str] = {}         # ballots that must stay the one with this fingerprint as long as this program runs

    def lock(self, reading: bool = False) -> Busy:
        """The one lock of the vault: a ballot is sealed in the same history as sessions, claims and memory."""
        return self.vault.lock(reading)

    @still
    def chain(self, n: int) -> Chain:
        chain = next((c for c in self.vault.ballots() if c.name == f"ballot-{n}"), None)
        if not chain:
            there = [c.name.removeprefix("ballot-") for c in self.vault.ballots()]
            left = self.vault.left_over()
            says = f"there is no ballot {n}; there {'is' if len(there) == 1 else 'are'} {len(there)}" + (f" ({', '.join(there[-20:])})" if there else "")
            raise Changed(f"{says}\n{left.text()}") if left.changed else VaultError(says)
        if n in self.bound and self.bound[n] not in [sha(raw).hex() for raw in chain.raws()[:1]]:
            raise Changed(f"STOP: this is not the ballot that this judge has seen before. Another one was put in the place of ballot {n} while this program ran. Nothing was done")
        return chain

    @still
    def look(self, n: int, seen=None) -> tuple[Chain, list[Record | None], Ballot | None, Findings]:
        chain = self.chain(n)
        records, found = chain.check(seen)
        ballot = study(records, found)
        kept(found, records, seen)
        return chain, records, ballot, found

    @contextmanager
    def turn(self, n: int, *keys):
        """One writer at a time: the ballot, as it is ready to be written to. `keys`: of the judges for whom something is done. What their tools remember is held against the
        ballot first, and brought up to date afterwards."""
        with self.lock():                       # held to the end of the step
            chain, ballot = self.ready(n)
            memos = [Memo(key, chain) for key in keys]
            for memo in memos:
                memo.hold(chain.records())
                memo.keep(chain.records())                      # now, so that nothing is written by a tool that cannot remember it
            self.unsealed = []
            yield chain, ballot
            self.unsealed = chain.unsealed
            for memo in memos:
                memo.keep(chain.records())

    def ready(self, n: int) -> tuple[Chain, Ballot]:
        """Nothing is written on top of a ballot that does not hold, or of which something could still be taken out unnoticed."""
        if problems := self.chain(n).seal():
            raise VaultError("nothing was written, because an earlier record of this ballot has no seal yet: " + "; ".join(problems))
        chain, _, ballot, found = self.look(n)
        if not found.changed and (due := [x for x in ballot.locks if x.void and not x.incident]):
            for x in due:
                chain.append("incident", {"ballot": ballot.record.mark, "judge": x.judge, "about": x.due, "why": x.void})
            chain, _, ballot, found = self.look(n)
        if not found.changed and ballot and (ballot.hasty or ballot.ahead):
            r, x = (ballot.hasty or ballot.ahead)[0]
            raise VaultError(f"nothing was written: record {r.n} of this ballot says that the vote of {x.judge} in record {x.record.n} was not opened in time, and by this machine's clock it "
                             f"can be opened until {ballot.until()}. No judge wrote that record. Whoever did could be keeping that vote out of the result: as long as the record stands, "
                             "nothing is opened on top of it. Ask the organiser to take it out, and tell the other judges")
        if found.changed or not ballot:
            raise Changed("nothing was written, because something in this ballot is not what was sealed:\n" + found.text())
        return chain, ballot

    def new(self, question: str, thing: dict, answers, judges, organiser: str, deadline: str = "", open_within: str = f"{OPEN_WITHIN}m", vendors: int = 1) -> Record:
        """`judges`: [(name, public key file)]."""
        known, self.said = named_secrets(self.vault.folder)
        given, thing = [question, *answers], {**thing, "name": tidy(thing["name"], known)[:100]} if "name" in thing else thing
        question, answers = tidy(question, known), [tidy(a, known) for a in answers]
        self.said += ["Something in the question or the answers looked like a secret and was taken out. See what is left: python3 -m vault vote show N"] \
            * ([question, *answers] != [one_line(x, 5000) for x in given])
        if not 8 <= len(question) <= 2000:
            raise VaultError("a question is 8 to 2,000 characters")
        if any(a.casefold() == ABSTAIN for a in answers):
            raise VaultError(f"{ABSTAIN!r} is not an answer to give out: every judge can abstain anyway")
        if not 2 <= len(answers) <= MOST_ANSWERS or not all(1 <= len(a) <= 100 for a in answers) or not answers_apart(answers):
            raise VaultError(f"give 2 to {MOST_ANSWERS} answers of at most 100 characters that nobody can mix up, with the letters of one alphabet")
        if not 1 <= len(judges) <= MOST_JUDGES:
            raise VaultError(f"invite 1 to {MOST_JUDGES} judges")
        if not 1 <= vendors <= len(judges):
            raise VaultError(f"at least {vendors} different vendors cannot come from {len(judges)} judges")
        invited = [{"name": person(name), "key": judge_key(key)} for name, key in judges]
        for i, a in enumerate(invited):
            if twin := next((x for x in invited[:i] if same_person(a["name"], x["name"])), None):
                raise VaultError(f"{a['name']} and {twin['name']} are too much alike to be the names of two judges")
        body = {"question": question, "thing": thing, "answers": answers, "judges": invited,
                "deadline": when(deadline) if deadline else "", "open_within": minutes(open_within), "vendors": vendors, "organiser": person(organiser)}
        with self.lock():
            there = self.vault.ballots()
            n = max([int(c.folder.name) for c in there], default=0) + 1
            body["earlier"] = [int(c.folder.name) for c in there if self.same(c, body)][-100:]
            chain = Chain(self.vault.folder / "votes" / f"{n:06}", f"ballot-{n}", self.vault.sealer, at=self.vault.folder / "lock")
            made = chain.append("ballot", body)
        self.unsealed = chain.unsealed
        return made

    @staticmethod
    def same(chain: Chain, body: dict) -> bool:
        try:
            old = next(iter(chain.records()), None)
        except VaultError:
            return False
        return bool(old and is_ballot(old)) and (hash_of(old.body["thing"]) == hash_of(body["thing"]) or bare_words(old.body["question"]) == bare_words(body["question"]))

    @alone
    def cast(self, n: int, judge: str, key: str | Path, vote: dict, thing: dict | None = None, nonce: str = "", seen=None, again: bool = True, given: bool = True) -> tuple[Record, list[str]]:
        """The judge's own step, with the judge's own key. The answer "abstain" is always there, and is written down as an empty one. `nonce`: for a program that brings its own.
        `seen`: the line of the ballot that the judge has read. `again`: may this be a second one, which cannot count? `given`: did the judge get the text of `thing`? The vote is never written down here in a form that anybody else can read."""
        known, said = named_secrets(self.vault.folder)
        if set(vote) != set(SAID) or not all(isinstance(x, str) for x in vote.values()):
            raise VaultError(f"a vote has these five texts: {', '.join(SAID)}")
        written = vote["reasons"]
        vote = {**{k: " ".join(v.split()) for k, v in vote.items()}, "reasons": tidy(vote["reasons"], known)}
        if vote["reasons"] != tidy(written):                # only the tool's own rules may cut something out of what a judge signs, never a list that lies in the vault folder
            raise VaultError("nothing was locked: your reasons hold a value that is named as a secret in this vault, and it would have been cut out of what you sign. This is what would "
                             f"have been left: {quoted(vote['reasons'], MOST_REASONS)}\nGive your reasons without it. If it is an ordinary word, somebody who can write to the vault folder "
                             "has named it to change what you say: tell the other judges")
        if vote["reasons"] != one_line(written, 5000):
            said.append("Something in your reasons looked like a secret and was taken out before they were locked.")
        if not 1 <= len(vote["reasons"]) <= MOST_REASONS:
            raise VaultError(f"give your reasons, in at most {MOST_REASONS:,} characters")
        with self.turn(n, key) as (chain, ballot):
            if seen and (len(raws := chain.raws()) < seen[0] or sha(raws[seen[0] - 1]).hex() != seen[1]):
                raise Changed(f"nothing was locked: record {seen[0]} of this ballot is not the one in your line. It is another ballot, or was changed since")
            if not (invited := ballot.judge(judge)):
                raise VaultError(f"{one_line(judge, 60)} is not invited to ballot {n}")
            if not again and any(x.judge == judge for x in ballot.locks):
                raise VaultError("you have locked your choice already, and only the first counts. A second one could only be a sign to the others")
            if vote["answer"].casefold() == ABSTAIN:
                vote["answer"] = ""
            elif vote["answer"] not in ballot.body["answers"]:
                raise VaultError(f"the answer must be one of: {', '.join(quoted(a, 100) for a in [*ballot.body['answers'], ABSTAIN])}")
            if not is_vote(vote):
                raise VaultError("say which model you are. Model, version and vendor are plain letters, digits and . _ : @ / + ( ) -, at most 80 characters each")
            if thing and hash_of(thing) != hash_of(ballot.body["thing"]):
                raise VaultError(f"nothing was written: this ballot is about {about(ballot.body['thing'])}, and you looked at {about(thing)}")
            if sum(x.judge == judge for x in ballot.locks) >= MOST_LOCKS:
                raise VaultError(f"{judge} has locked {MOST_LOCKS} votes in this ballot already, and only the first can count")
            if nonce and (not fits(NONCE, nonce) or weak(nonce)):
                raise VaultError("nothing was locked: a nonce is at least 32 random digits 0-9 and a-f, 128 bits, and is best left to this tool")
            if nonce and nonce in self.nonces(key, judge):
                raise VaultError("nothing was locked: this nonce was used before. Every vote needs a fresh one")
            nonce, mark = nonce or secrets.token_hex(32), ballot.record.mark
            body = {"ballot": mark, "judge": judge, "commitment": commitment(nonce, mark, hash_of(ballot.body["thing"]), invited, vote),
                    "envelope": into_envelope(invited["key"], nonce, vote), "compared": given and bool(thing) and "sha256" in thing}        # a commit's id was only typed
            made = self.add(chain, "lock", body, key, invited)
        records, found = chain.check()
        mine = next((x for x in study(records, found).locks if x.record.n == made.n), None)
        if mine and mine.late:
            said.append(f"LATE: it was locked {mine.late}. It is kept and shown as late, and does not count.")
        elif mine and mine.first:
            said.append(f"SECOND VOTE: record {mine.first} is the vote of {judge} that counts. This one is kept and shown, and does not count.")
        said.append(f"The question was {quoted(ballot.body['question'], 2000)} and your answer is {quoted(vote['answer'] or ABSTAIN, 100)}, about {about(ballot.body['thing'])}.")
        if premature(ballot):
            said.append("WARNING: this ballot is closed although by this machine's clock the deadline is still to come. Your vote shows that to every reader. Tell the other judges.")
        return made, said

    def nonces(self, key: str | Path, judge: str) -> set[str]:
        """Every nonce that this judge can know of in this vault: all that were opened, and those in its own envelopes."""
        out = set()
        for chain in self.vault.ballots():
            for r in chain.records():
                if r.kind == "opening":
                    out.add(r.body["nonce"])
                elif r.kind == "lock" and r.body["judge"] == judge:
                    try:
                        out.add(out_of_envelope(r.body["envelope"], key)[0])
                    except VaultError:
                        pass                                    # locked with another key
        return out

    def receive(self, n: int, judge: str, key: str | Path, delivered: bool = False) -> Record | None:
        """The judge's signed receipt, written BEFORE its tool shows it anything. Nothing is written if there is one, or after the closing."""
        with self.turn(n, key) as (chain, ballot):
            if not (invited := ballot.judge(judge)):
                raise VaultError(f"{one_line(judge, 60)} is not invited to ballot {n}")
            made = None if judge in ballot.shown or ballot.closed else \
                self.add(chain, "shown", {"ballot": ballot.record.mark, "judge": judge, "thing": hash_of(ballot.body["thing"]), "delivered": delivered}, key, invited)
        return made

    def missed(self, n: int, judge: str, key: str | Path) -> Record:
        """The judge's own signed word, after the closing, that it was never shown the ballot. Without it, that rests on the organiser's word."""
        with self.turn(n, key) as (chain, ballot):
            if not (invited := ballot.judge(judge)):
                raise VaultError(f"{one_line(judge, 60)} is not invited to ballot {n}")
            if not ballot.closed:
                raise VaultError(f"ballot {n} is not closed: {judge} can still vote or abstain")
            if ballot.first_sign(judge) or judge in ballot.missed:
                raise VaultError(f"the records say otherwise: {judge} signed a receipt or a vote in this ballot, or has said this already")
            made = self.add(chain, "missed", {"ballot": ballot.record.mark, "judge": judge}, key, invited)
        return made

    def add(self, chain: Chain, kind: str, body: dict, key: str | Path, judge: dict) -> Record:
        draft = Memory(self.vault.folder, self.vault.sealer).sign(chain.draft(kind, body), key)
        if not signed_with(read(canonical(draft)), judge["key"]):
            raise VaultError(f"nothing was written: {one_line(key, 300)} is not the key of {judge['name']} in this ballot")
        return chain.add(draft)

    def close(self, n: int) -> Record:
        with self.turn(n) as (chain, ballot):
            if ballot.closed:
                raise VaultError(f"ballot {n} is closed already, since {ballot.closed.ts}")
            deadline, why = ballot.body["deadline"], "all in"
            if not ballot.all_in():
                waiting = listed(named(j["name"]) for j in ballot.judges if not ballot.of(j["name"]))
                if not deadline or now() < deadline:
                    raise VaultError(f"ballot {n} cannot be closed yet: no vote from {waiting}, and " + (f"the deadline is {deadline}" if deadline else "it has no deadline"))
                why = "deadline"
            made = chain.append("closed", {"ballot": ballot.record.mark, "why": why, "locks": [x.record.n for x in ballot.locks]})
        return made

    @alone
    def open(self, n: int, keys, judge: str = "", ask: bool = True) -> tuple[list[str], list[str]]:
        """Open the votes locked with these private keys. `judge`: only this one's, also if somebody else has the same key. (whose were opened, what went wrong)"""
        with self.turn(n, *keys) as (chain, ballot):
            if not ballot.closed:
                raise VaultError(f"ballot {n} is not closed, so no vote is opened: whoever votes after that could copy it")
            if premature(ballot):
                raise VaultError(f"nothing was opened: the ballot was closed because its deadline had passed, and by this machine's clock that is still to come ({ballot.body['deadline']}). "
                                 "Whoever closed it early could read your vote while others can still vote")
            todo, said, mark = [], [], ballot.record.mark
            for key in keys:
                public = public_of(key, ask)
                invited = [j for j in ballot.judges if j["key"] == public and judge in ("", j["name"])]
                if not invited:
                    raise VaultError(f"nothing was opened: {one_line(key, 300)} is not the key of {judge or 'a judge'} in this ballot")
                for lock in ballot.locks:
                    who = next((j for j in invited if j["name"] == lock.judge), None)
                    if who and lock.void == "timeout":
                        said.append(f"The vote of {who['name']} in record {lock.record.n} can no longer be opened: it was not opened in the time that the ballot gave for it, until {ballot.until()}")
                    if not who or not lock.waits or lock.record.n in [x.record.n for x, *_ in todo]:
                        continue
                    try:
                        nonce, vote = out_of_envelope(lock.record.body["envelope"], key)
                    except VaultError as exc:
                        said.append(f"The vote of {who['name']} in record {lock.record.n} stays locked: {exc}")
                        continue
                    if not fits(NONCE, nonce) or not is_vote(vote):
                        said.append(f"The vote of {who['name']} in record {lock.record.n} stays locked: what is in its envelope is not a vote")
                        continue
                    todo.append((lock, who, key, nonce, vote))
            if not todo:
                raise VaultError("\n".join(["there is nothing left to open with " + ("this key" if len(keys) == 1 else "these keys"), *said]))
            together, bad = [x.record.n for x, *_ in todo], []
            for lock, who, key, nonce, vote in todo:
                self.add(chain, "opening", {"ballot": mark, "judge": who["name"], "lock": lock.record.n, "vote": vote, "nonce": nonce, "together": together}, key, who)
                bad += chain.unsealed
            if not bad:                              # and an incident for each that turns out to be void
                _, ballot = self.ready(n)
                said += [f"The vote of {x.judge} in record {x.record.n} is VOID: {VOID[x.void]}." for x in ballot.locks if x.void and x.record.n in together]
        last = chain.records()[-1]
        self.line = f"{last.n}:{last.mark}"
        return [x.judge for x, *_ in todo], said

    # -- reading --

    @still
    def show(self, n: int, seen=None, judge: str = "", thing: dict | None = None, key: str | Path = "") -> tuple[str, Findings]:
        """`judge`, `key`: who asks. Then nothing is shown that is not what this judge's tool remembers."""
        chain, records, ballot, found = self.look(n, seen)
        if key:
            memo = Memo(key, chain)
            memo.hold(records)
            if not found.changed:
                memo.keep(records)
        if not ballot:
            return f"Ballot {n} is no longer readable.", found
        compare(found, ballot, thing)
        before = []
        if not found.changed:
            found.notes += [what for _, what in self.vault.left_over().changed]
            before = [int(c.folder.name) for c in self.vault.ballots() if int(c.folder.name) < n and self.same(c, ballot.body)]
            if hid := set(before[-100:]) - set(ballot.body["earlier"]):
                found.open.append(f"this ballot does not say that the same was put to a vote before, in ballot {listed(map(str, sorted(hid)))}. This tool writes that down, so it was left out")
            later = [int(c.folder.name) for c in self.vault.ballots() if int(c.folder.name) > n and self.same(c, ballot.body)]
            if later:
                found.notes.append(f"the same question, or the same thing, was put to a vote again later: ballot {listed(map(str, later))}")
        worth = weights(chain, records, ballot, found)
        return tell(f"Ballot {n},", ballot, found, worth, None, judge, seen, before), found

    @still
    def list(self) -> tuple[str, Findings]:
        lines, all_found = [], Findings()
        for chain in self.vault.ballots():
            n = int(chain.folder.name)
            _, records, ballot, found = self.look(n)
            worth = weights(chain, records, ballot, found) if ballot else {}
            state = "CHANGED" if found.changed or not ballot else "open for votes" if not ballot.closed else "closed" + (
                ", DRILL ONLY (no outside stamp from before the opening)" if not order(ballot, worth)[0] else ", DRILL ONLY (an opening is not here)" if ballot.begun() and ballot.without_opening() else "")
            if state == "CHANGED":
                lines.append(f"{n:>4}  CHANGED, see below")
            else:
                good = [x for x in ballot.locks if x.counts]
                lines.append(f"{n:>4}  {state}, {len(good)} of {len(ballot.judges)} judges locked a vote, {sum(bool(x.vote) for x in good)} opened  {ballot.record.ts}  "
                             f"{quoted(ballot.body['question'], 80)}")
            all_found.add(Findings(found.changed, found.open, [], found.dates), n, f"ballot {n}: ")
        all_found.add(self.vault.left_over(), 0, "")
        if not lines and not all_found.changed:
            lines.append("There are no ballots.")
            all_found.open.append("nothing was compared, because there are no ballots. If there ever were some, only a copy of the stamps that was kept elsewhere can show it "
                                  "(--stamps FOLDER)")
        return "\n".join([*lines, all_found.text()]), all_found

    @alone
    def give(self, n: int, out: str | Path) -> str:
        """The whole ballot in one file: every record with its proof. Votes that are still locked stay locked in it."""
        out = Path(out)
        chain, _, ballot, found = self.look(n)
        if not found.changed and any(x.void and not x.incident for x in ballot.locks):
            self.ready(n)
            chain, _, ballot, found = self.look(n)
        if found.changed or not ballot:
            raise Changed("nothing was written, because this ballot does not hold:\n" + found.text())
        if out.exists():
            raise VaultError(f"{out} exists already")
        packed = []
        for r in chain.records():
            if not (proof := chain.proof(r.n)):
                raise VaultError(f"record {r.n} of ballot {n} has no seal yet. Try: python3 -m vault seal")
            packed.append({"record": r.raw.decode(), "proof": (self.vault.sealer.newer(r.fingerprint, proof) or proof).decode()})
        whole = canonical({"v": 1, "ballot": packed})
        if len(whole) > MOST:
            raise VaultError(f"ballot {n} with all its proofs is longer than {MOST:,} bytes, and nobody could check it")
        write(out, whole)
        silent = listed(dict.fromkeys(named(x.judge) for x in ballot.locks if x.waits)) if any(x.waits for x in ballot.locks) else ""
        return "\n".join([f"{out} holds ballot {n} with all {len(packed)} records. What is opened in it is readable to anyone.",
                          *[f"The vote that {silent} locked and that is not opened here can only be read with the judge's own key."] * bool(silent),
                          "The reader checks it with:",
                          f"  python3 -m vault vote check {out.name} --explorer https://blockstream.info/api" + "".join(f" --judge {re.sub('[^A-Za-z0-9._-]', '-', j['name'])}.pub" for j in ballot.judges),
                          "Each KEY.pub should come from that judge, not from you."])


def kept(found: Findings, records: list[Record | None], seen) -> None:
    """What the lines say that somebody kept: is each of their records in this copy, and what is it?"""
    for n, mark in pins(seen):
        r = records[n - 1] if 1 <= n <= len(records) else None
        if not r or r.mark != mark:
            found.changed.append((n, f"MISSING: the record {n} that your line names (--seen {n}:{mark[:8]}...) is not in this copy. If a judge got this line when it opened its vote, then that "
                                  "opening was left out here, or something else was put in its place. Do not use this result: ask the judge and whoever made the copy"))
        elif r.kind in ("lock", "opening"):
            found.notes.append(f"your line {n}:{mark[:8]}... fits: record {n} is {'the opening of a vote' if r.kind == 'opening' else 'a locked vote'} of {named(str(r.body.get('judge')))}")
        else:
            found.notes.append(f"your line {n}:{mark[:8]}... fits, and what stands up to record {n} is as it was. That record is no opening of a vote, and the line says nothing about later ones")


def compare(found: Findings, ballot: Ballot, thing: dict | None) -> None:
    if not thing:
        return
    if hash_of(thing) != hash_of(ballot.body["thing"]):
        found.changed.append((1, f"what you have is not what was judged: yours is {about(thing)}"))
    else:
        found.notes.append("what you have is exactly the thing that was judged")


# -- the reader's side of `give` -------------------------------------------------------------------------------------------------------------------------------

def check_file(path: str | Path, sealer, trusted=(), thing: dict | None = None, seen=None) -> tuple[str, Findings]:
    """`trusted`: public keys of judges, as the reader got them from those judges. The files' names are what the reader calls them."""
    mine = [trusted_key(k) for k in trusted]
    try:
        f = only(json.loads(read_some(path, MOST), object_pairs_hook=once), {"v", "ballot"})
        json.dumps(f, ensure_ascii=False).encode()              # half a character, which JSON can hold, is a ValueError
        if type(f["v"]) is not int or f["v"] != 1 or not isinstance(f["ballot"], list) or not 1 <= len(f["ballot"]) <= MOST_RECORDS:
            raise ValueError
        packed = [(read(only(x, {"record", "proof"})["record"].encode()), x["proof"].encode()) for x in f["ballot"]]
        if not re.fullmatch(r"ballot-[0-9]{1,9}", name := packed[0][0].chain):
            raise ValueError
    except (VaultError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return f"{one_line(path, 300)} cannot be read as a ballot.", Findings([(1, "this is not a ballot file as this tool writes it: it was changed or damaged")])
    with tempfile.TemporaryDirectory() as t:                    # laid out as in a vault, so that the same code looks at it
        write(Path(t) / "records.jsonl", b"".join(r.raw + b"\n" for r, _ in packed))
        for i, (_, proof) in enumerate(packed, 1):
            write(Path(t) / "proofs" / f"{i:06}", proof)
        chain = Chain(Path(t), name, sealer)
        records, found = chain.check(seen)
        ballot = study(records, found)
        kept(found, records, seen)
        if not ballot:
            return "This ballot is not readable.", found
        compare(found, ballot, thing)
        worth = weights(chain, records, ballot, found)
    if not found.changed:
        _, strange = whose(ballot, mine)
        if strange:
            found.open.append(f"nothing shows you that the votes of {listed(map(named, strange))} are theirs. Get each judge's public key from that judge and name it with --judge KEY.pub")
        for k in mine:
            if not any(k.key == j["key"] for j in ballot.judges):
                found.notes.append(f"the key in {quoted(k.file, 60)} belongs to no judge of this ballot")
        last = records[-1]
        found.notes.append(f"this file ends with record {last.n} of {last.ts}. Whoever gave it to you could have left out what came after"
                           + (". Where it shows no opening of a vote, ask that judge" if ballot.without_opening() else ""))
        if ballot.closed and not ballot.all_in():
            found.notes.append("if a judge who is shown here as not voting says that it did, compare the line that it was given when it locked its vote (--seen). Such a line is only "
                               "that judge's word, unless somebody else kept it too")
        found.notes.append("the organiser could have held other ballots about the same thing and shown you only this one, or have given somebody else a different one with this number")
        if sealer.kept is None:
            found.notes.append("nothing here shows that the organiser kept only one history: compare with a copy of the stamps that somebody else kept (--stamps FOLDER), or with a "
                               "line kept from the closing (--seen)")
    return tell(f"{name.replace('ballot-', 'Ballot ')},", ballot, found, worth, mine, "", seen), found
