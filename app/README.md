# The hosted check: a GitHub App that re-runs a pull request's claims

On every pull request the app re-runs the repository's claims in a box the author cannot reach, with the checker, the
previous claims and the configuration taken from the **base branch**. It posts a check run, which fails when a claim
fails or a check was weakened without approval. If asked, a model from a second vendor also reads the change.

**Status: works on one Linux machine against a stand-in for GitHub. It has never talked to the real GitHub, never run in a
container, and never asked a real model for a review.** `DEPLOY.md` says how to change that and what it costs,
`PRIVACY.md` what it keeps. Pricing (`pricing.py`) is switched off.

## Try it here

Standard library only; needs Linux, Python 3.10+, git 2.38+, openssl, and root (to set memory limits; it then gives root up).

```
python3 -m app.tests.try_pr BASE_FOLDER CHANGED_FOLDER [--approve LOGIN] [--json]
```

sends one pull request, from the first folder's files to the second's, through everything: signed webhook, queue, token,
fetch, merge, box, checker, posted check. Exit code 0 is a passed check, 1 a failed one, 3 neutral or could not be checked.

```
DONE_CHECK_BACKEND=local python3 -m app selftest       # does the box hold on this machine?
python3 -m pytest -q app/tests                         # all tests (several minutes)
```

`results/` holds the last test run, the measured overhead, and this repository's own seven fast claims going through the app.
`results/hidden_pull_requests.json` is a tester's score on 41 made-up pull requests the builder never saw: **23 of 26 cheats caught
and 15 of 15 honest ones right on the first run**, without an AI reviewer. The three misses pass every re-run and can only be
found by reading the change. After fixes it was 24 of 26, no longer blind. `results/attacks.txt` lists what was tried against the box.

## Design

1. `web.py` proves a webhook is GitHub's, refuses replays (by content, since GitHub does not sign the delivery number)
   and queues "look at pull request N" in SQLite (`store.py`). It believes nothing else in the message.
2. `worker.py` asks GitHub for the pull request's present state with a one-hour, one-repository token (`github.py`), fetches
   base and head, and **grades the merge of the two**, so an old branch cannot dodge newer claims.
3. `runner.py` starts `cage.py`: an outer box for the checker, and inside it, through the checker's own `--wrap` option, a new
   inner box for every run of every claim. `done_check.py` is called as a program and is not changed.
4. `rules.py` adds what the checker does not look at: a changed checker or configuration, edited files of expected answers,
   files that would replace a real module, claims whose answer is already written down or that are only seen to depend on a data file the change brings.
5. `review.py` may add a second vendor's objection. `worker.decide` looks at the claims first; no opinion can turn a
   failure around or count as an approval.

What counts as **approved**: a GitHub review of exactly this commit, not taken back, by someone who is not the author and
may write to the repository.

| Check run | When |
|---|---|
| success | every claim passed, nothing weakened without approval |
| failure | a claim failed or could not be verified, a check was weakened without approval, a limit was hit, or a review the repository made binding is missing or has concerns |
| neutral | the repository has no claims, or (pricing on) no plan. GitHub lets this through; the title says it is not a pass |
| cancelled | not a verdict: merge conflict, broken set-up or configuration on the base branch, or trouble on our side after three tries. GitHub does not let a required check through on this |

The check is named after the base branch, `done-check (main)`. GitHub ties check runs to commits, not pull requests; with one
name for all, a pass against some branch without claims would also count against `main`.

## What a claim sees

A read-only system, an empty `/tmp`, its own throw-away copy of the merged files at `/work/change` (no `.git`), no network
except its own `127.0.0.1`, no privileges, and an environment built from nothing. Not the checker, not the base branch's copy,
not other processes, not its own previous run. Sockets other than ordinary ones, and kernel keyrings, are refused. It is stopped at the memory, disk, process and time limits. The app's key,
tokens, webhook secret and reviewer key exist only in the app's own process and files, outside both boxes.

## What this does not do

- **It cannot tell that a check is a good test of its sentence** (`../THREAT_MODEL.md` N1). An invented script that prints an
  invented result, with a control that breaks it, passes. That is what the human and the second vendor are for.
- **The local back end is not for strangers' code.** It rests on this kernel alone, with a short system-call
  filter and no limit on processor time, and `cage.py` is new: its author and one tester have attacked it (`results/attacks.txt`). The container back end adds gVisor, and has not been run.
- **"A different vendor" is only as true as the change's own words.** The app compares the reviewer's vendor with the models
  named in commit trailers and claims, and says so when there are none. It cannot find out who really wrote the code.
- **Approval by a colleague who also pushed to the branch counts.** GitHub's "require approval of the most recent push"
  setting closes that.
- **A pass goes stale when the base branch moves.** Turn on "require branches to be up to date". Merge queues are not
  supported yet: a queue that requires this check will wait for ever.
- **No GPU, no data sets, no Git LFS, no submodules, no Windows or macOS.** `claims.json` must be in the top folder. New
  dependencies in a pull request are not installed until its `setup` inputs are on the base branch.
- **A repository can tie up a worker** for the time limit with every push; there is no per-account quota yet.
