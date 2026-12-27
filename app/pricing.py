"""The place where a paid plan would be enforced. Switched off: unless DONE_CHECK_PRICING is exactly "on", every
repository is served and this file reads nothing. No price has been decided, so none is written here."""

from __future__ import annotations

import json


def allowed(settings, repo: str, private: bool) -> bool:
    """Public repositories are always free. A private one is served if its owner is in the plans file:
    {"owner-name": "plan-name"}."""
    if settings.pricing != "on" or not private:
        return True
    with open(settings.plans_file, encoding="utf-8") as f:
        return repo.split("/")[0].lower() in {owner.lower() for owner in json.load(f)}
