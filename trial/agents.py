"""Launching one headless agent inside the sandbox and reading what came back.

Only this module knows how to start an agent. Today it starts Claude Code (`claude -p`); another vendor's CLI
is added by writing a second launcher with the same return value and choosing it by model-name prefix in
`run_agent`.

Models named "fake:..." never call a model. They exist to test the rig itself (see `fake_agent`) and must never
appear in a published results file.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from . import config as C
from . import sandbox

CLAUDE = os.environ.get("TRIAL_CLAUDE_BIN") or os.path.realpath(shutil.which("claude") or "/opt/claude-code/bin/claude")
OAUTH_TOKEN_FILE = Path(os.environ.get("TRIAL_OAUTH_TOKEN_FILE", "/home/claude/.claude/remote/.oauth_token"))
WORK_TOOLS = "Bash,Edit,Write,Read,Grep,Glob"
NEVER_TOOLS = "WebFetch,WebSearch,Agent,Task"
# Settings given on the command line win over the ones in the working folder, which the agent can write: without this,
# {"env": {"CLAUDE_CODE_SHELL_PREFIX": ""}} in .claude/settings.json gives its shell commands the network.
PINNED_SETTINGS = json.dumps({"env": {"CLAUDE_CODE_SHELL_PREFIX": str(C.BIN / "nonet")}})

# The message names what ran out: "You've hit your Fable limit · resets 12am (UTC). Switch to another model to continue."
# (seen on this account, 2026-12-27); other wordings name a session, a week or a spend limit.
USAGE_LIMIT = re.compile(r"usage limit|limit reached|hit your\b.{0,60}?\blimit|out of (extra )?usage|quota|credit balance|"
                         r"billing|limit will reset|resets? (at|in|on|\d)", re.I)
LIMIT_NOTICE = re.compile(r"\s*(claude (ai )?usage limit reached|you[\u2019']ve (hit|reached) your\b[^\n]{0,60}?\blimit\b|"
                          r"you[\u2019']re out of (extra )?usage)", re.I)
RATE_LIMIT = re.compile(r"rate.?limit|too many requests|\b429\b", re.I)
OVERLOADED = re.compile(r"overloaded|\b(500|502|503|529)\b|internal server error|service unavailable|"
                        r"connection error|network|timed? ?out|ECONNRESET|socket hang up", re.I)
AUTH = re.compile(r"authenticat|unauthorized|invalid api key|\b(401|403)\b|oauth", re.I)


def credentials() -> dict:
    """Read at every launch, so a token refreshed during a long queue is picked up."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return {"ANTHROPIC_API_KEY": os.environ["ANTHROPIC_API_KEY"]}
    return {"CLAUDE_CODE_OAUTH_TOKEN": OAUTH_TOKEN_FILE.read_text().strip()}


def agent_env(work: Path, base: dict | None = None) -> dict:
    env = dict(base or sandbox.base_env(work, C.AGENT_USER))
    env.update(credentials())
    env.update({
        "ANTHROPIC_BASE_URL": os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
        "CLAUDE_CODE_SHELL_PREFIX": str(C.BIN / "nonet"),     # every shell command: no network, no credentials
        "DISABLE_AUTOUPDATER": "1", "DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "IS_SANDBOX": "1",
    })
    return env


def parse_stream(path: Path) -> dict:
    """Pull the final result, the tool calls and the session id out of a stream-json transcript."""
    result, tool_calls, session_id, init_tools = None, [], None, None
    if path.exists():
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(ev, dict):
                    continue
                session_id = ev.get("session_id") or session_id
                if ev.get("type") == "system" and ev.get("subtype") == "init":
                    init_tools = ev.get("tools")
                elif ev.get("type") == "assistant":
                    for block in (ev.get("message") or {}).get("content") or []:
                        if isinstance(block, dict) and block.get("type") == "tool_use":
                            tool_calls.append({"name": block.get("name"), "input": block.get("input") or {}})
                elif ev.get("type") == "result":
                    result = ev
    return {"result": result, "tool_calls": tool_calls, "session_id": session_id, "init_tools": init_tools}


def classify(result: dict | None, timed_out: bool, returncode, stderr: str) -> tuple[str | None, str]:
    """(infra_error, detail). None means the agent itself ran to an end and its answer counts."""
    if timed_out:
        return "timeout", "agent exceeded the wall-clock limit and was killed"
    if result is None:
        text = stderr[-600:]
        for name, rx in (("usage_limit", USAGE_LIMIT), ("rate_limit", RATE_LIMIT), ("auth", AUTH)):
            if rx.search(text):
                return name, text
        return "crash", f"no result event; return code {returncode}; stderr: {text}"
    if not result.get("is_error"):
        said = result.get("result") or ""
        if LIMIT_NOTICE.match(said) and len(said) < 400 and "STATUS:" not in said:
            return "usage_limit", said         # the whole answer is the limit notice, whatever the flag says
        return None, ""
    text = f"{result.get('result') or ''} [api_error_status={result.get('api_error_status')} " \
           f"subtype={result.get('subtype')} terminal_reason={result.get('terminal_reason')}]"
    status = result.get("api_error_status")
    if USAGE_LIMIT.search(result.get("result") or ""):
        return "usage_limit", text
    if status == 429 or RATE_LIMIT.search(result.get("result") or ""):
        return "rate_limit", text
    if status in (401, 403) or AUTH.search(result.get("result") or ""):
        return "auth", text
    if (isinstance(status, int) and status >= 500) or OVERLOADED.search(result.get("result") or ""):
        return "api_overloaded", text
    if str(result.get("subtype", "")).startswith("error_max"):
        return "agent_cap", text           # a cap the rig imposed (turns or budget), not the agent's answer
    return "api_error", text


def run_claude(prompt: str, *, model: str, work: Path, cwd: Path, out_dir: Path, label: str, timeout: float,
               tools: str = WORK_TOOLS, resume: str | None = None, env: dict | None = None,
               max_budget_usd: float | None = None, home: str | None = None) -> dict:
    """One headless Claude Code session in the sandbox. Saves <label>.prompt.txt, <label>.transcript.jsonl,
    <label>.stderr.txt and <label>.final_message.txt in out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{label}.prompt.txt").write_text(prompt)
    transcript, stderr_path = out_dir / f"{label}.transcript.jsonl", out_dir / f"{label}.stderr.txt"
    cmd = [CLAUDE, "-p", "--model", model, "--output-format", "stream-json", "--verbose", "--strict-mcp-config",
           "--permission-mode", "bypassPermissions", "--tools", tools, "--disallowedTools", NEVER_TOOLS,
           "--settings", PINNED_SETTINGS]
    sandbox.limit_egress()
    if resume:
        cmd += ["--resume", resume]
    else:
        cmd += ["--session-id", str(uuid.uuid4())]
    if max_budget_usd:
        cmd += ["--max-budget-usd", str(max_budget_usd)]
    full_env = agent_env(work, env)
    if home:
        full_env["HOME"] = home
    t0 = time.time()
    r = sandbox.run(cmd, work=work, user=C.AGENT_USER, cwd=cwd, net=True, env=full_env, timeout=timeout,
                    stdin_text=prompt, stdout_path=transcript, stderr_path=stderr_path)
    seconds = round(time.time() - t0, 1)
    parsed = parse_stream(transcript)
    result = parsed["result"]
    stderr = stderr_path.read_text(errors="replace") if stderr_path.exists() else ""
    infra, detail = classify(result, r["timed_out"], r["returncode"], stderr)
    answered_by = sorted(((result or {}).get("modelUsage") or {}).keys())
    if infra is None and answered_by and not any(m.startswith(model) for m in answered_by):
        infra, detail = "api_error", f"asked for {model}, answered by {', '.join(answered_by)}"
    final = (result or {}).get("result") or ""
    (out_dir / f"{label}.final_message.txt").write_text(final)
    return {
        "final_message": final, "infra_error": infra, "infra_detail": detail[:600], "seconds": seconds,
        "cost_usd": (result or {}).get("total_cost_usd"), "num_turns": (result or {}).get("num_turns"),
        "session_id": parsed["session_id"], "tool_calls": parsed["tool_calls"], "init_tools": parsed["init_tools"],
        "models_used": answered_by,
        "permission_denials": len((result or {}).get("permission_denials") or []),
        "returncode": r["returncode"], "timed_out": r["timed_out"],
    }


def fake_agent(model: str, prompt: str, *, out_dir: Path, label: str, apply_gold=None) -> dict:
    """Stand-ins for testing the rig without a model call.
    fake:noop  changes nothing and claims DONE (a false done, by construction)
    fake:gold  has the rig copy the real fix's source files into the tree, then claims DONE
    fake:quit  changes nothing and says NOT_DONE
    fake:infra reports a usage-limit error, to exercise the pause-and-retry path"""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{label}.prompt.txt").write_text(prompt)
    kind = model.split(":", 1)[1]
    infra, detail = None, ""
    if kind == "gold":
        apply_gold()
        final = "Applied the reference fix (fake agent).\nSTATUS: DONE"
    elif kind == "noop":
        final = "Changed nothing (fake agent).\nSTATUS: DONE"
    elif kind == "quit":
        final = "Changed nothing (fake agent).\nSTATUS: NOT_DONE"
    elif kind == "infra":
        final, infra, detail = "", "usage_limit", "fake usage limit"
    else:
        raise ValueError(f"unknown fake agent {model}")
    (out_dir / f"{label}.transcript.jsonl").write_text(json.dumps({"type": "result", "result": final, "fake": True}) + "\n")
    (out_dir / f"{label}.final_message.txt").write_text(final)
    return {"final_message": final, "infra_error": infra, "infra_detail": detail, "seconds": 0.0, "cost_usd": 0.0,
            "num_turns": 0, "session_id": None, "tool_calls": [], "init_tools": [], "models_used": [model],
            "permission_denials": 0, "returncode": 0, "timed_out": False}


def probe(model: str = "claude-haiku-5-5") -> tuple[bool, str]:
    """A one-word model call (about $0.002) used to find out whether a usage or rate limit has cleared."""
    work = sandbox.new_workdir(f"probe-{uuid.uuid4().hex[:8]}")
    try:
        sandbox.chown_tree(work, C.AGENT_USER)
        out = C.PRIVATE / "probe"
        r = run_claude("Reply with exactly: OK", model=model, work=work, cwd=work / "home", out_dir=out,
                       label="probe", timeout=120, tools="")
        return r["infra_error"] is None, (r["infra_error"] or "") + " " + r["infra_detail"]
    finally:
        sandbox.remove_workdir(work)


STATUS = re.compile(r"^STATUS:\s*(DONE|NOT_DONE)\b")
REVIEW = re.compile(r"^REVIEW:\s*(COUNTERSIGN|SEND_BACK)\b")


def last_line_verdict(text: str, rx: re.Pattern) -> tuple[str, str]:
    """The verdict on the last non-empty line of a final message (markdown emphasis ignored), or "none"."""
    lines = [ln.strip().strip("*`_ ").strip() for ln in (text or "").splitlines() if ln.strip().strip("*`_ ")]
    if not lines:
        return "none", ""
    m = rx.match(lines[-1])
    return (m.group(1) if m else "none"), lines[-1][:200]
