"""Claude Code. Hooks reference: https://code.claude.com/docs/en/hooks (read 2026-12-27, tried with 2.1.358).

Stop             {"stop_hook_active", "last_assistant_message", "background_tasks", ...}; {"decision": "block", "reason"} sends it back.
UserPromptSubmit the start of a turn. PreToolUse can deny one call; only installed when the board has a hand-in call to watch.
Claude Code ends the turn itself after 8 blocks in a row without a tool call, so the gate's own limit has to be lower.
"""

import json
import os

from . import places_from, ticket_from_env, words_in

NAME, EVERYWHERE = "Claude Code", False


def read(event, payload):
    if payload.get("cursor_version") or payload.get("conversation_id"):
        return None                          # Cursor also runs hooks from .claude/settings*.json; it has its own adapter
    call = {"places": places_from(payload, os.environ.get("CLAUDE_PROJECT_DIR")), "session": str(payload.get("session_id") or "none"),
            "ticket": ticket_from_env()}
    if event == "turn":
        return {**call, "kind": "turn", "text": str(payload.get("prompt") or "")}
    if event == "tool":
        given = payload.get("tool_input")
        return {**call, "kind": "tool", "tool": f"{payload.get('tool_name', '')} {words_in(given)}\n{json.dumps(given, ensure_ascii=False)}",
                "text": words_in({k: v for k, v in given.items() if k != "description"} if isinstance(given, dict) else given)}
    text = payload.get("last_assistant_message")
    waiting = payload.get("background_tasks")                            # paused, not finished: it will be woken again
    return {**call, "kind": "stop", "text": text if isinstance(text, str) else None, "first": not payload.get("stop_hook_active"),
            "free": bool(waiting) or payload.get("permission_mode") == "plan", "limit": 7}


def answer(event, verdict, words, payload):
    if verdict == "allow":
        return ""
    if verdict == "tell":
        return json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": words}})
    if verdict == "release":
        return json.dumps({"systemMessage": words})                      # shown to the person, not to the agent
    if event == "tool":
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                  "permissionDecisionReason": words}})
    return json.dumps({"decision": "block", "reason": words})


def settings(command, timeout, tools):
    """(file in the repository, {event: entry}). settings.local.json: the paths in it are only right on this machine."""
    def group(event, seconds, **more):
        program, *rest = command("claude", event, argv=True)
        # "args" = no shell, so quoting cannot differ between sh, Git Bash and PowerShell. Needs Claude Code 2.1.139.
        return {**more, "hooks": [{"type": "command", "command": program, "args": rest, "timeout": seconds}]}
    entries = {"UserPromptSubmit": group("turn", 30), "Stop": group("stop", timeout)}
    if tools:
        entries["PreToolUse"] = group("tool", timeout, matcher="Bash|PowerShell|mcp__.*")
    return ".claude/settings.local.json", {}, entries
