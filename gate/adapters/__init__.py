"""One thin adapter per agent. Each module has the same five names:

NAME        how the agent is called in messages
EVERYWHERE  True when the agent's hooks are set per user, so the gate must first ask whether this folder is gated
read        the agent's event -> {"kind": turn|text|stop|tool, "places", "session", "text", ...}, or None to stay out
answer      the gate's verdict (allow | tell | block | release) -> what to print for this agent
install     (in install.py's terms) which file to edit and which entries to put in it
"""


def places_from(payload: dict, *more) -> list:
    """Folders this event is about, most general first."""
    import os
    found = [p for p in more if isinstance(p, str) and p]
    if isinstance(payload.get("cwd"), str) and payload["cwd"]:
        found.append(payload["cwd"])
    return found or [os.getcwd()]


def words_in(value) -> str:
    """All text inside a tool call's arguments, one piece per line."""
    if isinstance(value, dict):
        return "\n".join(filter(None, map(words_in, value.values())))
    if isinstance(value, list):
        return "\n".join(filter(None, map(words_in, value)))
    return value if isinstance(value, str) else "" if value is None else str(value)


def ticket_from_env() -> str:
    import os
    return os.environ.get("DONE_GATE_TICKET", "")
