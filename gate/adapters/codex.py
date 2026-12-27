"""Codex CLI. Schemas: github.com/openai/codex, codex-rs/hooks/schema/generated (read 2026-12-27 at 966b4b1, tried with 0.180.0 and a scripted model).

Same event names and the same answers as Claude Code, in .codex/hooks.json. Two differences matter:
a command is one string given to a shell, and Codex does not run a new or changed hook until the person has trusted it
in /hooks and trusts the folder.
"""

from . import places_from, ticket_from_env
from . import claude_code

NAME, EVERYWHERE = "Codex", False


def read(event, payload):
    call = claude_code.read(event, {k: v for k, v in payload.items() if k not in ("cursor_version", "conversation_id")})
    roots = payload.get("workspace_roots")
    call["places"] = places_from(payload, *(roots[:1] if isinstance(roots, list) else []))
    call["ticket"] = ticket_from_env()
    if call["kind"] == "stop":
        call["limit"] = None                 # Codex keeps no limit of its own
    return call


def answer(event, verdict, words, payload):
    return claude_code.answer(event, verdict, words, payload)


def settings(command, timeout, tools):
    def group(event, seconds, **more):
        return {**more, "hooks": [{"type": "command", "command": command("codex", event), "timeout": seconds}]}
    entries = {"UserPromptSubmit": group("turn", 30), "Stop": group("stop", timeout)}
    if tools:
        entries["PreToolUse"] = group("tool", timeout, matcher="Bash|shell.*|exec_command|mcp__.*")
    return ".codex/hooks.json", {}, entries
