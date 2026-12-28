"""Switch off the checks behind a sealed "done" one at a time, and see whether the tests notice.   python3 -m vault.tests.mutants [NUMBER...]

Each change is made in a copy of this repository, never here. A change that no test notices is a check that nothing holds up. Writes
vault/results/claim_mutants.json when all of them were run."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parents[2]
TESTS = ["vault/tests/test_attacks.py", "vault/tests/test_attacks_2.py", "vault/tests/test_done.py", "vault/tests/test_sessions.py", "-k", "not recover and not storage and not price and not watch and not test_11_a_line and not test_everything"]
MUTANTS = [         # (file, what stands there, what stands there instead)
    ("vault/done.py", 'or print_of(words) != claim.body["words"]:\n        found.changed', "or False:\n        found.changed"),
    ("vault/done.py", 'history.sha(there[k - 1]).hex() != s["fingerprint"]', "False"),
    ("vault/done.py", 'elif s:\n        fits_time(found, r, theirs)', 'elif s:\n        pass'),
    ("vault/done.py", "                    fits_time(found, r, records_then[-1])\n", "                    pass\n"),
    ("vault/done.py", '(theirs.chain, theirs.n, theirs.mark) != (s["id"], s["record"], s["fingerprint"])', "False"),
    ("vault/done.py", 'b["about"] == claim.mark and all(b[k] == claim.body[k] for k in REPEATED)', "True"),
    ("vault/done.py", '"" if self.checkers.signed_by(r, name) else', '"" if True else'),
    ("vault/done.py", "if signed_with(v, t.key)), None)", "if True), None)"),
    ("vault/done.py", 'if any(v.record.body["verdict"] == "failed" for v in last.values())', "if False"),
    ("vault/done.py", 'if same_person(checker, claim.body["author"]):', "if False:"),
    ("vault/done.py", "                said += fits_app_row(Path(evidence).read_bytes(), claim, verdict)\n", "                pass\n"),
    ("vault/done.py", 'history.sha(raws[s["record"] - 1]).hex() != s["fingerprint"]', "False"),
    ("vault/done.py", "        found.add(aside, record.n, ", "        (lambda *x: None)(aside, record.n, "),
    ("vault/done.py", "vault.sealer, only=True, at", "vault.sealer, at"),
    ("vault/chain.py", "if len(missing) > wrong:", "if False:"),
    ("vault/chain.py", 'if s.kind == "wrong":', "if False:"),
    ("vault/chain.py", "if s.row and own > s.row + SLACK or s.block and own > s.block + DRIFT:", "if False:"),
    ("vault/chain.py", "elif s.row and own < s.row - SLACK:", "elif False:"),
    ("vault/chain.py", "elif s.block and own < s.block - LATE:", "elif False:"),
    ("vault/chain.py", "and set_back(last.ts, r.ts)", "and False"),
    ("vault/chain.py", "                    found.changed.append((n, str(exc)))", "                    pass"),
    ("vault/seals.py", "            if found.changed:\n                raise SealError(f\"the sealed history was", "            if False:\n                raise SealError(f\"the sealed history was"),
    ("vault/seals.py", 'if rows[n - 1] != raw or row["body"]["fingerprint"] != fingerprint.hex():', "if False:"),
    ("vault/seals.py", 'if row["body"]["fingerprint"] != fingerprint.hex():\n            return Standing("wrong", f"its proof', 'if False:\n            return Standing("wrong", f"its proof'),
    ("vault/seals.py", "if self.rows and self.rows.get(n, raw if n > max(self.rows) else b\"\") != raw:", "if False:"),
    ("vault/seals.py", "            if found.changed:\n                return Standing(\"wrong\", \"; \"", "            if False:\n                return Standing(\"wrong\", \"; \""),
    ("vault/seals.py", 'if not ots:\n            return Standing("waiting"', 'if not ots:\n            return Standing("sealed"'),
    ("vault/seals.py", 'if s.kind != "final" or found.bare:', "if False:"),
    ("vault/seals.py", 'self.times[n - 1], s.time if s.kind == "final" else 0', "self.times[n - 1], 1.0"),
    ("vault/seals.py", "self.times[-1] if self.times else 0", "0"),
    ("vault/seals.py", "or history.seal(rows[after:seal.seq], seal.ts) != seal", ""),
    ("vault/__main__.py", "if not stamper:", "if False:"),
    ("vault/__main__.py", "        if not a.send:", "        if False:"),
    ("vault/connector.py", "    return app\n", "    vault.sealer.prepare(); __import__('urllib.request').request.urlopen('http://127.0.0.1:9')\n    return app\n"),
    # what was added after the first attack from outside
    ("vault/done.py", 'fits(COMMIT, b["commit"]) and fits(NAME, b["author"])', "True"),
    ("vault/done.py", 'and fits(SESSION, s["id"]) and fits(MARK, s["fingerprint"])', ""),
    ("vault/done.py", 'text_of(b["repository"], 300)', "True"),
    ("vault/done.py", 'fits(NAME, b["checker"]) and text_of(b["how"], MOST_HOW)', "True"),
    ("vault/done.py", "if fits(PLAIN_ADDRESS, repository) else quoted(repository, 300)", ""),
    ("vault/chain.py", "one_line(x, 700)", "x"),
    ("vault/__main__.py", "builtins.print(*map(plain, text), **options)", "builtins.print(*text, **options)"),
    ("vault/chain.py", "            if not damaged:\n                found.changed.append((len(raws) + 1, str(exc)))", "            pass"),
    ("vault/done.py", "        if not lines and not found.changed:", "        if False:"),
    ("vault/done.py", "found.add(Findings(own.changed, own.open, [], own.dates), r.n, \"\")", "pass"),
    ("vault/done.py", "        if not claim or words and print_of(words)", "        if False and print_of(words)"),
    ("vault/done.py", "        if not words:\n            raise VaultError(f\"nothing was signed", "        if False:\n            raise VaultError(f\"nothing was signed"),
    ("vault/done.py", "sorted(verdicts, key=lambda v: v.record.n)", "verdicts"),
    ("vault/done.py", "    if other and not same_person(signer.file, checker):", "    if False:"),
    ("vault/done.py", "    if same_person(signer.file, author):", "    if False:"),
    ("vault/done.py", "raws, own = shared.chain.raws(), shared.verify()", "raws, own = shared.chain.raws(), Findings()"),
    ("vault/chain.py", "if of and s.of and s.of != of.hex():", "if False:"),
    ("vault/done.py", "if repository and not (len(repository) <= 300 and REPOSITORY.fullmatch(repository)):", "if False:"),
    ("vault/done.py", "if x and x.kind == \"done\" and x.n not in seen and shaped(x) and (like := alike(text(x.n), mine)):", "if False:"),
    ("vault/done.py", "while n := at.body[\"replaces\"]:", "while (n := 0):"),
    ("vault/seals.py", "if self.kept and n > self.reach else \"\"", "if False else \"\""),
    ("vault/__main__.py", "        print(f\"NOT YET SEALED: {p}\")", "        pass"),
    ("vault/__main__.py", "    return 3 if problems else 0", "    return 0"),
    ("vault/done.py", "tidy(claim, known), one_line", "tidy(claim), one_line"),
    ("vault/done.py", " tidy(how, known)\n        if verdict", " tidy(how)\n        if verdict"),
    ("vault/done.py", 'or re.search(r"(?<!//git)(?<!^git)@", repository)', ""),
    ("app/stamp.py", "if steps > MOST_STEPS or ends > MOST_ENDS or named > MOST_BLOCKS:", "if False:"),
    ("vault/done.py", "if commit and not WHOLE.fullmatch(commit):", "if False:"),
    ("vault/done.py", "(a SHORT id: another commit can be made that fits it)", ""),
    ("vault/sessions.py", "        if rows:\n            found.changed.append((0,", "        if False:\n            found.changed.append((0,"),
    ("vault/done.py", '", who is not its author."', '"."'),
    ("vault/done.py", "new = [p for p in pieces if p > before]", "new = pieces[-1:]"),
    ("vault/done.py", "if (pieces := claim.body[\"session\"][\"pieces\"]) and pieces[1] != there:", "if False:"),
    ("vault/done.py", "if not isinstance(thing, dict) or set(thing) != names:", "if False:"),
    ("vault/done.py", "if len(out := dict(pairs)) != len(pairs):", "if len(out := dict(pairs)) < 0:"),
    ("vault/seals.py", 'set(p) != {"row", "stamp"} or ', ""),
    ("vault/done.py", "    if len(set(numbers)) != len(numbers):", "    if False:"),
    ("vault/done.py", "if mine and mine != repo.lower() and", "if False and"),
    ("vault/done.py", 'in ("Cc", "Cs", "Zl", "Zp")', 'in ("Cc", "Zl", "Zp")'),
    # and after the second one
    ("vault/memory.py", "            if not m or not NAME.fullmatch(m[1])", "            if not m:\n                continue\n            if not NAME.fullmatch(m[1])"),
    ("vault/memory.py", " or m[3] in out.values() or any(same_person(m[1], x) for x in out)", ""),
    ("vault/memory.py", "signed_with(record, checkers[name])", "any(signed_with(record, x.split()[-1]) for x in self.trusted.read_text().splitlines() if x.split()[-1:] and x[:1] != '#')"),
    ("vault/base.py", "        with self.lock():\n", "        if True:\n"),
    ("vault/base.py", "        with self.lock(reading=True):\n", "        if True:\n"),
    ("vault/sessions.py", "    @alone\n    def close(", "    def close("),
    ("vault/sessions.py", "        if not self.is_open(session):                       #", "        if False:                       #"),
    ("vault/chain.py", "proven = [int(p.name) for p in proofs.iterdir()", "proven = []; [int(p.name) for p in proofs.iterdir()"),
    ("app/store.py", 'if row["kind"] == "sealed" and row["body"] == {"fingerprint": fingerprint, "history": of}:', "if False:"),
    ("vault/seals.py", "return [raw for raw in self.load() if history_of(raw) == history.hex()]", "return [self.rows[n - 1] for (_, of), n in self.index.items() if of == history.hex()]"),
    ("vault/sessions.py", "MOST if most is None else max(most - total, 0)", "MOST"),
    ("vault/age.py", "    if not SECRET.fullmatch(secret):", "    if False:"),
    ("vault/base.py", "        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):", "        if False:"),
    ("vault/base.py", "if c in BLANK or c in", "if c in"),
    ("vault/base.py", "if always or MAY_BE_THEIRS.search(line)", "if False"),
    ("vault/memory.py", "    x, y = looks(a), looks(b)", "    return ''"),
    ("vault/done.py", "        lines.sort(key=lambda x: x[0] != FAILED)", "        pass"),
    ("vault/memory.py", "        if (found := self.check()).changed:\n            raise Changed(\"NOT SHOWN", "        if False:\n            raise Changed(\"NOT SHOWN"),
    ("vault/memory.py", "        if not key and (name := ", "        if False and (name := "),
    ("vault/memory.py", "        if now == UNREADABLE:", "        if False:"),
    ("vault/memory.py", "for t in trusted if t not in fresh or t not in unsaid)", "for t in trusted)"),
    ("vault/memory.py", "for t in [*fresh, *(t for t in trusted if t not in fresh)]:", "for t in trusted:"),
    ("vault/sessions.py", 'source | {"log": ""})', 'source | {"log": "", "known": ""})'),
    ("vault/sessions.py", "values += [value, line] if len(line := one_line(value, 10**6)) >= 4 else [value]", "values += [value]"),
    ("app/stamp.py", "        if not self.explorer:\n            return", "        if merkle_root in self.known or not self.explorer:\n            return"),
    ("vault/done.py", 'elif one_line(words["text"], MOST_WORDS) != words["text"]:', "elif False:"),
    ("vault/done.py", "mark = hashlib.sha256(salt.encode())", "mark = hashlib.sha256()"),
    ("vault/seals.py", "        try:\n            return self.waiting()\n", "        try:\n            raise ValueError\n"),
    ("vault/__main__.py", "    if name not in vault.sessions():\n", "    if True:\n"),
]


def one(n: int, folder: Path) -> dict:
    file, old, new = MUTANTS[n - 1]
    text = (ROOT / file).read_text()
    if text.count(old) != 1:
        raise SystemExit(f"change {n}: its text stands {text.count(old)} times in {file}, not once")
    (folder / file).write_text(text.replace(old, new))
    p = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *TESTS], cwd=folder, capture_output=True, text=True)
    (folder / file).write_text(text)
    red = [x.split("::")[1].split(" - ")[0] for x in p.stdout.splitlines() if x.startswith("FAILED")]
    return {"n": n, "file": file, "was": old, "became": new, "noticed by": red[0] if red else ""}


def main(chosen: list[int]) -> int:
    folder = Path(tempfile.mkdtemp()) / "copy"
    shutil.copytree(ROOT, folder, ignore=shutil.ignore_patterns(".git", "__pycache__", "planted_*"))
    out = []
    for n in chosen or range(1, len(MUTANTS) + 1):
        out.append(one(n, folder))
        print(n, out[-1]["noticed by"] or "NOBODY NOTICED: " + out[-1]["was"], flush=True)
    shutil.rmtree(folder.parent)
    if not chosen:
        (ROOT / "vault/results/claim_mutants.json").write_text(json.dumps(out, indent=1) + "\n")
    return 0 if all(x["noticed by"] for x in out) else 1


if __name__ == "__main__":
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.exit(main([int(a) for a in sys.argv[1:]]))
