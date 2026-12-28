"""Measurements behind the numbers in README.md. Nothing is sent anywhere.

    python3 -m vault.measure secrets SET...      a planted set: a folder with session.jsonl, session.txt, answers.json, or a .json.gz of one
    python3 -m vault.measure pack FOLDER OUT.json.gz
    python3 -m vault.measure logs FILE...        [--piece=BYTES] time and size on real logs; prints totals only, never their content
    python3 -m vault.measure memory OUT.txt      make a memory of 100 made-up checked lessons, time it, write its index to OUT.txt
    python3 -m vault.measure history [N]         what the sealed history costs: N rows (1,000), one "done" on top, and a look at it
    python3 -m vault.measure words LOG           print what was said and shown in a session, without the log's own bookkeeping
"""

from __future__ import annotations

import gzip
import json
import lzma
import os
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from vault.memory import Memory, ssh_keygen
from vault.redact import Cleaner
from vault.sessions import PIECE, Vault, lines_of

FILES = ("session.jsonl", "session.txt")


def load_set(where: str) -> dict:
    path = Path(where)
    if path.is_dir():
        return {name: (path / name).read_text() for name in FILES} | {"answers": json.loads((path / "answers.json").read_text())}
    return json.loads(gzip.decompress(path.read_bytes()))


def plain(name: str, text: str) -> str:
    """The text as a reader sees it: for JSON lines, every string decoded."""
    if not name.endswith(".jsonl"):
        return text
    out = []

    def walk(thing):
        if isinstance(thing, dict):
            for k, v in thing.items():
                out.append(k)
                walk(v)
        elif isinstance(thing, list):
            for v in thing:
                walk(v)
        else:
            out.append(str(thing))
    for line in text.splitlines():
        if line.strip():
            walk(json.loads(line))
    return "\n".join(out)


def score(data: dict) -> dict:
    """A secret counts as found only if no part of it that matters is left: for one of several lines, every line must be gone."""
    after, before, removed = {}, {}, []
    for name in FILES:
        lines, gone = Cleaner("jsonl" if name.endswith("l") else "text").feed(data[name].splitlines(keepends=True))
        before[name], after[name] = plain(name, data[name]), plain(name, "".join(lines))
        removed += gone
    rows, broken = [], []
    for s in data["answers"]["secrets"]:
        values = s["value"] if isinstance(s["value"], list) else [s["value"]]
        if not all(v in before[s["file"]] for v in values):
            broken.append(s["kind"])
            continue
        rows.append({**{k: s[k] for k in ("file", "kind", "where", "difficulty")}, "found": not any(v in after[s["file"]] for v in values)})
    kept = []
    for h in data["answers"]["harmless"]:
        if h["value"] in before[h["file"]]:
            kept.append({"file": h["file"], "kind": h["kind"], "kept": after[h["file"]].count(h["value"]) == before[h["file"]].count(h["value"])})
    return {"secrets": rows, "harmless": kept, "not in the file": broken, "removals": len(removed)}


def secrets(where: list[str], show: bool) -> dict:
    out = {}
    for w in where:
        s = score(load_set(w))
        by = Counter((r["difficulty"], r["found"]) for r in s["secrets"])
        levels = {d: f"{by[d, True]} of {by[d, True] + by[d, False]}" for d in ("plain", "awkward", "very hard")}
        out[w] = {"found": sum(r["found"] for r in s["secrets"]), "secrets": len(s["secrets"]), "by difficulty": levels,
                  "harmless kept": sum(r["kept"] for r in s["harmless"]), "harmless": len(s["harmless"]), "removals": s["removals"],
                  "not in the file": len(s["not in the file"])}
        if show:
            out[w]["missed"] = [r for r in s["secrets"] if not r["found"]]
            out[w]["wrongly removed"] = [r for r in s["harmless"] if not r["kept"]]
    return out


def cpu() -> float:
    """Seconds of processor time, of this program and of the age programs it started. Unlike the clock, a busy machine does not inflate it much."""
    t = os.times()
    return t.user + t.system + t.children_user + t.children_system


def words(raw: bytes) -> str:
    out = []

    def content(c):
        if isinstance(c, str):
            out.append(c)
        for b in c if isinstance(c, list) else []:
            if isinstance(b, dict):
                out.extend(v for k, v in b.items() if k in ("text", "thinking") and isinstance(v, str))
                if "input" in b:
                    out.append(json.dumps(b["input"], ensure_ascii=False))
                content(b.get("content"))
    for line in raw.splitlines():
        try:
            thing = json.loads(line)
            content(thing["message"]["content"])
        except (ValueError, KeyError, TypeError):
            continue
    return "\n".join(out)


def held(raw: bytes) -> int:
    """The most tokens the model itself reported holding at once in this session."""
    most = 0
    for line in raw.splitlines():
        try:
            u = json.loads(line)["message"]["usage"]
            most = max(most, sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return most


def logs(files: list[str], piece: int = PIECE) -> dict:
    """Totals only: nothing in the result says what is in the logs."""
    t = Counter()
    kinds, sizes, tokens = Counter(), [], []
    with tempfile.TemporaryDirectory() as tmp:
        vault = Vault(Path(tmp) / "v")
        vault.init(Path(tmp) / "recovery.key")
        for f in files:
            raw = Path(f).read_bytes()
            at = cpu()
            _, removed = Cleaner("jsonl").feed(lines_of(raw))
            t["seconds to find secrets"] += cpu() - at
            at = cpu()
            s = vault.start(f, "jsonl")
            added = vault.add(s, last=True, piece=piece)
            t["seconds for everything"] += cpu() - at
            at = cpu()
            assert vault.verify(s).changed == []
            t["seconds to check and unlock"] += cpu() - at
            t["bytes"] += len(raw)
            t["locked bytes"] += added.locked
            t["pieces"] += added.pieces
            t["bytes as one xz file, not locked"] += len(lzma.compress(raw, preset=6))
            t["bytes of words"] += len(words(raw).encode())
            t["removals"] += len(removed)
            t["different values removed"] += len({r.number for r in removed})
            t["logs with a removal"] += bool(removed)
            kinds.update(r.kind if not r.kind.startswith("value of") else "value under a secret name" for r in removed)
            sizes.append((len(raw), added.locked))
            tokens.append(held(raw))
            vault.destroy(s)
    mb = t["bytes"] / 1e6
    return {"logs": len(files), "piece size": piece, **{k: round(v, 2) for k, v in t.items()},
            "for each MB of log": {k: round(t[k] / mb, 3) for k in ("seconds to find secrets", "seconds for everything", "seconds to check and unlock")}
            | {"locked KB": round(t["locked bytes"] / 1e3 / mb, 1), "removals": round(t["removals"] / mb, 1)},
            "median log": {"bytes": int(statistics.median(a for a, _ in sizes)), "locked bytes": int(statistics.median(b for _, b in sizes)),
                           "tokens the model held at most": int(statistics.median(tokens))},
            "tokens the model held at most, all logs": sum(tokens), "removals by kind": dict(kinds.most_common())}


def memory(out: str, n: int = 100) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["DONE_VAULT_STATE"] = f"{tmp}/state"     # not in the user's own home folder
        vault, key = Vault(Path(tmp) / "v"), Path(tmp) / "bob"
        vault.init(Path(tmp) / "recovery.key")
        subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        m = Memory(vault.folder, vault.sealer)
        m.trust("bob", f"{key}.pub")
        parts = ("the parser", "the build", "the date code", "the cache", "the release script"), ("fails when", "is slow when", "is safe when", "needs a retry when"), \
            ("the input is empty.", "two runs start at once.", "the locale is not English.", "the disk is nearly full.", "the clock moves back.")
        for i in range(n):
            text = f"In module {i}, {parts[0][i % 5]} {parts[1][i % 4]} {parts[2][i // 5 % 5]} Seen in {i % 7 + 2} runs out of 10."
            r = m.save(text, f"runs/{i:03}/output.txt", "ann")
            m.judge(r.n, "passed", "bob", key, "ran it again")
        m = Memory(vault.folder, vault.sealer)              # as a new session would, with nothing remembered
        at = time.perf_counter()
        text = m.load()
        spent = time.perf_counter() - at
        Path(out).write_text(text)
        return {"checked lessons": n, "blocks": 2 * n, "index bytes": len(text.encode()), "lessons shown": text.count("\n["), "seconds to check and load": round(spent, 2),
                "everything, bytes": len(m.load(10**7).encode())}


def history(n: int = 1000) -> dict:
    from vault.base import sha                              # here, because rescore.py runs this file beside an old copy that has no such parts
    from vault.done import Claims
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["DONE_VAULT_STATE"] = f"{tmp}/state"
        vault, times = Vault(Path(tmp) / "v"), []
        vault.init(Path(tmp) / "recovery.key")
        for i in range(n):
            at = time.perf_counter()
            vault.sealer.seal(sha(str(i).encode()), sha(b"one"))
            times.append(time.perf_counter() - at)
        log = Path(tmp) / "log.txt"
        log.write_text("working\n" * 100)
        vault = Vault(vault.folder)                         # as a new program would
        session = vault.start(log)
        vault.add(session)
        out, claims = {"rows": n, "ms to seal one record, median": round(1000 * statistics.median(times), 1)}, Claims(Vault(vault.folder))
        for what, step in (("ms for one done, with its session", lambda: claims.seal("The work is done now", "", "ann", session)),
                           ("ms to check it, in a new program", lambda: Claims(Vault(vault.folder)).verify(1))):
            at = time.perf_counter()
            step()
            out[what] = round(1000 * (time.perf_counter() - at))
        return out


def main(argv: list[str]) -> int:
    what, rest = argv[0] if argv else "", argv[1:]
    if what == "secrets" and rest:
        show = "--missed" in rest
        print(json.dumps(secrets([r for r in rest if r != "--missed"], show), indent=1))
    elif what == "pack" and len(rest) == 2:
        Path(rest[1]).write_bytes(gzip.compress(json.dumps(load_set(rest[0])).encode(), mtime=0))
    elif what == "logs" and rest:
        size = int(rest.pop(0).partition("=")[2]) if rest[0].startswith("--piece=") else PIECE
        print(json.dumps(logs(rest, size), indent=1))
    elif what == "memory" and rest:
        print(json.dumps(memory(rest[0]), indent=1))
    elif what == "history":
        print(json.dumps(history(*map(int, rest)), indent=1))
    elif what == "words" and rest:
        print(words(Path(rest[0]).read_bytes()))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
