"""Install over existing hook settings, uninstall, compare every byte (and file mode) in the repository, the home and .git/info."""
import hashlib, json, os, shutil, stat, subprocess, sys, tempfile
from pathlib import Path
GATE = Path(os.environ.get("GATE", Path(__file__).resolve().parents[1]))
CL = {"permissions": {"allow": ["Bash(ls:*)"]}, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo \u00fc >/dev/null"}]}],
      "PostToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "./fmt.sh"}]}]}, "model": "x"}
CU = {"hooks": {"stop": [{"command": "./notify.sh"}], "afterFileEdit": [{"command": "./fmt.sh"}]}, "version": 1}
CO = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "true", "timeout": 5}]}]}}
YAML = "# my settings\nmodel: big   # keep\nhooks:\n  pre_verify:\n    - command: './mine.sh'   # mine\n      timeout: 20\n\nagent:\n  max_verify_nudges: 3\n"
ALLOW = {"approvals": [{"event": "pre_verify", "command": "./mine.sh", "approved_at": "2026-12-01T00:00:00+00:00"}]}
def odd(v): return json.dumps(v, indent=4, ensure_ascii=False).replace('": ', '" : ')           # no final newline, own spacing
VARIANTS = {
 "usual": lambda v: json.dumps(v, indent=2) + "\n", "own spacing, no final newline": odd,
 "one line": lambda v: json.dumps(v), "windows line ends + BOM": lambda v: "\ufeff" + (json.dumps(v, indent=2) + "\n").replace("\n", "\r\n"),
 "empty hooks object": lambda v: json.dumps({**v, "hooks": {}}, indent=2) + "\n", "empty file": lambda v: "", "no files": None, "no files, exclude list without final newline": None, "no files and no exclude file": None}
def state(*roots):
    out = {}
    for r in roots:
        for p in sorted(r.rglob("*")):
            if p.is_file() and "/.git/" not in str(p) or str(p).endswith("info/exclude"):
                out[str(p.relative_to(r.parent))] = (hashlib.sha256(p.read_bytes()).hexdigest(), oct(stat.S_IMODE(p.stat().st_mode)))
            elif p.is_dir() and "/.git" not in str(p): out[str(p.relative_to(r.parent)) + "/"] = "folder"
    return out
bad = n = 0
for name, form in VARIANTS.items():
    for story in ("once", "twice", "other repo too"):
        t = Path(tempfile.mkdtemp()); repo, home = t / "repo", t / "home"; hh = home / ".hermes"
        repo.mkdir(); hh.mkdir(parents=True); (home/".claude").mkdir()
        (home/".claude/settings.json").write_text(odd(CL))
        if form:
            for p, v in ((repo/".claude/settings.local.json", CL), (repo/".cursor/hooks.json", CU), (repo/".codex/hooks.json", CO), (hh/"shell-hooks-allowlist.json", ALLOW)):
                p.parent.mkdir(exist_ok=True); p.write_bytes(form(v).encode()); p.chmod(0o640)
            y = "" if name == "empty file" else YAML.rstrip("\n") if "final" in name else YAML.replace("\n", "\r\n") if "windows" in name else YAML
            (hh/"config.yaml").write_bytes((("\ufeff" if "BOM" in name else "") + y).encode())
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        if "final" in name: (repo/".git/info/exclude").write_text("*.tmp")
        if "no exclude" in name: (repo/".git/info/exclude").unlink()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "DONE_GATE", "HERMES"))}; env["HOME"] = str(home)
        def run(where, *a):
            d = subprocess.run([sys.executable, str(GATE/"install.py"), str(where), *a], env=env, capture_output=True, text=True)
            if d.returncode: print("   exit", d.returncode, d.stdout[-300:], d.stderr[-300:])
        before = state(repo, home)
        run(repo, "--no-check", "--approve-hermes")
        during = state(repo, home)
        if story == "twice": run(repo, "--no-check", "--approve-hermes", "--handin-pattern", "x")
        if story == "other repo too": (t/"r2").mkdir(); run(t/"r2", "--no-check", "--approve-hermes"); run(t/"r2", "--uninstall")
        run(repo, "--uninstall")
        after = {k: v for k, v in state(repo, home).items() if ".done-gate" not in k}
        n += 1
        diff = sorted(k for k in {*before, *after} if before.get(k) != after.get(k))
        changed = sum(before.get(k) != v for k, v in during.items() if ".done-gate" not in k)
        bad += bool(diff)
        print(f"{'DIFFERS' if diff else 'identical':<10} {name} / {story}: {changed} changed while installed; after uninstall different: {diff}")
        shutil.rmtree(t)
print(f"{n-bad} of {n} set-ups byte-identical after uninstall")
