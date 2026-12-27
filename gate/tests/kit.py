"""Shared by the tests: a small repository with real work in it, and ways to call the gate as the agents do."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

GATE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GATE))

GOOD = {"id": "C-1", "claim": "The total of 1, 2 and 3 is 6", "cmd": ["python", "check_total.py"], "expect": "total 6",
        "control": {"file": "total.py", "find": "sum(rows)", "replace": "sum(rows[:-1])"}}


class Bench:
    def __init__(self, tmp: Path, git=False):
        self.root, self.home, self.hermes = tmp / "my repo", tmp / "gate home", tmp / "hermes home"
        self.root.mkdir()
        self.hermes.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CURSOR", "CODEX", "HERMES", "DONE_GATE", "VIRTUAL_ENV", "GIT_"))}
        self.env.update(DONE_GATE_HOME=str(self.home), HERMES_HOME=str(self.hermes), PYTHONDONTWRITEBYTECODE="1")
        self.write("total.py", "def total(rows):\n    return sum(rows)\n")
        self.write("check_total.py", "from total import total\nprint('total', total([1, 2, 3]))\n")
        if git:
            self.git("init", "-q")
            self.git("add", "-A")
            self.commit()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout

    def commit(self):
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x", "--allow-empty")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def claims(self, *claims, name="claims.json"):
        return self.write(name, json.dumps({"claims": list(claims)}))

    def run(self, *args, stdin="", cwd=None, env=None):
        return subprocess.run([sys.executable, *map(str, args)], input=stdin, capture_output=True, text=True, encoding="utf-8",
                              cwd=cwd or self.root, env={**self.env, **(env or {})}, timeout=120)

    def install(self, *args):
        return self.run(GATE / "install.py", self.root, *args)

    def handin(self, *args, **more):
        return self.run(self.home / "app" / "done_gate.py", "handin", "--root", self.root, *args, **more)

    def check(self, *args):
        return self.run(self.home / "app" / "done_gate.py", "check", "--root", self.root, *args)

    def hook(self, agent, event, payload, env=None, raw=None):
        """Run the command that the installer put in the agent's own settings file, the way that agent runs it."""
        done = subprocess.run(self.line(agent, event), shell=agent in ("cursor", "codex"), input=raw if raw is not None else json.dumps(payload),
                              capture_output=True, text=True, encoding="utf-8", cwd=self.root, env={**self.env, **(env or {})}, timeout=120)
        self.stderr = done.stderr
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout) if done.stdout.strip() else {}

    def line(self, agent, event):
        if agent == "hermes":
            text = (self.hermes / "config.yaml").read_text(encoding="utf-8")
            line = next(ln for ln in text.splitlines() if ln.strip().endswith(f"hook hermes {event}'"))
            return shlex.split(line.split("command: ", 1)[1].strip()[1:-1].replace("''", "'"))
        path = {"claude": ".claude/settings.local.json", "cursor": ".cursor/hooks.json", "codex": ".codex/hooks.json"}[agent]
        for entries in json.loads((self.root / path).read_text(encoding="utf-8"))["hooks"].values():
            for entry in entries:
                for h in entry.get("hooks", [entry]):
                    words = " ".join([h["command"], *h.get("args", [])])
                    if "done_gate.py" in words and words.endswith(f"hook {agent} {event}"):
                        return [h["command"], *h["args"]] if agent == "claude" else h["command"]
        raise AssertionError(f"no {event} hook for {agent}")

    def stop(self, agent, text, again=0, session="s1", env=None, **more):
        """The agent ends its turn with this message. Returns (blocked, what the agent is told, the whole answer)."""
        if agent == "claude":
            said = self.hook(agent, "stop", {"hook_event_name": "Stop", "session_id": session, "transcript_path": "/x.jsonl", "cwd": str(self.root),
                                             "permission_mode": "default", "stop_hook_active": bool(again), "last_assistant_message": text, **more}, env)
        elif agent == "codex":
            said = self.hook(agent, "stop", {"hook_event_name": "Stop", "session_id": session, "turn_id": "t", "transcript_path": None, "cwd": str(self.root),
                                             "model": "m", "permission_mode": "default", "stop_hook_active": bool(again), "last_assistant_message": text, **more}, env)
        elif agent == "cursor":
            common = {"conversation_id": session, "generation_id": "g", "model": "m", "cursor_version": "2.5", "workspace_roots": [str(self.root)],
                      "user_email": None, "transcript_path": None}
            assert self.hook(agent, "text", {**common, "hook_event_name": "afterAgentResponse", "text": text}, env) == {}
            said = self.hook(agent, "stop", {**common, "hook_event_name": "stop", "status": "completed", "loop_count": again, **more}, env)
        else:
            said = self.hook(agent, "stop", {"hook_event_name": "pre_verify", "tool_name": None, "tool_input": None, "session_id": session, "cwd": str(self.root),
                                             "profile": "default", "extra": {"final_response": text, "attempt": again, "coding": True, "platform": "cli",
                                                                             "changed_paths": [str(self.root / "total.py")], "kanban_task_id": "", **more}}, env)
        told = said.get("followup_message") or (said.get("reason") if said.get("decision") == "block" else None)
        return bool(told), told or "", said

    def turn(self, agent="claude", prompt="please do it", session="s1"):
        return self.hook(agent, "turn", {"session_id": session, "conversation_id": session, "cwd": str(self.root), "workspace_roots": [str(self.root)],
                                         "prompt": prompt, "extra": {"user_message": prompt}} if agent != "claude" else
                         {"session_id": session, "cwd": str(self.root), "prompt": prompt})

    def log(self):
        path = self.home / "log.jsonl"
        return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
