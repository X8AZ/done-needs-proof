"""Installing, installing twice, and putting everything back."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from kit import GATE, Bench

import install as installer  # noqa: E402  (kit puts the gate folder on the path)
from adapters import hermes  # noqa: E402

FILES = {"claude": ".claude/settings.local.json", "cursor": ".cursor/hooks.json", "codex": ".codex/hooks.json"}
OWN = {
    "claude": {"permissions": {"allow": ["Bash(ls:*)"]}, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}],
                                                                       "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "guard"}]}]}},
    "cursor": {"version": 1, "hooks": {"stop": [{"command": "./notify.sh"}], "afterFileEdit": [{"command": "./format.sh"}]}},
    "codex": {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "beep é"}]}]}},
}
YAML = [
    "",
    "model: gpt  # my favourite\n",
    "model: x\nhooks: {}\nagent:\n  max_turns: 5\n",
    "hooks:\n  post_tool_call:\n    - matcher: \"write_file\"\n      command: \"~/fmt.sh\"   # keep me\nagent:\n  max_turns: 5\n",
    "hooks:\n  pre_verify:\n  - command: 'mine'\n    timeout: 5\n\n# a remark\nagent: {}\n",
    "hooks:\n    pre_tool_call:\n        - matcher: terminal\n          command: guard\n    pre_verify:\n        - command: other\n",
    "hooks:\nmodel: y\n",
]


@pytest.fixture
def bench(tmp_path):
    return Bench(tmp_path)


def own_files(bench):
    for agent, value in OWN.items():
        # odd spacing on purpose: a restore must give back these bytes, not merely the same settings
        bench.write(FILES[agent], json.dumps(value, indent=3, ensure_ascii=False) + "\n\n")
    (bench.hermes / "config.yaml").write_text(YAML[3], encoding="utf-8")
    return picture(bench)


def picture(bench):
    return {p: p.read_bytes() for p in [*bench.root.rglob("*"), *bench.hermes.rglob("*")] if p.is_file() and ".git/" not in p.as_posix()}


def test_one_command_and_every_hook_blocks_a_false_done(bench):
    done = bench.install()
    assert done.returncode == 0, done.stdout + done.stderr
    for name in ("Claude Code", "Cursor", "Codex", "Hermes"):
        assert f"hook ok   {name}" in done.stdout
    assert "trust" in done.stdout and "not approved yet" in done.stdout
    assert not (bench.home / "log.jsonl").exists()                       # trying the hooks is not a decision about real work


def test_existing_hooks_are_kept_and_uninstall_gives_back_the_same_bytes(bench):
    before = own_files(bench)
    assert bench.install("--no-check").returncode == 0
    for agent, value in OWN.items():
        now = json.loads((bench.root / FILES[agent]).read_text(encoding="utf-8"))
        for event, entries in value["hooks"].items():
            assert now["hooks"][event][: len(entries)] == entries
        assert {k: v for k, v in now.items() if k != "hooks"} == {k: v for k, v in value.items() if k != "hooks"}
        assert "done_gate.py" in json.dumps(now)
    assert bench.install("--no-check").returncode == 0
    assert bench.install("--uninstall").returncode == 0
    assert picture(bench) == before
    assert not (bench.home / "app").exists()


def test_uninstall_without_earlier_settings_leaves_nothing(bench):
    before = picture(bench)
    bench.install("--no-check")
    bench.install("--uninstall")
    assert picture(bench) == before
    assert not any((bench.root / d).exists() for d in (".claude", ".cursor", ".codex"))


def test_installing_twice_adds_nothing(bench):
    own_files(bench)
    bench.install("--no-check")
    once = picture(bench)
    done = bench.install("--no-check")
    assert picture(bench) == once and done.stdout.count("already set") == 4


def test_settings_changed_after_installing_survive_uninstall(bench):
    own_files(bench)
    bench.install("--no-check")
    path = bench.root / FILES["claude"]
    value = json.loads(path.read_text())
    value["hooks"]["Stop"].append({"hooks": [{"type": "command", "command": "later"}]})
    value["model"] = "opus"
    path.write_text(json.dumps(value))
    fresh = bench.root / FILES["codex"]
    fresh.write_text(fresh.read_text() + "\n")
    bench.install("--no-check")                                          # again, on top of the edited file
    bench.install("--uninstall")
    now = json.loads(path.read_text())
    assert now["model"] == "opus" and [h["hooks"][0]["command"] for h in now["hooks"]["Stop"]] == ["say done", "later"]
    assert "done_gate.py" not in path.read_text()
    assert json.loads(fresh.read_text(encoding="utf-8")) == OWN["codex"]


@pytest.mark.parametrize("bad", ["// a comment\n{}", "[1]", '{"hooks": []}', '{"hooks": {"Stop": {}}}'])
def test_a_file_it_cannot_read_stops_everything_before_anything_changes(bench, bad):
    own_files(bench)
    bench.write(FILES["codex"], bad)
    before = picture(bench)
    done = bench.install()
    assert done.returncode == 1 and "nothing was changed" in done.stdout and "hooks.json" in done.stdout
    assert picture(bench) == before and not bench.home.exists()
    assert bench.install("--agents", "claude,cursor", "--no-check").returncode == 0


def test_leaving_an_agent_out_later_removes_its_hooks(bench):
    bench.install("--no-check")
    bench.install("--agents", "claude", "--no-check")
    assert (bench.root / FILES["claude"]).exists() and not (bench.root / FILES["cursor"]).exists()
    assert "done_gate" not in (bench.hermes / "config.yaml").read_text() if (bench.hermes / "config.yaml").exists() else True


def test_hermes_stays_while_another_repository_uses_it(bench, tmp_path):
    other = tmp_path / "second"
    other.mkdir()
    bench.install("--no-check")
    bench.run(GATE / "install.py", other, "--no-check")
    bench.install("--uninstall")
    assert "done_gate.py" in (bench.hermes / "config.yaml").read_text() and (bench.home / "app").exists()
    bench.run(GATE / "install.py", other, "--uninstall")
    assert not (bench.hermes / "config.yaml").exists() and not (bench.home / "app").exists()


@pytest.mark.parametrize("text", YAML)
def test_hermes_yaml(text):
    entries = hermes.wanted(lambda *a, **k: "py 'x y'/done_gate.py " + " ".join(a), 600, False)
    new = hermes.add_to(text, entries)
    assert hermes.add_to(new, entries) == new
    assert hermes.remove_from(new) == text
    yaml = pytest.importorskip("yaml")
    value, old = yaml.safe_load(new), yaml.safe_load(text) or {}
    for event, fields in entries.items():
        assert dict(fields) in value["hooks"][event]
        for mine in (old.get("hooks") or {}).get(event) or []:
            assert mine in value["hooks"][event]
    assert {k: v for k, v in value.items() if k != "hooks"} == {k: v for k, v in old.items() if k != "hooks"}
    bare = yaml.safe_dump(value)                                         # Hermes rewrote the file: comments and markers are gone
    assert yaml.safe_load(hermes.remove_from(bare)) in (old, {**old, "hooks": None})


@pytest.mark.parametrize("text", ["hooks: {pre_verify: [{command: x}]}\n", "hooks:\n  pre_verify: [{command: x}]\n", "hooks:\n\tpre_verify:\n", "hooks:\n  a:\nhooks:\n  b:\n"])
def test_hermes_yaml_it_cannot_edit_is_refused(text):
    with pytest.raises(ValueError):
        hermes.add_to(text, hermes.wanted(lambda *a, **k: "done_gate.py", 600, False))


def test_approving_hermes_and_taking_it_back(bench):
    path = bench.hermes / "shell-hooks-allowlist.json"
    path.write_text(json.dumps({"approvals": [{"event": "pre_verify", "command": "mine"}]}))
    done = bench.install("--approve-hermes")
    assert "not approved yet" not in done.stdout and len(json.loads(path.read_text())["approvals"]) == 4
    bench.install("--uninstall")
    assert json.loads(path.read_text())["approvals"] == [{"event": "pre_verify", "command": "mine"}]


def test_check_notices_a_hook_that_is_gone_or_dead(bench):
    assert bench.install("--check").returncode == 1
    bench.install("--no-check")
    (bench.root / FILES["cursor"]).write_text('{"version": 1, "hooks": {}}')
    path = bench.root / FILES["codex"]
    path.write_text(path.read_text().replace("hook codex stop", "hook codex --nonsense stop"))
    done = bench.install("--check")
    assert done.returncode == 1 and "NOT LIVE  Cursor: its entry is gone" in done.stdout and "NOT LIVE  Codex: the hook ran but did not block" in done.stdout
    assert "hook ok   Claude Code" in done.stdout


def test_git_never_sees_the_new_files(tmp_path):
    b = Bench(tmp_path, git=True)
    exclude = b.root / ".git/info/exclude"
    before = exclude.read_bytes()
    b.install("--no-check")
    assert b.git("status", "--porcelain") == ""
    b.install("--uninstall")
    assert exclude.read_bytes() == before and b.git("status", "--porcelain") == ""


def test_a_tracked_settings_file_is_pointed_out(tmp_path):
    b = Bench(tmp_path, git=True)
    b.write(FILES["cursor"], json.dumps(OWN["cursor"]))
    b.git("add", "-A")
    b.commit()
    assert "do not commit that change" in b.install("--no-check").stdout


def test_windows_line_endings_and_bom_survive(bench):
    raw = b"\xef\xbb\xbf" + json.dumps(OWN["cursor"], indent=2).replace("\n", "\r\n").encode()
    path = bench.write(FILES["cursor"], "")
    path.write_bytes(raw)
    bench.install("--no-check")
    now = path.read_bytes()
    assert now.startswith(b"\xef\xbb\xbf") and b"\n" not in now.replace(b"\r\n", b"")
    bench.install("--uninstall")
    assert path.read_bytes() == raw


# --- Windows, as far as it can be tried without Windows: the command lines, not the machine ---------------------

def windows_line(monkeypatch, tmp_path):
    monkeypatch.setattr(installer.os, "name", "nt")
    monkeypatch.setattr(installer, "_launcher", "py -3")
    monkeypatch.setattr(installer, "app", lambda: _FakeWindowsPath("C:\\Users\\Jo Smith\\.done-gate\\app"))
    monkeypatch.setattr(installer, "Path", _FakeWindowsPath)
    return installer.command("cursor", "stop")


class _FakeWindowsPath(str):
    def __truediv__(self, more):
        return _FakeWindowsPath(f"{self}\\{more}")

    def as_posix(self):
        return self.replace("\\", "/")


def test_windows_command_line_reads_the_same_in_every_shell(monkeypatch, tmp_path):
    line = windows_line(monkeypatch, tmp_path)
    monkeypatch.undo()
    assert line == 'py -3 -I "C:/Users/Jo Smith/.done-gate/app/done_gate.py" hook cursor stop'
    # First word bare (cmd, PowerShell and Git Bash agree on that), no backslash (Git Bash would eat it), nothing PowerShell expands.
    assert not any(c in line for c in "\\$`&|<>^%;()'")
    sys.path.insert(0, str(Path(__file__).parent))
    import shlex
    want = ["py", "-3", "-I", "C:/Users/Jo Smith/.done-gate/app/done_gate.py", "hook", "cursor", "stop"]
    assert shlex.split(line) == want
    assert [w.strip('"') for w in shlex.split(line, posix=False)] == want        # how Hermes splits a line on Windows


def test_claude_gets_a_list_not_a_line(bench):
    bench.install("--no-check")
    hook = json.loads((bench.root / FILES["claude"]).read_text())["hooks"]["Stop"][0]["hooks"][0]
    assert hook["args"][-3:] == ["hook", "claude", "stop"] and os.path.isabs(hook["command"]) and " " not in hook["command"]


def test_installing_from_a_virtual_environment_does_not_depend_on_it(bench, tmp_path):
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(tmp_path / "v")], check=True)
    python = tmp_path / "v" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run([str(python), str(GATE / "install.py"), str(bench.root), "--no-check"], env=bench.env, check=True, capture_output=True)
    assert str(tmp_path / "v") not in (bench.root / FILES["claude"]).read_text()
