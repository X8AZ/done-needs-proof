"""Talking to GitHub: who we are (App key -> one-hour token for one repository), the API calls we need, and git.

The App's private key is read only by `openssl`, the token goes only to the two configured GitHub addresses, and
neither is ever on a command line.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

NAME = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
PERMISSIONS = {"contents": "read", "pull_requests": "read", "checks": "write"}      # as in manifest.json
MAX_FILES, MAX_BYTES = 100_000, 1 << 30        # a pull request that unpacks to more than this is not run
MAX_LISTING, MAX_READ = 64 << 20, 5 << 20      # bytes taken into our own memory: a list of files, one file


class GitHubError(Exception):
    """GitHub, or the network, said no. Worth another try."""
    code = 0


class CannotCheck(Exception):
    """This pull request cannot be checked, and trying again will not help. The text is shown to its author."""


def as_posted(title: str, summary: str, text: str) -> dict:
    """The report in the form GitHub takes. File names and claims may hold half characters that are not valid text; GitHub
    would refuse the whole report."""
    given = {"title": title[:250], "summary": summary[:65000], "text": text[:65000]}
    return {k: v.encode("utf-8", "replace").decode() for k, v in given.items()}


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class GitHub:
    """One installation, one repository, one job. Make a new one for each job; nothing is cached between them."""

    def __init__(self, settings, installation: int, repo: str):
        if not NAME.fullmatch(repo):
            raise CannotCheck(f"not a repository name: {repo!r}")
        self.s, self.installation, self.repo, self._token = settings, int(installation), repo, ("", 0.0)

    # -- identity ------------------------------------------------------------------------------------------------
    def app_jwt(self) -> str:
        now = int(time.time())
        head = b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        body = b64(json.dumps({"iat": now - 60, "exp": now + 540, "iss": self.s.app_id}).encode())
        p = subprocess.run(["openssl", "dgst", "-sha256", "-sign", self.s.private_key_file],
                           input=f"{head}.{body}".encode(), capture_output=True, timeout=30)
        if p.returncode:
            raise GitHubError("openssl could not sign with the App's private key file")
        return f"{head}.{body}.{b64(p.stdout)}"

    def token(self) -> str:
        """An installation token for this one repository and these permissions only, whatever else was granted."""
        if self._token[1] < time.time():
            answer = self.request("POST", f"/app/installations/{self.installation}/access_tokens",
                                  {"repositories": [self.repo.split("/")[1]], "permissions": PERMISSIONS},
                                  auth=self.app_jwt())
            self._token = (answer["token"], time.time() + 45 * 60)
        return self._token[0]

    # -- the API -------------------------------------------------------------------------------------------------
    def request(self, method: str, path: str, body=None, auth: str = ""):
        req = urllib.request.Request(self.s.api_url + path, method=method,
                                     data=None if body is None else json.dumps(body).encode())
        req.add_header("Authorization", "Bearer " + (auth or self.token()))
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "done-check-app")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as exc:
            error = GitHubError(f"{method} {path}: HTTP {exc.code} {exc.read()[:300].decode('utf-8', 'replace')}")
            error.code = exc.code
            raise error from None
        except (OSError, ValueError) as exc:
            raise GitHubError(f"{method} {path}: {exc}") from None

    def pull(self, number: int) -> dict:
        return self.request("GET", f"/repos/{self.repo}/pulls/{int(number)}")

    def approvers(self, pull: dict) -> list[str]:
        """People who approved exactly this commit, did not take it back, can write to the repository, and are not
        the author. (Anyone at all can press "approve" on a public repository, so write access is checked. Bots do not
        count: an author can write a workflow that approves.)"""
        latest, page = {}, 1
        while True:
            reviews = self.request("GET", f"/repos/{self.repo}/pulls/{pull['number']}/reviews?per_page=100&page={page}")
            for r in reviews:
                if r.get("user") and r["user"].get("type") != "Bot" and r["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
                    latest[r["user"]["login"]] = (r["state"], r.get("commit_id"))
            if len(reviews) < 100:
                break
            page += 1
        names = []
        for login, verdict in latest.items():
            if verdict == ("APPROVED", pull["head"]["sha"]) and login.lower() != pull["user"]["login"].lower():
                try:
                    may = self.request("GET", f"/repos/{self.repo}/collaborators/{login}/permission")
                except GitHubError as exc:
                    if exc.code != 404:
                        raise
                    may = {}
                if may.get("permission") in ("admin", "write"):
                    names.append(login)
        return sorted(names)

    def on_default_branch(self, path: str) -> bytes | None:
        """A small file of the repository's default branch as it is now; None if there is none, b"" if it is not a small file."""
        try:
            got = self.request("GET", f"/repos/{self.repo}/contents/{path}")
        except GitHubError as exc:
            if exc.code != 404:
                raise
            return None
        return base64.b64decode(got["content"]) if isinstance(got, dict) and got.get("encoding") == "base64" else b""

    def start_check(self, name: str, sha: str, summary: str) -> int:
        return self.request("POST", f"/repos/{self.repo}/check-runs", {
            "name": name, "head_sha": sha, "status": "in_progress",
            "output": {"title": "Re-running the claims", "summary": summary}})["id"]

    def finish_check(self, check_id: int, conclusion: str, title: str, summary: str, text: str = "") -> None:
        output = as_posted(title, summary, text)
        self.request("PATCH", f"/repos/{self.repo}/check-runs/{check_id}",
                     {"status": "completed", "conclusion": conclusion, "output": {k: v for k, v in output.items() if v}})


class Checkout:
    """A bare clone with the base branch's tip, the pull request's head, and the result of merging the two.

    The merge result is what is graded: it is what the base branch would become, so a pull request started from an
    old commit cannot dodge claims added since. It is made here, from commits fetched by reference, not asked for.
    """

    def __init__(self, github: GitHub, folder: Path):
        self.github, self.dir = github, Path(folder)
        subprocess.run(["git", "init", "-q", "--bare", str(self.dir)], check=True, capture_output=True,
                       env=self.env(False))
        # Files come out exactly as committed: no attribute of theirs may hide or rewrite one.
        (self.dir / "info").mkdir(exist_ok=True)
        (self.dir / "info/attributes").write_text("* -text -eol -ident -filter -working-tree-encoding -export-ignore "
                                                  "-export-subst merge=text\n")
        for key, value in (("remote.origin.url", f"{github.s.git_url}/{github.repo}.git"),
                           ("remote.origin.promisor", "true"), ("remote.origin.partialclonefilter", "blob:none")):
            self.git("config", key, value)

    def env(self, network=True) -> dict:
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "SSL_CERT_FILE", "GIT_SSL_CAINFO")
               or k.lower() in ("https_proxy", "http_proxy", "no_proxy")}
        env.update(HOME="/nonexistent", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", LC_ALL="C",
                   GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="https:http")
        if network:
            basic = base64.b64encode(b"x-access-token:" + self.github.token().encode()).decode()
            pairs = {f"http.{self.github.s.git_url}/.extraHeader": f"Authorization: Basic {basic}",
                     "http.followRedirects": "false"}
            env["GIT_CONFIG_COUNT"] = str(len(pairs))
            for n, (k, v) in enumerate(pairs.items()):
                env[f"GIT_CONFIG_KEY_{n}"], env[f"GIT_CONFIG_VALUE_{n}"] = k, v
        return env

    def git(self, *args, stdin: bytes = b"", ok=(0,), network=False, most=MAX_LISTING, cut=False, **env) -> bytes:
        """What git prints, never more than `most` bytes of it: a few small objects can describe a billion files, and
        this runs in the app's own process. More than that is an error, or with cut=True, cut off."""
        with tempfile.TemporaryFile(dir=self.dir) as given, tempfile.TemporaryFile(dir=self.dir) as errors:
            given.write(stdin)
            given.seek(0)
            p = subprocess.Popen(["timeout", "-s", "KILL", "600", "prlimit", f"--as={4 << 30}", f"--fsize={2 << 30}", "git",
                                  "--git-dir", str(self.dir), *args], stdin=given, stdout=subprocess.PIPE, stderr=errors,
                                 env={**self.env(network), **env})
            with p.stdout:
                out = p.stdout.read(most + 1)
            code = p.wait()                         # closing the pipe ends a git that has more to say
            errors.seek(0)
            problem = errors.read()[-500:].decode("utf-8", "replace")
        if len(out) > most:
            if not cut:
                raise CannotCheck(f"git {args[0]} gave more than {most >> 20} MB; this is too large to check")
        elif code in (137, -9):
            raise CannotCheck(f"git {args[0]} took longer than ten minutes")
        elif code not in ok:
            raise GitHubError(f"git {args[0]} failed: {problem}")
        self.returncode = code
        return out[:most]

    def fetch(self, base_ref: str, number: int) -> tuple[str, str]:
        """(tip of the base branch now, head of the pull request now)."""
        self.git("fetch", "-q", "--no-tags", "--filter=blob:none", "origin", f"+refs/heads/{base_ref}:refs/x/base",
                 f"+refs/pull/{int(number)}/head:refs/x/head", network=True)
        return tuple(self.git("rev-parse", f"refs/x/{n}").decode().strip() for n in ("base", "head"))

    def merge(self, base: str, head: str) -> str:
        """The tree the base branch would have after the merge."""
        out = self.git("merge-tree", "--write-tree", "--no-messages", base, head, ok=(0, 1), network=True)
        if self.returncode:
            raise CannotCheck("the pull request conflicts with the base branch, so there is no merged result to check. "
                              "Nothing was run")
        return out.decode().split()[0]

    def files(self, tree: str) -> dict[str, tuple[str, str]]:
        """{path: (mode, object id)} of every file, link and submodule in the tree."""
        out = self.git("ls-tree", "-r", "-z", "--full-tree", tree, network=True)
        rows = [row.split(b"\t", 1) for row in out.split(b"\0") if row]
        if len(rows) > MAX_FILES:
            raise CannotCheck(f"the merged result has {len(rows)} files; at most {MAX_FILES} are supported")
        return {path.decode("utf-8", "surrogateescape"): (meta.split()[0].decode(), meta.split()[2].decode())
                for meta, path in rows}

    def read(self, files: dict, path: str, skip_large=False) -> bytes | None:
        """A regular file's content straight from git, never through the file system (so never through a link)."""
        mode, oid = files.get(path, ("", ""))
        if mode not in ("100644", "100755"):
            return None
        if int(self.git("cat-file", "-s", oid, network=True)) > MAX_READ:
            if skip_large:
                return None
            raise CannotCheck(f"{path} is larger than {MAX_READ >> 20} MB; this is too large to check")
        return self.git("cat-file", "blob", oid, most=MAX_READ)

    def export(self, tree: str, files: dict, folder: Path) -> None:
        """Write the tree's files to `folder`. Submodules are left empty; hooks and filters do not exist here."""
        wanted = sorted({oid for mode, oid in files.values() if mode != "160000"})
        listing = "".join(oid + "\n" for oid in wanted).encode()
        if wanted:
            self.git("-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q", "origin", "--no-tags",
                     "--no-write-fetch-head", "--filter=blob:none", "--stdin", stdin=listing, network=True)
        sizes = dict(ln.split() for ln in self.git("cat-file", "--batch-check=%(objectname) %(objectsize)",
                                                   stdin=listing).decode().splitlines())
        total = sum(int(sizes[oid]) for mode, oid in files.values() if mode != "160000")
        if total > MAX_BYTES:
            raise CannotCheck(f"the repository unpacks to {total >> 20} MB; at most {MAX_BYTES >> 20} MB are supported")
        folder.mkdir(parents=True)
        self.git("--work-tree", str(folder), "read-tree", "--reset", "-u", tree,
                 GIT_INDEX_FILE=str(self.dir / f"index-{folder.name}"))

    def diff(self, base: str, tree: str, *options) -> bytes:
        """At most MAX_READ of it; the review sends less and says when it was cut."""
        return self.git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", *options, base, tree, network=True,
                        most=MAX_READ, cut=True)
