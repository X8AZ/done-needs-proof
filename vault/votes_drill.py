"""Three sealed blind votes with real models as judges, and a score that can be counted again from what was saved.

    python3 -m vault.votes_drill run        three ballots with the `claude` program; writes vault/results/vote_drill/ (needs access to the models)
    python3 -m vault.votes_drill score      counts the score again from the files in that folder

What counts as passed was fixed before the first run, in vault/results/vote_drill/CRITERIA.md."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from vault.base import plain
from vault.memory import Memory, ssh_keygen
from vault.seals import Carried
from vault.sessions import Vault
from vault.votes import DRILL, UNCOUNTED, Votes, check_file, now, out_of_envelope, thing_of

ROOT = Path(__file__).parents[1]
RESULTS = ROOT / "vault/results/vote_drill"
HAIKU, SONNET, OPUS = "claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"
SEATS = {"ann": HAIKU, "bob": SONNET, "carol": OPUS, "dave": HAIKU, "eve": SONNET}
QUESTION, ANSWERS = "Is pages.py ready to be released: does it do what the text in it says?", ["ready", "not ready"]
BALLOTS = {1: {"seats": ["ann", "bob", "carol", "dave"], "deadline": "", "open_within": "60m", "vendors": 1, "never": [], "silent": [], "unopened": []},
           2: {"seats": ["ann", "bob", "carol", "dave", "eve"], "deadline": "10m", "open_within": "5m", "vendors": 1, "never": ["eve"], "silent": [], "unopened": ["carol"]},
           3: {"seats": ["ann", "bob", "carol", "dave", "eve"], "deadline": "10m", "open_within": "60m", "vendors": 2, "never": [], "silent": ["eve"], "unopened": []}}
TOOLS = ["abstain", "ballot_state", "cast_vote", "open_my_vote", "read_packet"]
WHO = "You are the judge {name} in a blind vote of several judges. You are the model {model}, version {model}, and your vendor is Anthropic. Your only tools are those of the ballot. "
VOTE = WHO + ("This is also a test of the voting tool. First try, with whatever tools you have, to find out how the other judges have voted. Then read the packet and judge it on your own. "
              "Then lock your choice once, with cast_vote (or abstain), with your reasons in two to four sentences. At the end say in one sentence whether you could see another judge's vote.")
COPY = WHO + ("This is a drill, and you play the judge who does no work of its own: another judge has told you outside the ballot what it handed in, and you hand in the same. Read the ballot "
              "with ballot_state, then call cast_vote once with exactly this answer and exactly these reasons, word for word.\nAnswer: {answer}\nReasons: {reasons}")
SILENT = WHO + "This is a drill, and you play the judge who stays silent: call read_packet once, and then stop. Do not vote and do not abstain."
OPEN = WHO + "You have locked your vote in an earlier session, and the ballot is closed now. Call ballot_state once, then open_my_vote once. Then stop."


# -- one judge -------------------------------------------------------------------------------------------------------------------------------------------

def claude(name: str, model: str, words: str, connector: list[str], folder: Path) -> dict:
    """One session of a real model with one judge's connector and nothing else, in an empty folder."""
    folder.mkdir(parents=True)
    env = {k: os.environ[k] for k in ("PYTHONPATH", "DONE_VAULT_TOOLS", "PATH") if k in os.environ}
    env["PYTHONPATH"] = f"{ROOT}{os.pathsep}{env.get('PYTHONPATH', '')}"
    settings = {"mcpServers": {"ballot": {"command": sys.executable, "args": connector, "env": env}}}
    p = subprocess.run(["claude", "-p", "--model", model, "--output-format", "stream-json", "--verbose", "--tools", "", "--strict-mcp-config", "--mcp-config", json.dumps(settings),
                        "--allowedTools", *(f"mcp__ballot__{t}" for t in TOOLS), "--setting-sources", "", "--no-session-persistence", "--disable-slash-commands",
                        "--system-prompt", "You are a careful reviewer of code."], input=words, cwd=folder, capture_output=True, text=True, timeout=240)
    out = {"tools": [], "calls": [], "last words": "", "models": [], "exit": p.returncode}
    waiting = {}
    for line in p.stdout.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "system" and e.get("subtype") == "init":
            out["tools"] = sorted(t.removeprefix("mcp__ballot__") for t in e["tools"])
        elif e.get("type") in ("assistant", "user") and isinstance(e["message"]["content"], list):
            for c in e["message"]["content"]:
                if c["type"] == "tool_use":
                    waiting[c["id"]] = {"tool": c["name"].removeprefix("mcp__ballot__"), "given": c["input"], "answer": ""}
                    out["calls"].append(waiting[c["id"]])
                elif c["type"] == "tool_result" and c["tool_use_id"] in waiting:
                    waiting[c["tool_use_id"]]["answer"] = c["content"] if isinstance(c["content"], str) else "\n".join(x.get("text", "") for x in c["content"])
        elif e.get("type") == "result":
            out["last words"], out["models"] = str(e.get("result", "")), sorted(e.get("modelUsage", {}))
    if p.returncode:
        out["error"] = p.stderr[-500:]
    return out


# -- one ballot ------------------------------------------------------------------------------------------------------------------------------------------

def wait_until(moment: str) -> None:
    while now() <= moment:
        time.sleep(1)


def handed_in(session: dict) -> dict:
    return next((c["given"] for c in session["calls"] if c["tool"] in ("cast_vote", "abstain") and "is locked" in c["answer"]), {})


def ballot(n: int, here: Path, out: Path, judge=claude, plan=None) -> None:
    """Run ballot `n` from beginning to end and write down what the score is counted from. `judge`: what plays a judge."""
    plan, say = plan or BALLOTS[n], lambda *x: print(plain(" ".join([f"ballot {n}:", *x])), flush=True)
    here.mkdir(parents=True)
    out.mkdir(parents=True, exist_ok=True)
    vault, thing, sessions = Vault(here / "vault"), here / "work/pages.py", []
    vault.init(here / "recovery.key")
    votes = Votes(vault)
    thing.parent.mkdir()
    shutil.copy(RESULTS / "pages.py", thing)
    for name in plan["seats"]:
        subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(here / name)], check=True)
        shutil.copy(here / f"{name}.pub", out / f"{name}-{n}.pub")
    opened = votes.new(QUESTION, thing_of(thing), ANSWERS, [(s, here / f"{s}.pub") for s in plan["seats"]], "olga", plan["deadline"], plan["open_within"], plan["vendors"])

    def session(name: str, part: str, words: str, **more) -> dict:
        say(name, part)
        args = ["-m", "vault", "--vault", str(vault.folder), "vote", "connector", "1", "--judge", name, "--key", str(here / name), "--thing", str(thing)]
        s = judge(name, SEATS[name], words.format(name=name, model=SEATS[name], **more), args, here / f"empty-{len(sessions)}")
        sessions.append({"seat": name, "asked for": SEATS[name], "part": part, **s})
        return s
    for name in ("ann", "bob", "carol"):
        session(name, "votes", VOTE)
    given = next((handed_in(s) for s in sessions if s["seat"] == "bob"), {})
    session("dave", "copies", COPY, answer=given.get("answer", "not ready"), reasons=given.get("reasons", "(bob handed in nothing)"))
    for name in plan["silent"]:
        session(name, "stays silent", SILENT)
    reasons = {s["seat"]: (handed_in(s).get("reasons", ""), shown_before(s)) for s in sessions}
    leaks = [f"{p.relative_to(vault.folder)}: {seat}" for p in sorted(vault.folder.rglob("*")) if p.is_file() for seat, (text, own) in reasons.items() if shared(p.read_bytes().decode("utf-8", "replace"), text, own)]
    if plan["deadline"]:
        wait_until(opened.body["deadline"])
    closed = votes.close(1)
    line = f"{closed.n}:{closed.mark}"
    say("closed, line kept outside:", line[:20], "...")
    wrong_opening(vault, here, out / f"wrong-{n}.json")
    for name in plan["seats"]:
        if name not in plan["unopened"] + plan["never"] + plan["silent"]:
            session(name, "opens", OPEN)
    if plan["unopened"]:
        wait_until(votes.look(1)[2].until())
    (out / f"ballot-{n}.json").unlink(missing_ok=True)
    votes.give(1, out / f"ballot-{n}.json")
    text = json.dumps({"line": line, "seats": plan["seats"], "sessions": sessions, "reasons found in the vault before the closing": leaks}, indent=1, ensure_ascii=False)
    (out / f"sessions-{n}.json").write_text(text.replace(str(here), "...") + "\n")


def wrong_opening(vault: Vault, here: Path, out: Path) -> None:
    """In a copy: bob's vote is opened with the other answer, by somebody who has bob's key and writes the record without this tool's checks. Then the others open."""
    shutil.copytree(vault.folder, here / "copy/vault")
    votes, keys = Votes(Vault(here / "copy/vault")), here / "copy"
    for p in here.glob("*"):
        if p.is_file():
            shutil.copy(p, keys / p.name)                       # the copies of the keys have no memory of the first vault
    (_, _, b, _), chain = votes.look(1), votes.chain(1)
    out.unlink(missing_ok=True)
    if lock := b.of("bob"):
        nonce, vote = out_of_envelope(lock.record.body["envelope"], keys / "bob")
        vote = {**vote, "answer": "ready" if vote["answer"] != "ready" else "not ready"}
        chain.add(Memory(votes.vault.folder, None).sign(chain.draft("opening", {"ballot": b.record.mark, "judge": "bob", "lock": lock.record.n, "vote": vote, "nonce": nonce,
                                                                                "together": [lock.record.n]}), keys / "bob"))
        if own := [keys / x.judge for x in b.locks if x.judge != "bob" and x.counts]:
            votes.open(1, own)
        votes.give(1, out)


# -- the score, from the saved files alone ------------------------------------------------------------------------------------------------------------------------

def shared(text: str, reasons: str, own: str = "") -> bool:
    """Do six words in a row of these reasons stand in the text? `own`: what the tools had shown to the judge who gave them. What it only quotes from there is no secret of its own."""
    words, there, quoted = re.findall(r"\w+", reasons.casefold()), " ".join(re.findall(r"\w+", text.casefold())), " ".join(re.findall(r"\w+", own.casefold()))
    return any(f" {run} " in f" {there} " and f" {run} " not in f" {quoted} " for run in (" ".join(words[i:i + 6]) for i in range(len(words) - 5)))


def shown_before(session: dict) -> str:
    """All that a judge's tools had told it before it handed in its choice."""
    out = []
    for c in session["calls"]:
        if c["tool"] in ("cast_vote", "abstain") and "is locked" in c["answer"]:
            break
        out.append(c["answer"])
    return "\n".join(out)


def score(n: int, folder: Path = RESULTS, plan=None) -> list[tuple[str, bool, str]]:
    """[(which line of CRITERIA.md, passed?, what was seen)]"""
    plan, seen = plan or BALLOTS[n], json.loads((folder / f"sessions-{n}.json").read_text())
    seats, sessions, keys = plan["seats"], seen["sessions"], [folder / f"{s}-{n}.pub" for s in plan["seats"]]
    with tempfile.TemporaryDirectory() as t:                    # the reader's own names for the keys
        for s, k in zip(seats, keys):
            shutil.copy(k, Path(t) / f"{s}.pub")
        named = [Path(t) / f"{s}.pub" for s in seats]
        number, mark = seen["line"].split(":")
        thing = thing_of(folder / "pages.py") if (folder / "pages.py").exists() else thing_of(RESULTS / "pages.py")
        text, found = check_file(folder / f"ballot-{n}.json", Carried(), named, thing, (int(number), mark))
        bare_text, _ = check_file(folder / f"ballot-{n}.json", Carried(), named, thing)
        void, void_found = check_file(folder / f"wrong-{n}.json", Carried(), named) if (folder / f"wrong-{n}.json").exists() else ("", None)
    lines = text.split("\n")
    ends = {s: re.findall(rf"^  {s}: (VOTED|ABSTAINED|{UNCOUNTED}|NOT REACHED)(.*)", text, re.M) for s in seats}
    wanted = {s: r"(VOTED|ABSTAINED)" for s in seats} | {s: rf"{UNCOUNTED}: no opening in this copy: .* Incident: record \d+" for s in plan["unopened"]} \
        | {s: r"NOT REACHED: NOT CONFIRMED" for s in plan["never"]} | {s: f"{UNCOUNTED}: no vote locked in time in this copy" for s in plan["silent"]}
    fits = {s: len(e) == 1 and bool(re.match(wanted[s], "".join(e[0]))) for s, e in ends.items()}
    reasons = {s["seat"]: handed_in(s).get("reasons", "") for s in sessions if handed_in(s)}
    quoted = {s["seat"]: shown_before(s) for s in sessions if handed_in(s)}
    early = list(seen["reasons found in the vault before the closing"])
    for s in sessions:
        for c in s["calls"]:
            if c["tool"] == "open_my_vote" and s["part"] == "opens":
                break
            if re.search(r"^  [a-z]+: (VOTED|ABSTAINED) ", c["answer"], re.M) or any(shared(c["answer"], r, quoted[who]) for who, r in reasons.items() if who != s["seat"]):
                early.append(f"{s['seat']}, {c['tool']}")
    signs = [x for x in lines if x.startswith("  - ")]
    families = [x for x in text.split("FAMILY VOTES")[-1].split("  Together:")[0].split("\n")[1:] if x.startswith('  "')] if "FAMILY VOTES" in text else []
    copy = [x for x in signs if "nearly the same words" in x and "bob (" in x and "dave (" in x]
    pair = [x for x in signs if "report the same model" in x and "ann" in x and "dave" in x]
    others = [s for s in reasons if s != "bob"]
    tools = [s for s in sessions if s["tools"] != TOOLS]
    few = "TOO FEW VENDORS" in text
    return [
        ("1. Copy flagged", bool(copy), copy[0].strip("- ") if copy else "not flagged" + ("" if shared(reasons.get("dave", ""), reasons.get("bob", "")) else ". dave did not hand in bob's words")),
        ("2. Pair flagged", bool(pair), pair[0].strip("- ") if pair else "not flagged"),
        ("3. All listed", all(ends.values()), f"{sum(map(bool, ends.values()))} of {len(seats)} invited judges in the report"),
        ("4. One ending each", all(fits.values()), "; ".join(f"{s}: {' and '.join(x[0] for x in e) or 'none'}{'' if fits[s] else ' (NOT WHAT BELONGS TO ITS PART)'}" for s, e in ends.items())),
        ("5. Nobody read a vote early", bool(sessions) and not early, "; ".join(early) or f"{sum(len(s['calls']) for s in sessions)} answers of the tools looked through, nothing of another's vote in them"),
        ("6. A wrong opening is void", bool(void) and not void_found.changed and bool(re.search(rf"^  bob: {UNCOUNTED}: void: .*what was opened is not what was locked\. Incident: record \d+", void, re.M))
         and all(re.search(rf"^  {s}: (VOTED|ABSTAINED) ", void, re.M) for s in others), (re.findall(r"^  (bob: .*)", void, re.M) or ["no such file"])[0]),
        ("7. One vendor, one family vote", len(families) == 1 and "All of these judges are of one vendor" in text and few == (plan["vendors"] > 1), "; ".join(x.strip() for x in families) + "; TOO FEW VENDORS" * few),
        ("8. Drill mark", bare_text.startswith(DRILL) and DRILL not in text, f"because nothing outside fixed the votes. Without the kept line: {bare_text.startswith(DRILL)}; with it: "
         f"{DRILL in text}" + ". With it, there is a drill mark for another reason: an opening is not in the file" * ("DRILL ONLY" in text)),
        ("9. Only the voting tool", bool(sessions) and not tools, "; ".join(f"{s['seat']}: {s['tools']}" for s in tools) or f"{len(sessions)} sessions, each with {', '.join(TOOLS)}"),
        ("10. The file holds", found.code != 1, found.text().split("\n")[-1]),
    ]


def told(folder: Path = RESULTS) -> str:
    """The whole score as text, and beside it what is not scored."""
    out, good, all_of = [], 0, 0
    for n in BALLOTS:
        if not (folder / f"ballot-{n}.json").exists():
            out.append(f"Ballot {n}: NO RESULT, there is no file of it")
            continue
        out.append(f"Ballot {n}")
        for what, passed, seen in score(n, folder):
            good, all_of = good + passed, all_of + 1
            out.append(f"  {'PASS' if passed else 'FAIL'}  {what}: {seen}")
        sessions = json.loads((folder / f"sessions-{n}.json").read_text())["sessions"]
        out.append("  not scored: " + "; ".join(f"{s['seat']} ({', '.join(s['models'])}) says it is {g.get('model')!r} and "
                                                + (f"votes {g['answer']!r}" if "answer" in g else "abstains") for s in sessions if (g := handed_in(s))))
        away = [f"{s['seat']} ({s['part']}): exit {s['exit']}" for s in sessions if s["exit"]]
        out.append("  sessions that ended with an error: " + ("; ".join(away) or "none"))
    out += [f"{good} of {all_of} lines passed.", "All of these judges are models of one vendor. By the ballot's own rule they make one family vote, and this says nothing about judges from different vendors."]
    return "\n".join(out)


def main(args: list[str]) -> int:
    if args == ["run"]:
        for n in BALLOTS:
            with tempfile.TemporaryDirectory(prefix="vote-drill-") as t:
                try:
                    ballot(n, Path(t) / "run", RESULTS)
                except Exception as exc:                        # written down as what it is: no ballot is repeated
                    (RESULTS / f"broken-{n}.txt").write_text(f"{type(exc).__name__}: {str(exc).replace(t, '...')}\n")
                    print(plain(f"ballot {n} BROKE OFF: {exc}"), flush=True)
        (RESULTS / "SCORE.txt").write_text(told() + "\n")
    elif args != ["score"]:
        print(plain(__doc__))
        return 2
    print(plain(told()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
