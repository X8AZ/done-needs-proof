#!/usr/bin/env python3
"""Fetch every agent instruction file a repository has at the commit its HEAD ref points to.

    python3 audit/fetch.py --out DATA_DIR LIST [LIST ...]

LIST files are JSON lines ({"repo": "owner/name", "group": "research", ...}; a URL in "repo", "url",
"repo_url", "repository" or "github" also works) or tab-separated "owner/name<TAB>group".

For each repository (GitHub, and gitlab.com on a best-effort basis), with no API and no token:
  1. ask the git endpoint what HEAD is (protocol-v2 ls-refs, one small POST). This separates repositories
     that do not exist (or are private) and empty repositories from repositories that exist.
  2. list every path in the HEAD commit with a shallow clone that downloads no file contents
     (`git clone --bare --depth 1 --filter=blob:none`), and match the paths against PATTERNS below.
     This is how nested files (.cursor/rules/*.mdc, sub-directory AGENTS.md, .github/instructions/...)
     are reached without the API.
  3. download each matching file from raw.githubusercontent.com at that commit, check it against the
     git blob hash from step 2, and save it.
`--discover probe` replaces step 2 by requesting a fixed list of root paths (ROOT_PROBE) from
raw.githubusercontent.com/<repo>/HEAD/, for use if the git endpoint starts refusing clones.

Outputs in DATA_DIR (all append-only, so an interrupted run resumes where it stopped; repositories whose
last record is a transient error are tried again):
  repos.jsonl     one record per repository: status, head commit, default branch, every file found
  requests.tsv    every request made: time, kind, repository, path, status, bytes, seconds, attempt
  blobs/ab/<sha>  file contents, stored once per git blob hash (the de-duplication key for exact copies)
  files/<host>/<owner>/<repo>/<path>   the same contents laid out by repository (hard links)
  sessions.jsonl  one line per run: requests, seconds, sustained rate

Polite: a bounded number of workers (--workers), one keep-alive connection per worker and host, and on
429 or 5xx every worker pauses (Retry-After if given, else exponential backoff with jitter).
Standard library only; needs `git` on PATH. Fetched text is untrusted: nothing here executes it.
"""
import argparse, collections, hashlib, http.client, json, os, random, re, shutil, ssl, subprocess, sys
import tempfile, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

UA = "instruction-file-audit/0.1 (research; polite, resumable)"
MAX_BYTES = 2_000_000          # larger files are saved truncated and flagged
MAX_TRIES = 6
VENDORED = re.compile(r"(?:^|/)(?:node_modules|vendor|vendored|third[_-]?party|site-packages|\.venv|venv|bower_components|Pods)/", re.I)

# kind: core  = a file an agent loads by default for the repository or one of its directories
#       rules = a file in a tool's rule folder (may be scoped to some paths)
#       skills = on-demand material (skills, commands, sub-agent and prompt definitions)
# Each pattern names the tool that reads the path. audit/RULES.md lists how often each matched.
PATTERNS = [
    ("core", "agents-md", r"(?:^|/)AGENTS(?:\.override)?\.md$|^(?i:agents?)\.md$"),   # AGENTS.md (Codex, Cursor, Copilot, Jules, Amp, ...), any directory; other spellings and AGENT.md (older Amp name) at the root only
    ("core", "claude", r"(?:^|/)CLAUDE(?:\.local)?\.md$|^(?i:claude)\.md$"),         # Claude Code, incl. .claude/CLAUDE.md and nested
    ("core", "gemini", r"(?:^|/)GEMINI\.md$|^(?i:gemini)\.md$"),                    # Gemini CLI
    ("core", "copilot", r"^\.github/copilot-instructions\.md$"),               # GitHub Copilot
    ("core", "cursor-legacy", r"^\.cursorrules$"),                             # Cursor (older single file)
    ("core", "windsurf-legacy", r"^\.windsurfrules$"),                         # Windsurf (older single file)
    ("core", "cline", r"^\.clinerules$"),                                      # Cline (single-file form)
    ("core", "aider", r"^CONVENTIONS\.md$"),                                   # aider's documented convention file; often a human document
    ("core", "junie", r"^\.junie/guidelines\.md$"),                            # JetBrains Junie
    ("core", "roo", r"^\.roorules$"),                                          # Roo Code
    ("core", "goose", r"^\.goosehints$"),                                      # Goose
    ("core", "zed", r"^\.rules$"),                                             # Zed
    ("core", "augment", r"^\.augment-guidelines$"),                            # Augment
    ("core", "qwen", r"(?:^|/)QWEN\.md$"),                                     # Qwen Code
    ("core", "crush", r"^CRUSH\.md$"),                                         # Crush
    ("core", "warp", r"^WARP\.md$"),                                           # Warp
    ("core", "replit", r"^replit\.md$"),                                       # Replit Agent
    ("core", "openhands", r"^\.openhands/microagents/repo\.md$"),              # OpenHands
    ("rules", "cursor", r"(?:^|/)\.cursor/rules/.+\.(?:mdc|md)$"),
    ("rules", "copilot", r"^\.github/instructions/.+\.md$"),
    ("rules", "claude", r"(?:^|/)\.claude/rules/.+\.md$"),
    ("rules", "windsurf", r"^\.windsurf/rules/.+\.md$"),
    ("rules", "cline", r"^\.clinerules/.+\.(?:md|txt)$"),
    ("rules", "roo", r"^\.roo/rules[^/]*/.+\.(?:md|txt)$"),
    ("rules", "kiro", r"^\.kiro/steering/.+\.md$"),
    ("rules", "amazonq", r"^\.amazonq/rules/.+\.md$"),
    ("rules", "augment", r"^\.augment/rules/.+\.md$"),
    ("rules", "continue", r"^\.continue/rules/.+\.md$"),
    ("rules", "trae", r"^\.trae/rules/.+\.md$"),
    ("rules", "junie", r"^\.junie/.+\.md$"),
    ("rules", "antigravity", r"^\.agent/rules/.+\.md$"),
    ("rules", "openhands", r"^\.openhands/microagents/.+\.md$"),
    ("skills", "claude", r"(?:^|/)\.claude/(?:skills/.+/SKILL\.md|commands/.+\.md|agents/.+\.md)$"),
    ("skills", "agents-dir", r"^\.agents/skills/.+/SKILL\.md$"),
    ("skills", "copilot", r"^\.github/(?:agents/.+\.md|prompts/.+\.prompt\.md|chatmodes/.+\.md)$"),
    ("skills", "codex", r"^\.codex/(?:skills/.+/SKILL\.md|prompts/.+\.md)$"),
]
PATTERNS = [(k, t, re.compile(rx)) for k, t, rx in PATTERNS]
# Rule folders that are sometimes a symlink to another folder (e.g. .claude/skills -> ../.agents/skills).
LINKABLE_DIRS = {".cursor/rules", ".claude/rules", ".claude/skills", ".claude/commands", ".claude/agents",
                 ".github/instructions", ".windsurf/rules", ".clinerules", ".agents/skills", ".claude", ".cursor"}
# Paths that look related but are not collected; logged per repository so the pattern list can be revisited.
BROAD = re.compile(r"(?i)(?:^|[/._-])(?:agents?|claude|codex|gemini|copilot|cursor|windsurf|cline|llms?|ai[-_]?(?:policy|usage|guidelines|rules|contribut\w*|assist\w*))(?:[._-][^/]*)?\.(?:md|mdc|txt|rst)$|^\.[a-z]+(?:rules|hints)$")
# --discover probe: fixed root paths, requested blind.
ROOT_PROBE = ["AGENTS.md", "CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md", ".cursorrules",
              ".windsurfrules", ".clinerules", "CONVENTIONS.md", ".claude/CLAUDE.md", ".junie/guidelines.md",
              ".roorules", ".goosehints", ".rules", "AGENT.md"]
KIND_ORDER = {"core": 0, "pointer_target": 0, "rules": 1, "skills": 2}
RAW = {"github.com": "https://raw.githubusercontent.com/{repo}/{ref}/{path}",
       "gitlab.com": "https://gitlab.com/{repo}/-/raw/{ref}/{path}"}


def classify_path(path):
    if VENDORED.search(path):
        return None
    for kind, tool, rx in PATTERNS:
        if rx.search(path):
            return kind, tool
    return None


def git_blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def text_sha(data):
    """Hash of the text after removing differences that do not change what it says to a reader:
    line-ending style, trailing spaces, leading/trailing blank lines. The key for 'distinct text'."""
    t = data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    t = "\n".join(l.rstrip() for l in t.split("\n")).strip("\n")
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:24]


def parse_repo(s):
    """'owner/name' or a repository URL -> (host, 'owner/name') or (host_or_None, None) if unusable."""
    s = (s or "").strip()
    if not s:
        return None, None
    host = "github.com"
    m = re.match(r"^(?:git\+)?(?:https?://|git://|ssh://git@|git@)?(?:www\.)?([A-Za-z0-9.-]+\.[a-z]{2,})[:/](.+)$", s)
    if m:
        host, s = m.group(1).lower(), m.group(2)
    s = re.sub(r"[?#].*$", "", s).strip("/")
    s = re.sub(r"\.git$", "", s)
    parts = [p for p in s.split("/") if p]
    if host == "gitlab.com":
        if "-" in parts:
            parts = parts[:parts.index("-")]
        if len(parts) < 2:
            return host, None
        repo = "/".join(parts)
    else:
        if len(parts) < 2:
            return host, None
        repo = "/".join(parts[:2])
    if not re.fullmatch(r"[A-Za-z0-9_.\-/]+", repo) or ".." in repo:
        return host, None
    return host, repo


def read_lists(paths, default_group=None):
    """-> ordered dict key -> {'host','repo','groups':[...],'sources':[...]}; invalid rows listed separately."""
    out, bad = collections.OrderedDict(), []
    for p in paths:
        src_default = os.path.splitext(os.path.basename(p))[0]
        with open(p, encoding="utf-8", errors="replace") as fh:
            for ln, line in enumerate(fh, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("{"):
                    try:
                        row = json.loads(line)
                    except ValueError:
                        bad.append((p, ln, line[:120])); continue
                    name = next((row[k] for k in ("repo", "full_name", "github", "repo_url", "repository", "url") if row.get(k)), None)
                    group = row.get("group") or row.get("groups") or default_group
                    source = row.get("source") or row.get("sources") or row.get("registry") or row.get("list") or src_default
                    if isinstance(source, str) and ";" in source:
                        source = [x.strip() for x in source.split(";") if x.strip()]
                else:
                    f = line.split("\t")
                    name, group, source = f[0], (f[1] if len(f) > 1 and f[1] else default_group), src_default
                host, repo = parse_repo(name if isinstance(name, str) else "")
                if not repo:
                    bad.append((p, ln, line[:120])); continue
                key = f"{host}/{repo}".lower()
                e = out.setdefault(key, {"host": host, "repo": repo, "groups": [], "sources": []})
                for lst, v in ((e["groups"], group), (e["sources"], source)):
                    for x in (v if isinstance(v, list) else [v]):
                        if x and x not in lst:
                            lst.append(x)
    return out, bad


class Net:
    """Keep-alive HTTPS (through HTTPS_PROXY if set), shared cool-down on 429/5xx, request log."""

    def __init__(self, logpath):
        self.local = threading.local()
        self.lock = threading.Lock()
        self.log = open(logpath, "a", buffering=1)
        if self.log.tell() == 0:
            self.log.write("ts\tkind\trepo\tpath\tstatus\tbytes\tsecs\tattempt\n")
        self.cool_until = 0.0
        self.n = collections.Counter()
        self.ctx = ssl.create_default_context()
        px = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        self.proxy = urllib.parse.urlsplit(px) if px else None

    def record(self, kind, repo, path, status, nbytes, secs, attempt):
        with self.lock:
            self.n[kind] += 1
            self.n["status:%s" % status] += 1
            self.log.write("%.3f\t%s\t%s\t%s\t%s\t%d\t%.3f\t%d\n" % (time.time(), kind, repo, path, status, nbytes, secs, attempt))

    def _conn(self, host):
        conns = self.local.__dict__.setdefault("conns", {})
        c = conns.get(host)
        if c is None:
            if self.proxy:
                c = http.client.HTTPSConnection(self.proxy.hostname, self.proxy.port, context=self.ctx, timeout=40)
                c.set_tunnel(host, 443)
            else:
                c = http.client.HTTPSConnection(host, 443, context=self.ctx, timeout=40)
            conns[host] = c
        return c

    def _drop(self, host):
        c = self.local.__dict__.setdefault("conns", {}).pop(host, None)
        if c:
            try: c.close()
            except Exception: pass

    def pause(self, secs):
        with self.lock:
            self.cool_until = max(self.cool_until, time.time() + secs)
            self.n["backoffs"] += 1

    def wait(self):
        while True:
            d = self.cool_until - time.time()
            if d <= 0:
                return
            time.sleep(min(d, 5) + random.random() * 0.2)

    def request(self, kind, repo, method, url, body=None, headers=None, logpath=""):
        """-> (status, bytes). status is an int, or a string 'ERR:...' after MAX_TRIES failures."""
        u = urllib.parse.urlsplit(url)
        target = urllib.parse.quote(u.path, safe="/%@:+~,;=!$&'()*") + (("?" + u.query) if u.query else "")
        hdrs = {"User-Agent": UA, "Accept-Encoding": "identity"}
        hdrs.update(headers or {})
        status, data = "ERR:none", b""
        for attempt in range(1, MAX_TRIES + 1):
            self.wait()
            t0 = time.time()
            try:
                c = self._conn(u.hostname)
                c.request(method, target, body=body, headers=hdrs)
                r = c.getresponse()
                data = r.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:      # do not reuse a connection with unread body
                    self._drop(u.hostname)
                status, retry_after = r.status, r.getheader("Retry-After")
            except (OSError, http.client.HTTPException) as e:
                self._drop(u.hostname)
                status = "ERR:" + (type(e).__name__ + ":" + str(e))[:60].replace("\t", " ").replace("\n", " ")
                self.record(kind, repo, logpath, status, 0, time.time() - t0, attempt)
                if "Tunnel connection failed: 403" in str(e):   # host not allowed by the local network policy
                    return "ERR:proxy_denied", b""
                time.sleep(min(60, 1.5 ** attempt) + random.random())
                continue
            self.record(kind, repo, logpath, status, len(data), time.time() - t0, attempt)
            limited = status == 429 or 500 <= status < 600 or (status == 403 and b"rate limit" in data[:2000].lower())
            if not limited:
                return status, data
            try:
                ra = float(retry_after) if retry_after else 0.0
            except ValueError:
                ra = 0.0
            self.pause(min(300, max(ra, 2.0 * 2 ** attempt)) + random.random() * 2)
        return status, data


def ls_refs(net, host, repo):
    """-> ('ok', sha, branch) | ('empty',None,None) | ('not_found',None,None) | ('error:<why>',None,None)"""
    body = b"0014command=ls-refs\n0001000csymrefs\n0014ref-prefix HEAD\n0000"
    st, data = net.request("lsrefs", repo, "POST", f"https://{host}/{repo}.git/git-upload-pack", body=body,
                           headers={"Git-Protocol": "version=2", "Content-Type": "application/x-git-upload-pack-request",
                                    "Accept": "application/x-git-upload-pack-result"})
    if st == 200:
        m = re.search(rb"([0-9a-f]{40,64}) HEAD(?: symref-target:refs/heads/(\S+))?", data)
        if m:
            return "ok", m.group(1).decode(), (m.group(2) or b"").decode() or None
        if data.strip() in (b"0000", b""):
            return "empty", None, None
        return "error:lsrefs_unparsed", None, None
    if st in (401, 403, 404):       # GitHub answers 401 for a repository that does not exist or is private
        return "not_found", None, None
    return "error:lsrefs_%s" % st, None, None


GIT_ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="/bin/true", GIT_LFS_SKIP_SMUDGE="1")


def list_tree(net, host, repo, tmpdir):
    """Shallow clone without file contents -> (head_sha, [(mode, sha, path)]) or raises RuntimeError(why)."""
    url = f"https://{host}/{repo}.git"
    last = "unknown"
    for attempt in range(1, 5):
        net.wait()
        d = tempfile.mkdtemp(dir=tmpdir, suffix=".git")
        t0 = time.time()
        try:
            p = subprocess.run(["git", "clone", "-q", "--bare", "--depth", "1", "--filter=blob:none", "--no-tags",
                                "--single-branch", url, d], env=GIT_ENV, capture_output=True, timeout=300)
            err = p.stderr.decode("utf-8", "replace")
            if p.returncode == 0:
                head = subprocess.run(["git", "--git-dir", d, "rev-parse", "HEAD"], env=GIT_ENV, capture_output=True, timeout=60)
                tree = subprocess.run(["git", "--git-dir", d, "ls-tree", "-r", "-z", "HEAD"], env=GIT_ENV, capture_output=True, timeout=300)
                if head.returncode == 0 and tree.returncode == 0:
                    net.record("clone", repo, "", "git:0", len(tree.stdout), time.time() - t0, attempt)
                    ents = []
                    for rec in tree.stdout.split(b"\0"):
                        if not rec:
                            continue
                        meta, _, path = rec.partition(b"\t")
                        mode, typ, sha = meta.decode().split()
                        if typ == "blob":
                            ents.append((mode, sha, path.decode("utf-8", "replace")))
                    return head.stdout.decode().strip(), ents
                last = "lstree_failed"
            else:
                last = ("not_found" if re.search(r"not found|could not read Username|Authentication failed", err) else
                        "throttled" if re.search(r"\b429\b|rate limit|error: 5\d\d|returned error: 5", err) else
                        "git_rc%d:%s" % (p.returncode, err.strip().splitlines()[-1][:80] if err.strip() else ""))
        except subprocess.TimeoutExpired:
            last = "timeout"
        finally:
            shutil.rmtree(d, ignore_errors=True)
        net.record("clone", repo, "", "git:" + last.replace("\t", " "), 0, time.time() - t0, attempt)
        if last == "not_found":
            break
        if last == "throttled":
            net.pause(15 * 2 ** attempt)
        else:
            time.sleep(2 ** attempt + random.random())
    raise RuntimeError(last)


class Store:
    def __init__(self, out):
        self.out = out
        os.makedirs(os.path.join(out, "blobs"), exist_ok=True)

    def blob_path(self, sha):
        return os.path.join(self.out, "blobs", sha[:2], sha)

    def has(self, sha):
        return os.path.exists(self.blob_path(sha))

    def read(self, sha):
        with open(self.blob_path(sha), "rb") as fh:
            return fh.read()

    def put(self, data):
        sha = git_blob_sha(data)
        p = self.blob_path(sha)
        if not os.path.exists(p):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".%d.%d.tmp" % (os.getpid(), threading.get_ident())
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, p)
        return sha

    def link(self, sha, host, repo, path):
        parts = [x for x in path.split("/") if x not in ("", ".", "..")]
        dst = os.path.join(self.out, "files", host, *repo.split("/"), *parts)
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.lexists(dst):
                os.remove(dst)
            os.link(self.blob_path(sha), dst)
        except OSError:
            try: shutil.copyfile(self.blob_path(sha), dst)
            except OSError: pass


def norm_join(base_dir, rel):
    parts = [] if rel.startswith("/") else [p for p in base_dir.split("/") if p]
    for p in rel.strip("/").split("/"):
        if p in ("", "."):
            continue
        if p == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(p)
    return "/".join(parts)


POINTER_TOKEN = re.compile(r"(?<![\w/.-])@?((?:\.{0,2}/)?[\w.\-]+(?:/[\w.\-]+)*\.(?:md|mdc|txt|rst))\b")
IMPORT_LINE = re.compile(r"(?m)^\s*(?:[-*]\s*)?@((?:\.{0,2}/)?[\w.\-]+(?:/[\w.\-]+)*\.(?:md|mdc|txt))\s*$")


def process(net, store, ent, args):
    host, repo = ent["host"], ent["repo"]
    rec = {"repo": repo, "host": host, "groups": ent["groups"], "sources": ent["sources"],
           "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    t0 = time.time()
    if host not in RAW:
        rec["status"] = "unsupported_host"
        return rec
    st, head, branch = ls_refs(net, host, repo)
    if st != "ok":
        rec["status"] = st if st in ("empty", "not_found") else "error"
        if rec["status"] == "error":
            rec["error"] = st
        return rec
    rec.update(head=head, branch=branch)
    files, seen, notes = [], [], []

    def fetch(path, ref, want_sha=None):
        """-> (blob_sha, data) or (None, status)."""
        if want_sha and store.has(want_sha):
            net.record("raw-cached", repo, path, "have", 0, 0, 0)
            return want_sha, store.read(want_sha)
        s, data = net.request("raw", repo, "GET", RAW[host].format(repo=repo, ref=ref, path=path), logpath=path)
        if s != 200:
            return None, s
        if host != "github.com" and data[:200].lstrip().lower().startswith((b"<!doctype html", b"<html")):
            return None, "html"
        return store.put(data), data

    if args.discover == "tree":
        try:
            head2, tree = list_tree(net, host, repo, args.tmp)
        except RuntimeError as e:
            rec.update(status="error", error="clone:" + str(e))
            return rec
        rec["head"] = head = head2
        rec["tree_paths"] = len(tree)
        bypath = {p: (m, s) for m, s, p in tree}
        cands = []                              # (path as the agent sees it, real path, kind, tool)
        for mode, sha, path in tree:
            c = classify_path(path)
            if c:
                cands.append((path, path, c[0], c[1]))
            elif mode == "120000" and path in LINKABLE_DIRS:       # a rule folder that is a symlink
                b, data = fetch(path, head, sha)
                tgt = norm_join(os.path.dirname(path), data.decode("utf-8", "replace").strip()) if b else None
                if tgt:
                    for p2 in bypath:
                        if p2.startswith(tgt + "/"):
                            virt = path + p2[len(tgt):]
                            c2 = classify_path(virt)
                            if c2:
                                cands.append((virt, p2, c2[0], c2[1]))
                    notes.append("dir_symlink:%s->%s" % (path, tgt))
            elif BROAD.search(path) and not VENDORED.search(path) and len(seen) < 40:
                seen.append(path)
        cands.sort(key=lambda c: (KIND_ORDER[c[2]], c[0].count("/"), c[0]))
        if len(cands) > args.max_files:
            rec["truncated"] = len(cands) - args.max_files
            rec["found_by_kind"] = dict(collections.Counter(c[2] for c in cands))
            cands = cands[:args.max_files]
        for virt, real, kind, tool in cands:
            mode, sha = bypath[real]
            f = {"path": virt, "kind": kind, "tool": tool, "mode": mode}
            if real != virt:
                f["real_path"] = real
            b, data = fetch(real, head, sha)
            if b is None:
                f["status"] = "fetch_%s" % data
                files.append(f); continue
            if mode == "120000":                # file symlink: the blob is the target path
                link = data.decode("utf-8", "replace").strip()
                tgt = norm_join(os.path.dirname(real), link)
                if tgt not in bypath and norm_join("", link) in bypath:     # link written relative to the root
                    tgt = norm_join("", link)
                f["symlink_to"] = tgt
                if not tgt or tgt not in bypath:
                    f["status"] = "symlink_unresolved"
                    files.append(f); continue
                b, data = fetch(tgt, head, bypath[tgt][1])
                if b is None:
                    f["status"] = "fetch_%s" % data
                    files.append(f); continue
            elif b != sha and len(data) <= MAX_BYTES:
                notes.append("blob_mismatch:%s" % real)
            f.update(status="ok", blob=b, bytes=len(data), text_sha=text_sha(data))
            if len(data) > MAX_BYTES:
                f["truncated"] = True
            store.link(b, host, repo, virt)
            files.append(f)
        # follow pointers one level: tiny files that only name another file, and @imports in Claude files
        have = {f.get("symlink_to") or f.get("real_path") or f["path"] for f in files}
        for f in list(files):
            if f.get("status") != "ok" or f["kind"] != "core":
                continue
            text = store.read(f["blob"]).decode("utf-8", "replace")
            toks = IMPORT_LINE.findall(text) if f["tool"] == "claude" else []
            if len(text.strip()) <= 600:
                toks += POINTER_TOKEN.findall(text)
            base = os.path.dirname(f.get("symlink_to") or f.get("real_path") or f["path"])
            n = 0
            for tok in dict.fromkeys(toks):
                for cand in (norm_join(base, tok), norm_join("", tok)):
                    if cand and cand in bypath and cand not in have and n < 8 and bypath[cand][0] != "120000":
                        b, data = fetch(cand, head, bypath[cand][1])
                        if b is None:
                            break
                        have.add(cand); n += 1
                        store.link(b, host, repo, cand)
                        files.append({"path": cand, "kind": "pointer_target", "tool": "pointer", "mode": bypath[cand][0],
                                      "pointed_from": f["path"], "status": "ok", "blob": b, "bytes": len(data),
                                      "text_sha": text_sha(data)})
                        break
    else:                                       # probe: fixed root paths at the HEAD ref, no listing
        for path in ROOT_PROBE:
            s, data = net.request("raw", repo, "GET", RAW[host].format(repo=repo, ref="HEAD", path=path), logpath=path)
            if s == 200 and data.strip() and not data[:200].lstrip().lower().startswith((b"<!doctype html", b"<html")):
                b = store.put(data)
                store.link(b, host, repo, path)
                kind, tool = classify_path(path)
                files.append({"path": path, "kind": kind, "tool": tool, "status": "ok", "blob": b, "bytes": len(data),
                              "text_sha": text_sha(data)})
            elif isinstance(s, str) or s not in (200, 404):
                notes.append("probe_%s:%s" % (s, path))
        if any(n.startswith("probe_") for n in notes):
            rec.update(status="error", error="probe_incomplete", files=files, notes=notes)
            return rec
    if any(str(f.get("status", "")).startswith("fetch_") and not str(f["status"]).endswith("404") for f in files):
        rec.update(status="error", error="file_fetch_failed")
    else:
        rec["status"] = "ok_with_files" if any(f.get("status") == "ok" for f in files) else "ok_no_files"
    rec.update(files=files, secs=round(time.time() - t0, 2))
    if seen:
        rec["seen_not_collected"] = seen
    if notes:
        rec["notes"] = notes
    return rec


def load_done(path):
    last = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue            # a torn last line from an interrupted run
                last[f"{r.get('host', 'github.com')}/{r['repo']}".lower()] = r
    return last


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("lists", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=8, help="repositories in flight at once (default 8)")
    ap.add_argument("--discover", choices=["tree", "probe"], default="tree")
    ap.add_argument("--max-files", type=int, default=80, help="per repository; core files first, then rules, then skills")
    ap.add_argument("--default-group", default=None)
    ap.add_argument("--limit", type=int, default=0, help="stop after this many repositories (testing)")
    ap.add_argument("--only-groups", default=None, help="comma-separated; fetch only repositories listed under one of these "
                    "groups now (pass every list file all the same, so a repository keeps all its groups)")
    ap.add_argument("--no-retry-errors", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    args.tmp = os.path.join(args.out, "tmp")
    shutil.rmtree(args.tmp, ignore_errors=True)
    os.makedirs(args.tmp)
    todo, bad = read_lists(args.lists, args.default_group)
    with open(os.path.join(args.out, "invalid_rows.tsv"), "w") as fh:
        for b in bad:
            fh.write("%s\t%d\t%s\n" % b)
    done = load_done(os.path.join(args.out, "repos.jsonl"))
    wanted = list(todo.items())
    if args.only_groups:
        og = set(args.only_groups.split(","))
        wanted = [(k, e) for k, e in wanted if og & set(e["groups"])]
    work = [e for k, e in wanted
            if k not in done or (done[k].get("status") == "error" and not args.no_retry_errors)]
    n_done = len(wanted) - len(work)
    if args.limit:
        work = work[:args.limit]
    print(f"listed {len(todo)} repositories ({len(bad)} unusable rows); selected {len(wanted)}; "
          f"already done {n_done}; to do now {len(work)}", flush=True)
    net, store = Net(os.path.join(args.out, "requests.tsv")), Store(args.out)
    out = open(os.path.join(args.out, "repos.jsonl"), "a", buffering=1)
    wlock, t0, counts = threading.Lock(), time.time(), collections.Counter()

    def one(e):
        try:
            r = process(net, store, e, args)
        except Exception as ex:                 # never lose the run to one repository
            r = {"repo": e["repo"], "host": e["host"], "groups": e["groups"], "sources": e["sources"],
                 "status": "error", "error": "exception:%s:%s" % (type(ex).__name__, str(ex)[:200])}
        with wlock:
            out.write(json.dumps(r, ensure_ascii=False) + "\n")
            counts[r["status"]] += 1
            n = sum(counts.values())
            if n % 200 == 0 or n == len(work):
                el = time.time() - t0
                print(f"{n}/{len(work)} repos  {el:.0f}s  {n / el:.1f} repos/s  {dict(counts)}  backoffs={net.n['backoffs']}", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for f in as_completed([ex.submit(one, e) for e in work]):
            f.result()
    el = time.time() - t0
    http_n = net.n["lsrefs"] + net.n["raw"]
    sess = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)), "seconds": round(el, 1), "workers": args.workers,
            "discover": args.discover, "repos": sum(counts.values()), "by_status": dict(counts),
            "http_requests": http_n, "clones": net.n["clone"], "raw_cached": net.n["raw-cached"],
            "requests_per_sec": round((http_n + net.n["clone"]) / el, 2) if el else None,
            "repos_per_sec": round(sum(counts.values()) / el, 2) if el else None, "backoffs": net.n["backoffs"],
            "statuses": {k[7:]: v for k, v in net.n.items() if k.startswith("status:")}}
    with open(os.path.join(args.out, "sessions.jsonl"), "a") as fh:
        fh.write(json.dumps(sess) + "\n")
    print(json.dumps(sess, indent=1))
    shutil.rmtree(args.tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
