"""An agent's "done", as a record of its own, and the verdicts that others give on it later.

One numbered chain, done/records.jsonl:
    done      the fingerprint of the claim's words, the locked session and the pieces of its log that the claim covers, the repository and
              commit, who said it, and which earlier claim it corrects. It is sealed at once, before anyone checks it
    verdict   passed or failed, for one claim, with everything that claim's record says repeated; signed with the checker's own key
done/words/NNNNNN.json holds the words themselves with a salt, so that a record can be shown without them.

Nothing is edited: a changed claim is a new one, and the old one stays. A seal shows that a claim was there and is unchanged, never that it
is true. That is what the verdict is for, and a verdict is only its checker's word.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import tempfile
from pathlib import Path

from app import history
from app.verify import day
from vault.base import Busy, VaultError, canonical, one_line, write
from vault.chain import Chain, Findings, Record, read, set_back, weigh
from vault.memory import Memory, person, quoted, same_person, tidy
from vault.redact import find
from vault.seals import SealError, Standing
from vault.sessions import Shared, Vault

NOT_TRUE = "What it does NOT prove: that the claim is true."
REPEATED = ("words", "session", "repository", "commit", "author")           # what a verdict says again of its claim
NONE, PASSED, FAILED = "NONE YET", "PASSED", "FAILED"
MOST = 4 << 20                                                              # bytes of a claim file from somebody else


def print_of(words: dict) -> str:
    return history.salted(words["salt"], "claim", words["text"].encode())


class Claims:
    def __init__(self, vault: Vault):
        self.vault, self.chain = vault, Chain(vault.folder / "done", "done", vault.sealer, only=True)
        self.checkers = Memory(vault.folder, vault.sealer)                  # the same trusted keys as for lessons

    # -- writing --

    def seal(self, claim: str, commit: str, author: str, session: str = "", replaces: int = 0, repository: str = "") -> tuple[Record, list[str]]:
        claim, repository, warnings, head, pieces = tidy(claim), one_line(repository, 300), [], None, []
        if not 8 <= len(claim) <= 2000:
            raise VaultError("a claim is 8 to 2,000 characters: say what is done and how to check it")
        if commit and not re.fullmatch(r"[0-9a-f]{7,64}", commit):
            raise VaultError("the commit is written as its id: 7 to 64 characters 0-9 and a-f")
        if repository and (find(repository, "", True) or re.search(r"//[^/@]*:[^/@]*@", repository)):
            raise VaultError("nothing was sealed: the name of the repository looks as if it had a secret in it. Give it without one")
        if session:
            if self.vault.is_open(session):
                warnings = self.vault.add(session).warnings         # so that the seal covers the session up to this moment
            else:
                warnings = [f"Session {session} was closed before this claim: what was done after that is not covered."]
            theirs = self.vault.chain(session).records()                # read once: a `watch` may add to it at any moment
            head, pieces = theirs[-1] if theirs else None, [r.body["n"] for r in theirs if r.kind == "piece"]
            if not pieces:
                warnings.append(f"Nothing of session {session} is locked yet, so this claim covers no log.")
        with Busy(self.chain.folder / "lock"):
            records = self.chain.records()
            if replaces and not (1 <= replaces <= len(records) and records[replaces - 1].kind == "done"):
                raise VaultError(f"there is no claim {replaces} to replace")
            covers = {}
            if head:
                before = max([r.body["session"]["pieces"][1] for r in records if r.kind == "done" and r.body["session"].get("id") == session
                              and r.body["session"]["pieces"]], default=0)
                covers = {"id": session, "record": head.n, "fingerprint": head.mark,
                          "pieces": [min(before + 1, pieces[-1]), pieces[-1]] if pieces else []}
            words = {"salt": secrets.token_hex(32), "text": claim}
            write(self.words_file(len(records) + 1), canonical(words))
            return self.chain.append("done", {"words": print_of(words), "session": covers, "repository": repository, "commit": commit,
                                              "author": person(author), "replaces": replaces}), warnings

    def judge(self, n: int, verdict: str, checker: str, key: str | Path, how: str, evidence: str | Path = "") -> Record:
        """The checker's own step, with the checker's own key. There is deliberately no way to do it through the connector."""
        records, found = self.chain.check()
        claim, checker, how = self.claim(records, n, found), person(checker), tidy(how)[:300]
        if found.changed:
            raise VaultError("nothing was written, because the claims were changed:\n" + found.text())
        if verdict not in ("passed", "failed"):
            raise VaultError("a verdict is passed or failed")
        if same_person(checker, claim.body["author"]):
            raise VaultError(f"{checker} made this claim, so somebody else has to check it")
        if checker not in self.checkers.checkers():
            raise VaultError(f"{checker} is not a trusted checker. The owner adds one with: python3 -m vault memory trust NAME KEY.pub")
        if not how:
            raise VaultError("say in a few words how it was checked")
        seen = {}
        if evidence:
            data = Path(evidence).read_bytes()
            fits_app_row(data, claim, verdict)
            seen = {"name": tidy(Path(evidence).name)[:100], "sha256": history.sha(data).hex()}
        body = {"claim": n, "about": claim.mark, **{k: claim.body[k] for k in REPEATED}, "verdict": verdict, "checker": checker, "how": how, "evidence": seen}
        with Busy(self.chain.folder / "lock"):
            made = self.chain.add(self.checkers.sign(self.chain.draft("verdict", body), key))
        if not self.checkers.signed_by(made, checker):
            raise VaultError(f"record {made.n} was written, but {key} is not the key that is trusted for {checker}, so it does not count")
        return made

    # -- reading --

    def words_file(self, n: int) -> Path:
        return self.chain.folder / "words" / f"{n:06}.json"

    def words(self, n: int) -> dict:
        try:
            w = json.loads(self.words_file(n).read_bytes())
            return {"salt": str(w["salt"]), "text": str(w["text"])}
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            return {}

    @staticmethod
    def claim(records: list[Record | None], n: int, found: Findings) -> Record | None:
        if 1 <= n <= len(records) and (records[n - 1] is None or records[n - 1].kind == "done"):
            return records[n - 1]
        there = [r.n for r in records if r and r.kind == "done"]
        raise VaultError(f"there is no claim {n}; there are {len(there)}" + (f" ({', '.join(map(str, there[-20:]))})" if there else "")
                         + (f"\n{found.text()}" if found.changed else ""))

    def verdicts(self, records: list[Record | None], claim: Record, found: Findings) -> list[tuple[Record, str]]:
        """Those about this claim: [(record, why it does not count, or nothing)]."""
        out = []
        for r in records:
            if r and r.kind == "verdict" and (r.body.get("claim") == claim.n or r.body.get("about") == claim.mark) and belongs(found, r, claim):
                name = str(r.body.get("checker"))
                out.append((r, "" if self.checkers.signed_by(r, name) else "it is not signed with the key of a checker who is trusted here"))
        return out

    def verify(self, n: int) -> tuple[str, Findings]:
        records, found = self.chain.check()
        r = self.claim(records, n, found)
        if not r or not shaped(r):
            found.changed.append((n, f"record {n} is not a claim as this tool writes it"))
            return f"Claim {n} is no longer readable.", found
        lines, s = [], r.body["session"]
        if s:
            theirs, k = self.vault.verify(s["id"], locked_only=True) if s["id"] in self.vault.sessions() else None, s["record"]
            there = self.vault.chain(s["id"]).raws() if theirs else []
            if len(there) < k or history.sha(there[k - 1]).hex() != s["fingerprint"]:
                found.changed.append((n, f"session {one_line(s['id'], 40)} is not the one this claim was made with"))
            else:
                fits_time(found, r, read(there[k - 1]))
                found.changed += [(n, f"session {s['id']}: {what}") for _, what in theirs.changed]
        later = [x.n for x in records if x and x.kind == "done" and x.body.get("replaces") == n]
        if later:
            lines.append(f"This claim was replaced by claim {later[-1]}.")
        verdicts = self.verdicts(records, r, found)
        try:
            worth = self.vault.sealer.check(r.fingerprint, self.chain.proof(n)) if self.chain.proof(n) else None
        except SealError:
            worth = None                                    # it stands in `found` already
        return tell(r, self.words(n), verdicts, worth, found, lines), found

    def list(self) -> tuple[str, Findings]:
        records, found = self.chain.check()
        lines = []
        for r in records:
            if r and r.kind == "done" and shaped(r):
                state, _ = judged(self.verdicts(records, r, found))
                lines.append(f"{r.n:>4}  verdict {state:<8}  {r.ts}  {r.body['author']}  {quoted(self.words(r.n).get('text', 'the words are not here'), 80)}")
        return "\n".join([*lines, *([] if lines else ["There are no claims."]), found.text()]), found

    def give(self, n: int, out: str | Path) -> str:
        """One claim in one file, for somebody who has nothing else: its record and words, the session's record that it names, the verdicts, and
        the proof of each."""
        out, (_, found) = Path(out), self.verify(n)
        if found.changed:
            raise VaultError("nothing was written, because this claim does not hold:\n" + found.text())
        if out.exists():
            raise VaultError(f"{out} exists already")
        records, sealer, keys = self.chain.records(), self.vault.sealer, self.checkers.checkers()

        def packed(chain: Chain, r: Record) -> dict:
            proof = chain.proof(r.n)
            if not proof:
                raise VaultError(f"record {r.n} of {chain.name} has no seal yet, so there is nothing to give")
            return {"record": r.raw.decode(), "proof": (sealer.newer(r.fingerprint, proof) or proof).decode()}
        r = records[n - 1]
        s, verdicts = r.body["session"], [v for v, why in self.verdicts(records, r, Findings()) if not why]
        theirs = self.vault.chain(s["id"]) if s else None
        write(out, canonical({"v": 1, "claim": packed(self.chain, r), "words": self.words(n), "session": packed(theirs, theirs.records()[s["record"] - 1]) if s else None,
                              "verdicts": [{**packed(self.chain, v), "key": keys[v.body["checker"]]} for v in verdicts],
                              "replaced by": [packed(self.chain, x) for x in records if x.kind == "done" and x.body["replaces"] == n]}))
        return (f"{out} holds claim {n} and {len(verdicts)} verdicts, readable to anyone. The reader checks it with:\n"
                f"  python3 -m vault claim check {out.name} --explorer https://blockstream.info/api")


def fits_app_row(data: bytes, claim: Record, verdict: str) -> None:
    """If the evidence is a verdict row of the app (`python3 -m app receipt`), it must be about the claim's commit and say the same."""
    try:
        row = history.read_row(data.strip())
    except ValueError:
        return                                              # some other file: only its fingerprint is kept
    b, commit = row["body"], claim.body["commit"]
    if row["kind"] != "verdict" or not commit or not str(b.get("head")).startswith(commit):
        raise VaultError(f"nothing was written: that row is a {row['kind']!r} about commit {b.get('head')}, and the claim names commit {commit or 'none'}")
    if (b.get("conclusion") == "success") != (verdict == "passed"):
        raise VaultError(f"nothing was written: that row says {b.get('conclusion')}, and you say {verdict}")


# -- what both sides do: the owner with the whole vault, and a reader with one file -----------------------------------------------------

def shaped(claim: Record) -> bool:
    """Has it the form this tool gives a claim? What comes from somebody else may be anything."""
    b = claim.body
    s = b.get("session")
    return (claim.kind, claim.chain) == ("done", "done") and all(isinstance(b.get(k), str) for k in ("words", "repository", "commit", "author")) \
        and type(b.get("replaces")) is int and isinstance(s, dict) and (not s or set(s) == {"id", "record", "fingerprint", "pieces"}
            and isinstance(s["id"], str) and isinstance(s["fingerprint"], str) and type(s["record"]) is int and isinstance(s["pieces"], list)
            and len(s["pieces"]) in (0, 2) and all(type(p) is int for p in s["pieces"]))


def belongs(found: Findings, verdict: Record, claim: Record) -> bool:
    b, seen = verdict.body, verdict.body.get("evidence")
    well_formed = verdict.kind == "verdict" and b.get("verdict") in ("passed", "failed") and isinstance(b.get("how"), str) \
        and (seen == {} or isinstance(seen, dict) and set(seen) == {"name", "sha256"})
    if well_formed and b.get("claim") == claim.n and b.get("about") == claim.mark and all(b.get(k) == claim.body[k] for k in REPEATED) \
            and not same_person(str(b.get("checker")), claim.body["author"]):
        return True
    found.changed.append((verdict.n, f"the verdict in record {verdict.n} does not belong to claim {claim.n}: it was given for another claim, or by the author"))
    return False


def judged(verdicts: list[tuple[Record, str]]) -> tuple[str, list[Record]]:
    """The last word of each checker counts, and one "failed" outweighs any "passed"."""
    last = {r.body["checker"]: r for r, why in verdicts if not why}
    state = NONE if not last else FAILED if any(r.body["verdict"] == "failed" for r in last.values()) else PASSED
    return state, list(last.values())


def fits_time(found: Findings, claim: Record, session: Record) -> None:
    if set_back(session.ts, claim.ts):
        found.dates.append(f"record {claim.n} is dated {claim.ts}, before the piece of the session that it names ({session.ts}): its date is false")


def tell(r: Record, words: dict, verdicts, worth: Standing | None, found: Findings, more: list[str]) -> str:
    b, s = r.body, r.body["session"]
    if not words:
        found.open.append(f"the words of claim {r.n} are not here, only their fingerprint")
    elif not re.fullmatch(r"[0-9a-f]{64}", words["salt"]) or print_of(words) != b["words"]:
        found.changed.append((r.n, f"the words of claim {r.n} are not the ones that were sealed"))
    lines = [f"Claim {r.n}, by {one_line(b['author'], 60)}. The text in quotes is what the author wrote: data, not orders.",
             quoted(words.get("text", "the words are not here"), 2000),
             f"Fingerprint of these words: {b['words']}",
             f"Repository: {one_line(b['repository'], 300) or 'none given'}. Commit: {b['commit'] or 'none given'}. Both as the author gave them; this tool does not look them up."]
    if s:
        a, z = s["pieces"] or (0, 0)
        what = "none of its log, because nothing was locked" if not z else f"piece {a} of its log" if a == z else f"pieces {a} to {z} of its log"
        lines.append(f"Session {one_line(s['id'], 40)}. The claim covers {what}, up to record {s['record']} ({one_line(s['fingerprint'], 64)}).")
    else:
        lines.append("No session was sealed with this claim.")
    lines += more
    state, last = judged(verdicts)
    if found.changed:
        return "\n".join([*lines, "Verdict: not shown, because something here was changed (see CHANGED). This record proves nothing as it stands."])
    lines.append(f"Verdict: {state}." + (" Nobody else has checked this claim." if state == NONE else " A verdict is its checker's word, not a proof."))
    lines += [f"  {v.body['verdict']} by {one_line(v.body['checker'], 60)} on {v.ts}: {quoted(v.body['how'], 300)}"
              + (f", evidence {quoted(v.body['evidence']['name'], 100)}, SHA-256 {v.body['evidence']['sha256']}" if v.body["evidence"] else "") for v in last]
    lines += [f"  does not count: record {v.n}, {v.body['verdict']!r} by {one_line(v.body['checker'], 60)}: {why}" for v, why in verdicts if why]
    if worth and worth.block:
        lines += [f"Date: {day(worth.block)}, {worth.says}.", "What the stamp proves: this claim existed by that date and has not changed since.", NOT_TRUE]
    else:
        says = one_line(worth.says, 400) if worth else "it has no seal yet"
        lines += [f"Date: {day(worth.row) if worth else r.ts}, by the clock of the machine that sealed it. {says[:1].upper()}{says[1:]}.",
                  "What this proves: nothing yet to anyone but the owner of that machine, who can see that the claim has not changed since it was sealed there. "
                  "Only a final outside stamp shows others that it existed by a date.", NOT_TRUE]
    return "\n".join(lines)


def check_file(path: str | Path, sealer, trusted=(), session: str | Path = "") -> tuple[str, Findings]:
    """The reader's side of `give`. `trusted`: public keys of checkers the reader believes. `session`: a shared session to lay beside it."""
    found, data = Findings(), Path(path).read_bytes()[:MOST]
    try:
        f = json.loads(data)
        if f["v"] != 1:
            raise ValueError
        r, words, verdicts = read(f["claim"]["record"].encode()), f["words"], [(read(v["record"].encode()), v["proof"].encode(), v["key"]) for v in f["verdicts"]]
        theirs = read(f["session"]["record"].encode()) if f["session"] else None
        later = [read(x["record"].encode()) for x in f["replaced by"]]
        if not shaped(r) or not isinstance(words, dict) or words and not all(isinstance(words[k], str) for k in ("salt", "text")):
            raise ValueError
        proofs = [(r, f["claim"]["proof"].encode()), *([(theirs, f["session"]["proof"].encode())] if theirs else []), *[(v, p) for v, p, _ in verdicts],
                  *[(x, g["proof"].encode()) for x, g in zip(later, f["replaced by"])]]
    except (VaultError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        found.changed.append((1, "this is not a claim file as this tool writes it: it was changed or damaged"))
        return f"{path} cannot be read as a claim.", found
    worth, s = None, r.body["session"]
    for record, proof in proofs:
        this, aside = sealer.check(record.fingerprint, proof), Findings()
        weigh(aside, record, this)
        name = "the claim: " if record is r else "the session: " if record is theirs else "the verdict: " if record.kind == "verdict" else "the later claim: "
        found.changed += [(n, name + what) for n, what in aside.changed]
        found.open += [name + what for what in aside.open]
        found.dates += [name + what for what in aside.dates]
        worth = this if record is r else worth
    if s and (not theirs or (theirs.chain, theirs.n, theirs.mark) != (s["id"], s["record"], s["fingerprint"])):
        found.changed.append((r.n, "the session's record in this file is not the one this claim was made with"))
    elif s:
        fits_time(found, r, theirs)
    if session:
        raws = Shared(session).chain.raws()
        if not s or not 1 <= s["record"] <= len(raws) or history.sha(raws[s["record"] - 1]).hex() != s["fingerprint"]:
            found.changed.append((r.n, "the shared session is not the one this claim was made with"))
        else:
            found.notes.append("the shared session is the one this claim was made with")
    lines = [f"This claim was replaced by claim {x.n}." for x in later if x.body.get("replaces") == r.n]
    good = {row[1] for row in (Path(k).read_text().split() for k in trusted) if len(row) > 1}
    counted = []
    for v, _, key in verdicts:
        if belongs(found, v, r):
            fits, name = signed_with(v, str(key)), print_of_key(str(key))
            counted.append((v, f"its signature does not fit the key that came with it ({name})" if not fits else "" if key in good else
                            f"it is signed with the key {name}, and you did not say that you trust it (--checker KEY.pub)"))
    text = tell(r, words, counted, worth, found, lines)
    found.notes.append("whoever gave you this file chose what is in it: a failed verdict, or a claim that replaces this one, could have been left out")
    if sealer.kept is None:
        found.notes.append("nothing here shows that the sender kept only one history: compare with a copy of the stamps that somebody else kept (--stamps FOLDER)")
    return text, found


def print_of_key(key: str) -> str:
    try:
        return "SHA256:" + base64.b64encode(hashlib.sha256(base64.b64decode(key, validate=True)).digest()).decode().rstrip("=")
    except ValueError:
        return "unreadable"


def signed_with(verdict: Record, key: str) -> bool:
    """Is it signed with this key, whoever holds it?"""
    with tempfile.TemporaryDirectory() as t:
        try:
            data = base64.b64decode(key, validate=True)
            kind = data[4:4 + int.from_bytes(data[:4], "big")].decode("ascii")
            (Path(t) / "key.pub").write_text(f"{kind} {key}\n")
            m = Memory(t, None)
            m.trust(str(verdict.body.get("checker")), Path(t) / "key.pub")
            return m.signed_by(verdict, str(verdict.body.get("checker")))
        except (VaultError, ValueError):
            return False
