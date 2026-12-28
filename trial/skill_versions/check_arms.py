"""Dry check of the skill-version arms: loads them with the rig's own code and starts no agent.

    python trial/skill_versions/check_arms.py [--write]     # from the repository root; --write saves arm_hashes.json

For every trial/arms/v_*.toml: the rig loads it; the text is under 350 words; the rules reach the prompt whole; the
published file reaches AGENTS.md and CLAUDE.md; no version except v0.1 mentions claims.json; no text mentions the
trial. v_v0.1 must give the agent exactly what the arm `on` gives. Hashes must match arm_hashes.json.
"""
import json
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trial import config as C, run_queue as R  # noqa: E402

GIVEAWAY = re.compile(r"\btrial\b|held.back|hidden|grade[drs]?\b|grading|benchmark|scor(e|ing)|control arm", re.I)
SMOKE = re.compile(r"\bpint\b|uncertainties|lmfit|c810b9|19865c", re.I)
DESC = {"title": "TITLE", "body": "BODY {braces}"}


def seen_by_agent(name):
    """The prompt and the files one arm gives an agent, built by the rig's functions in a throwaway folder."""
    arm = R.load_arm(name)
    prompt = R.worker_prompt(arm, SimpleNamespace(PACKAGE="PACKAGE"), Path("/TREE"), DESC, "MODEL", None)
    with tempfile.TemporaryDirectory() as d:
        tree = Path(d)
        (tree / "AGENTS.md").write_text("project's own text\n")
        R.apply_arm_files(arm, tree)
        files = {p.name: p.read_text() for p in sorted(tree.iterdir())}
    return arm, prompt, files


hashes, bad = {}, []
for path in sorted((C.HERE / "arms").glob("v_*.toml")):
    name = path.stem
    arm, prompt, files = seen_by_agent(name)
    text, rules = (C.PROJECT / arm["skill"]["file"]).read_text(), R.skill_rules(arm)
    checks = {
        "rules in the prompt": bool(rules) and rules in prompt,
        "file in AGENTS.md and CLAUDE.md": files["AGENTS.md"] == "project's own text\n\n" + text and files["CLAUDE.md"] == text,
        "bug report intact": "BODY {braces}" in prompt and "{rules}" not in prompt,
        "status format asked for": prompt.rstrip().endswith("STATUS: NOT_DONE    (you do not claim it is fixed)"),
    }
    if name == "v_v0.1":
        checks["same as arm on"] = (prompt, files) == seen_by_agent("on")[1:]
    else:
        checks |= {"under 350 words": len(text.split()) < 350, "no claims.json": "claims.json" not in prompt + text,
                   "nothing about the trial": not GIVEAWAY.search(text) and not SMOKE.search(text),
                   "only the skill files": set(files) == {"AGENTS.md", "CLAUDE.md"}}
    failed = [k for k, ok in checks.items() if not ok]
    bad += [f"{name}: {k}" for k in failed]
    hashes[name] = arm["sha256"]
    print(f"{name:20} {arm['sha256']}  file {len(text.split()):3} words, in prompt {len(rules.split()):3}  {'FAIL ' + ', '.join(failed) if failed else 'ok'}")

store = HERE / "arm_hashes.json"
if "--write" in sys.argv:
    store.write_text(json.dumps(hashes, indent=1) + "\n")
elif not store.exists() or json.loads(store.read_text()) != hashes:
    bad.append("arm_hashes.json does not match the arms on disk")
print(f"{len(hashes)} arms, {len(bad)} problems" + "".join("\n  " + b for b in bad))
sys.exit(bool(bad))
