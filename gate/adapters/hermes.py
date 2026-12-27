"""Hermes Agent (NousResearch). Reference: the "Event Hooks" page of its docs, "Shell Hooks" section (read 2026-12-27; tried with 0.19.0 and a scripted model).

pre_verify      fires when a turn that edited files with Hermes's own file tools is about to end; {"decision": "block", "reason"}
                keeps it going, at most 3 times (agent.max_verify_nudges). It does NOT fire for a turn that only ran
                terminal commands or only talked, so the board's hand-in step is needed as well.
pre_tool_call   blocks one call. Used for Hermes's own board tools and for the board call given to the installer.
pre_llm_call    the start of a turn.
Hooks live in the user's config.yaml, not in the repository, and each must be approved once.
"""

import json
import os
import re
import sys
from pathlib import Path

from . import places_from, words_in

NAME, EVERYWHERE = "Hermes", True
HANDIN_TOOLS = "kanban_complete|kanban_request_review"
BEGIN, END = "# >>> done-gate (added by gate/install.py; remove with --uninstall)", "# <<< done-gate"


def read(event, payload):
    extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else {}
    call = {"places": places_from(payload), "seconds": 270,             # Hermes ends a hook after 300 and then lets the turn finish
            "session": str(payload.get("session_id") or "none"),
            "ticket": os.environ.get("DONE_GATE_TICKET") or str(extra.get("kanban_task_id") or "")}
    if event == "turn":
        return {**call, "kind": "turn", "text": str(extra.get("user_message") or "")}
    if event == "tool":
        name, given = str(payload.get("tool_name") or ""), payload.get("tool_input")
        if re.fullmatch(HANDIN_TOOLS, name) and isinstance(given, dict) and given.get("task_id"):
            call["ticket"] = str(given["task_id"])
        return {**call, "kind": "tool", "tool": f"{name} {words_in(given)}\n{json.dumps(given, ensure_ascii=False)}", "text": words_in(given),
                "handin": bool(re.fullmatch(HANDIN_TOOLS, name))}
    attempt = extra.get("attempt") if isinstance(extra.get("attempt"), int) else 0
    changed = extra.get("changed_paths")
    text = extra.get("final_response")
    return {**call, "kind": "stop", "text": text if isinstance(text, str) else None, "first": attempt == 0, "blocks": attempt,
            "changed": {str(p) for p in changed} if isinstance(changed, list) else None,
            "limit": 2}                      # Hermes stops asking after 3, so the third time has to be the letting go


def answer(event, verdict, words, payload):
    if verdict == "block":
        return json.dumps({"decision": "block", "reason": words})
    if verdict == "tell":
        return json.dumps({"context": words})
    return "{}"


# --- config.yaml, edited as text: the standard library has no YAML, and a rewrite would lose the owner's comments ---

def config_file() -> Path:
    if os.environ.get("HERMES_HOME", "").strip():
        return Path(os.path.expanduser(os.path.expandvars(os.environ["HERMES_HOME"]))) / "config.yaml"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "hermes" / "config.yaml"
    return Path.home() / ".hermes" / "config.yaml"


def wanted(command, timeout, tools):
    seconds = min(timeout, 300)                                          # Hermes allows no more
    matcher = f"{HANDIN_TOOLS}|terminal|mcp_.*" if tools else HANDIN_TOOLS
    return {"pre_llm_call": [("command", command("hermes", "turn")), ("timeout", 30)],
            "pre_verify": [("command", command("hermes", "stop")), ("timeout", seconds)],
            "pre_tool_call": [("matcher", matcher), ("command", command("hermes", "tool")), ("timeout", seconds), ("fail_closed", True)]}


def yaml_value(value) -> str:
    return json.dumps(value) if isinstance(value, (int, bool)) else "'" + value.replace("'", "''") + "'"


def add_to(text: str, entries: dict) -> str:
    """The config with the entries added inside marked lines. ValueError when the file is laid out in a way this cannot edit."""
    text = remove_from(text)
    lines = text.splitlines()
    if any("\t" in ln[: len(ln) - len(ln.lstrip())] for ln in lines):
        raise ValueError("it is indented with tabs")

    def item(fields, pad):
        out = [f"{pad}- {fields[0][0]}: {yaml_value(fields[0][1])}"]
        return out + [f"{pad}  {k}: {yaml_value(v)}" for k, v in fields[1:]]

    top = [i for i, ln in enumerate(lines) if re.match(r"hooks\s*:", ln)]
    if len(top) > 1:
        raise ValueError("it has more than one hooks: section")
    if not top:
        block = [BEGIN, "hooks:"]
        for event, fields in entries.items():
            block += [f"  {event}:"] + item(fields, "    ")
        return ("\n".join(lines) + "\n" if lines else "") + "\n".join(block + [END]) + "\n"
    start = top[0]
    after = re.sub(r"\s#.*$", "", lines[start].split(":", 1)[1]).strip()
    if after not in ("", "{}", "null", "~"):
        raise ValueError("its hooks: section is written on one line")
    if after:
        lines[start:start + 1] = [f"{BEGIN} was: {lines[start]}", "hooks:", END]
        start += 1
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0] in " #-"):
        end += 1
    body = [i for i in range(start + 1, end) if lines[i].strip() and not lines[i].lstrip().startswith("#")]
    width = len(lines[body[0]]) - len(lines[body[0]].lstrip()) if body else 2
    if body and width == 0:
        raise ValueError("its hooks: section is not indented")
    added = []
    for event, fields in entries.items():
        at = [i for i in body if re.match(rf" {{{width}}}{event}\s*:", lines[i])]
        if not at:
            added += [" " * width + f"{event}:"] + item(fields, " " * (width + 2))
            continue
        if re.sub(r"\s#.*$", "", lines[at[0]].split(":", 1)[1]).strip():
            raise ValueError(f"its hooks: {event}: list is written on one line")
        first = next((i for i in body if i > at[0]), None)
        pad = len(lines[first]) - len(lines[first].lstrip()) if first is not None and lines[first].lstrip().startswith("-") else width + 2
        lines[at[0]] += "\0" + "\n".join([BEGIN] + item(fields, " " * pad) + [END])
    if added:
        lines[start + 1 if after else start] += "\0" + "\n".join([BEGIN] + added + [END])
    return "\n".join(ln.replace("\0", "\n") for ln in lines) + "\n"


def remove_from(text: str) -> str:
    """The config without the marked lines, and without unmarked leftovers if Hermes rewrote the file and dropped comments."""
    out, inside = [], False
    for ln in text.splitlines():
        if ln.startswith(BEGIN):
            inside = True
            if " was: " in ln:
                out.append(ln.split(" was: ", 1)[1])
        elif inside and ln.startswith(END):
            inside = False
        elif not inside:
            out.append(ln)
    if inside:
        raise ValueError(f"it has a line {BEGIN!r} without its closing {END!r}")
    i = 0
    while i < len(out):
        m = re.match(r"(\s*)- ", out[i])
        if not m:
            i += 1
            continue
        stop = i + 1
        while stop < len(out) and out[stop].strip() and len(out[stop]) - len(out[stop].lstrip()) > len(m.group(1)):
            stop += 1
        if "done_gate.py" in "".join(out[i:stop]):
            alone = i > 0 and re.match(r"\s+\w+\s*:\s*$", out[i - 1]) and (stop == len(out) or not out[stop].startswith(m.group(1) + "-"))
            del out[i - 1 if alone else i:stop]
            i -= 1 if alone else 0
        else:
            i = stop
    return "\n".join(out) + ("\n" if out and (text.endswith("\n") or BEGIN in text) else "")
