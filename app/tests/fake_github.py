"""A stand-in for GitHub, for tests only: the few API calls the app makes, git over HTTP, signed webhooks, and (at
/v1/chat/completions) a second-vendor model that answers whatever the test tells it to.

Written from GitHub's public documentation. It has NOT been compared with the real service. It is strict where the
app could be sloppy: a wrong key, an expired or over-long app token, a missing permission or a repository outside the
token's list is refused as GitHub documents it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

INSTALLATION, APP_ID = 4242, "1001"
GIT_ENV = {"PATH": os.environ["PATH"], "HOME": "/nonexistent", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@example.invalid", "GIT_COMMITTER_NAME": "a",
           "GIT_COMMITTER_EMAIL": "a@example.invalid"}


def git(folder, *args, **env) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True,
                          env={**GIT_ENV, **env}).stdout.strip()


class FakeGitHub:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.key = self.folder / "app.pem"
        subprocess.run(["openssl", "genrsa", "-out", str(self.key), "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", str(self.key), "-pubout", "-out", str(self.folder / "app.pub")],
                       check=True, capture_output=True)
        self.pulls, self.reviews, self.permissions, self.checks, self.tokens = {}, {}, {}, [], {}
        self.log, self.fail = [], []                    # requests seen; [(regex, code)] to refuse once each
        self.model_answer, self.model_asked = "", []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_one(self):
                fake.handle(self)
            do_GET = do_POST = do_PATCH = handle_one

            def log_message(self, *a):
                pass
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    # -- making repositories and pull requests -----------------------------------------------------------------------
    def commit(self, repo: str, branch: str, source, start=None, message="change") -> str:
        """Make `branch` hold exactly the files of `source` (a folder, or {path: text}; None as text deletes)."""
        bare = self.folder / "repos" / f"{repo}.git"
        if not bare.exists():
            bare.mkdir(parents=True)
            git(bare, "init", "-q", "--bare", "-b", "main")
            for k, v in (("http.receivepack", "false"), ("uploadpack.allowFilter", "true"),
                         ("uploadpack.allowAnySHA1InWant", "true")):
                git(bare, "config", k, v)
        tree = self.folder / f"tree-{uuid.uuid4().hex}"
        if isinstance(source, dict):
            tree.mkdir()
            if start:
                git(bare, "--work-tree", str(tree), "checkout", "-q", start, "--", ".")
            for path, text in source.items():
                at = tree / path
                if text is None:
                    at.unlink()
                else:
                    at.parent.mkdir(parents=True, exist_ok=True)
                    if text.startswith("-> "):
                        at.unlink(missing_ok=True)
                        at.symlink_to(text[3:])
                    else:
                        at.write_text(text)
        else:
            shutil.copytree(source, tree, symlinks=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        index = {"GIT_INDEX_FILE": str(tree) + ".index"}
        git(tree, "--git-dir", str(bare), "--work-tree", str(tree), "add", "-f", "-A", ".", **index)
        oid = git(bare, "write-tree", **index)
        sha = git(bare, "commit-tree", oid, "-m", message, *(["-p", start] if start else []))
        git(bare, "update-ref", f"refs/heads/{branch}", sha)
        shutil.rmtree(tree)
        return sha

    def pull(self, repo: str, base, change, author="author", base_ref="main", private=False, message="change") -> int:
        """A new pull request in a new repository: `base` is the base branch, `change` the author's version."""
        tip = self.commit(repo, base_ref, base)
        return self.open(repo, tip, change, author, base_ref, private, message)

    def open(self, repo, start, change, author="author", base_ref="main", private=False, message="change") -> int:
        number = 1 + max([n for r, n in self.pulls if r == repo], default=0)
        self.pulls[repo, number] = {"number": number, "state": "open", "user": {"login": author},
                                    "base": {"ref": base_ref, "repo": {"full_name": repo, "private": private}}}
        self.push(repo, number, change, start, message)
        return number

    def push(self, repo, number, change, start=None, message="change") -> str:
        pull = self.pulls[repo, number]
        sha = self.commit(repo, f"pr-{number}", change, start or pull["head"]["sha"], message)
        git(self.folder / "repos" / f"{repo}.git", "update-ref", f"refs/pull/{number}/head", sha)
        pull["head"] = {"sha": sha}
        pull["updated_at"] = time.time()
        return sha

    def approve(self, repo, number, login, permission="write", state="APPROVED", sha=None):
        self.permissions[login] = permission
        self.reviews.setdefault((repo, number), []).append(
            {"user": {"login": login}, "state": state, "commit_id": sha or self.pulls[repo, number]["head"]["sha"]})

    # -- webhooks ------------------------------------------------------------------------------------------------------
    def deliver(self, to: str, secret: str, event: str, payload: dict, signature=None, delivery=None) -> tuple[int, str]:
        body = json.dumps(payload).encode()
        signature = signature if signature is not None else \
            "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        req = urllib.request.Request(to + "/webhook", data=body, headers={
            "X-GitHub-Event": event, "X-GitHub-Delivery": delivery or str(uuid.uuid4()),
            "X-Hub-Signature-256": signature, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode()

    def payload(self, repo, number, action="opened", **more) -> dict:
        return {"action": action, "number": number, "pull_request": self.pulls[repo, number],
                "repository": {"full_name": repo}, "installation": {"id": INSTALLATION}, **more}

    # -- serving -------------------------------------------------------------------------------------------------------
    def handle(self, h) -> None:
        body = h.rfile.read(int(h.headers.get("Content-Length") or 0))
        if h.headers.get("Transfer-Encoding") == "chunked":
            while (size := int(h.rfile.readline(), 16)):
                body += h.rfile.read(size)
                h.rfile.readline()
        path, _, query = h.path.partition("?")
        auth = h.headers.get("Authorization", "")
        self.log.append((h.command, h.path, auth))
        for rule in self.fail:
            if re.search(rule[0], h.path):
                self.fail.remove(rule)
                return self.answer(h, rule[1], {"message": "made to fail"})
        if ".git/" in path:
            return self.serve_git(h, path, query, body, auth)
        if re.search(rb"\\ud[89a-f]..(?!\\ud[c-f])", body, re.I):          # half a character: not valid text
            return self.answer(h, 400, {"message": "Problems parsing JSON"})
        code, data = self.api(h.command, path, query, json.loads(body or b"null"), auth)
        self.answer(h, code, data)

    @staticmethod
    def answer(h, code, data, kind="application/json"):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        h.send_response(code)
        h.send_header("Content-Type", kind)
        h.send_header("Content-Length", str(len(raw)))
        h.end_headers()
        h.wfile.write(raw)

    def may(self, token: str, repo: str, permission: str, level="read") -> bool:
        t = self.tokens.get(token)
        have = (t or {}).get("permissions", {}).get(permission)
        return bool(t) and t["expires"] > time.time() and repo in t["repos"] and (have == "write" or have == level)

    def app_token_ok(self, jwt: str) -> bool:
        try:
            head, body, sig = jwt.split(".")
            pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))      # noqa: E731
            (self.folder / "sig").write_bytes(pad(sig))
            ok = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(self.folder / "app.pub"), "-signature",
                                 str(self.folder / "sig")], input=f"{head}.{body}".encode(), capture_output=True)
            claims = json.loads(pad(body))
            return ok.returncode == 0 and claims["iss"] == APP_ID and claims["iat"] <= time.time() < claims["exp"] \
                <= time.time() + 600
        except (ValueError, KeyError):
            return False

    def api(self, method, path, query, data, auth):
        token = auth.removeprefix("Bearer ")
        if path == "/v1/chat/completions":
            self.model_asked.append((auth, data))
            return 200, {"id": "answer-1", "model": data["model"] + "-2026-served", "usage": {"prompt_tokens": 10},
                         "choices": [{"message": {"role": "assistant", "content": self.model_answer}}]}
        if m := re.fullmatch(r"/app/installations/(\d+)/access_tokens", path):
            if not self.app_token_ok(token):
                return 401, {"message": "bad app token"}
            if int(m[1]) != INSTALLATION:
                return 404, {"message": "Not Found"}
            owner = {r.split("/")[1]: r for r, _ in self.pulls}
            new = "ghs_" + secrets.token_hex(18)
            self.tokens[new] = {"permissions": data["permissions"], "repos": [owner[r] for r in data["repositories"]],
                                "expires": time.time() + 3600}
            return 201, {"token": new}
        m = re.fullmatch(r"/repos/([^/]+/[^/]+)/(.+)", path)
        if not m or token not in self.tokens:
            return 401, {"message": "Bad credentials"}
        repo, rest = m[1], m[2]
        denied = 403, {"message": "Resource not accessible by integration"}
        if p := re.fullmatch(r"pulls/(\d+)(/reviews)?", rest):
            if not self.may(token, repo, "pull_requests"):
                return denied
            key = repo, int(p[1])
            if not p[2]:
                return (200, self.pulls[key]) if key in self.pulls else (404, {"message": "Not Found"})
            page = int(re.search(r"\bpage=(\d+)", query)[1])
            return 200, self.reviews.get(key, [])[(page - 1) * 100:page * 100]
        if p := re.fullmatch(r"contents/(.+)", rest):       # without a "ref": the default branch
            if not self.may(token, repo, "contents"):
                return denied
            found = subprocess.run(["git", "-C", str(self.folder / "repos" / f"{repo}.git"), "cat-file", "blob", f"HEAD:{p[1]}"],
                                   capture_output=True, env=GIT_ENV)
            return (404, {"message": "Not Found"}) if found.returncode else (200, {
                "type": "file", "encoding": "base64", "content": base64.encodebytes(found.stdout).decode()})
        if p := re.fullmatch(r"collaborators/([^/]+)/permission", rest):
            level = self.permissions.get(p[1], "read")
            return (200, {"permission": level}) if level else (404, {"message": "Not Found"})
        if rest.startswith("check-runs"):
            if not self.may(token, repo, "checks", "write"):
                return denied
            if method == "POST":
                n = len(self.checks) + 1
                self.checks.append({"id": n, "repo": repo, "url": f"{self.url}/repos/{repo}/check-runs/{n}", **data})
                return 201, self.checks[-1]
            run = self.checks[int(rest.split("/")[1]) - 1]
            if data.get("conclusion") not in ("success", "failure", "neutral", "cancelled", "timed_out", "action_required"):
                return 422, {"message": "bad conclusion"}
            if max(len(data["output"].get(k, "")) for k in ("summary", "text")) > 65535:
                return 422, {"message": "output too long"}
            run.update(data)
            return 200, run
        return 404, {"message": "Not Found"}

    def serve_git(self, h, path, query, body, auth):
        repo = path.strip("/").split(".git/")[0]
        try:
            user, token = base64.b64decode(auth.removeprefix("Basic ")).decode().split(":", 1)
        except ValueError:
            user, token = "", ""
        if user != "x-access-token" or not self.may(token, repo, "contents"):
            return self.answer(h, 401, {"message": "no"})
        env = {**GIT_ENV, "GIT_PROJECT_ROOT": str(self.folder / "repos"), "GIT_HTTP_EXPORT_ALL": "1", "PATH_INFO": path,
               "QUERY_STRING": query, "REQUEST_METHOD": h.command, "CONTENT_TYPE": h.headers.get("Content-Type", ""),
               "CONTENT_LENGTH": str(len(body)), "GIT_PROTOCOL": h.headers.get("Git-Protocol", ""),
               "HTTP_CONTENT_ENCODING": h.headers.get("Content-Encoding", "")}
        out = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True).stdout
        head, _, data = out.partition(b"\r\n\r\n")
        fields = dict(ln.split(": ", 1) for ln in head.decode().split("\r\n"))
        self.answer(h, int(fields.get("Status", "200").split()[0]), data, fields.get("Content-Type", ""))
