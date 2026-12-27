"""Cursor. Reference: https://cursor.com/docs/hooks; field names, units and shells checked against @cursor/sdk 1.7.0 (npm),
whose own hook runner also ran the installed hooks. Not run in the Cursor app or its CLI: neither could be signed in here.

stop                 {"status", "loop_count"}; {"followup_message": text} makes Cursor send the text as the next message.
                     It cannot hold the first "done" back from the screen; the agent is sent back right after it.
afterAgentResponse   {"text"}: the only event that carries what the agent said, so it is remembered for "stop".
beforeSubmitPrompt   the start of a turn. beforeShellExecution / beforeMCPExecution can deny the board's hand-in call.
Timeouts are in seconds (default 60). Commands run in PowerShell on Windows. Cursor also runs hooks it finds in
.claude/settings*.json; the Claude adapter recognises that and stays silent.
"""

import json

from . import places_from, ticket_from_env, words_in

NAME, EVERYWHERE = "Cursor", False


def read(event, payload):
    roots = payload.get("workspace_roots")
    call = {"places": places_from(payload, *(roots[:1] if isinstance(roots, list) else [])), "ticket": ticket_from_env(),
            "session": str(payload.get("conversation_id") or payload.get("session_id") or "none")}
    if event == "turn":
        return {**call, "kind": "turn", "text": str(payload.get("prompt") or "")}
    if event == "text":
        return {**call, "kind": "text", "text": str(payload.get("text") or "")}
    if event == "tool":
        given = payload.get("tool_input")
        if isinstance(given, str):
            try:
                given = json.loads(given)
            except ValueError:
                pass
        said = str(payload.get("command") or "") if "tool_name" not in payload else words_in(given)
        return {**call, "kind": "tool", "tool": f"{payload.get('tool_name', 'Shell')} {said}\n{json.dumps(given, ensure_ascii=False)}", "text": said}
    if payload.get("status") in ("aborted", "error"):
        return None                          # the person stopped it, or it crashed: nothing is being handed in
    turns = payload.get("loop_count")
    turns = turns if isinstance(turns, int) else 0
    return {**call, "kind": "stop", "text": None, "first": turns == 0}


def answer(event, verdict, words, payload):
    if event == "tool":
        if verdict == "block":
            return json.dumps({"permission": "deny", "user_message": words, "agent_message": words})
        return json.dumps({"permission": "allow"})
    if event == "turn":
        return json.dumps({"continue": True, **({"additional_context": words} if verdict == "tell" else {})})
    return json.dumps({"followup_message": words} if event == "stop" and verdict == "block" else {})


def settings(command, timeout, tools):
    def one(event, seconds, **more):
        return {"command": command("cursor", event), "timeout": seconds, **more}
    entries = {"beforeSubmitPrompt": one("turn", 30), "afterAgentResponse": one("text", 30), "stop": one("stop", timeout, loop_limit=10)}
    if tools:
        entries.update(beforeShellExecution=one("tool", timeout), beforeMCPExecution=one("tool", timeout))
    return ".cursor/hooks.json", {"version": 1}, entries
