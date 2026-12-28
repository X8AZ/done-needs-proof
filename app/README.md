# The hosted check: a GitHub App that re-runs a pull request's claims

On every pull request the app re-runs the repository's claims in a box the author cannot reach, with the checker, the
previous claims and the configuration taken from the **base branch**. It posts a check run, which fails when a claim
fails or a check was weakened without approval. If asked, a model from a second vendor also reads the change.

**Status: works on one Linux machine against a stand-in for GitHub. It has never talked to the real GitHub, never run in a
container, and never asked a real model for a review.** `DEPLOY.md` says how to change that and what it costs,
`PRIVACY.md` what it keeps. Pricing (`pricing.py`) is switched off.

## Try it here

Standard library only (outside stamps need three small packages, `requirements-stamp.txt`); needs Linux, Python 3.10+, git 2.38+, openssl, and root (to set memory limits; it then gives root up).

```
python3 -m app.tests.try_pr BASE_FOLDER CHANGED_FOLDER [--approve LOGIN] [--json]
```

sends one pull request, from the first folder's files to the second's, through everything: signed webhook, queue, token,
fetch, merge, box, checker, posted check. Exit code 0 is a passed check, 1 a failed one, 3 neutral or could not be checked.

```
DONE_CHECK_BACKEND=local python3 -m app selftest       # does the box hold on this machine?
python3 -m pytest -q app/tests                         # all tests (several minutes; those of the stamp need requirements-stamp.txt)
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
5. `history.py` (rows, links, Merkle tree), `stamp.py` (the outside stamp) and `verify.py` (the checker) are the sealed history.
   `vault/` uses the same code for a history of its own, in another database, with rows of the kind "sealed".
6. `review.py` may add a second vendor's objection. `worker.decide` looks at the claims first; no opinion can turn a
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

## The sealed history

Every check leaves numbered rows in the app's database: "started" **before** any code is fetched or run, and how it ended
(verdict, failed try, or interrupted) before anyone sees the result. So a run that went badly, was killed or was tried again
stays on record. If the ending cannot be written, the result is not posted; the run is done again. Only one app can run on a data
folder; a second one does not start. Each row holds the fingerprint of the row before it, a random salt, and salted fingerprints of the report and,
if the team gives one, of its agent's session log. The log itself never comes here: the team runs
`python3 -m app.verify fingerprint LOG` and puts the line it prints into the commit message.

That alone does not stop the person who runs the app: they could rewrite the whole database. So, **if the operator turns it on**
(`DEPLOY.md`; off by default), new rows are regularly gathered into one fingerprint, a Merkle root, and stamped outside with
OpenTimestamps, which ends in a Bitcoin block. All that is made for the outside is `{seq, ts, root, leaf_count}`, and what is sent
is only the SHA-256 of that. A repository says yes or no with `"stamp_history"` in `.done-check.json` on its **default branch**; the app
looks there before it writes a check's first row, whichever branch the pull request is for. Without a word, a public repository is in and
a private one is out. Rows that are left out go into a second, "private" history. It is numbered and linked too, but nothing protects
it against the person who runs the app.

```
python3 -m app.verify row ROW.json --stamps COPY --explorer URL   # anyone with a row and its proof; needs neither the app nor its database
python3 -m app.verify history --stamps COPY --explorer URL        # the operator: everything, against a copy of the stamps
python3 -m app receipt FOLDER 12 13                      # the operator: write out rows 12 and 13 with their proofs, for the team
```

A proof is an ordinary `.ots` file, so the standard `ots` program reads it too. `python3 -m app.verify --help` explains the exit codes.

**What it is worth.** `python3 -m app.tests.cheats` makes 12 cheats at every place in a made-up 72-row history whose first 66 rows
are stamped (`results/history_cheats.json` has every trial):

| Cheat | Places | Plain local chain | Sealed, a copy of the stamps kept | Sealed, nothing kept | Sealed, one check's last line kept |
|---|---|---|---|---|---|
| edit one row | 72 | 72 shown | 71 shown, 1 missed | 71 shown, 1 missed | 72 shown |
| delete one row | 71 | 71 shown | 71 shown | 71 shown | 71 shown |
| cut off the tail | 71 | 71 missed | 65 shown, 6 missed | 50 doubt, 21 missed | 71 shown |
| rewrite from a row on, re-link, keep the dates | 72 | 72 missed | 66 shown, 6 missed | 60 doubt, 12 missed | 72 shown |
| rewrite from a row on, re-link, date it today | 72 | 72 missed | 66 shown, 6 missed | 50 doubt, 22 missed | 72 shown |
| rewrite from a row on, re-link, date it a year ahead | 72 | 72 missed | 66 shown, 6 fault | 72 fault | 72 shown |
| drop a started run, re-link | 36 | 36 missed | 33 shown, 3 missed | 30 doubt, 6 missed | 36 shown |
| drop only the started row, re-link | 36 | 36 missed | 36 shown | 36 shown | 36 shown |
| swap two rows | 71 | 71 shown | 71 shown | 71 shown | 71 shown |
| replay an old stamp | 10 | 10 missed | 10 shown | 10 fault | 10 shown |
| restore an old database | 11 | 11 missed | 10 shown, 1 missed | 11 missed | 11 shown |
| forge a pending stamp | 11 | 11 missed | 11 shown | 10 doubt, 1 missed | 11 shown |

*Shown* means that the checker says CHANGED. *Fault* means FAULTY: a date or a stamp is false, by mistake or on purpose. *Doubt* means that it
finds no contradiction but says the stamp came too late to rule out a rewrite. *Missed* means that it says no more than about an honest history. A plain chain notices only cheats that forget to
re-link it; it has no stamps, so the last three are plain rewrites or old copies to it. The table is about the stamped history. In the
private one, a cheat that re-links the rows shows only against a line kept from a check, and the checker says NO PROOF for all of it.

- **A copy of the stamps must be kept where the operator cannot reach it.** With one, every cheat on a stamped row was noticed; the misses
  are all in the six newest rows, which had no stamp yet. Without one, whoever holds the database can also throw away the stamps:
  then an older copy, a history started over with today's dates, or rows of the last two days written and stamped anew look honest. The
  stamp files name no repository.
- **Each finished check ends with its row's number and fingerprint**, however long the claims are. One such line, kept by anyone (`--seen`), showed
  every cheat on the rows up to it, stamped or not. The one exception: after three tries that got no ending written, or that never got as
  far as a first row, the check says "could not be checked" and has no such line.
- **Guessing.** From the fingerprint of a plain row, all 5 of 5 rows were found with 5,040 guesses each; of the salted rows,
  none (the salt is 256 random bits).

**What it does not show.** A seal shows "not changed since", never "true": a wrong verdict can be sealed too. Rows after the last
stamp are not protected yet. A fresh stamp is only a calendar's promise, which anybody can type; it counts for nothing until it is in
a Bitcoin block and that block's header has been looked at. An operator could keep two histories from the first day and stamp both; that
shows only when a row is compared with stamps (`--stamps`) or check lines (`--seen`) kept from the other one. Dates are the app's own: the
checker finds one that is later than the row's block, or more than two days before it, and nothing finer. Nothing
here notices a pull request the app was never asked to check, or never started. The app itself does not look at Bitcoin blocks: if a
calendar names a false one, only `app.verify` finds out.

**Not tried:** the real OpenTimestamps servers and a real block explorer. Both were stand-ins, spoken to with the real library. A real
published proof and a real block header are read correctly in the tests, but not a pair that belongs together.

**Time added to a check** (`results/history_cost.json`, a busy machine): 14 ms for the two rows (95 of 100 runs under 28 ms; no slower
with 100,000 rows before), 17 ms for reading the commit messages and 9 ms for asking the stand-in for GitHub what the repository chose (the way to
the real GitHub and back comes on top and was not measured), beside the 1.85 s the app itself needs. Stamping runs on its own and does not hold
up a check. Checking a history of 100,600 rows took 14 s.

Why the library and not our own format: `opentimestamps` 0.5.0 is the reference one, and its proofs can be checked without us. It is
LGPL-3.0-or-later, as is `python-bitcoinlib`; `pycryptodomex` is BSD and public domain. They are installed as published, not copied
into this Apache-licensed project, and loaded only when a proof is made or read. They need Python 3.11.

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
