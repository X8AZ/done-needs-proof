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
TESTS = ["vault/tests/test_done.py", "vault/tests/test_sessions.py", "-k", "not recover and not storage and not price and not watch"]
MUTANTS = [         # (file, what stands there, what stands there instead)
    ("vault/done.py", 'or print_of(words) != b["words"]', ""),
    ("vault/done.py", 'history.sha(there[k - 1]).hex() != s["fingerprint"]', "False"),
    ("vault/done.py", 'elif s:\n        fits_time(found, r, theirs)', 'elif s:\n        pass'),
    ("vault/done.py", "                fits_time(found, r, read(there[k - 1]))\n", ""),
    ("vault/done.py", '(theirs.chain, theirs.n, theirs.mark) != (s["id"], s["record"], s["fingerprint"])', "False"),
    ("vault/done.py", 'b.get("about") == claim.mark and all(b.get(k) == claim.body[k] for k in REPEATED)', "True"),
    ("vault/done.py", '"" if self.checkers.signed_by(r, name) else', '"" if True else'),
    ("vault/done.py", 'fits, name = signed_with(v, str(key)), print_of_key(str(key))', 'fits, name = True, print_of_key(str(key))'),
    ("vault/done.py", '"" if key in good else', '"" if True else'),
    ("vault/done.py", 'if any(r.body["verdict"] == "failed" for r in last.values())', "if False"),
    ("vault/done.py", "if same_person(checker, claim.body[\"author\"]):", "if False:"),
    ("vault/done.py", "            fits_app_row(data, claim, verdict)\n", ""),
    ("vault/done.py", 'history.sha(raws[s["record"] - 1]).hex() != s["fingerprint"]', "False"),
    ("vault/done.py", "found.changed += [(n, name + what) for n, what in aside.changed]", "pass"),
    ("vault/done.py", "vault.sealer, only=True)", "vault.sealer)"),
    ("vault/chain.py", "if len(missing) > wrong:", "if False:"),
    ("vault/chain.py", 'if s.kind == "wrong":', "if False:"),
    ("vault/chain.py", "if s.row and own > s.row + SLACK or s.block and own > s.block + DRIFT:", "if False:"),
    ("vault/chain.py", "elif s.row and own < s.row - SLACK:", "elif False:"),
    ("vault/chain.py", "elif s.block and own < s.block - LATE:", "elif False:"),
    ("vault/chain.py", "and set_back(last.ts, r.ts)", "and False"),
    ("vault/chain.py", "found.changed.append((n, str(exc)))", "pass"),
    ("vault/seals.py", "            if found.changed:\n                raise SealError(f\"the sealed history was", "            if False:\n                raise SealError(f\"the sealed history was"),
    ("vault/seals.py", 'if rows[n - 1] != raw or row["body"]["fingerprint"] != fingerprint.hex():', "if False:"),
    ("vault/seals.py", 'if row["body"]["fingerprint"] != fingerprint.hex():\n            return Standing("wrong", f"its proof', 'if False:\n            return Standing("wrong", f"its proof'),
    ("vault/seals.py", "if self.rows and self.rows.get(n, raw if n > max(self.rows) else b\"\") != raw:", "if False:"),
    ("vault/seals.py", "            if found.changed:\n                return Standing(\"wrong\", \"; \"", "            if False:\n                return Standing(\"wrong\", \"; \""),
    ("vault/seals.py", 'if not ots:\n            return Standing("waiting"', 'if not ots:\n            return Standing("sealed"'),
    ("vault/seals.py", 'if s.kind != "final" or found.bare:', "if False:"),
    ("vault/seals.py", 's.time if s.kind == "final" else 0)', "1.0)"),
    ("vault/seals.py", "self.times[-1] if self.times else 0", "0"),
    ("vault/seals.py", "or history.seal(rows[after:seal.seq], seal.ts) != seal", ""),
    ("vault/__main__.py", "if not stamper:", "if False:"),
    ("vault/__main__.py", "        if not a.send:", "        if False:"),
    ("vault/connector.py", "    return app\n", "    vault.sealer.prepare(); __import__('urllib.request').request.urlopen('http://127.0.0.1:9')\n    return app\n"),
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
