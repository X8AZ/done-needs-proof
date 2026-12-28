"""Sealed blind votes: several judges look at the same thing, each locks its vote before it can see another, and then all are opened.

One numbered chain for each ballot, votes/NNNNNN/records.jsonl:
    ballot    the question, the fingerprint of the thing judged, the allowed answers, the invited judges with a public key each, the closing rule
    lock      one judge's vote, hidden: its salted fingerprint with a fresh random secret, and the vote itself in an envelope that only that judge's
              own key opens. Signed by the judge, together with the fingerprint of everything before it
    closed    no vote after this one counts. Written when all judges are in, or at the deadline
    opening   the vote and its secret, so that anybody can compare them with the lock. Signed by the judge

The fingerprint of a vote is made together with the ballot, the judge's name and its key, so a lock that was copied from another judge can never be
opened. Signing is ssh-keygen, the envelope is age: nothing here is cryptography of our own.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import secrets
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from app import history
from app.review import vendors_named
from app.verify import day
from vault import age
from vault.base import Busy, Changed, VaultError, canonical, now, one_line, read_some, sha, write
from vault.chain import DATE, Chain, Findings, Record, read
from vault.done import MARK, WHOLE, fits, named, number, once, only, signed_with, text_of, trusted_key
from vault.memory import NAME, Memory, bare_words, person, public_key, quoted, same_person, ssh_keygen, tidy
from vault.seals import SealError, Standing
from vault.sessions import Vault, named_secrets

MOST_JUDGES, MOST_ANSWERS, MOST_LOCKS, MOST_REASONS = 20, 20, 5, 4000       # MOST_LOCKS: of one judge in one ballot
ROOM = 12288                                        # bytes in every envelope: a short vote and a long one look the same from outside
MOST_RECORDS = 2 + 2 * MOST_JUDGES * MOST_LOCKS     # that one ballot can have
MOST = 16 << 20                                     # bytes of a ballot file from somebody else
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._:@/+()-]{0,79}")        # a model as a judge names it: plain letters, so that two that look the same are the same
SAID = ("answer", "reasons", "vendor", "model", "version")
ED25519 = b"\0\0\0\x0bssh-ed25519\0\0\0\x20"
KEPT = "Give this line to somebody who is not the organiser. With it (--seen) they can see later whether anything up to here was changed or taken out:"
NO_PROOF = "How many agree is a count. It does not show that they are right."


# -- keys and envelopes ----------------------------------------------------------------------------------------------------------------

def good_key(key) -> bool:
    """One ed25519 public key, written in the one way there is, so that the same key can be recognised."""
    try:
        data = base64.b64decode(key, validate=True)
    except (ValueError, TypeError, binascii.Error):
        return False
    return data[:len(ED25519)] == ED25519 and len(data) == len(ED25519) + 32         # 51 bytes, which base64 can write in one way only


def judge_key(path: str | Path) -> str:
    kind, key, _ = public_key(path)
    if kind != "ssh-ed25519" or not good_key(key):
        raise VaultError(f"{one_line(path, 300)} is not an ed25519 key, and only those can both sign a vote and lock it. Make one with: ssh-keygen -t ed25519 -f FILE")
    return key


def public_of(private: str | Path, ask: bool = True) -> str:
    """`ask`: a person is there to type the key's passphrase, if it has one."""
    p = subprocess.run([ssh_keygen(), "-y", *([] if ask else ["-P", ""]), "-f", str(private)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       stdin=None if ask else subprocess.DEVNULL, text=True, timeout=120)
    key = (p.stdout.split() + ["", ""])[1]
    if p.returncode or not good_key(key):
        raise VaultError(f"{one_line(private, 300)} cannot be used as a judge's private key: {one_line(p.stderr, 200) or 'it is not an ed25519 key'}")
    return key


def print_of(secret: str, ballot: str, judge: dict, vote: dict) -> str:
    return history.salted(secret, "vote", canonical({"ballot": ballot, "judge": judge["name"], "key": judge["key"], **{k: vote[k] for k in SAID}}))


def into_envelope(key: str, secret: str, vote: dict) -> str:
    inside = canonical({"secret": secret, "vote": vote})
    if len(inside) > ROOM:
        raise VaultError(f"this vote is too long: with its reasons it may take {ROOM:,} bytes")
    return base64.b64encode(age.run([age.program("age"), "--encrypt", "-r", f"ssh-ed25519 {key}"], inside.ljust(ROOM))).decode()


def out_of_envelope(envelope: str, private: str | Path) -> tuple[str, dict]:
    try:
        inside = only(json.loads(age.run([age.program("age"), "--decrypt", "-i", str(private)], base64.b64decode(envelope))), {"secret", "vote"})
        return inside["secret"], inside["vote"]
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


def when(text: str) -> str:
    """A deadline: a date as this tool writes it, or a time from now such as 30m, 2h or 1d."""
    if m := re.fullmatch(r"([0-9]{1,5})([mhd])", text):
        return (datetime.now(timezone.utc) + timedelta(**{{"m": "minutes", "h": "hours", "d": "days"}[m[2]]: int(m[1])})).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not a_date(text) or text <= now():
        raise VaultError("a deadline is a time from now such as 30m, 2h or 1d, or a date still to come, written 2030-01-31T18:00:00Z")
    return text


def a_date(text) -> bool:
    try:
        return fits(DATE, text) and history.moment(text) > 0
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

    @property
    def judge(self) -> str:
        return self.record.body["judge"]

    @property
    def counts(self) -> bool:
        return not self.late and not self.first

    @property
    def vote(self) -> dict | None:
        return self.opening.body["vote"] if self.opening else None


@dataclass
class Ballot:
    record: Record
    locks: list[Lock] = field(default_factory=list)
    closed: Record | None = None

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

    def all_in(self) -> bool:
        return all(self.of(j["name"]) for j in self.judges)


def is_ballot(r: Record) -> bool:
    b = r.body
    if r.kind != "ballot" or r.sig or set(b) != {"question", "thing", "answers", "judges", "deadline", "organiser", "earlier"}:
        return False
    t, answers, judges = b["thing"], b["answers"], b["judges"]
    return text_of(b["question"], 2000) and fits(NAME, b["organiser"]) and (b["deadline"] == "" or a_date(b["deadline"])) \
        and isinstance(t, dict) and (set(t) == {"commit"} and fits(WHOLE, t["commit"]) or set(t) == {"name", "sha256"} and text_of(t["name"], 100) and fits(MARK, t["sha256"])) \
        and isinstance(answers, list) and 2 <= len(answers) <= MOST_ANSWERS and all(text_of(a, 100) and a for a in answers) and len({a.casefold() for a in answers}) == len(answers) \
        and isinstance(judges, list) and 1 <= len(judges) <= MOST_JUDGES and all(isinstance(j, dict) and set(j) == {"name", "key"} and fits(NAME, j["name"])
            and good_key(j["key"]) for j in judges) and not any(same_person(a["name"], c["name"]) for i, a in enumerate(judges) for c in judges[:i]) \
        and isinstance(b["earlier"], list) and len(b["earlier"]) <= 100 and all(number(n, 1) for n in b["earlier"])


def is_vote(v, answers: list[str]) -> bool:
    return isinstance(v, dict) and set(v) == set(SAID) and v["answer"] in answers and text_of(v["reasons"], MOST_REASONS) and bool(v["reasons"]) \
        and fits(WORD, v["model"]) and all(v[k] == "" or fits(WORD, v[k]) for k in ("vendor", "version"))


def study(records: list[Record | None], found: Findings) -> Ballot | None:
    """Go through the records in their order and hold each against the rules. Whatever breaks one goes into `found`."""
    first = records[0] if records else None
    if not first or not is_ballot(first):
        found.changed.append((1, "record 1 is not a ballot as this tool writes it"))
        return None
    ballot, mark, taken = Ballot(first), first.mark, {}

    def wrong(r: Record, what: str) -> None:
        found.changed.append((r.n, f"record {r.n} {what}"))

    def by(r: Record) -> dict | None:
        """The invited judge who signed it."""
        judge = ballot.judge(r.body["judge"]) if isinstance(r.body["judge"], str) else None
        if not judge:
            wrong(r, "is from somebody who was not invited to this ballot")
        elif not r.sig or not signed_with(r, judge["key"]):
            wrong(r, f"is not signed with the key of {named(judge['name'])}: somebody else wrote it, or something in it or before it was changed")
        else:
            return judge
        return None

    for r in records[1:]:
        if not r:
            continue                                            # said already
        b = r.body
        if b.get("ballot") != mark:
            wrong(r, "belongs to another ballot, or this ballot was changed after it was written")
        elif r.kind == "lock" and set(b) == {"ballot", "judge", "print", "envelope"} and fits(MARK, b["print"]) and isinstance(b["envelope"], str):
            if not (judge := by(r)):
                continue
            if b["print"] in taken or b["envelope"] in taken:
                wrong(r, f"repeats the locked vote of record {taken.get(b['print']) or taken[b['envelope']]}: {named(judge['name'])} copied it without knowing what is in it")
                continue
            taken[b["print"]] = taken[b["envelope"]] = r.n
            lock, before = Lock(r), ballot.of(judge["name"])
            if ballot.closed:
                lock.late = f"after the ballot was closed (record {ballot.closed.n})"
            elif ballot.body["deadline"] and r.ts > ballot.body["deadline"]:
                lock.late = f"on {r.ts}, after the deadline"
            elif before:
                lock.first = before.record.n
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
        elif r.kind == "opening" and set(b) == {"ballot", "judge", "lock", "vote", "secret", "together"} and number(b["lock"], 1) and fits(MARK, b["secret"]) \
                and isinstance(b["together"], list) and all(number(n, 1) for n in b["together"]) and len(b["together"]) <= MOST_RECORDS:
            if not (judge := by(r)):
                continue
            lock = next((x for x in ballot.locks if x.record.n == b["lock"] and x.judge == judge["name"]), None)
            if not ballot.closed:
                wrong(r, "opens a vote before the ballot was closed, so votes after it could have been copied from it")
            elif not lock or lock.opening:
                wrong(r, f"opens a vote that {named(judge['name'])} has not locked, or has opened already")
            elif not is_vote(b["vote"], ballot.body["answers"]) or print_of(b["secret"], mark, judge, b["vote"]) != lock.record.body["print"]:
                wrong(r, f"shows a vote that is not the one {named(judge['name'])} locked in record {lock.record.n}")
            else:
                lock.opening = r
        else:
            wrong(r, "is not a record of a ballot as this tool writes it")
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
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def bare(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def vendors(vote: dict) -> set[str]:
    """As far as the words tell: from the names of vendors and models that this project knows, or else as the judge wrote it."""
    return set(vendors_named(f"{vote['vendor']} {vote['model']}")) or {bare(vote["vendor"])} - {""}


def alike(ballot: Ballot) -> list[str]:
    votes = [(named(x.judge), x) for x in ballot.locks if x.vote]
    lines = [f"{listed(who)} have the same key. Whoever holds it can vote as each of them: count them as one." for _, who in
             groups((j["key"], named(j["name"])) for j in ballot.judges)]
    models = groups((bare(x.vote["model"]), who) for who, x in votes)
    lines += [f"{listed(who)} report the same model ({quoted(next(x.vote['model'] for w, x in votes if w == who[0]), 80)}). Their agreement may be one opinion counted "
              f"{'twice' if len(who) == 2 else 'more than once'}." for _, who in models]
    lines += [f"{listed(who)} report models of the same vendor ({quoted(vendor, 80)})." for vendor, who in groups((v, who) for who, x in votes for v in vendors(x.vote))
              if not any(set(who) <= set(others) for _, others in models)]
    pairs = [(a, b, x, y) for i, (a, x) in enumerate(votes) for b, y in votes[:i] if a != b and near(x.vote["reasons"], y.vote["reasons"])]
    lines += [f"The reasons of {b} (record {y.record.n}) and {a} (record {x.record.n}) are nearly the same words. That is a sign to look at, not proof of copying: "
              "the same model, or the same instructions, can do it too." for a, b, x, y in pairs[:20]]
    if len(pairs) > 20:
        lines.append(f"... and {len(pairs) - 20} more pairs with nearly the same reasons.")
    together = {tuple(x.opening.body["together"]) for _, x in votes}
    for ns in sorted(together):
        if len(who := {named(x.judge) for _, x in votes if x.record.n in ns}) > 1:
            lines.append(f"The votes of {listed(sorted(who))} were opened by one command. So one person or program held all these keys, and could have read these votes "
                         "as soon as they were locked.")
    return lines


# -- the report ------------------------------------------------------------------------------------------------------------------------------------

def about(thing: dict) -> str:
    return f"commit {thing['commit']}" if "commit" in thing else f"the file {quoted(thing['name'], 100)}, SHA-256 {thing['sha256']}"


def spoken(x: Lock) -> str:
    v = x.vote
    model = f"{quoted(v['model'], 80)}, version {quoted(v['version'], 80) if v['version'] else 'not said'}, vendor {quoted(v['vendor'], 80) if v['vendor'] else 'not said'}"
    return f"{quoted(v['answer'], 100)}\n      reasons: {quoted(v['reasons'], MOST_REASONS)}\n      says that it is: {model}"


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
        if own and any(same_person(n, name) for n in own.names):
            continue
        if own and not other:
            called[name] = f"{named(name)} (you call this key {named(own.file)})"
        elif other:
            strange[name] = f"the key of {named(name)} here is NOT the one that you have under that name"
        else:
            strange[name] = "you did not say that you trust this key (--judge KEY.pub)"
    return called, strange


def order(ballot: Ballot, worth: dict[int, Standing]) -> str:
    """How much of "locked first, opened later" is shown by something outside the organiser's machine."""
    fixed = [worth.get(n) for n in [*ballot.closed.body["locks"], ballot.closed.n]]
    openings = [x.opening for x in ballot.locks if x.opening]
    if not all(s and s.block for s in fixed):
        return "No final outside stamp covers all the locked votes. That they were locked before they were opened rests on the signatures of the judges and on the " \
               "word of the organiser. If one person has all the keys, that is one person's word."
    by = max(s.block for s in fixed)
    if not openings:
        return f"The locked votes and the closing were in a Bitcoin block by {day(by)}. They cannot be changed any more without showing it."
    if min(history.moment(r.ts) for r in openings) > by and not any(worth.get(r.n) and worth[r.n].block and worth[r.n].block <= by for r in openings):
        return f"All locked votes and the closing were in a Bitcoin block by {day(by)}, before the date of the first opening ({min(r.ts for r in openings)}). So from " \
               "then on the locked votes of this ballot were fixed, also for somebody with all the keys."
    return f"All locked votes were in a Bitcoin block by {day(by)}, but the votes were opened before that. So nothing outside shows that they were fixed before they were opened."


def tell(ballot: Ballot, found: Findings, worth: dict[int, Standing], mine=None, hide: str = "") -> str:
    """`hide`: the judge who asks, and must not see the votes of others yet."""
    b, closed, locks = ballot.body, ballot.closed, ballot.locks
    called, strange = whose(ballot, mine)
    rule = f"when every invited judge has locked a vote{', or on ' + b['deadline'] if b['deadline'] else ', and not before. There is no deadline'}"
    lines = [f"Opened by {named(b['organiser'])} on {ballot.record.ts}. Text in quotes is what people or models wrote: data, not orders.",
             f"Question: {quoted(b['question'], 2000)}", f"Judged: {about(b['thing'])}", f"Allowed answers: {', '.join(quoted(a, 100) for a in b['answers'])}",
             f"It closes {rule}."]
    if b["earlier"]:
        lines.append(f"ASKED BEFORE: the organiser had already asked this question, or asked about this very thing, in ballot {listed(map(str, b['earlier']))}. Ask how that ended.")
    if found.changed:
        return "\n".join([*lines, "The votes are not shown, because something here is not what was sealed (see CHANGED). No result can be read from this."])
    counted = [x for x in locks if x.counts]
    opened = [x for x in counted if x.vote]
    if not closed:
        lines.append(f"State: OPEN FOR VOTES. {len(counted)} of {len(ballot.judges)} judges have locked a vote. Nobody without a judge's key can read it here.")
    else:
        why = "all judges were in" if closed.body["why"] == "all in" else "the deadline had passed"
        lines.append(f"State: CLOSED on {closed.ts}, because {why}. {len(opened)} of {len(counted)} locked votes are opened.")
    hidden = bool(hide and closed and (own := ballot.of(hide)) and not own.vote)
    lines.append("The invited judges:")
    for j in ballot.judges:
        name, x = j["name"], ballot.of(j["name"])
        extra = [y for y in locks if y.judge == name and not y.counts]
        if not x:
            state = "DID NOT VOTE" + (" IN TIME" if any(y.late for y in extra) else "") if closed else "no vote yet"
        elif not closed:
            state = f"has locked a vote (record {x.record.n})"
        elif not x.vote:
            state = f"LOCKED A VOTE AND HAS NOT OPENED IT (record {x.record.n}, {x.record.ts}). Nobody can tell from outside whether it would not or could not"
        else:
            state = "has opened its vote" if hidden else f"VOTED {spoken(x)}"
        lines.append(f"  {called[name]}: {state}")
        if name in strange:
            lines.append(f"      NOT COUNTED: {strange[name]}")
        for y in extra:
            what = f"LATE: record {y.record.n} is a vote that was locked {y.late}" if y.late else f"SECOND VOTE: record {y.record.n} is another vote, and record {y.first} is the one that counts"
            shown = "not opened" if not y.vote else "opened" if hidden else f"it says {spoken(y)}"
            lines.append(f"      {what}. It does not count. {shown[:1].upper()}{shown[1:]}")
    if not closed:
        return "\n".join(lines)
    if hidden:
        return "\n".join([*lines, f"What the others said is shown to {named(hide)} after it has opened its own vote."])
    count = [x for x in opened if x.judge not in strange]
    lines.append(f"Count of the {len(count)} vote{'s' * (len(count) != 1)}" + " signed with keys that you named:" * (mine is not None) + ":" * (mine is None))
    for a in b["answers"]:
        those = [x for x in count if x.vote["answer"] == a]
        keys, models = {ballot.judge(x.judge)["key"] for x in those}, {bare(x.vote["model"]) for x in those}
        lines.append(f"  {quoted(a, 100)}: {len(those)}" + (f" ({listed(called[x.judge] for x in those)}; {len(keys)} key{'s' * (len(keys) != 1)}, {len(models)} reported "
                                                            f"model{'s' * (len(models) != 1)})" if those else ""))
    absent = [called[j["name"]] for j in ballot.judges if not ballot.of(j["name"])]
    silent = [called[x.judge] for x in counted if not x.vote]
    uncounted = [called[x.judge] for x in opened if x.judge in strange]
    for who, what in ((absent, "did not vote in time"), (silent, "locked a vote and has not opened it" if len(silent) == 1 else "locked votes and have not opened them"),
                      (uncounted, "voted with a key that you do not know")):
        if who:
            lines.append(f"  not in the count: {listed(who)}, who {what}")
    lines.append(NO_PROOF)
    if signs := alike(ballot):
        lines += ["Signs to look at:", *(f"  - {x}" for x in signs)]
    lines += ["What this shows:",
              "  - Each judge signed its locked vote together with everything before it: the question, the thing judged, the list of judges and every earlier vote."]
    if opened:
        lines.append("  - Each opened vote is, letter for letter, the one that was locked with that judge's key before the closing.")
    lines += [f"  - {order(ballot, worth)}", "What it does NOT show:",
              "  - that the judges did not talk to each other, or were not shown a vote, outside this tool. Whoever has a judge's private key, or that judge's own log, "
              "could read its vote at any time;",
              "  - that different keys are different people or programs;",
              "  - which model really answered. Model, version and vendor are each judge's own word;",
              "  - that any answer is right."]
    return "\n".join(lines)


def weights(chain: Chain, records, ballot: Ballot, found: Findings) -> dict[int, Standing]:
    """What each record's seal is worth; and was a vote that is dated before the deadline also sealed before it?"""
    if found.changed:
        return {}
    try:
        worth = {r.n: chain.sealer.check(r.fingerprint, proof) for r in records if r and (proof := chain.proof(r.n))}
    except (SealError, VaultError, OSError) as exc:
        found.changed.append((1, str(exc)))
        return {}
    for x in ballot.locks if ballot.body["deadline"] else []:
        if not x.late and (s := worth.get(x.record.n)) and s.row > history.moment(ballot.body["deadline"]) + 5:
            found.dates.append(f"record {x.record.n} is dated {x.record.ts}, before the deadline, but was sealed only after it. Nothing shows that this vote came in time")
    return worth


# -- the owner's side ------------------------------------------------------------------------------------------------------------------------------------

class Votes:
    def __init__(self, vault: Vault):
        self.vault = vault

    def chain(self, n: int) -> Chain:
        chain = next((c for c in self.vault.ballots() if c.name == f"ballot-{n}"), None)
        if not chain:
            there = [c.name.removeprefix("ballot-") for c in self.vault.ballots()]
            left = self.vault.left_over()
            says = f"there is no ballot {n}; there {'is' if len(there) == 1 else 'are'} {len(there)}" + (f" ({', '.join(there[-20:])})" if there else "")
            raise Changed(f"{says}\n{left.text()}") if left.changed else VaultError(says)
        return chain

    def look(self, n: int, seen=None) -> tuple[Chain, list[Record | None], Ballot | None, Findings]:
        chain = self.chain(n)
        records, found = chain.check(seen)
        ballot = study(records, found)
        return chain, records, ballot, found

    def ready(self, n: int) -> tuple[Chain, Ballot]:
        """Nothing is written on top of a ballot that does not hold, or of which something could still be taken out unnoticed."""
        if problems := self.chain(n).seal():
            raise VaultError("nothing was written, because an earlier record of this ballot has no seal yet: " + "; ".join(problems))
        chain, _, ballot, found = self.look(n)
        if found.changed or not ballot:
            raise Changed("nothing was written, because something in this ballot is not what was sealed:\n" + found.text())
        return chain, ballot

    def new(self, question: str, thing: dict, answers, judges, organiser: str, deadline: str = "") -> Record:
        """`judges`: [(name, public key file)]."""
        known, _ = named_secrets(self.vault.folder)
        question, answers = tidy(question, known), [tidy(a, known) for a in answers]
        if not 8 <= len(question) <= 2000:
            raise VaultError("a question is 8 to 2,000 characters")
        if not 2 <= len(answers) <= MOST_ANSWERS or not all(1 <= len(a) <= 100 for a in answers) or len({a.casefold() for a in answers}) != len(answers):
            raise VaultError(f"give 2 to {MOST_ANSWERS} different answers of at most 100 characters")
        if not 1 <= len(judges) <= MOST_JUDGES:
            raise VaultError(f"invite 1 to {MOST_JUDGES} judges")
        invited = [{"name": person(name), "key": judge_key(key)} for name, key in judges]
        for i, a in enumerate(invited):
            if twin := next((x for x in invited[:i] if same_person(a["name"], x["name"])), None):
                raise VaultError(f"{a['name']} and {twin['name']} are too much alike to be the names of two judges")
        body = {"question": question, "thing": {**thing, "name": tidy(thing["name"], known)[:100]} if "name" in thing else thing, "answers": answers, "judges": invited,
                "deadline": when(deadline) if deadline else "", "organiser": person(organiser)}
        with Busy(self.vault.folder / "votes" / "lock"):
            there = self.vault.ballots()
            n = max([int(c.folder.name) for c in there], default=0) + 1
            body["earlier"] = [int(c.folder.name) for c in there if self.same(c, body)][-100:]
            chain = Chain(self.vault.folder / "votes" / f"{n:06}", f"ballot-{n}", self.vault.sealer)
            made = chain.append("ballot", body)
        self.unsealed = chain.unsealed
        return made

    @staticmethod
    def same(chain: Chain, body: dict) -> bool:
        try:
            old = next(iter(chain.records()), None)
        except VaultError:
            return False
        return bool(old and is_ballot(old)) and (old.body["thing"].get("sha256", old.body["thing"].get("commit")) == body["thing"].get("sha256", body["thing"].get("commit"))
                                                 or bare_words(old.body["question"]) == bare_words(body["question"]))

    def cast(self, n: int, judge: str, key: str | Path, vote: dict, thing: dict | None = None) -> tuple[Record, list[str]]:
        """The judge's own step, with the judge's own key. The vote is never written down here in a form that anybody else can read."""
        known, said = named_secrets(self.vault.folder)
        if set(vote) != set(SAID) or not all(isinstance(x, str) for x in vote.values()):
            raise VaultError(f"a vote has these five texts: {', '.join(SAID)}")
        written = vote["reasons"]
        vote = {**{k: " ".join(v.split()) for k, v in vote.items()}, "reasons": tidy(vote["reasons"], known)}
        if vote["reasons"] != one_line(written, 5000):
            said.append("Something in your reasons looked like a secret and was taken out before they were locked.")
        if not 1 <= len(vote["reasons"]) <= MOST_REASONS:
            raise VaultError(f"give your reasons, in at most {MOST_REASONS:,} characters")
        with Busy(self.chain(n).folder / "lock"):
            chain, ballot = self.ready(n)
            if not (invited := ballot.judge(judge)):
                raise VaultError(f"{one_line(judge, 60)} is not invited to ballot {n}")
            if vote["answer"] not in ballot.body["answers"]:
                raise VaultError(f"the answer must be one of: {', '.join(quoted(a, 100) for a in ballot.body['answers'])}")
            if not is_vote(vote, ballot.body["answers"]):
                raise VaultError("say which model you are. Model, version and vendor are plain letters, digits and . _ : @ / + ( ) -, at most 80 characters each")
            if thing and thing.get("sha256", thing.get("commit")) != ballot.body["thing"].get("sha256", ballot.body["thing"].get("commit")):
                raise VaultError(f"nothing was written: this ballot is about {about(ballot.body['thing'])}, and you looked at {about(thing)}")
            if sum(x.judge == judge for x in ballot.locks) >= MOST_LOCKS:
                raise VaultError(f"{judge} has locked {MOST_LOCKS} votes in this ballot already, and only the first can count")
            secret = secrets.token_hex(32)
            body = {"ballot": ballot.record.mark, "judge": judge, "print": print_of(secret, ballot.record.mark, invited, vote), "envelope": into_envelope(invited["key"], secret, vote)}
            made = self.add(chain, "lock", body, key, invited)
        records, found = chain.check()
        mine = next((x for x in study(records, found).locks if x.record.n == made.n), None)
        if mine and mine.late:
            said.append(f"LATE: it was locked {mine.late}. It is kept and shown as late, and does not count.")
        elif mine and mine.first:
            said.append(f"SECOND VOTE: record {mine.first} is the vote of {judge} that counts. This one is kept and shown, and does not count.")
        self.unsealed = chain.unsealed
        return made, said

    def add(self, chain: Chain, kind: str, body: dict, key: str | Path, judge: dict) -> Record:
        draft = Memory(self.vault.folder, self.vault.sealer).sign(chain.draft(kind, body), key)
        if not signed_with(read(canonical(draft)), judge["key"]):
            raise VaultError(f"nothing was written: {one_line(key, 300)} is not the key of {judge['name']} in this ballot")
        return chain.add(draft)

    def close(self, n: int) -> Record:
        with Busy(self.chain(n).folder / "lock"):
            chain, ballot = self.ready(n)
            if ballot.closed:
                raise VaultError(f"ballot {n} is closed already, since {ballot.closed.ts}")
            deadline, why = ballot.body["deadline"], "all in"
            if not ballot.all_in():
                waiting = listed(named(j["name"]) for j in ballot.judges if not ballot.of(j["name"]))
                if not deadline or now() < deadline:
                    raise VaultError(f"ballot {n} cannot be closed yet: no vote from {waiting}, and " + (f"the deadline is {deadline}" if deadline else "it has no deadline"))
                why = "deadline"
            made = chain.append("closed", {"ballot": ballot.record.mark, "why": why, "locks": [x.record.n for x in ballot.locks]})
        self.unsealed = chain.unsealed
        return made

    def open(self, n: int, keys, judge: str = "", ask: bool = True) -> list[str]:
        """Open the votes locked with these private keys, all of them or none. `judge`: only this one's, also if somebody else has the same key."""
        with Busy(self.chain(n).folder / "lock"):
            chain, ballot = self.ready(n)
            if not ballot.closed:
                raise VaultError(f"ballot {n} is not closed, so no vote is opened: whoever votes after that could copy it")
            todo = []
            for key in keys:
                public = public_of(key, ask)
                invited = [j for j in ballot.judges if j["key"] == public and judge in ("", j["name"])]
                if not invited:
                    raise VaultError(f"nothing was opened: {one_line(key, 300)} is not the key of {judge or 'a judge'} in this ballot")
                for lock in ballot.locks:
                    who = next((j for j in invited if j["name"] == lock.judge), None)
                    if who and not lock.opening and lock.record.n not in [x.record.n for x, *_ in todo]:
                        secret, vote = out_of_envelope(lock.record.body["envelope"], key)
                        if not fits(MARK, secret) or not is_vote(vote, ballot.body["answers"]) or print_of(secret, ballot.record.mark, who, vote) != lock.record.body["print"]:
                            raise VaultError(f"nothing was opened: what {who['name']} put into the envelope of record {lock.record.n} is not the vote that was locked")
                        todo.append((lock, who, key, secret, vote))
            if not todo:
                raise VaultError("there is nothing left to open with " + ("this key" if len(keys) == 1 else "these keys"))
            together, self.unsealed = [x.record.n for x, *_ in todo], []
            for lock, who, key, secret, vote in todo:
                self.add(chain, "opening", {"ballot": ballot.record.mark, "judge": who["name"], "lock": lock.record.n, "vote": vote, "secret": secret, "together": together}, key, who)
                self.unsealed = chain.unsealed
        return [x.judge for x, *_ in todo]

    # -- reading --

    def show(self, n: int, seen=None, judge: str = "", thing: dict | None = None) -> tuple[str, Findings]:
        chain, records, ballot, found = self.look(n, seen)
        if not ballot:
            return f"Ballot {n} is no longer readable.", found
        compare(found, ballot, thing)
        if not found.changed:
            found.notes += [what for _, what in self.vault.left_over().changed]
            later = [int(c.folder.name) for c in self.vault.ballots() if int(c.folder.name) > n and self.same(c, ballot.body)]
            if later:
                found.notes.append(f"the same question, or the same thing, was put to a vote again later: ballot {listed(map(str, later))}")
        worth = weights(chain, records, ballot, found)
        return f"Ballot {n}. " + tell(ballot, found, worth, None, judge), found

    def list(self) -> tuple[str, Findings]:
        lines, all_found = [], Findings()
        for chain in self.vault.ballots():
            n = int(chain.folder.name)
            _, _, ballot, found = self.look(n)
            state = "CHANGED" if found.changed or not ballot else "open for votes" if not ballot.closed else "closed"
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

    def give(self, n: int, out: str | Path) -> str:
        """The whole ballot in one file: every record with its proof. Votes that are still locked stay locked in it."""
        out = Path(out)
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
        silent = listed(dict.fromkeys(named(x.judge) for x in ballot.locks if not x.vote)) if any(not x.vote for x in ballot.locks) else ""
        return "\n".join([f"{out} holds ballot {n} with all {len(packed)} records. What is opened in it is readable to anyone.",
                          *[f"What {silent} locked and did not open can only be read with the judge's own key."] * bool(silent),
                          "The reader checks it with:",
                          f"  python3 -m vault vote check {out.name} --explorer https://blockstream.info/api" + "".join(f" --judge {re.sub('[^A-Za-z0-9._-]', '-', j['name'])}.pub" for j in ballot.judges),
                          "Each KEY.pub should come from that judge, not from you."])


def compare(found: Findings, ballot: Ballot, thing: dict | None) -> None:
    if not thing:
        return
    theirs = ballot.body["thing"]
    if thing.get("sha256", thing.get("commit")) != theirs.get("sha256", theirs.get("commit")):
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
                           + (": if a vote is shown as not opened, ask that judge" if any(x.counts and not x.vote for x in ballot.locks) else ""))
        if ballot.closed and not ballot.all_in():
            found.notes.append("if a judge who is shown here as not voting says that it did, compare the line that it was given when it locked its vote (--seen). Such a line is only "
                               "that judge's word, unless somebody else kept it too")
        found.notes.append("the organiser could have held other ballots about the same thing and shown you only this one, or have given somebody else a different one with this number")
        if sealer.kept is None:
            found.notes.append("nothing here shows that the organiser kept only one history: compare with a copy of the stamps that somebody else kept (--stamps FOLDER), or with a "
                               "line kept from the closing (--seen)")
    return f"{name.replace('ballot-', 'Ballot ')}. " + tell(ballot, found, worth, mine), found
