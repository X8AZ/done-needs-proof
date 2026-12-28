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

VOTES, CLI = "vault/votes.py", "vault/votes_cli.py"
TESTS = ["vault/tests/test_votes.py", "-k", "not walk_through"]
RESULTS = mutants.ROOT / "vault/results/vote_mutants.json"
MUTANTS = [         # (file, what stands there, what stands there instead)
    # what is hidden
    (VOTES, "secret = secrets.token_hex(32)", 'secret = "00" * 32'),
    (VOTES, "inside.ljust(ROOM)", "inside"),
    (VOTES, "if len(inside) > ROOM:", "if False:"),
    (VOTES, 'hidden = bool(hide and closed and (own := ballot.of(hide)) and not own.vote)', "hidden = False"),
    (VOTES, '"envelope": into_envelope(invited["key"], secret, vote)}', '"envelope": base64.b64encode(canonical({"secret": secret, "vote": vote}).ljust(ROOM)).decode()}'),
    # what a fingerprint of a vote is bound to
    (VOTES, '"judge": judge["name"], "key": judge["key"], **{k: vote[k] for k in SAID}', '**{k: vote[k] for k in SAID}'),
    (VOTES, 'canonical({"ballot": ballot, "judge"', 'canonical({"judge"'),
    # the rules a ballot is held against
    (VOTES, "        if not judge:\n            wrong(r, ", "        if not judge:\n            (lambda *x: None)(r, "),
    (VOTES, 'elif not r.sig or not signed_with(r, judge["key"]):', "elif False:"),
    (VOTES, 'if b.get("ballot") != mark:', "if False:"),
    (VOTES, 'if b["print"] in taken or b["envelope"] in taken:', "if False:"),
    (VOTES, 'if b["print"] in taken or b["envelope"] in taken:', 'if b["print"] in taken and b["envelope"] in taken:'),
    (VOTES, "            if ballot.closed:\n                lock.late", "            if False:\n                lock.late"),
    (VOTES, 'elif ballot.body["deadline"] and r.ts > ballot.body["deadline"]:', "elif False:"),
    (VOTES, "            elif before:\n", "            elif False:\n"),
    (VOTES, '            if ballot.closed:\n                wrong(r, "closes', '            if False:\n                wrong(r, "closes'),
    (VOTES, 'elif b["locks"] != [x.record.n for x in ballot.locks]:', "elif False:"),
    (VOTES, 'b["why"] == "all in" and ballot.all_in()', 'b["why"] == "all in"'),
    (VOTES, 'b["why"] == "deadline" and ballot.body["deadline"] and r.ts >= ballot.body["deadline"]', 'b["why"] == "deadline"'),
    (VOTES, "            if not ballot.closed:\n                wrong(", "            if False:\n                wrong("),
    (VOTES, "            elif not lock or lock.opening:", "            elif not lock:"),
    (VOTES, 'print_of(b["secret"], mark, judge, b["vote"]) != lock.record.body["print"]:', "False:"),
    (VOTES, 'elif not is_vote(b["vote"], ballot.body["answers"]) or print_of', "elif print_of"),
    (VOTES, '            wrong(r, "is not a record of a ballot as this tool writes it")', "            pass"),
    (VOTES, 'if not first or not is_ballot(first):', "if not first:"),
    # what is said
    (VOTES, "AND HAS NOT OPENED IT (record", "(record"),
    (VOTES, 'state = "DID NOT VOTE" + (', 'state = "" + ('),
    (VOTES, "        for y in extra:\n", "        for y in []:\n"),
    (VOTES, "if who:\n            lines.append(f\"  not in the count", "if False:\n            lines.append(f\"  not in the count"),
    (VOTES, "    if found.changed:\n        return \"\\n\".join([*lines, \"The votes are not shown", "    if False:\n        return \"\\n\".join([*lines, \"The votes are not shown"),
    (VOTES, 'groups((j["key"], named(j["name"])) for j in ballot.judges)', "[]"),
    (VOTES, 'groups((bare(x.vote["model"]), who) for who, x in votes)', "[]"),
    (VOTES, "groups((v, who) for who, x in votes for v in vendors(x.vote))", "[]"),
    (VOTES, 'if a != b and near(x.vote["reasons"], y.vote["reasons"])', "if False"),
    (VOTES, "if len(who := {named(x.judge) for _, x in votes if x.record.n in ns}) > 1:", "if len(who := set()) > 1:"),
    (VOTES, '    if b["earlier"]:\n', "    if False:\n"),
    (VOTES, "            if later:\n", "            if False:\n"),
    (VOTES, "    if not all(s and s.block for s in fixed):", "    if not all(fixed):"),
    (VOTES, "if min(history.moment(r.ts) for r in openings) > by and not any(worth.get(r.n) and worth[r.n].block and worth[r.n].block <= by for r in openings):", "if True:"),
    (VOTES, "if not x.late and (s := worth.get(x.record.n))", "if False and (s := worth.get(x.record.n))"),
    # what a reader believes
    (VOTES, "own = next((t for t in mine if t.key == j[\"key\"]), None)", "own = next((t for t in mine if same_person(t.file, name)), None)"),
    (VOTES, "        if own and not other:", "        if own:"),
    (VOTES, "count = [x for x in opened if x.judge not in strange]", "count = opened"),
    (VOTES, "        if strange:\n", "        if False:\n"),
    (VOTES, 'if thing.get("sha256", thing.get("commit")) != theirs.get("sha256", theirs.get("commit")):', "if False:"),
    (VOTES, "records, found = chain.check(seen)\n        ballot = study(records, found)\n        if not ballot:", "records, found = chain.check()\n        ballot = study(records, found)\n        if not ballot:"),
    (VOTES, "chain = self.chain(n)\n        records, found = chain.check(seen)", "chain = self.chain(n)\n        records, found = chain.check()"),
    (VOTES, 'only(x, {"record", "proof"})["record"]', 'x["record"]'),
    (VOTES, 'only(json.loads(read_some(path, MOST), object_pairs_hook=once), {"v", "ballot"})', "json.loads(read_some(path, MOST), object_pairs_hook=once)"),
    # what the tool refuses to write
    (VOTES, "        if problems := self.chain(n).seal():", "        if problems := []:"),
    (VOTES, "        if found.changed or not ballot:\n            raise Changed(\"nothing was written, because something", "        if False:\n            raise Changed(\"nothing was written, because something"),
    (VOTES, "            if not (invited := ballot.judge(judge)):", "            if not (invited := ballot.judge(judge) or ballot.judges[0]):"),
    (VOTES, 'if vote["answer"] not in ballot.body["answers"]:', "if False:"),
    (VOTES, 'if thing and thing.get("sha256", thing.get("commit")) != ballot.body', "if False and thing != ballot.body"),
    (VOTES, "if sum(x.judge == judge for x in ballot.locks) >= MOST_LOCKS:", "if False:"),
    (VOTES, 'if not signed_with(read(canonical(draft)), judge["key"]):', "if False:"),
    (VOTES, "            if not ballot.closed:\n                raise VaultError(f\"ballot {n} is not closed", "            if False:\n                raise VaultError(f\"ballot {n} is not closed"),
    (VOTES, "                if not deadline or now() < deadline:", "                if False:"),
    (VOTES, 'if j["key"] == public and judge in ("", j["name"])]', 'if j["key"] == public]'),
    (VOTES, 'if twin := next((x for x in invited[:i] if same_person(a["name"], x["name"])), None):', "if twin := None:"),
    (VOTES, 'if kind != "ssh-ed25519" or not good_key(key):', "if False:"),
    (VOTES, '"reasons": tidy(vote["reasons"], known)}', '"reasons": one_line(vote["reasons"], 5000)}'),
    ("vault/sessions.py", 'Chain(self.folder / "memory", "memory", self.sealer), *self.ballots()]\n            return', 'Chain(self.folder / "memory", "memory", self.sealer)]\n            return'),
    ("vault/sessions.py", '\n                  *self.ballots()]', "]"),
    # the connector
    (CLI, "text, found = votes.show(n, judge=judge)", "text, found = votes.show(n)"),
    (CLI, "votes.open(n, [key], judge, ask=False)", "votes.open(n, [key], ask=False)"),
    (CLI, 'if ballot and not any(j == {"name": judge, "key": public_of(key, ask=False)} for j in ballot.judges):', "if False:"),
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
