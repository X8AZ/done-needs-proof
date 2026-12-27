"""The real app (`python -m app serve`, its own process, configured only by environment variables) beside a fake
GitHub. `python -m app.tests.try_pr` and the end-to-end tests both use it."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from app.tests.fake_github import APP_ID, FakeGitHub

ROOT = Path(__file__).resolve().parents[2]
SECRET = "webhook-secret-for-tests"
KEY = "sk-reviewer-key-for-tests"


class Site:
    def __init__(self, folder: Path, **settings):
        self.folder = Path(folder)
        self.github = FakeGitHub(self.folder)
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        self.url, self.n = f"http://127.0.0.1:{port}", 0
        self.settings = {"app_id": APP_ID, "private_key_file": str(self.github.key), "webhook_secret": SECRET,
                         "api_url": self.github.url, "git_url": self.github.url, "data_dir": str(self.folder / "data"),
                         "listen": f"127.0.0.1:{port}", "backend": "local", **settings}
        self.start()

    def start(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("DONE_CHECK_")}
        env.update({"DONE_CHECK_" + k.upper(): str(v) for k, v in self.settings.items()})
        self.log = self.folder / "app.log"
        self.p = subprocess.Popen([sys.executable, "-m", "app", "serve"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                                  stderr=open(self.log, "ab"))
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url + "/healthz", timeout=5)
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("the app did not start:\n" + self.log.read_text())

    def stop(self, how=signal.SIGTERM):
        self.p.send_signal(how)
        self.p.wait(30)

    def deliver(self, event, payload, **more):
        return self.github.deliver(self.url, SECRET, event, payload, **more)

    def result(self, repo, sha, after=0) -> dict:
        """The newest finished check run on this commit, once there are more than `after` of them."""
        end = time.time() + 300 + 60 * float(self.settings.get("minutes", 30))
        while time.time() < end:
            runs = [c for c in self.github.checks if c["repo"] == repo and c["head_sha"] == sha]
            if len(runs) > after and runs[-1]["status"] == "completed":
                return runs[-1]
            time.sleep(0.05)
        raise TimeoutError("no finished check; the app's log ends:\n" + self.log.read_text()[-3000:])

    def try_pull(self, base, change, approve=(), **more) -> dict:
        """New repository, new pull request, signed webhook: the check run that comes back."""
        self.n += 1
        repo = f"owner/repo{self.n}"
        number = self.github.pull(repo, base, change, **more)
        for login in approve:
            self.github.approve(repo, number, login)
        assert self.deliver("pull_request", self.github.payload(repo, number))[0] == 202
        return self.result(repo, self.github.pulls[repo, number]["head"]["sha"])
