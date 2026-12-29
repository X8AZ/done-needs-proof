"""Switch off the checks behind a sealed blind vote one at a time, and see whether the tests notice.   python3 -m vault.tests.vote_mutants [NUMBER...]

Made like mutants.py, in a copy of this repository. Every result is written to vault/results/vote_mutants.json, so that it can be run in parts."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from vault.tests import mutants

VOTES, CLI, PLAIN = "vault/votes.py", "vault/votes_cli.py", "vault/votes_plain.py"
TESTS = ["vault/tests/test_attacks_3.py", "vault/tests/test_votes.py", "-k", "not walk_through and not every_check"]
RESULTS = mutants.ROOT / "vault/results/vote_mutants.json"
MUTANTS = [         # (file, what stands there, what stands there instead)
    # what is hidden
    (VOTES, "nonce or secrets.token_hex(32)", 'nonce or "00" * 32'),
    (VOTES, "inside.ljust(ROOM)", "inside"),
    (VOTES, "if len(envelope) != ENVELOPE:\n        raise", "if False:\n        raise"),
    (VOTES, "bool(hide and (own := ballot.of(hide)) and own.waits)", "False"),
    (VOTES, '"envelope": into_envelope(invited["key"], nonce, vote)', '"envelope": base64.b64encode(canonical({"nonce": nonce, "vote": vote}).ljust(20693)).decode()'),
    # what a commitment holds
    (VOTES, '{"domain": DOMAIN, "ballot": ballot', '{"ballot": ballot'),
    (VOTES, '"ballot": ballot, "thing": thing', '"thing": thing'),
    (VOTES, '"thing": thing, "judge": judge["name"]', '"judge": judge["name"]'),
    (VOTES, '"judge": judge["name"], "key": judge["key"], "nonce"', '"key": judge["key"], "nonce"'),
    (VOTES, '"key": judge["key"], "nonce": nonce', '"nonce": nonce'),
    (VOTES, "return len(nonce) < LEAST_NONCE or", "return"),
    (VOTES, " or len(set(bytes.fromhex(nonce))) < 5", ""),
    # the rules a ballot is held against
    (VOTES, "        if not judge:\n            wrong(r, ", "        if not judge:\n            (lambda *x: None)(r, "),
    (VOTES, 'elif not 0 < len(r.sig) <= MOST_SIG or not signed_with(r, judge["key"]):', "elif False:"),
    (VOTES, "elif not 0 < len(r.sig) <= MOST_SIG or", "elif"),
    (VOTES, 'if b.get("ballot") != mark:', "if False:"),
    (VOTES, 'if b["commitment"] in taken or b["envelope"] in taken:', "if False:"),
    (VOTES, 'if b["commitment"] in taken or b["envelope"] in taken:', 'if b["commitment"] in taken and b["envelope"] in taken:'),
    (VOTES, "            if ballot.closed:\n                lock.late", "            if False:\n                lock.late"),
    (VOTES, 'elif ballot.body["deadline"] and r.ts > ballot.body["deadline"]:', "elif False:"),
    (VOTES, "            elif before:\n", "            elif False:\n"),
    (VOTES, '            if ballot.closed:\n                wrong(r, "closes', '            if False:\n                wrong(r, "closes'),
    (VOTES, 'elif b["locks"] != [x.record.n for x in ballot.locks]:', "elif False:"),
    (VOTES, 'b["why"] == "all in" and ballot.all_in()', 'b["why"] == "all in"'),
    (VOTES, 'b["why"] == "deadline" and ballot.body["deadline"] and r.ts >= ballot.body["deadline"]', 'b["why"] == "deadline"'),
    (VOTES, "            if not ballot.closed:\n                wrong(", "            if False:\n                wrong("),
    (VOTES, "            elif not lock or not lock.waits:", "            elif not lock:"),
    (VOTES, 'if commitment(b["nonce"], mark, thing, judge, b["vote"]) != lock.record.body["commitment"]:', "if False:"),
    (VOTES, 'elif weak(b["nonce"]):', "elif False:"),
    (VOTES, 'elif b["nonce"] in nonces:', "elif False:"),
    (VOTES, 'elif b["vote"]["answer"] not in allowed:', "elif False:"),
    (VOTES, '            odd(r, "is not a record of a ballot as this tool writes it"', '            (lambda *x: None)(r, "is not a record of a ballot as this tool writes it"'),
    (VOTES, 'if author and len(r.sig) <= MOST_SIG and signed_with(r, author["key"]) else ""', 'if author else ""'),
    (VOTES, "if not first or not is_ballot(first):", "if not first:"),
    (VOTES, 'if len(b["envelope"]) != ENVELOPE:', "if False:"),
    (VOTES, 'if sum(x.judge == judge["name"] for x in ballot.locks) >= MOST_LOCKS:', "if False:"),
    (VOTES, "and answers_apart(answers) \\\n", "\\\n"),
    (VOTES, " and len(alphabets(\" \".join(answers))) <= 1", ""),
    # receipts, incidents and the four endings
    (VOTES, 'if judge["name"] in ballot.shown:', "if False:"),
    (VOTES, 'if not ballot.closed or ballot.first_sign(judge["name"]) or judge["name"] in ballot.missed:\n                    wrong', "if False:\n                    wrong"),
    (VOTES, '                wrong(r, "tells of an incident', '                (lambda *x: None)(r, "tells of an incident'),
    (VOTES, "if not found.changed and (due := ", "if False and (due := "),
    (VOTES, "        elif x.void and not x.incident:\n            found.open", "        if False:\n            found.open"),
    (VOTES, "        if r := self.reached(name):", "        if False:"),
    (VOTES, "(not self.closed or r.n < self.closed.n) and not", "not"),
    (VOTES, "    if ballot.unconfirmed():", "    if False:"),
    (VOTES, 'in ("", "timeout"):\n                return UNCOUNTED', 'in ("", "timeout"):\n                return ABSTAINED'),
    (VOTES, "            made = None if judge in ballot.shown or ballot.closed else", "            made = None if judge in ballot.shown else"),
    (CLI, "    r = votes.receive(n, judge, key, bool(file))", "    r = None"),
    (CLI, 'if ballot and hash_of(thing) != hash_of(ballot.body["thing"]):', "if False:"),
    # the time for opening, and how many vendors
    (VOTES, "elif lock.counts and r.ts > ballot.until():", "elif False:"),
    (VOTES, "            if late:\n                late.spoil", "            if False:\n                late.spoil"),
    (VOTES, 'x.record.n == b["about"] and r.ts > ballot.until()), None)', 'x.record.n == b["about"]), None)'),
    (VOTES, "    if ballot.closed and now() > ballot.until():", "    if False:"),
    (VOTES, "(s := worth.get(x.incident.n)) and s.row < end - 5:", "False:"),
    (VOTES, "(s := worth.get(x.opening.n)) and s.row > end + 5:", "False:"),
    (VOTES, '    if begun and len(there) < b["vendors"] > 1:', "    if False:"),
    (VOTES, "if vendor != UNNAMED and any(", "if any("),
    (VOTES, 'if vendor != UNNAMED and any(x.vote["answer"] for x in own)]', "if vendor != UNNAMED]"),
    (VOTES, "(sure if by(records, limit) else unsure)", "sure"),
    # commitments of a plainer form
    (PLAIN, "        if twins:\n", "        if False:\n"),
    (PLAIN, 'if x["commitment"] not in plain_commitments(tag, o):', "if False:"),
    (PLAIN, 'if not fits(NONCE, o["nonce"]) or weak(o["nonce"]):', "if False:"),
    (PLAIN, 'if nonces.count(o["nonce"]) > 1 and not twins:', "if False:"),
    (PLAIN, 'if packet and o["packet_hash"] != packet:', "if False:"),
    (PLAIN, "        if len(own) > 1:", "        if False:"),
    (PLAIN, 'if sum(y["seat"] == x["seat"] for y in made) > 1:', "if False:"),
    (PLAIN, 'if not any(x["seat"] == o["seat"] for x in made):', "if False:"),
    # what is said
    (VOTES, "        head.append(DRILL + how)", "        pass"),
    (VOTES, "ballot.closed.n <= n < min(", "ballot.closed.n <= seen[0] or min("),
    (VOTES, "ballot.closed.n <= n < min(", "seen[0] < min("),
    (VOTES, "    lines.append(NO_PROOF)", "    pass"),
    (VOTES, "                  for y in locks if y.judge == name and not y.counts]", "                  for y in []]"),
    (VOTES, "if who := [called[x.judge] for x in opened if x.judge in strange]:", "if who := []:"),
    (VOTES, "    if found.changed:\n        return \"\\n\".join([*lines, \"The votes are not shown", "    if False:\n        return \"\\n\".join([*lines, \"The votes are not shown"),
    (VOTES, 'groups((j["key"], named(j["name"])) for j in ballot.judges)', "[]"),
    (VOTES, 'models = groups((bare(x.vote["model"]), who) for who, x in votes)', "models = []"),
    (VOTES, "for old in [f for f in out if f[0] & names or f[1] & models]:", "for old in []:"),
    (VOTES, "if f[0] & names or f[1] & models]", "if f[0] & names]"),
    (VOTES, "'SPLIT' if len(given) > 1 else", "'SPLIT' if False else"),
    (VOTES, "    if len(count) > 1 and len(families(count)) == 1:", "    if False:"),
    (VOTES, 'if a != b and near(x.vote["reasons"], y.vote["reasons"])', "if False"),
    (VOTES, "if len(who := {who for who, x in those if x.record.n in ns}) > 1:", "if len(who := set()) > 1:"),
    (VOTES, 'those = [(who, x) for who, x in votes if tuple(x.opening.body["together"]) == ns]', "those = votes"),
    (VOTES, 'if earlier := sorted({*b["earlier"], *before}):', "if earlier := []:"),
    (VOTES, "            if later:\n", "            if False:\n"),
    (VOTES, 'if hid := set(before[-100:]) - set(ballot.body["earlier"]):', "if hid := set():"),
    (VOTES, "    if not all(s and s.block for s in fixed):", "    if not all(fixed):"),
    (VOTES, "if min(history.moment(r.ts) for r in openings) > by + DRIFT and not any(worth.get(r.n) and worth[r.n].block and worth[r.n].block <= by for r in openings):", "if True:"),
    (VOTES, "if not x.late and (s := worth.get(x.record.n))", "if False and (s := worth.get(x.record.n))"),
    (VOTES, "if (s := worth.get(c.n)) and s.row < limit - 5:", "if False:"),
    (VOTES, "if r and r.n > c.n and history.moment(r.ts) < limit - 5]", "if False]"),
    (VOTES, "    if ballot.early:", "    if False:"),
    (VOTES, 'if who := [called[x.judge] for x in counted if not x.record.body["compared"] and', "if who := [called[x.judge] for x in counted if False and"),
    # what a reader believes
    (VOTES, "own = next((t for t in mine if t.key == j[\"key\"]), None)", "own = next((t for t in mine if same_person(t.file, name)), None)"),
    (VOTES, "if own and not other and same_person(own.file, name):", "if own and not other:"),
    (VOTES, "        if own and not other:\n", "        if own:\n"),
    (VOTES, "count = [x for x in opened if x.judge not in strange]", "count = opened"),
    (VOTES, "        if strange:\n", "        if False:\n"),
    (VOTES, 'if hash_of(thing) != hash_of(ballot.body["thing"]):\n        found', "if False:\n        found"),
    (VOTES, "records, found = chain.check(seen)\n        ballot = study(records, found)\n        kept(found, records, seen)\n        if not ballot:", "records, found = chain.check()\n        ballot = study(records, found)\n        if not ballot:"),
    (VOTES, "chain = self.chain(n)\n        records, found = chain.check(seen)", "chain = self.chain(n)\n        records, found = chain.check()"),
    (VOTES, 'only(x, {"record", "proof"})["record"]', 'x["record"]'),
    (VOTES, 'only(json.loads(read_some(path, MOST), object_pairs_hook=once), {"v", "ballot"})', "json.loads(read_some(path, MOST), object_pairs_hook=once)"),
    ("vault/base.py", 'if c in BLANK or c in', 'if c in'),
    ("vault/chain.py", "        if not found.gone and max(proven, default=0) > len(raws):", "        if not found.gone and max(proven := [int(p.name) for p in proofs.iterdir()], default=0) > len(raws):"),
    # what the tool refuses to write
    (VOTES, "        if problems := self.chain(n).seal():", "        if problems := []:"),
    (VOTES, "        if found.changed or not ballot:\n            raise Changed(\"nothing was written, because something", "        if False:\n            raise Changed(\"nothing was written, because something"),
    (VOTES, 'raise VaultError(f"{one_line(judge, 60)} is not invited to ballot {n}")\n            if not again', "invited = ballot.judges[0]\n            if not again"),
    (VOTES, 'elif vote["answer"] not in ballot.body["answers"]:', "elif False:"),
    (VOTES, 'if thing and hash_of(thing) != hash_of(ballot.body["thing"]):', "if False:"),
    (VOTES, "if sum(x.judge == judge for x in ballot.locks) >= MOST_LOCKS:", "if False:"),
    (VOTES, "if nonce and (not fits(NONCE, nonce) or weak(nonce)):", "if False:"),
    (VOTES, "if nonce and nonce in self.nonces(key, judge):", "if False:"),
    (VOTES, 'if not signed_with(read(canonical(draft)), judge["key"]):', "if False:"),
    (VOTES, "            if not ballot.closed:\n                raise VaultError(f\"ballot {n} is not closed, so", "            if False:\n                raise VaultError(f\"ballot {n} is not closed, so"),
    (VOTES, "            if not ballot.closed:\n                raise VaultError(f\"ballot {n} is not closed: ", "            if False:\n                raise VaultError(f\"ballot {n} is not closed: "),
    (VOTES, "                if not deadline or now() < deadline:", "                if False:"),
    (VOTES, "            if premature(ballot):\n                raise", "            if False:\n                raise"),
    (VOTES, 'if j["key"] == public and judge in ("", j["name"])]', 'if j["key"] == public]'),
    (VOTES, 'if twin := next((x for x in invited[:i] if same_person(a["name"], x["name"])), None):', "if twin := None:"),
    (VOTES, 'if kind != "ssh-ed25519" or not good_key(key):', "if False:"),
    (VOTES, '"reasons": tidy(vote["reasons"], known)}', '"reasons": one_line(vote["reasons"], 5000)}'),
    ("vault/sessions.py", 'Chain(self.folder / "memory", "memory", self.sealer), *self.ballots()]\n            return', 'Chain(self.folder / "memory", "memory", self.sealer)]\n            return'),
    ("vault/sessions.py", 'at=lock), *self.ballots()]', "at=lock)]"),
    ("vault/sessions.py", 'self.sealer, at=self.folder / "lock") for f in sorted(', "self.sealer) for f in sorted("),
    (VOTES, 'f"ballot-{n}", self.vault.sealer, at=self.vault.folder / "lock")', 'f"ballot-{n}", self.vault.sealer)'),
    (VOTES, "        with self.lock():                       # held", "        if True:                                # held"),
    (VOTES, "    @still\n    def show(", "    def show("),
    # what a judge's tool remembers
    (VOTES, '(where in self.where or x["ballot"] == first)', '(x["ballot"] == first)'),
    (VOTES, '(where in self.where or x["ballot"] == first)', "(where in self.where)"),
    (VOTES, 'records[x["n"] - 1].mark == x["mark"])', "True)"),
    (VOTES, "                memo.hold(chain.records())\n", "                pass\n"),
    (VOTES, "            memo.hold(records)\n", "            pass\n"),
    (VOTES, "            for memo in memos:\n                memo.keep(chain.records())\n", ""),
    (VOTES, "sha(raws[seen[0] - 1]).hex() != seen[1]):", "False):"),
    # the connector
    (CLI, "said, found = votes.show(n, judge=judge, key=key)", "said, found = votes.show(n, key=key)"),
    (CLI, "        votes.show(n, judge=judge, key=key) ", "        pass "),
    (CLI, "judged, again=False, given=bool(read))", "judged, given=bool(read))"),
    (CLI, "votes.open(n, [key], judge, ask=False)", "votes.open(n, [key], ask=False)"),
    (CLI, 'if ballot and not any(j == {"name": judge, "key": public_of(key, ask=False)} for j in ballot.judges):', "if False:"),
    # the third attack from outside
    ("vault/base.py", 'if f.is_symlink():', 'if False:'),
    ("vault/base.py", '            no_links(self.path.parent)\n', ''),
    ("vault/base.py", '    except subprocess.TimeoutExpired:\n        raise VaultError', '    except ZeroDivisionError:\n        raise VaultError'),
    ("vault/base.py", '    if isinstance(text, Shown):\n        return text\n', ''),
    ("vault/base.py", 'if marks and c in " \\t⟦":', 'if marks and c in " \\t":'),
    ("vault/base.py", 'out.append(c if above < 5 else mark)', 'out.append(c * (above < 5))'),
    ("vault/sessions.py", 'if (c.folder / "proofs").exists() or c.raws()]', ']'),
    ("vault/sessions.py", 'if (c.folder / "proofs").exists() or c.raws()]', 'if c.raws()]'),
    ("vault/__main__.py", '{quoted(log, 500) if (log :=', '{log if (log :='),
    (VOTES, '{os.path.abspath(chain.folder), os.path.realpath(chain.folder)}', '{os.path.realpath(chain.folder)}'),
    (VOTES, '{os.path.abspath(chain.folder), os.path.realpath(chain.folder)}', '{os.path.abspath(chain.folder)}'),
    (VOTES, 'if n in self.bound and', 'if False and'),
    (CLI, '        votes.bound[n] = ballot.record.mark ', '        pass '),
    (VOTES, 'if x.opening or x.void not in ("", "timeout"):', 'if x.void:'),
    (VOTES, "{DRILL_ONLY if good else 'INCOMPLETE: '}", 'INCOMPLETE: '),
    (VOTES, 'if silent := [called[n] for n in ballot.silent()]:', 'if silent := []:'),
    (VOTES, 'if x.void == "timeout" and not x.opening:', 'if False:'),
    (VOTES, 'if ballot.begun() and ballot.without_opening() else', 'if False else'),
    (VOTES, '        kept(found, records, seen)\n        return chain', '        return chain'),
    (VOTES, '        kept(found, records, seen)\n        if not ballot:', '        if not ballot:'),
    (CLI, '*opened(votes, a.n), ', ''),
    (CLI, '*opened(votes, n), ', ''),
    (VOTES, '        elif not a_date(r.ts):', '        elif False:'),
    (VOTES, 'or r.sig or not a_date(r.ts) or', 'or r.sig or'),
    (VOTES, 'text < "9000" and ', ''),
    (VOTES, 'if ballot.first_sign(judge) or judge in ballot.missed:', 'if judge in ballot.missed:'),
    (VOTES, 'if r := self.first_sign(name):', 'if r := None:'),
    (VOTES, '> by + DRIFT and not any(', '> by and not any('),
    (VOTES, 's.block + DRIFT <= history', 's.block <= history'),
    (VOTES, '"compared": given and bool(thing)', '"compared": bool(thing)'),
    (VOTES, ' and "sha256" in thing}', '}'),
    (VOTES, 'and r.n < x.record.n and r.body["delivered"]', 'and r.body["delivered"]'),
    (VOTES, 'and r.n < x.record.n and r.body["delivered"]', 'and False'),
    (VOTES, 'known, self.said = named_secrets(', 'known, _ = named_secrets('),
]


def one(n: int, folder: Path) -> dict:
    """As in mutants.py, but a test also notices by not getting through its preparation, which here is a whole ballot."""
    file, old, new = MUTANTS[n - 1]
    text = (mutants.ROOT / file).read_text()
    if text.count(old) != 1:
        raise SystemExit(f"change {n}: its text stands {text.count(old)} times in {file}, not once")
    (folder / file).write_text(text.replace(old, new))
    p = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *TESTS], cwd=folder, capture_output=True, text=True)
    (folder / file).write_text(text)
    red = [x.split("::")[1].split(" - ")[0] for x in p.stdout.splitlines() if x.startswith(("FAILED", "ERROR vault"))]
    return {"n": n, "file": file, "was": old, "became": new, "noticed by": red[0] if red else ""}


def main(chosen: list[int]) -> int:
    folder = Path(tempfile.mkdtemp()) / "copy"
    shutil.copytree(mutants.ROOT, folder, ignore=shutil.ignore_patterns(".git", "__pycache__", "planted_*"))
    done = {} if not chosen or not RESULTS.exists() else {x["n"]: x for x in json.loads(RESULTS.read_text())}
    for n in chosen or range(1, len(MUTANTS) + 1):
        done[n] = one(n, folder)
        print(n, done[n]["noticed by"] or "NOBODY NOTICED: " + done[n]["was"], flush=True)
        RESULTS.write_text(json.dumps([done[k] for k in sorted(done)], indent=1) + "\n")
    shutil.rmtree(folder.parent)
    return 0 if all(x["noticed by"] for x in done.values()) else 1


if __name__ == "__main__":
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.exit(main([int(a) for a in sys.argv[1:]]))
