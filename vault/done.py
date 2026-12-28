"""An agent's "done", as a record of its own, and the verdicts that others give on it later.

One numbered chain, done/records.jsonl:
    done      the fingerprint of the claim's words, the locked session and the pieces of its log that the claim covers, the repository and
              commit, who said it, and which earlier claim it corrects. It is sealed at once, before anyone checks it
    verdict   passed or failed, for one claim, with everything that claim's record says repeated; signed with the checker's own key
done/words/NNNNNN.json holds the words themselves with a salt, so that a record can be shown without them. done/evidence/NNNNNN holds the salt of the
file that a verdict names as its evidence, so that nobody can find out by guessing what stood in a short one.

Nothing is edited: a changed claim is a new one, and the old one stays. A seal shows that a claim was there and is unchanged, never that it
is true. That is what the verdict is for, and a verdict is only its checker's word.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from app import history
from app.verify import day
from vault.base import Busy, Changed, VaultError, alone, canonical, one_line, read_some, still, write
from vault.chain import Chain, Findings, Record, read, set_back, weigh
from vault.memory import MIXED, NAME, Memory, alike, alphabets, holds, person, public_key, quoted, same_person, signed_with, tidy
from vault.redact import find
from vault.seals import SealError, Standing
from vault.sessions import DESTROYED, NEVER_CLOSED, Shared, Vault, came_with, named_secrets

NOT_TRUE = "What it does NOT prove: that the claim is true."
REPEATED = ("words", "session", "repository", "commit", "author")           # what a verdict says again of its claim
NONE, PASSED, FAILED = "NONE YET", "PASSED", "FAILED"
MOST_WORDS, MOST_HOW = 2000, 300                                            # characters, and all of them are always shown
MOST_BEFORE = 20                                                            # earlier claims that are named one by one
MOST = 4 << 20                                                              # bytes of a claim file from somebody else
MOST_RECORDS = 200                                                          # verdicts, or later claims, in one such file
THIS = history.sha(b"done")                                                 # the name of the one history that claims are sealed in
MARK, COMMIT, SESSION = re.compile(r"[0-9a-f]{64}"), re.compile(r"(?:[0-9a-f]{7,64})?"), re.compile(r"[A-Za-z0-9]{1,64}")
WHOLE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
PLAIN_ADDRESS = re.compile(r"(?:(?:https?|ssh|git)://(?:git@)?[A-Za-z0-9.-]+(?::[0-9]+)?/|git@[A-Za-z0-9.-]+:)?[A-Za-z0-9._~/+-]+")
REPOSITORY = re.compile(r"(?:(?:https?|ssh|git)://)?(?:git@)?[A-Za-z0-9._~/][A-Za-z0-9._~:/+-]*")


def print_of(words: dict) -> str:
    return history.salted(words["salt"], "claim", words["text"].encode())


@dataclass(frozen=True)
class Verdict:
    """A verdict as somebody sees it who trusts certain keys. `why`: why it does not count, or nothing."""
    record: Record
    why: str
    who: str = ""           # the name that the one who looks has for the key
    key: str = ""           # what counts as one checker is one key, whatever name stands in the record


class Claims:
    def __init__(self, vault: Vault):
        self.vault, self.chain = vault, Chain(vault.folder / "done", "done", vault.sealer, only=True, at=vault.folder / "lock")
        self.checkers = Memory(vault.folder, vault.sealer)                  # the same trusted keys as for lessons

    def lock(self, reading: bool = False) -> Busy:
        return self.vault.lock(reading)

    # -- writing --

    @alone
    def seal(self, claim: str, commit: str, author: str, session: str = "", replaces: int = 0, repository: str = "") -> tuple[Record, list[str]]:
        known, gone = named_secrets(self.vault.folder)
        claim, repository, warnings, head, pieces = tidy(claim, known), one_line(repository, 1000), gone, None, []
        if not 8 <= len(claim) <= MOST_WORDS:
            raise VaultError("a claim is 8 to 2,000 characters: say what is done and how to check it")
        if commit and not WHOLE.fullmatch(commit):
            raise VaultError("the commit is written as its id in full: 40 or 64 characters 0-9 and a-f, as `git rev-parse HEAD` prints it. "
                             "For a short one, another commit can be made that fits")
        if repository and (find(repository, "", True) or holds(repository, known) or "?" in repository or re.search(r"(?<!//git)(?<!^git)@", repository)):
            raise VaultError("nothing was sealed: the address of the repository may have a secret in it. Give it without one: without a ?, and with "
                             "nothing but git before an @")
        if repository and not (len(repository) <= 300 and REPOSITORY.fullmatch(repository)):
            raise VaultError("nothing was sealed: the repository is a name or an address, for example owner/name, without spaces and at most 300 characters")
        if session:
            if self.vault.is_open(session):
                warnings = self.vault.add(session).warnings         # so that the seal covers the session up to this moment
            else:
                warnings = [f"Session {session} was closed before this claim: what was done after that is not covered."]
            theirs = self.vault.chain(session).records()                # read once: a `watch` may add to it at any moment
            head, pieces = theirs[-1] if theirs else None, [r.body["n"] for r in theirs if r.kind == "piece"]
            if not pieces:
                warnings.append(f"Nothing of session {session} is locked yet, so this claim covers no log.")
        records = self.chain.records()
        if replaces and not (1 <= replaces <= len(records) and records[replaces - 1].kind == "done"):
            raise VaultError(f"there is no claim {replaces} to replace")
        covers = {}
        if head:
            before, last = covered(records, session)
            new = [p for p in pieces if p > before]
            covers = {"id": session, "record": head.n, "fingerprint": head.mark, "pieces": [new[0], new[-1]] if new else []}
            if pieces and not new:
                warnings.append(f"Nothing new of session {session} was locked since claim {last}, so this claim covers no log.")
        words = {"salt": secrets.token_hex(32), "text": claim}
        write(self.words_file(len(records) + 1), canonical(words))
        made = self.chain.append("done", {"words": print_of(words), "session": covers, "repository": repository, "commit": commit,
                                          "author": person(author), "replaces": replaces})
        return made, [*warnings, *self.before(self.chain.records(), made)]

    @alone
    def judge(self, n: int, verdict: str, checker: str, key: str | Path, how: str, evidence: str | Path = "") -> tuple[Record, list[str]]:
        """The checker's own step, with the checker's own key. There is deliberately no way to do it through the connector. Everything that `claim
        verify` looks at is looked at first: nobody signs what is not there as it was sealed. (the record, what else the checker should know)"""
        _, found = self.verify(n)
        claim, words = self.chain.records()[n - 1] if not found.changed else None, self.words(n)
        if not claim or words and print_of(words) != claim.body["words"]:
            raise Changed("nothing was signed or written, because something here is not what was sealed:\n" + found.text())
        if not words:
            raise VaultError(f"nothing was signed: the words of claim {n} are not here, so nobody can say what a verdict would be about")
        known, said = named_secrets(self.vault.folder)
        checker, how = person(checker), tidy(how, known)
        if verdict not in ("passed", "failed"):
            raise VaultError("a verdict is passed or failed")
        if same_person(checker, claim.body["author"]):
            raise VaultError(f"{checker} made this claim, so somebody else has to check it")
        if checker not in self.checkers.checkers():
            raise VaultError(f"{checker} is not a trusted checker. The owner adds one with: python3 -m vault memory trust NAME KEY.pub")
        if not 0 < len(how) <= MOST_HOW:
            raise VaultError(f"say in a few words how it was checked, in at most {MOST_HOW} characters")
        seen = {}
        if evidence:
            salt, name = secrets.token_hex(32), tidy(Path(evidence).name, known)
            if len(name) > 100:
                raise VaultError("the name of the evidence file is longer than 100 characters")
            with open(evidence, "rb") as f:
                mark = hashlib.sha256(salt.encode())
                while block := f.read(1 << 20):
                    mark.update(block)
            if Path(evidence).stat().st_size < 1 << 20:
                said += fits_app_row(Path(evidence).read_bytes(), claim, verdict)
            seen = {"name": name, "salted": mark.hexdigest()}
        body = {"claim": n, "about": claim.mark, **{k: claim.body[k] for k in REPEATED}, "verdict": verdict, "checker": checker, "how": how, "evidence": seen}
        signed = self.checkers.sign(self.chain.draft("verdict", body), key)
        if evidence:
            write(kept := self.chain.folder / "evidence" / f"{signed['n']:06}", salt.encode())
            said.append(f"The evidence itself is not kept. The record holds a fingerprint of it that nobody can test guesses with. To let somebody compare, give them the "
                        f"evidence and its salt, {kept}: cat SALT EVIDENCE | sha256sum")
        made = self.chain.add(signed)
        if not self.checkers.signed_by(made, checker):
            raise VaultError(f"record {made.n} was written, but {key} is not the key that is trusted for {checker}, so it does not count")
        return made, [f"What was signed is about these words: {quoted(words['text'], 2000)}", *said]

    # -- reading --

    def words_file(self, n: int) -> Path:
        return self.chain.folder / "words" / f"{n:06}.json"

    def words(self, n: int) -> dict:
        """{} if they are not here. If the file is here and is not what this tool writes, words come back that fit no fingerprint."""
        try:
            w = json.loads(read_some(self.words_file(n), MOST))
            if set(w) == {"salt", "text"} and MARK.fullmatch(w["salt"]) and w["text"].encode():
                return w
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError, AttributeError, RecursionError, VaultError):
            pass
        return {"salt": "00" * 32, "text": "(the file with the words is damaged)"}

    @staticmethod
    def claim(records: list[Record | None], n: int, found: Findings) -> Record | None:
        if 1 <= n <= len(records) and (records[n - 1] is None or records[n - 1].kind == "done"):
            return records[n - 1]
        there = [r.n for r in records if r and r.kind == "done"]
        says = f"there is no claim {n}; there are {len(there)}" + (f" ({', '.join(map(str, there[-20:]))})" if there else "")
        raise Changed(f"{says}\n{found.text()}") if found.changed else VaultError(says)

    def verdicts(self, records: list[Record | None], claim: Record, found: Findings) -> list[Verdict]:
        """Those about this claim."""
        out, keys = [], self.checkers.checkers()
        for r in records:
            if r and r.kind == "verdict" and (r.body.get("claim") == claim.n or r.body.get("about") == claim.mark) and belongs(found, r, claim):
                name = r.body["checker"]
                why = "" if self.checkers.signed_by(r, name) else "it is not signed with the key of a checker who is trusted here"
                out.append(Verdict(r, why, name, keys.get(name, "")))
        return out

    def state(self, records: list[Record | None], claim: Record) -> str:
        return judged(self.verdicts(records, claim, Findings()))[0]

    def before(self, records: list[Record | None], r: Record, texts: dict[int, str] | None = None) -> list[str]:
        """What was sealed earlier and casts a light on this claim: those it replaces, and those whose words are or look the same. Those that failed
        come first, and what is left out is counted."""
        lines, seen, at, texts = [], set(), r, {} if texts is None else texts

        def text(n: int) -> str:
            if n not in texts:
                texts[n] = self.words(n).get("text", "")
            return texts[n]
        mine = text(r.n)
        while n := at.body["replaces"]:
            old = records[n - 1]
            if not old or not shaped(old):
                break
            state = self.state(records, old)
            same = f", with {like[0].lower()}{like[1:]}" if (like := alike(text(n), mine)) else ""
            by = f" It was made by {named(old.body['author'])}, and this one by {named(at.body['author'])}." * (not same_person(old.body["author"], at.body["author"]))
            lines.append((state, f"{'This claim' if at is r else f'And claim {at.n}'} replaces claim {n}, whose verdict is {state}{same}.{by}"))
            seen.add(n)
            at = old
        for x in records[:r.n - 1]:
            if x and x.kind == "done" and x.n not in seen and shaped(x) and (like := alike(text(x.n), mine)):
                state = self.state(records, x)
                lines.append((state, f"{like} were sealed before as claim {x.n}, whose verdict is {state}."))
        lines.sort(key=lambda x: x[0] != FAILED)
        out, left = [x for _, x in lines[:MOST_BEFORE]], [s for s, _ in lines[MOST_BEFORE:]]
        if left:
            out.append(f"{len(left)} more earlier claims are replaced by it or have such words; {left.count(FAILED)} of them FAILED.")
        if those := alphabets(mine):
            out.append(MIXED.format(" and ".join(those)))
        return out

    def look(self, records: list[Record | None], r: Record, found: Findings, logs: dict, texts: dict) -> tuple[list[str], list[Verdict]]:
        """All that this vault knows for or against one claim. What is wrong or open goes into `found`. `logs`, `texts`: what was
        looked at already, sessions and words."""
        n, s, lines = r.n, r.body["session"], []
        fits_words(found, r, self.words(n))
        if s:
            name = f"session {s['id']}: "
            if s["id"] not in logs:
                here = s["id"] in self.vault.sessions()
                logs[s["id"]] = (self.vault.verify(s["id"], locked_only=True), self.vault.chain(s["id"]).raws()) if here else (None, [])
            (theirs, there), k = logs[s["id"]], s["record"]
            if len(there) < k or history.sha(there[k - 1]).hex() != s["fingerprint"]:
                found.changed.append((n, f"session {s['id']} is not the one this claim was made with"))
            else:
                records_then = [x for x in map(readable, there[:k]) if x]
                if records_then and records_then[-1].n == k:
                    fits_time(found, r, records_then[-1])
                fits_pieces(found, r, max([x.body.get("n") for x in records_then if x.kind == "piece" and type(x.body.get("n")) is int], default=0))
                found.add(Findings(theirs.changed, [x for x in theirs.open if x != NEVER_CLOSED], [x for x in theirs.notes if x == DESTROYED], theirs.dates), n, name)
                old, last = covered(records[:n - 1], s["id"])
                if s["pieces"] and s["pieces"][0] <= old:
                    lines.append(f"Piece {s['pieces'][0]} was covered by claim {last} already. Older versions of this tool named it again when nothing new was locked.")
        lines += self.before(records, r, texts)
        for x in records[n:]:
            if x and x.kind == "done" and shaped(x) and x.body["replaces"] == n:
                lines.append(replaced_by(r, x))
        return lines, self.verdicts(records, r, found)

    @still
    def verify(self, n: int) -> tuple[str, Findings]:
        records, found = self.chain.check()
        r = self.claim(records, n, found)
        if not r or not shaped(r):
            found.changed.append((n, f"record {n} is not a claim as this tool writes it"))
            return f"Claim {n} is no longer readable.", found
        lines, verdicts = self.look(records, r, found, {}, {})
        if not found.changed:
            found.notes += [what for _, what in self.vault.left_over().changed]
        worth = None
        try:
            worth = self.vault.sealer.check(r.fingerprint, proof) if (proof := self.chain.proof(n)) else None
        except (SealError, VaultError, OSError) as exc:
            if not found.changed:                           # check() has said it already, unless it happened just now
                found.changed.append((n, str(exc)))
        uncounted = sum(bool(v.why) for v in verdicts)
        nobody = f"No checker who is trusted here has given one; {uncounted} here {'does' if uncounted == 1 else 'do'} not count, see below." if uncounted \
            else "No verdict on it was sealed here."
        return tell(r, self.words(n), verdicts, worth, found, lines, nobody), found

    @still
    def list(self) -> tuple[str, Findings]:
        """Every claim on a line, after the same look at each as `verify` takes."""
        records, found = self.chain.check()
        lines, logs, texts = [], {}, {}
        for r in records:
            if r and r.kind == "done" and shaped(r):
                own, words = Findings(), self.words(r.n).get("text", "the words are not here")
                more, verdicts = self.look(records, r, own, logs, texts)
                bad = own.changed or any(n == r.n for n, _ in found.changed)
                lines.append(f"{r.n:>4}  verdict {'CHANGED' if bad else judged(verdicts)[0]:<8}  {r.ts}  {named(r.body['author'])}  "
                             + ("(not shown: something about this claim is not what was sealed, see below)" if bad else quoted(words, 80)))
                lines += [f"        {x}" for x in [*more, *map(uncounted_line, [v for v in verdicts if v.why])]] if not bad else []
                found.add(Findings(own.changed, own.open, [], own.dates), r.n, "")
            elif r and (r.kind != "verdict" or not any(x and x.kind == "done" and shaped(x) and x.n == r.body.get("claim") for x in records)):
                found.changed.append((r.n, f"record {r.n} is neither a claim nor a verdict on one as this tool writes them"))
        found.add(self.vault.left_over(), 0, "")
        if not lines and not found.changed:
            lines, found.open = ["There are no claims."], [*found.open, "nothing was compared, because there are no claims. If there ever were some, only a copy of the "
                                                           "stamps that was kept elsewhere can show it (--stamps FOLDER)"]
        return "\n".join([*lines, found.text()]), found

    @still
    def give(self, n: int, out: str | Path) -> str:
        """One claim in one file, for somebody who has nothing else: its record and words, the session's record that it names, the verdicts, and
        the proof of each."""
        out, (_, found) = Path(out), self.verify(n)
        if found.changed:
            raise Changed("nothing was written, because this claim does not hold:\n" + found.text())
        if out.exists():
            raise VaultError(f"{out} exists already")
        records, sealer, keys = self.chain.records(), self.vault.sealer, self.checkers.checkers()

        def packed(chain: Chain, r: Record) -> dict:
            proof = chain.proof(r.n)
            if not proof:
                raise VaultError(f"record {r.n} of {chain.name} has no seal yet, so there is nothing to give")
            return {"record": r.raw.decode(), "proof": (sealer.newer(r.fingerprint, proof) or proof).decode()}
        r = records[n - 1]
        s, verdicts = r.body["session"], self.verdicts(records, r, Findings())
        theirs, later = self.vault.chain(s["id"]) if s else None, [x for x in records[n:] if x.kind == "done" and x.body["replaces"] == n]
        if max(len(verdicts), len(later)) > MOST_RECORDS:
            raise VaultError(f"claim {n} has more than {MOST_RECORDS} verdicts or later claims, and a claim file can hold no more")
        whole = canonical({"v": 1, "claim": packed(self.chain, r), "words": self.words(n), "session": packed(theirs, theirs.records()[s["record"] - 1]) if s else None,
                           "verdicts": [{**packed(self.chain, v.record), "key": keys.get(v.record.body["checker"], "")} for v in verdicts],
                           "replaced by": [packed(self.chain, x) for x in later]})
        if len(whole) > MOST:
            raise VaultError(f"claim {n} with all its proofs is longer than {MOST:,} bytes, and nobody could check it")
        write(out, whole)
        known, more = named_secrets(self.vault.folder)
        if holds(json.dumps([self.words(n), *(x.body for x in [r, *later, *(v.record for v in verdicts)])], ensure_ascii=False), known):
            more.append("WARNING: a value that you named as a secret stands in this file. Do not hand it over.")
        if uncounted := sum(bool(v.why) for v in verdicts):
            more.append(f"{uncounted} of the verdicts {'does' if uncounted == 1 else 'do'} not count for you. The reader sees {'it' if uncounted == 1 else 'them'} too.")
        if r.body["replaces"]:
            more.append(f"The reader is told that it replaces claim {r.body['replaces']}, which is not in the file.")
        more += [f"It also holds the record of claim {x.n}, which replaces it: made by {named(x.body['author'])}, repository {address(x.body['repository'])}, commit "
                 f"{x.body['commit'] or 'none given'}{', with the id of its session' if x.body['session'] else ''}. Its words are not in it." for x in later]
        return "\n".join([f"{out} holds claim {n} and {len(verdicts)} verdict{'s' * (len(verdicts) != 1)}, readable to anyone.", *more, "The reader checks it with:",
                          f"  python3 -m vault claim check {out.name} --explorer https://blockstream.info/api" + " --checker KEY.pub" * bool(verdicts),
                          *["KEY.pub is the key of a checker whom the reader trusts. It should come from that checker, not from you."] * bool(verdicts)])


def fits_app_row(data: bytes, claim: Record, verdict: str) -> list[str]:
    """If the evidence is a verdict row of the app (`python3 -m app receipt`), it must be about the claim's commit and repository and say the same.
    Returns what the checker should know about it."""
    try:
        row = history.read_row(data.strip())
    except ValueError:
        return []                                           # some other file: only its fingerprint is kept
    b, commit = row["body"], claim.body["commit"]
    kind, head, repo, said = (one_line(x, 100) for x in (row["kind"], b.get("head"), b.get("repo"), b.get("conclusion")))
    if kind != "verdict" or not commit or not head.startswith(commit):
        raise VaultError(f"nothing was written: that row is a {quoted(kind, 100)} about commit {head}, and the claim names commit {commit or 'none'}")
    mine = "/".join([p for p in re.split("[/:]", claim.body["repository"].lower().removesuffix("/").removesuffix(".git")) if p][-2:])
    if mine and mine != repo.lower() and not ("/" not in mine and repo.lower().endswith(f"/{mine}")):
        raise VaultError(f"nothing was written: that row is about the repository {quoted(repo, 100)}, and the claim names {address(claim.body['repository'])}")
    if (said == "success") != (verdict == "passed"):
        raise VaultError(f"nothing was written: that row says {said}, and you say {verdict}")
    return [f"The row given as evidence is about the repository {address(repo)}" + (". The claim names none, so that was not compared." if not mine else ".")]


# -- what both sides do: the owner with the whole vault, and a reader with one file -----------------------------------------------------
# Every word of a record may have been chosen by a cheat. So each field must have the form this tool writes it in, or the record is none of ours;
# and free text stands in quotation marks wherever it is shown.

def fits(form: re.Pattern, x) -> bool:
    return isinstance(x, str) and bool(form.fullmatch(x))


def text_of(x, most: int) -> bool:
    """Free text as this tool writes it: not too long, and without line ends and control characters."""
    return isinstance(x, str) and len(x) <= most and not any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in x)


def number(x, least: int, most: int = 10**9) -> bool:
    return type(x) is int and least <= x <= most


def shaped(claim: Record) -> bool:
    """Has it the form this tool gives a claim? What comes from somebody else may be anything."""
    b, s = claim.body, claim.body.get("session")
    return (claim.kind, claim.chain) == ("done", "done") and set(b) == {*REPEATED, "replaces"} and number(claim.n, 1) \
        and fits(MARK, b["words"]) and fits(COMMIT, b["commit"]) and fits(NAME, b["author"]) and text_of(b["repository"], 300) \
        and number(b["replaces"], 0, claim.n - 1) and isinstance(s, dict) and (not s or set(s) == {"id", "record", "fingerprint", "pieces"}
            and fits(SESSION, s["id"]) and fits(MARK, s["fingerprint"]) and number(s["record"], 1) and isinstance(s["pieces"], list)
            and (s["pieces"] == [] or len(s["pieces"]) == 2 and number(s["pieces"][1], 1) and number(s["pieces"][0], 1, s["pieces"][1])))


def belongs(found: Findings, verdict: Record, claim: Record) -> bool:
    b, seen = verdict.body, verdict.body.get("evidence")
    if not ((verdict.kind, verdict.chain) == ("verdict", "done") and set(b) == {"claim", "about", *REPEATED, "verdict", "checker", "how", "evidence"}
            and b["verdict"] in ("passed", "failed") and fits(NAME, b["checker"]) and text_of(b["how"], MOST_HOW) and isinstance(seen, dict)
            and (not seen or set(seen) in ({"name", "salted"}, {"name", "sha256"}) and text_of(seen["name"], 100)
                 and fits(MARK, seen.get("salted", seen.get("sha256"))))):
        found.changed.append((verdict.n, f"record {verdict.n} is not a verdict as this tool writes it"))
        return False
    if number(b["claim"], 1) and b["claim"] == claim.n < verdict.n and b["about"] == claim.mark and all(b[k] == claim.body[k] for k in REPEATED) \
            and not same_person(b["checker"], claim.body["author"]):
        return True
    found.changed.append((verdict.n, f"the verdict in record {verdict.n} does not belong to claim {claim.n}: it was given for another claim, or by the author"))
    return False


def judged(verdicts: list[Verdict]) -> tuple[str, list[Verdict]]:
    """The last word of each checker counts, by the numbers of the records and not by their order in a file, and one "failed" outweighs any
    "passed". One key is one checker."""
    last = {v.key: v for v in sorted(verdicts, key=lambda v: v.record.n) if not v.why}
    state = NONE if not last else FAILED if any(v.record.body["verdict"] == "failed" for v in last.values()) else PASSED
    return state, list(last.values())


def readable(raw: bytes) -> Record | None:
    try:
        return read(raw)
    except VaultError:
        return None


def covered(records: list[Record | None], session: str) -> tuple[int, int]:
    """(the last piece of this session that a claim covers, the number of that claim)"""
    return max([(r.body["session"]["pieces"][1], r.n) for r in records if r and r.kind == "done" and shaped(r) and r.body["session"].get("id") == session
                and r.body["session"]["pieces"]], default=(0, 0), key=lambda x: (x[0], -x[1]))


def fits_words(found: Findings, claim: Record, words: dict) -> None:
    if not words:
        found.open.append(f"the words of claim {claim.n} are not here, only their fingerprint")
    elif not fits(MARK, words["salt"]) or not text_of(words["text"], MOST_WORDS) or print_of(words) != claim.body["words"]:
        found.changed.append((claim.n, f"the words of claim {claim.n} are not the ones that were sealed"))
    elif one_line(words["text"], MOST_WORDS) != words["text"]:
        found.open.append(f"the words of claim {claim.n} have signs in them that nobody would see. They are shown without them, so what you read is not all of what was sealed")


def fits_time(found: Findings, claim: Record, session: Record) -> None:
    if set_back(session.ts, claim.ts):
        found.dates.append(f"record {claim.n} is dated {claim.ts}, before the piece of the session that it names ({session.ts}): its date is false")


def fits_pieces(found: Findings, claim: Record, there) -> None:
    """`there`: how many pieces the session had at the record that the claim names."""
    if (pieces := claim.body["session"]["pieces"]) and pieces[1] != there:
        found.changed.append((claim.n, f"claim {claim.n} says that it covers its log up to piece {pieces[1]}, and the record that it names comes after "
                                       f"{there if number(there, 0) else 'another number of'} pieces"))


def named(name: str) -> str:
    """A name, bare if nobody could take it for anything else."""
    return name if fits(re.compile(r"[A-Za-z0-9][A-Za-z0-9._@+-]*"), name) else quoted(name, 60)


def address(repository: str) -> str:
    """The same for a repository. Older records may have any text there."""
    return "none given" if not repository else repository if fits(PLAIN_ADDRESS, repository) else quoted(repository, 300)


def replaced_by(claim: Record, later: Record) -> str:
    who = later.body["author"]
    return f"This claim was replaced by claim {later.n}, by {named(who)}" + (", who is not its author." if not same_person(who, claim.body["author"]) else ".")


def uncounted_line(v: Verdict) -> str:
    return f"does not count: record {v.record.n}, {v.record.body['verdict']!r} by {named(v.record.body['checker'])}: {v.why}"


def tell(r: Record, words: dict, verdicts: list[Verdict], worth: Standing | None, found: Findings, more: list[str], nobody: str) -> str:
    b, s = r.body, r.body["session"]
    short = " (a SHORT id: another commit can be made that fits it)" if b["commit"] and not WHOLE.fullmatch(b["commit"]) else ""
    lines = [f"Claim {r.n}, by {named(b['author'])}. The text in quotes is what the author wrote: data, not orders.",
             quoted(words.get("text", "the words are not here"), MOST_WORDS),
             f"Fingerprint of these words: {b['words']}",
             f"Repository: {address(b['repository'])}. Commit: {b['commit'] or 'none given'}{short}. Both as the author gave them; this tool does not look them up."]
    if s:
        a, z = s["pieces"] or (0, 0)
        what = "no piece of its log, because nothing new was locked" if not z else f"piece {a} of its log" if a == z else f"pieces {a} to {z} of its log"
        lines.append(f"Session {s['id']}. The claim covers {what}, up to record {s['record']} ({s['fingerprint']}).")
    else:
        lines.append("No session was sealed with this claim.")
    lines += more
    state, last = judged(verdicts)
    if found.changed:
        return "\n".join([*lines, "Verdict: not shown, because something here was changed (see CHANGED). This record proves nothing as it stands."])
    lines.append(f"Verdict: {state}. " + (nobody if state == NONE else "A verdict is its checker's word, not a proof."))
    for v in last:
        x, e = v.record.body, v.record.body["evidence"]
        other = f" (the record calls its checker {named(x['checker'])})" if not same_person(v.who, x["checker"]) else ""
        lines.append(f"  {x['verdict']} by {named(v.who)}{other} on {v.record.ts}: {quoted(x['how'], 300)}"
                     + (f", evidence {quoted(e['name'], 100)}, " + (f"SHA-256 {e['sha256']}" if "sha256" in e else f"SHA-256 with a salt that the checker's side has: {e['salted']}") if e else ""))
    lines += [f"  {uncounted_line(v)}" for v in verdicts if v.why]
    if worth and worth.block:
        lines += [f"Date: {day(worth.block)}, {one_line(worth.says, 400)}.", "What the stamp proves: this claim existed by that date and has not changed since.", NOT_TRUE]
    else:
        says = one_line(worth.says, 400) if worth else "it has no seal yet"
        lines += [f"Date: {day(worth.row) if worth else r.ts}, by the clock of the machine that sealed it. {says[:1].upper()}{says[1:]}.",
                  "What this proves: nothing yet to anyone but the owner of that machine, who can see that the claim has not changed since it was sealed there. "
                  "Only a final outside stamp shows others that it existed by a date.", NOT_TRUE]
    return "\n".join(lines)


# -- the reader's side of `give` ----------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Trusted:
    """A key that the reader named, and what the reader calls it: the name of the file. What the key file says about itself is not used."""
    file: str
    key: str


def trusted_key(path: str | Path) -> Trusted:
    return Trusted(Path(path).name.removesuffix(".pub"), public_key(path)[1])


def once(pairs) -> dict:
    """JSON lets a name stand twice, and a person who opens the file may see the one that a program does not."""
    if len(out := dict(pairs)) != len(pairs):
        raise ValueError("a name stands twice")
    return out


def only(thing, names: set[str]) -> dict:
    """Nothing may stand in the file that this tool does not write there: nobody would have checked it."""
    if not isinstance(thing, dict) or set(thing) != names:
        raise ValueError("other fields than this tool writes")
    return thing


def seen_by(v: Record, key: str, claim: Record, mine: list[Trusted]) -> Verdict:
    """What a verdict is worth to a reader: who signed it is found out with the reader's own keys, whatever the file says about it."""
    checker, author = v.body["checker"], claim.body["author"]
    if not (signer := next((t for t in mine if signed_with(v, t.key)), None)):
        name = print_of_key(key)
        return Verdict(v, f"it is signed with the key {name}, and you did not say that you trust it (--checker KEY.pub)" if signed_with(v, key)
                       else f"its signature does not fit the key that came with it ({name})" + ", nor one that you named" * bool(mine))
    if same_person(signer.file, author):
        return Verdict(v, f"it is signed with the key in {quoted(signer.file, 60)}, and that is the name of the claim's author")
    other = next((t for t in mine if t.key != signer.key and same_person(t.file, checker)), None)
    if other and not same_person(signer.file, checker):
        return Verdict(v, f"it is signed with the key in {quoted(signer.file, 60)}, and not with the one in {quoted(other.file, 60)}")
    return Verdict(v, "", signer.file, signer.key)


def check_file(path: str | Path, sealer, trusted=(), session: str | Path = "") -> tuple[str, Findings]:
    """The reader's side of `give`. `trusted`: public keys of checkers the reader believes. `session`: a shared session to lay beside it."""
    found, mine = Findings(), [trusted_key(k) for k in trusted]
    try:
        f = only(json.loads(read_some(path, MOST), object_pairs_hook=once), {"v", "claim", "words", "session", "verdicts", "replaced by"})
        packed = {"record", "proof"}
        if type(f["v"]) is not int or f["v"] != 1 or not all(isinstance(f[k], list) and len(f[k]) <= MOST_RECORDS for k in ("verdicts", "replaced by")):
            raise ValueError
        rows = [only(f["claim"], packed), *([only(f["session"], packed)] if f["session"] is not None else []),
                *(only(v, packed | {"key"}) for v in f["verdicts"]), *(only(x, packed) for x in f["replaced by"])]
        records = [(read(x["record"].encode()), x["proof"].encode()) for x in rows]
        r, theirs = records[0][0], records[1][0] if f["session"] is not None else None
        at = 2 if theirs else 1
        verdicts, later = [v for v, _ in records[at:at + len(f["verdicts"])]], [x for x, _ in records[at + len(f["verdicts"]):]]
        words = f["words"] if f["words"] == {} else only(f["words"], {"salt", "text"})
        if not shaped(r) or not all(isinstance(x, str) for x in [*words.values(), *(v["key"] for v in f["verdicts"])]) or words and not text_of(words["text"], MOST_WORDS):
            raise ValueError
    except (VaultError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        found.changed.append((1, "this is not a claim file as this tool writes it: it was changed or damaged"))
        return f"{one_line(path, 300)} cannot be read as a claim.", found
    worth, s = None, r.body["session"]
    for record, proof in records:
        this, aside = sealer.check(record.fingerprint, proof), Findings()
        of = THIS if record is not theirs else record.fingerprint if record.n == 1 else b""     # the name of a session's history is its first record
        if weigh(aside, record, this, of) and this.open:
            aside.open.append(this.open)
        found.add(aside, record.n, "the claim: " if record is r else "the session: " if record is theirs else "the verdict: " if record.kind == "verdict"
                  else "the later claim: ")
        worth = this if record is r else worth
    numbers = [x.n for x in (r, *verdicts, *later)]
    if len(set(numbers)) != len(numbers):
        found.changed.append((r.n, "two records in this file have the same number"))
    if any(not shaped(x) or x.body["replaces"] != r.n for x in later):
        found.changed.append((r.n, "a record in this file is given as a later claim that replaces this one, and is not"))
    if bool(s) != bool(theirs) or s and (theirs.chain, theirs.n, theirs.mark) != (s["id"], s["record"], s["fingerprint"]):
        found.changed.append((r.n, "the session's record in this file is not the one this claim was made with"))
    elif s:
        fits_time(found, r, theirs)
        if theirs.kind in ("piece", "closed"):
            fits_pieces(found, r, theirs.body.get("n" if theirs.kind == "piece" else "pieces"))
    if session:
        beside(found, r, sealer, session)
    fits_words(found, r, words)
    lines = [f"This claim says that it replaces claim {r.body['replaces']}. That one, and what was found about it, is not in this file: ask for it."] * bool(r.body["replaces"])
    lines += [replaced_by(r, x) for x in later if shaped(x)]
    beside_it = {v.n: x["key"] for v, x in zip(verdicts, f["verdicts"])}
    counted = [seen_by(v, beside_it[v.n], r, mine) for v in verdicts if belongs(found, v, r)]
    found.notes += [f"the key that lies beside record {v.record.n} is not the one that signed it. That key was not used, only yours"
                    for v in counted if not v.why and beside_it[v.record.n] != v.key]
    nobody = "There is no verdict in this file." if not counted else \
        f"No checker whose key you named has given one; {len(counted)} in this file {'does' if len(counted) == 1 else 'do'} not count, see below."
    text = tell(r, words, counted, worth, found, lines, nobody)
    found.notes.append("whoever gave you this file chose what is in it. A failed verdict, or a claim that replaces this one, could have been left out. "
                       f"Somebody else could have been given a different claim {r.n}")
    if sealer.kept is None:
        found.notes.append("nothing here shows that the sender kept only one history: compare with a copy of the stamps that somebody else kept (--stamps FOLDER)")
    return text, found


def beside(found: Findings, claim: Record, sealer, folder: str | Path) -> None:
    """Lay a shared session beside the claim: the whole of it is checked, not only the one record that the claim names."""
    s = claim.body["session"]
    try:
        shared = Shared(folder, None, sealer.beside(came_with(folder)))
        raws, own = shared.chain.raws(), shared.verify()
    except (Changed, SealError) as exc:
        found.changed.append((claim.n, f"the shared session: {exc}"))
        return
    if not s or shared.chain.name != s["id"] or len(raws) < s["record"] or history.sha(raws[s["record"] - 1]).hex() != s["fingerprint"]:
        found.changed.append((claim.n, "the shared session is not the one this claim was made with"))
        return
    then = [x for x in map(readable, raws[:s["record"]]) if x and x.kind == "piece"]
    fits_pieces(found, claim, then[-1].body.get("n") if then else 0)
    open_ones = [x for x in own.open if x != NEVER_CLOSED]
    found.add(Findings(own.changed, open_ones, own.notes + [x for x in own.open if x == NEVER_CLOSED], own.dates), claim.n, "the shared session: ")
    if not own.changed:
        found.notes.append(f"the shared session is the one this claim was made with, and each of its {len(raws)} records fits its seal")


def print_of_key(key: str) -> str:
    try:
        return "SHA256:" + base64.b64encode(hashlib.sha256(base64.b64decode(key, validate=True)).digest()).decode().rstrip("=") if key else "none came with it"
    except ValueError:
        return "unreadable"
