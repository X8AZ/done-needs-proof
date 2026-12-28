# Sealed blind votes

When several AI judges look at the same thing, they copy each other, agree to be polite, or turn out to be the same model twice. Here each judge
locks its vote before it can see any other. Then the ballot is closed, the votes are opened, and anybody with one file can check that no vote was
changed, added, dropped or copied after the others were seen.

See it once, with five made-up judges: one tries to copy, one refuses to open, two are the same model. It takes about half a minute to run and two
to read. What it needs is under *Try it in five minutes* in [README.md](README.md).

```
python3 -m vault vote tour
```

## By hand

Each judge needs an ed25519 key of its own. In real use each judge makes its own and hands over only the `.pub` file.
Start in the top folder of this repository.

```
export PYTHONPATH=$PWD DONE_VAULT=/tmp/try/vault && mkdir -p /tmp/try/usb && cd /tmp/try
python3 -m vault init --recovery /tmp/try/usb/recovery.key
for j in ann bob carol; do ssh-keygen -q -t ed25519 -N '' -C $j -f /tmp/try/$j; done
echo 'def total(rows): return round(sum(rows), 2)' > totals.py

python3 -m vault vote new "Is totals.py ready to be released?" --thing totals.py --answer ready --answer "not ready" \
    --judge ann=ann.pub --judge bob=bob.pub --judge carol=carol.pub --organiser olga --deadline 2h
echo '{"answer": "ready", "reasons": "Every test passes.", "model": "model-x", "version": "1", "vendor": "X"}' > ann.json
python3 -m vault vote cast 1 --judge ann --key ann --thing totals.py --from ann.json
python3 -m vault vote cast 1 --judge bob --key bob --answer "not ready" --reasons "Negative amounts are rounded the wrong way." --model model-y
python3 -m vault vote cast 1 --judge carol --key carol --answer ready --reasons "It is short and it works." --model Model-X
python3 -m vault vote show 1                     # who has locked a vote, and nothing about how
python3 -m vault vote close 1                    # prints a line to give to somebody else. Read what it says before you go on
python3 -m vault vote open 1 --key ann --key bob
python3 -m vault vote show 1                     # carol: LOCKED A VOTE AND HAS NOT OPENED IT

python3 -m vault vote give 1 ballot.json
python3 -m vault vote check ballot.json --judge ann.pub --judge bob.pub --judge carol.pub --thing totals.py     # what the reader runs
```

A vote on the command line can be seen by others on the machine while the command runs, and stays in the shell's history. `--from FILE`, or `--from -` for
standard input, avoids that. Remove the file afterwards.

## The rules

- **The ballot** holds the question, the SHA-256 of the file judged (or a full commit id), the allowed answers, the judges with a public key each, and
  the deadline if there is one. It is sealed before anybody can vote.
- **Closing.** A ballot can be closed as soon as every invited judge has locked a vote, or once the deadline has passed. Without a deadline, one judge who stays
  away holds it up for good. Nothing closes by itself: somebody runs `vote close`.
- **A judge's first vote counts.** A second one, or one after the deadline or the closing, is kept, shown as such, and does not count. A judge can lock at most
  five in one ballot.
- **Opening** works only after the closing, and only with the judge's own key.
- **Every invited judge is in the result:** voted, did not vote, or locked a vote and has not opened it. The tool cannot tell "would not" from "could not".
- **If the same question or the same thing was voted on before** in this vault, the new ballot says so, and the reader sees it.
- **The result is a count.** The tool never calls an answer right because more judges gave it.

Two votes with the same reported model, vendor or key are pointed out. So are reasons in which most runs of three words are the same (a hint to look, not proof), and
votes that were opened by one command, because then one person had all those keys.

## How it is hidden and signed

The record of a locked vote holds a fingerprint (HMAC-SHA-256) of the vote with a fresh random secret of 256 bits, so nobody can find a short answer by
trying them all. The ballot, the judge's name and its key are part of the fingerprint, so a copied one can never be opened by somebody else. The vote and its secret lie
beside it in an envelope locked with [age](https://age-encryption.org) to that judge's key. All envelopes have the same size, so their length tells nothing.
The judge signs the record with `ssh-keygen`, together with the fingerprint of everything before it.

So an organiser **without** the judges' keys cannot change the question, or change or drop a vote that a later judge has signed over, even with the whole
machine and a history made anew: the signatures no longer fit.

The envelopes and signatures are not post-quantum. A judge's key that gets out later opens the votes that this judge never opened.

## What it cannot stop

- **Judges who talk outside it.** Nothing here can see that.
- **One person with several keys.** Different keys are not different people. The names of models are each judge's own word.
- **An organiser who drops the newest votes before anybody signs over them,** and says that those judges never came. Their own vault then shows a loss, but
  a reader of the file sees only "did not vote". The judge has the line printed when it voted. That line is only the judge's word unless somebody else kept it too.
- **A second ballot in another vault,** or one that was held until the answer pleased. A reader is told that this is possible, and no more.
- **An invited judge with a shell can spoil the ballot** by writing something false into it. It is then shown as CHANGED with that judge's name, and has no result.
- **Order in time is only as strong as the outside stamps.** Without one, dates and "locked first, opened later" rest on the signatures and the organiser's word. Real
  stamp servers have not been tried, see [README.md](README.md).

### What the organiser can see

| Who | Before the opening | What stays hidden |
|---|---|---|
| Reads the vault folder, or has the ballot file | the question, the judges' names and keys, who locked a vote and when, how many | answer, reasons, model, version, vendor |
| Has a judge's private key too | that judge's whole vote, from the moment it is locked | the votes of the other judges |
| Reads the judge program's own log (Claude Code keeps them under `~/.claude/projects`), its screen, or the file given to `--from` | that judge's whole vote, even before it is locked | the same |
| Is the administrator of the machine | everything | nothing |

## If you run all the judges yourself, on one machine

That is the weakest case, and no program can make it strong: you have every key, so you could read each vote at once, show it to the next judge, or make the whole
ballot anew. What this can do is keep the **judges** from each other, and fix the votes at a time that **others** can check. For that:

1. **Give each judge only its connector**: no shell, no files but the thing judged, no shared memory, a new session. All your judges run under your account, so a
   judge with a shell can read the other keys and logs. This matters more than anything else here.
2. **Set a deadline**, and use one ballot. Doing it again shows as ASKED BEFORE.
3. **After the closing and before the opening, get something outside.** Give the line that `vote close` prints to somebody else, or stamp the history
   (`python3 -m vault stamp`) and wait until the stamp is in a Bitcoin block. From then on you cannot change these votes either without its being
   seen. After the opening it is too late: the report then says that nothing outside shows the order.
4. **Take judges from different vendors.** Two of the same model are one opinion counted twice.
5. **Better still, let somebody else hold one judge's key.** What that judge signs covers every record before it, so you cannot make those anew alone.

What a reader can then know: these votes, on this thing, were fixed by that date, and none was changed since. What a reader still has only your word for: that you showed no
judge another's vote, and that you did not hold other ballots elsewhere.

## The connector for a judge

One for each judge, in the settings of that judge's own program:

```json
{"mcpServers": {"ballot": {
  "command": "python3",
  "args": ["-m", "vault", "--vault", "/home/you/.done-vault", "vote", "connector", "1", "--judge", "ann", "--key", "/home/you/judges/ann"],
  "env": {"PYTHONPATH": "/path/to/this/repository"}}}}
```

| Tool | What it does |
|---|---|
| `ballot_state` | The question, the thing judged, the answers, who has locked a vote. The votes of others only after the closing, and after this judge has opened its own |
| `cast_vote` | Locks this judge's vote |
| `open_my_vote` | After the closing, opens this judge's vote and no other |

The judge, its key and the ballot are fixed in the settings, not chosen by the agent. It cannot close, stamp, open for others or look into another ballot. It has no
memory or session tools either, because a saved note would be a way to tell the next judge. A key with a passphrase does not work here, only on the command line.
It was tried with the official Python client, not yet with real models as judges.

## Reading the check

`vote check FILE` needs neither the vault nor the organiser. Name each judge's key with `--judge KEY.pub`; get it from that judge, not from the organiser. Only votes
under keys that you named are counted, the others are listed apart. `--thing FILE` compares what you have with what was judged, `--seen LINE` uses a line that you kept,
`--stamps FOLDER` a copy of the stamps, `--explorer URL` looks up the Bitcoin block.

Exit codes: 0 unchanged, 1 something was changed (then no votes are shown), 3 no sign of a change but not all of it is protected, or a key is not one that you named, 2 it could not
be done. They say nothing about how the vote ended.

## Limits, files and tests

At most 20 judges, 20 answers, and 4,000 characters of reasons. All judges need access to the same vault folder: handing in a vote from another machine is not built.

`votes.py` holds the rules, the envelopes and the report, `votes_cli.py` the commands and the connector, `votes_tour.py` the walk-through. Tests:
`python3 -m pytest vault/tests/test_votes.py`. 67 checks in the code were
switched off, one at a time (`python3 -m vault.tests.vote_mutants`, results in `results/vote_mutants.json`), and a test noticed each of them. Four were noticed only after a
test was added or the counting was mended. The author of the code chose them, and nobody else has attacked it yet.
