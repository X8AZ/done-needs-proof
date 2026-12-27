"""The door: GitHub's webhooks come in here, are proven to be GitHub's, and become jobs. Nothing is run or fetched."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 5 << 20
log = logging.getLogger("done-check")


def signed(secret: str, body: bytes, header: str | None) -> bool:
    want = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(secret) and hmac.compare_digest(want.encode(), (header or "").encode("utf-8", "replace"))


def jobs_from(event: str, p: dict, pulls_with) -> list[tuple[int, str, int]]:
    """Which pull requests this delivery asks to have checked: [(installation, "owner/repo", number)]."""
    action, repo = p.get("action"), (p.get("repository") or {}).get("full_name")
    installation = (p.get("installation") or {}).get("id")
    if not repo or not installation:
        return []
    numbers = []
    if event == "pull_request":
        # "edited" matters only when the pull request was pointed at another base branch.
        if action in ("opened", "synchronize", "reopened") or (action == "edited" and "base" in (p.get("changes") or {})):
            numbers = [p["pull_request"]["number"]]
    elif event == "pull_request_review":
        # An approval can turn a weakened check green; taking it back must turn it red again.
        if action == "dismissed" or (action == "submitted" and p["review"]["state"].lower() != "commented"):
            numbers = [p["pull_request"]["number"]]
    elif event in ("check_run", "check_suite") and action == "rerequested":
        numbers = pulls_with(repo, p[event]["head_sha"])
    return [(int(installation), str(repo), int(n)) for n in numbers]


class Handler(BaseHTTPRequestHandler):
    timeout = 20                    # seconds a client may keep us waiting
    server_version, sys_version = "done-check", ""

    def reply(self, code: int, text: str) -> None:
        body = (text + "\n").encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply(200, "ok") if self.path == "/healthz" else self.reply(404, "nothing here")

    def do_POST(self):
        if self.path != "/webhook":
            return self.reply(404, "nothing here")
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch("[0-9]{1,9}", length) or int(length) > MAX_BODY:
            return self.reply(413, "too large, or no length given")
        body, end = b"", time.monotonic() + self.timeout
        while len(body) < int(length):              # not one read(): a byte every ten seconds would hold us for ever
            part = self.rfile.read1(int(length) - len(body))
            if not part or time.monotonic() > end:
                return self.reply(408, "too slow")
            body += part
        if not signed(self.server.secret, body, self.headers.get("X-Hub-Signature-256")):
            log.warning("refused a delivery with a bad signature")
            return self.reply(401, "bad signature")
        delivery, event = self.headers.get("X-GitHub-Delivery", ""), self.headers.get("X-GitHub-Event", "")
        if not delivery:
            return self.reply(400, "no delivery number")
        try:
            jobs = jobs_from(event, json.loads(body), self.server.store.pulls_with)
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return self.reply(400, "not a payload we understand")
        if not self.server.store.accept(delivery, body, jobs):
            return self.reply(200, "seen before, ignored")
        self.server.wake.set()
        self.reply(202, f"{len(jobs)} job(s) queued")

    def log_message(self, form, *args):
        log.info("%s %s", self.address_string(), form % args)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 512        # Python's own 5 drops part of a burst, and GitHub does not send again


def server(listen: str, secret: str, store, wake) -> Server:
    host, port = listen.rsplit(":", 1)
    s = Server((host, int(port)), Handler)
    s.secret, s.store, s.wake = secret, store, wake
    return s
