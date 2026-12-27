"""Send one pull request through the whole app on this machine, against the fake GitHub, and print the check it posts.

    python -m app.tests.try_pr BASE_FOLDER CHANGED_FOLDER [--approve LOGIN]... [--author LOGIN] [--json]

BASE_FOLDER is the base branch's files, CHANGED_FOLDER the author's version of them. Needs root (the local back end
sets memory limits as root, then gives root up). Exit code: 0 success, 1 failure, 3 neutral or cancelled.
"""

import argparse
import json
import sys
import tempfile

from app.tests.site import Site


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base")
    ap.add_argument("change")
    ap.add_argument("--approve", action="append", default=[], metavar="LOGIN", help="approves the exact commit, may write")
    ap.add_argument("--author", default="author")
    ap.add_argument("--message", default="change", help="the commit message, for example with a Co-Authored-By line")
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--json", action="store_true", help="print the raw check run")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="done-check-try-") as folder:
        site = Site(folder, minutes=a.minutes)
        try:
            check = site.try_pull(a.base, a.change, a.approve, author=a.author, message=a.message)
        finally:
            site.stop()
    if a.json:
        print(json.dumps(check, indent=2))
    else:
        print(f"{check['name']}: {check['conclusion'].upper()} - {check['output']['title']}\n\n{check['output']['summary']}")
    return {"success": 0, "failure": 1}.get(check["conclusion"], 3)


if __name__ == "__main__":
    sys.exit(main())
