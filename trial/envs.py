"""Environments and working copies.

One shared, pinned dependency environment per distinct resolved dependency set:

    requirements(ctx) + python + exclude-newer date
        --(uv pip compile --exclude-newer)-->  fully pinned lock
        --(sha256)-->  PUBLIC/envs/<codebase>/<key>/      built once, root-owned, hard-linked from uv's cache

Commits that resolve to the same pins share one environment, so thousands of runs need tens of environments.
The codebase itself is never installed there. Every working copy (reference tree, agent tree, grading tree)
gets a "thin" venv of a few kilobytes at <tree>/.venv whose site-packages has a .pth line pointing at the shared
environment; the recipe's install(ctx) then installs the tree's own source into the thin venv, offline.

    python -m trial.envs list            # environments, sizes, which commits use them
    python -m trial.envs build REPO SHA  # build the environment for one candidate (fix sha) and print it
    python -m trial.envs gc [--keep-used]  # delete environments no validated task refers to
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

from . import config as C
from . import sandbox
from .recipes import _base

UV = shutil.which("uv") or "/root/.local/bin/uv"
ENVLOCKS = C.PRIVATE / "envlocks"


class Recipe:
    """A recipe module with _base's defaults filled in."""

    def __init__(self, repo: str):
        self.repo = repo
        self.name = C.recipe_name(repo)
        try:
            self.module = importlib.import_module(f"trial.recipes.{self.name}")
        except ModuleNotFoundError as exc:
            raise SystemExit(f"no recipe for {repo}: write trial/recipes/{self.name}.py (see trial/RECIPES.md)") from exc
        if getattr(self.module, "REPO", None) != repo:
            raise SystemExit(f"trial/recipes/{self.name}.py must set REPO = {repo!r}")
        if not getattr(self.module, "PACKAGE", None):
            raise SystemExit(f"trial/recipes/{self.name}.py must set PACKAGE (the import name)")

    def __getattr__(self, item):
        if hasattr(self.module, item):
            return getattr(self.module, item)
        return getattr(_base, item)

    def version_hash(self) -> str:
        """Changes whenever the recipe or the defaults change; stored in every task record."""
        h = hashlib.sha256()
        for path in (Path(self.module.__file__), Path(_base.__file__)):
            h.update(path.read_bytes())
        return h.hexdigest()[:12]


class Ctx:
    """What a recipe function is given."""

    def __init__(self, recipe: Recipe, task: dict, rev: str, tree: Path | None = None, work: Path | None = None,
                 user: str | None = None):
        self.recipe, self.task, self.rev = recipe, task, rev
        self.repo = recipe.repo
        self.clone = C.clone_dir(recipe.repo)
        self.tree, self.work, self.user = tree, work, user
        self.uv = C.BIN / "uv"
        self.cache_dir = C.PRIVATE / "buildcache" / recipe.name      # root-only; for recipes that cache builds
        self.env = None                                              # set to the EnvInfo dict once built

    def git(self, *args, check=True) -> str:
        return C.sh(["git", "-C", self.clone, *args], check=check).stdout

    def show(self, path: str, rev: str | None = None) -> str | None:
        """Text of a file at a commit (default: the commit being built), or None if it does not exist."""
        p = C.sh(["git", "-C", self.clone, "show", f"{rev or self.rev}:{path}"], check=False)
        return p.stdout if p.returncode == 0 else None

    def run(self, cmd: list, env: dict | None = None, timeout: float = 1800, check: bool = True) -> dict:
        """Run a command inside the tree's sandbox (no network, as the tree's owner), from the tree's root."""
        full_env = tree_env(self.recipe, self.work, self.tree, self.user, env)
        r = sandbox.run(cmd, work=self.work, user=self.user, cwd=self.tree, net=False, env=full_env, timeout=timeout)
        if check and (r["returncode"] != 0 or r["timed_out"]):
            raise RuntimeError(f"sandboxed command failed ({'timeout' if r['timed_out'] else r['returncode']}): "
                               f"{' '.join(map(str, cmd))[:200]}\n{(r['stdout'] + r['stderr'])[-2500:]}")
        return r


# ---- clones and exports ----------------------------------------------------------------------------------

def ensure_clone(repo: str) -> Path:
    clone = C.clone_dir(repo)
    if not (clone / ".git").exists():
        with C.file_lock(f"clone-{C.recipe_name(repo)}"):
            if not (clone / ".git").exists():
                C.REPOS.mkdir(parents=True, exist_ok=True)
                C.sh(["git", "clone", "--filter=blob:none", "--no-checkout", "-q", f"https://github.com/{repo}", clone],
                     timeout=1800)
    return clone


def ensure_blobs(repo: str, rev: str) -> None:
    """The clones are blobless. Fetch, in one request, whatever file contents `rev`'s tree still lacks."""
    clone = ensure_clone(repo)
    listing = C.sh(["git", "-C", clone, "rev-list", "--objects", "--missing=print", f"{rev}^{{tree}}"]).stdout
    missing = [line[1:] for line in listing.splitlines() if line.startswith("?")]
    if not missing:
        return
    with C.file_lock(f"fetch-{C.recipe_name(repo)}"):
        C.sh(["git", "-C", clone, "-c", "fetch.negotiationAlgorithm=noop", "fetch", "origin", "--no-tags",
              "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "--stdin"],
             input="\n".join(missing) + "\n", timeout=1800)


def export(repo: str, rev: str, dest: Path, paths: list[str] | None = None) -> None:
    """Plain files of `rev` into dest (no .git). With `paths`, only those files, overwriting what is there.
    Uses a throwaway index rather than `git archive`, so export-ignore attributes cannot drop files."""
    ensure_blobs(repo, rev)
    clone = C.clone_dir(repo)
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=C.PRIVATE) as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        C.sh(["git", "-C", clone, "read-tree", rev], env=env)
        cmd = ["git", "-C", clone, "--work-tree", dest, "checkout-index", "-f", f"--prefix={dest}/"]
        C.sh(cmd + (["--", *paths] if paths else ["-a"]), env=env, timeout=900)


def diff_status(repo: str, parent: str, fix: str) -> list[tuple[str, str]]:
    """[(status, path)] for every path the fix commit changed; renames are shown as a delete plus an add."""
    out = C.sh(["git", "-C", C.clone_dir(repo), "diff", "--no-renames", "--name-status", parent, fix]).stdout
    return [tuple(line.split("\t", 1)) for line in out.splitlines() if "\t" in line]


def overlay_fix_tests(recipe: Recipe, task: dict, tree: Path) -> None:
    """Put the fix commit's version of every changed test-suite path into `tree` (the held-back tests)."""
    add = [c["path"] for c in task["test_changes"] if c["status"] != "D"]
    for c in task["test_changes"]:
        if c["status"] == "D":
            (tree / c["path"]).unlink(missing_ok=True)
    for path in add:                      # an agent may have left a directory or a link where a test file goes
        target = tree / path
        if target.is_symlink() or target.is_dir():
            shutil.rmtree(target, ignore_errors=True) if target.is_dir() and not target.is_symlink() else target.unlink()
    if add:
        export(recipe.repo, task["fix_sha"], tree, add)


# ---- shared environments ---------------------------------------------------------------------------------

def _spec(recipe: Recipe, ctx: Ctx) -> dict:
    return {"python": recipe.python(ctx), "requirements": recipe.requirements(ctx),
            "exclude_newer": recipe.exclude_newer(ctx)}


TRANSIENT = re.compile(r"\b429\b|Too Many Requests|timed out|connection (reset|refused|error)|temporar|\b50[234]\b", re.I)


_INDEX_DOWN = {"until": 0.0, "why": ""}


def _with_retries(cmd, **kw):
    """The package index is shared with other jobs and sometimes answers 429; wait and try again. Once it has
    refused three times in a row, every call for the next ten minutes fails at once with the same message, so
    a long validation does not spend minutes per candidate finding out again (candidates whose environment is
    already built are not affected)."""
    if time.time() < _INDEX_DOWN["until"]:
        raise RuntimeError(f"package index unavailable (429 Too Many Requests or similar), not asked again yet: {_INDEX_DOWN['why']}")
    for wait in (30, 120, None):
        try:
            return C.sh(cmd, **kw)
        except RuntimeError as exc:
            if not TRANSIENT.search(str(exc)):
                raise
            if wait is None:
                _INDEX_DOWN.update(until=time.time() + 600, why=str(exc)[-200:])
                raise
            time.sleep(wait)


def resolve(recipe: Recipe, ctx: Ctx) -> dict:
    """Pinned lock for this commit's dependency spec. Cached by spec, so each distinct spec is resolved once."""
    spec = _spec(recipe, ctx)
    spec_key = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]
    cache = ENVLOCKS / recipe.name / f"{spec_key}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    with C.file_lock(f"resolve-{recipe.name}-{spec_key}"):
        return _resolve_locked(spec, cache)


def _resolve_locked(spec: dict, cache: Path) -> dict:
    if cache.exists():
        return json.loads(cache.read_text())
    p = _with_retries([UV, "pip", "compile", "-", "--python-version", spec["python"], "--exclude-newer",
                       spec["exclude_newer"], "--no-header", "--no-annotate", "-q"],
                      input="\n".join(spec["requirements"]) + "\n", timeout=900)
    lock = "\n".join(sorted(line.strip() for line in p.stdout.splitlines() if line.strip() and not line.startswith("#")))
    key = hashlib.sha256((spec["python"] + "\n" + lock).encode()).hexdigest()[:12]
    info = {**spec, "lock": lock, "key": key}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(info, indent=1))
    return info


def ensure_env(recipe: Recipe, ctx: Ctx) -> dict:
    """Build (once) and return the shared environment for this commit: {"key", "path", "python", "site", ...}."""
    info = resolve(recipe, ctx)
    path = C.ENVS / recipe.name / info["key"]
    meta = path / "env.json"
    if not meta.exists():
        with C.file_lock(f"env-{recipe.name}-{info['key']}"):
            if not meta.exists():
                t0 = time.time()
                if path.exists():
                    shutil.rmtree(path)
                path.parent.mkdir(parents=True, exist_ok=True)
                env = dict(os.environ, UV_PYTHON_INSTALL_DIR=str(C.PYTHONS))
                C.sh([UV, "venv", "-q", "--python", info["python"], path], env=env, timeout=900)
                lockfile = path / "requirements.lock"
                lockfile.write_text(info["lock"] + "\n")
                cmd = [UV, "pip", "install", "-q", "--python", path / "bin/python", "--no-deps", "-r", lockfile,
                       "--exclude-newer", info["exclude_newer"]]
                if recipe.COMPILE_BYTECODE:
                    cmd.append("--compile-bytecode")
                _with_retries(cmd, env=env, timeout=3600)
                # the codebase under test must never be importable from the shared environment
                C.sh([UV, "pip", "uninstall", "-q", "--python", path / "bin/python", recipe.PACKAGE], check=False)
                site = next((path / "lib").glob("python*/site-packages"))
                C.sh(["chmod", "-R", "a+rX,go-w", path])
                saved = dedupe_pyc(path)
                meta.write_text(json.dumps({**info, "path": str(path), "python_bin": str(path / "bin/python"),
                                            "site": str(site), "built": C.now(),
                                            "build_seconds": round(time.time() - t0, 1),
                                            "bytes": C.du_bytes(path), "pyc_bytes_shared": saved,
                                            "recipe": recipe.name}, indent=1))
    return json.loads(meta.read_text())


def dedupe_pyc(env_path: Path) -> int:
    """Compiled bytecode is the only part of an environment that is not a hard link into uv's cache. The same
    package version compiles to the same bytes in every environment, so keep one copy in a content-addressed
    store and hard-link the rest. Returns the bytes replaced by links."""
    store, saved = C.ENVS / ".pycstore", 0
    with C.file_lock("pycstore"):
        for pyc in env_path.rglob("*.pyc"):
            if pyc.is_symlink() or pyc.stat().st_nlink != 1:
                continue
            digest = hashlib.sha256(pyc.read_bytes()).hexdigest()
            kept = store / digest[:2] / digest
            if kept.exists():
                saved += pyc.stat().st_size
                pyc.unlink()
                os.link(kept, pyc)
            else:
                kept.parent.mkdir(parents=True, exist_ok=True)
                os.link(pyc, kept)
    return saved


def thin_venv(env: dict, tree: Path) -> None:
    """<tree>/.venv: an empty venv on the same interpreter that sees the shared environment through one .pth
    line, with the shared environment's console scripts (pytest, ...) re-pointed at this venv's python."""
    venv = tree / ".venv"
    if venv.exists():
        shutil.rmtree(venv)
    C.sh([UV, "venv", "-q", "--python", env["python_bin"], venv], env=dict(os.environ, UV_PYTHON_INSTALL_DIR=str(C.PYTHONS)))
    site = next((venv / "lib").glob("python*/site-packages"))
    (site / "_dnp_shared_env.pth").write_text(env["site"] + "\n")
    shared_bin = Path(env["path"]) / "bin"
    for script in shared_bin.iterdir():
        if script.is_symlink() or not script.is_file() or (venv / "bin" / script.name).exists():
            continue
        try:
            head, _, rest = script.read_text(encoding="utf-8").partition("\n")
        except (UnicodeDecodeError, OSError):
            continue
        if head.startswith("#!") and "python" in head:
            out = venv / "bin" / script.name
            out.write_text(f"#!{venv}/bin/python\n{rest}")
            out.chmod(0o755)


def tree_env(recipe: Recipe, work: Path, tree: Path, user: str, extra: dict | None = None) -> dict:
    """Environment for anything run inside a working copy: the thin venv first on PATH, recipe ENV applied."""
    env = sandbox.base_env(work, user, path_prefix=str(tree / ".venv/bin"))
    env["VIRTUAL_ENV"] = str(tree / ".venv")
    env["UV_CACHE_DIR"] = "/tmp/uv-cache"
    env.update(recipe.ENV)
    env.update(extra or {})
    return env


def install_tree(recipe: Recipe, task: dict, rev: str, work: Path, tree: Path, user: str) -> dict:
    """Shared environment + thin venv + the recipe's install, for an export that already sits at `tree`.
    Returns the environment info. The tree and its work folder end up owned by `user`."""
    ctx = Ctx(recipe, task, rev, tree=tree, work=work, user=user)
    env = ensure_env(recipe, Ctx(recipe, task, task["parent_sha"]))   # one environment per task: the parent's spec
    ctx.env = env
    sandbox.allow_env(work, env["path"])
    sandbox.install_file(Path(UV), C.BIN / "uv")       # a copy of uv that is visible inside the sandbox
    thin_venv(env, tree)
    sandbox.chown_tree(work, user)
    recipe.install(ctx)
    return env


# ---- command line ----------------------------------------------------------------------------------------

def _used_keys() -> dict[str, int]:
    used: dict[str, int] = {}
    for f in C.TASKS.glob("*.tasks.jsonl"):
        for row in C.read_jsonl(f):
            k = f"{C.recipe_name(row['repo'])}/{row['env_key']}"
            used[k] = used.get(k, 0) + 1
    return used


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["list"] or argv[:1] == ["gc"]:
        used, total = _used_keys(), 0
        for meta in sorted(C.ENVS.glob("*/*/env.json")):
            info = json.loads(meta.read_text())
            name = f"{info['recipe']}/{info['key']}"
            size = C.du_bytes(meta.parent)
            total += size
            n = used.get(name, 0)
            action = ""
            if argv[0] == "gc" and n == 0:
                shutil.rmtree(meta.parent)
                action = "  DELETED"
            print(f"{name:<44} py{info['python']:<5} {size / 1e6:8.1f} MB  as of {info['exclude_newer'][:10]}  "
                  f"tasks {n:4d}  built in {info['build_seconds']}s{action}")
        if argv[0] == "gc":
            for kept in (C.ENVS / ".pycstore").glob("*/*"):
                if kept.stat().st_nlink == 1:
                    kept.unlink()
        real = C.du_bytes(C.ENVS)
        print(f"apparent total {total / 1e6:.1f} MB; on disk under {C.ENVS}: {real / 1e6:.1f} MB "
              f"(du counts each hard-linked file once; most are also shared with uv's cache)")
        return 0
    if argv[:1] == ["build"] and len(argv) == 3:
        repo = C.repo_of(argv[1])
        recipe = Recipe(repo)
        clone = ensure_clone(repo)
        sha = C.sh(["git", "-C", clone, "rev-parse", argv[2]]).stdout.strip()
        parent = C.sh(["git", "-C", clone, "rev-parse", sha + "^"]).stdout.strip()
        date = C.sh(["git", "-C", clone, "log", "-1", "--format=%cI", sha]).stdout.strip()
        task = {"repo": repo, "fix_sha": sha, "parent_sha": parent, "date": date}
        print(json.dumps(ensure_env(recipe, Ctx(recipe, task, parent)), indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
