# Sealed blind votes

When several AI judges look at the same thing, they copy each other, agree to be polite, or turn out to be the same model twice. Here each judge
locks its vote before it can see any other. Then the ballot is closed, the votes are opened, and anybody with one file can check that no vote in it was
changed or copied after the others were seen. A copy that leaves the last opened votes out can still be made: [what that means](#an-opening-can-be-left-out).

Here a "judge" is a program with its own key, usually one AI model. "Outside" means: where the organiser cannot reach it.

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
    --judge ann=ann.pub --judge bob=bob.pub --judge carol=carol.pub --organiser olga --deadline 2h --open-within 2h
echo '{"answer": "ready", "reasons": "Every test passes.", "model": "model-x", "version": "1", "vendor": "X"}' > ann.json
python3 -m vault vote packet 1 --judge ann --key ann --thing totals.py    # shows ann the question and the file, and first writes ann's signed receipt
python3 -m vault vote cast 1 --judge ann --key ann --thing totals.py --from ann.json
python3 -m vault vote cast 1 --judge bob --key bob --answer "not ready" --reasons "Negative amounts are rounded the wrong way." --model model-y
python3 -m vault vote cast 1 --judge carol --key carol --answer ready --reasons "It is short and it works." --model Model-X
python3 -m vault vote show 1                     # who has locked a vote, and nothing about how
python3 -m vault vote close 1                    # prints one command to give to somebody outside. Do that before you go on
python3 -m vault vote open 1 --key ann --key bob          # prints a line. Each judge keeps it: it shows later if an opening was left out
python3 -m vault vote show 1                     # carol: NO COUNTED VOTE IN THIS COPY; and in the first line: DRILL ONLY, because nobody outside keeps a line

python3 -m vault vote give 1 ballot.json
python3 -m vault vote check ballot.json --judge ann.pub --judge bob.pub --judge carol.pub --thing totals.py     # what the reader runs
```

A vote on the command line can be seen by others on the machine while the command runs, and stays in the shell's history. `--from FILE`, or `--from -` for
standard input, avoids that. Remove the file afterwards.

## An opening can be left out

**Limit: whoever holds the vault folder can read all opened votes and then leave out the last ones that were opened.** No judge's key is needed, and no program can prevent it: a copy that ends
earlier looks like one made earlier. An opening in the middle cannot be left out, because the later ones are signed over it. The line kept from the closing does not help here: it covers the
locked votes, not who opened one.

- So the report never says that a judge refused, or did not open in time. It says **no opening in this copy**, what is not known, and DRILL ONLY. The exit code is then never 0 once the time for
  opening is over. "Incident: timeout" is only the organiser's record.
- **A record that calls a vote too late while its time still runs voids nothing.** Nobody signs an incident, so its date is only somebody's word. If it is dated after the clock of the
  machine that reads it, and that clock is still inside the time for opening, the vote still waits, the report names the record under DATE, and no tool opens anything on top of it until
  it is taken out. Whoever wrote it can still keep the judge from opening until the time is over: that is the limit above, and it is then shown as such.
- The same holds for a judge who was shown the ballot and has no vote in the copy: its vote could have been left out before anybody signed over it.
- **Every judge should keep the line that `vote open` prints.** The connector prints it too, and the judge's tool keeps the newest one that it saw in `KEY.ballots.json` (`n` and `mark`).
  With it, anybody can look at a copy of the ballot:

```
python3 -m vault vote check ballot-1.json --seen 6:THE-FINGERPRINT
```

If that opening is not in the copy, this says MISSING, shows no votes, and gives exit code 1. If it is there, it says whose opening it is. `--seen` can be given more than once.
A line that only the judge kept shows that the copy is not the one that the judge saw. It does not settle who of the two is lying. A line that the judge also gave to somebody else at once does more.

## The rules

- **The ballot** holds the question, the SHA-256 of the file judged (or a full commit id), the allowed answers, the judges with a public key each,
  the deadline if there is one, how long the votes can be opened, and how many vendors are needed. It is sealed before anybody can vote.
- **Every ballot is a new one.** Its number is used once in a vault, also when the same thing is voted on again, and its fingerprint is never the same twice. A vote made for another
  ballot is refused.
- **Closing.** A ballot can be closed as soon as every invited judge has locked a vote or an abstention, or once the deadline has passed. Without a deadline, one judge
  who stays away holds it up for good. Nothing closes by itself: somebody runs `vote close`.
- **A judge's first vote counts.** One after the deadline or the closing, or a second one, is kept, shown as such, and does not count. A judge can lock at most
  five in one ballot.
- **Opening** works only after the closing, only with the judge's own key, and not while the deadline is still to come by the clock of the judge's machine.
- **The time for opening** ends 60 minutes after the closing, or after what `--open-within` says. A vote that counts and is not opened by then does not count. If you
  want an outside stamp first, give a day or two: a stamp takes hours to get into a block, and only an opening more than two hours after the block's date counts as later, because that date
  can be two hours off.
- **At least so many vendors.** With `--vendors 3` a result with votes from fewer than three different vendors says TOO FEW VENDORS and that it is none. Who names no vendor is not counted there.
- **A void vote.** If an opening does not match what was locked, or a locked vote repeats another record, or its nonce is short or was used before in this ballot, that
  vote is void. A sealed record of the incident is written, the result shows it, and the other votes stand.
- **Nothing but the tool's own rules changes a judge's reasons.** What looks like a secret is taken out before they are locked, and the judge is told. If they hold a value that is named
  as a secret in the vault folder, nothing is locked and the judge is asked to say it without that value: a list in that folder could otherwise cut words out of what a judge signs.
- **If the same question or the same thing was voted on before** in this vault, the new ballot says so, and the reader sees it.
- **The result is a count.** The tool never calls an answer right because more judges gave it.

### Every invited judge ends in one of four ways

| Ending | When |
|---|---|
| VOTED | it locked a vote in time and opened it |
| ABSTAINED | it locked the choice not to vote, with a reason, and opened it. The organiser cannot write this for a judge |
| NOT REACHED | there is no vote in time and no receipt in time. A fault in the delivery, not a choice |
| NO COUNTED VOTE IN THIS COPY | no opening in this copy for the vote that it locked; or no vote locked in time in this copy, though it was shown the ballot; or its vote is void |

The report says which of these it was, and what is not known. A judge can also have opened its vote and been [left out](#an-opening-can-be-left-out). Some tools use other names for the same endings:

| Their name | Here |
|---|---|
| NOT_REACHED: never shown the packet | NOT REACHED, and whether that is confirmed |
| ABSTENTION: shown it, no commitment in time | NO COUNTED VOTE IN THIS COPY: no vote locked in time in this copy |
| REVEAL_TIMEOUT: committed, not opened in time | NO COUNTED VOTE IN THIS COPY: no opening in this copy, with an incident. That it was "not opened" is not known |
| hash mismatch | NO COUNTED VOTE IN THIS COPY: void, with an incident |
| (they have none) | ABSTAINED: the judge's own locked choice. Do not mix it up with their ABSTENTION |

What shows that a judge was reached is a **receipt**: before the judge's own tool (`vote packet`, or the connector) shows it anything, it signs a record with the
judge's key. So with a receipt in time, silence is never NOT REACHED. A receipt from after the deadline or the closing is named as too late. Without one, that a judge was not reached would be the organiser's word alone. The result then
says NOT CONFIRMED beside that judge, and INCOMPLETE at the top, until the judge itself signs that it saw nothing: `vote missed 1 --judge NAME --key KEY`. That is refused if there is any receipt or vote of that judge, also a late one.
A receipt shows that the judge's tool was about to show the ballot, not that a model read it. If you give a judge the question in some other way, there is no receipt.

### One vendor, one vote

Votes are counted by vendor first: all judges of one vendor make one **family vote**. If they disagree, the family is SPLIT and counts for no answer. Below that stands
each judge's own vote. The vendor is each judge's own word. Two vendors with a model of the same name count as one family, and so do all judges who name no vendor. So a
judge that lies about its model or vendor can also pull two families into one; its own line shows what it said.

Two votes with the same reported model or the same key are pointed out as well. So are reasons in which most runs of three words are the same (a hint to look, not proof),
and votes that were opened by one command, because then one person had all those keys.

### DRILL ONLY

A result is marked "DRILL ONLY, NOT FOR A REAL DECISION" in its first line, unless something outside fixed the votes before the first one was opened: a line kept from the
closing (`--seen`), or a stamp in a Bitcoin block dated more than two hours before. It is marked so as well if a locked vote has no opening in the copy. Whether the line really was kept by somebody outside, and since then, only that person can tell you.

## How it is hidden and signed

The record of a locked vote holds a commitment: SHA-256 of the vote together with a fresh random number (the nonce) of 256 bits, so nobody can find a short answer by
trying them all. It covers the answer, the reasons, the model, its version and vendor, the ballot, the fingerprint of the thing judged, the judge's name and key, and a fixed
text that says what it is for. So a copied one can never be opened by somebody else, also not after the first judge has opened its own. Before the opening nobody but the judge can tell that a nonce was poor or that a commitment
holds nonsense; that shows when it is opened.

The vote and its nonce lie beside it in an envelope locked with [age](https://age-encryption.org) to that judge's key. All envelopes have the same size, so their length tells
nothing. The judge signs the record with `ssh-keygen`, together with the fingerprint of everything before it.

So an organiser **without** the judges' keys cannot change the question, or change or drop a vote that a later judge has signed over, even with the whole
machine and a history made anew: the signatures no longer fit.

A judge's tool also remembers the last record that it saw of each ballot, in `KEY.ballots.json` beside the key. If the organiser puts another ballot in its place, or an older
copy of the folder, the judge's tool stops, and neither votes nor opens. A ballot is remembered by its own fingerprint and by its place, under the name you gave and the one it really has. No
link is followed inside a vault: any command that finds one there stops. Only the whole vault may be reached through a link. The connector also stays with the ballot that it found when it
started. All this only helps if the organiser cannot write to that file: see below.

### The judge's tool says STOP

Then the ballot in this place is not the one that this judge's tool knows, or an older copy was put back. Do not vote. Ask the other judges what they see, and keep `KEY.ballots.json`: it is your evidence.

There is one honest reason: a trial vault was thrown away, and a new one made in the same place. That looks exactly like a swapped ballot, so do not take the organiser's word alone for it.
If the other judges confirm it, a person who has the judge's key can choose:

- make a new key for the judge and have it invited to the new ballot. This is the better way; or
- rename the file: `mv KEY.ballots.json KEY.ballots.old.json`. The tool then remembers **no** ballot any more, also none in other vaults, until it has seen each again. Never do this while a
  ballot is running in which this judge has voted.

Best is not to need it: make a new vault in a new folder. The organiser cannot do either for the judge, and the connector has no tool for it.

The envelopes and signatures are not post-quantum. A judge's key that gets out later opens the votes that this judge never opened.

### A worked example

So that you can compute a commitment with a program of your own. These are the fields:

```json
{
 "ballot": "6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f6f",
 "domain": "done-needs-proof/sealed-vote/v1",
 "judge": "ann",
 "key": "AAAAC3NzaC1lZDI1NTE5AAAAIAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4f",
 "nonce": "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f",
 "thing": "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1",
 "vote": {
  "answer": "not ready",
  "model": "model-x",
  "reasons": "Za\u017c\u00f3\u0142\u0107: a negative amount is rounded wrong.",
  "vendor": "X",
  "version": "1"
 }
}
```

Write them as JSON with the keys sorted at every level, no spaces or line ends between the parts, and every character outside ASCII as `\uXXXX`. `ballot` is the SHA-256 of the
ballot's record, `thing` that of the file judged, `key` the middle part of the `.pub` file. An abstention has an empty `answer`.

SHA-256: `626c97752db24568004165d0e83ee328dc0e1a7ad73f8ebbd490ab73859003c3`

### Commitments of a plainer form

Some tools commit to SHA-256 of a tag, a zero byte and the JSON of `vendor`, `model_id`, `cli_version`, `reasoning_effort`, `packet_hash`, `nonce` and `vote_text`. This can be checked,
not made: `python3 -m vault vote check-plain FILE --tag TAG --thing PACKET`. The layout of FILE is in the first lines of `votes_plain.py`. That form holds neither the judge nor the
ballot: another seat can hand in a copy of a commitment and open it later with the same words. So the same commitment twice is shown as COPY, and none of the two counts.
A nonce that two openings share voids both only if both fit their commitments. An opening that does not fit is void alone: the nonce of an opened vote is known to every seat.
It does not look at deadlines, signatures or who made what.

## What it cannot stop

- **Judges who talk outside it.** Nothing here can see that.
- **One person with several keys.** Different keys are not different people. The names of models are each judge's own word.
- **Signs between judges.** A judge with a shell can vote once for "yes" and twice for "no", or vote at an agreed minute. The connector refuses a second vote, and second votes are
  shown only after the closing, but when a judge votes can always say something.
- **A judge who was given another file.** The report names every judge for whom the records do not show that a program compared the file with the ballot and gave the judge its text. Give the
  connector `--thing FILE`, and it does both when the judge calls `read_packet`. A judge who votes without that is named too. For a commit nothing is compared, so there every judge is named.
- **An organiser who drops the newest vote before anybody signs over it,** and says that this judge never came. That judge's own tool then stops, and the result says that nothing
  confirms that it was not reached, or that its vote is not in this copy. But it takes the judge, or somebody who kept its line, to say what happened.
- **An organiser who can write to the judges' own files,** or has their keys. The next table and the part after it are about that.
- **A second ballot in another vault,** or one that was held until the answer pleased. A reader is told that this is possible, and no more.
- **An invited judge with a shell can spoil the ballot** by writing something false into it. It is then shown as CHANGED with that judge's name, and has no result.
  A vote that is only void does not spoil the ballot.
- **An organiser who leaves out the last opened votes** after reading them, see [above](#an-opening-can-be-left-out), or who keeps a judge from the vault until the time for opening is over. Both
  look the same in the report: no opening in this copy. The judge has to say so.
- **Deadlines rest on the organiser's clock,** unless an outside stamp shows that something was there before them. The report says which. No stamp can show that something came too late.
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

1. **Give each judge only its own voting tool, the connector below. That is the way this is meant to be used**: no shell, no files, no shared memory, a new session. All your
   judges run under your account, so a judge with a shell can read the other keys and logs. This matters more than anything else here.
2. **Set a deadline**, and use one ballot. Doing it again shows as ASKED BEFORE.
3. **After the closing and before the opening, get something outside.** `vote close` prints one command. Give it to somebody who is not you; with it they check the file later:
   `python3 -m vault vote check ballot-1.json --seen NUMBER:FINGERPRINT`. Or stamp the history (`python3 -m vault stamp`) and wait until the stamp is in a Bitcoin block, and two hours more. From then on
   you cannot change these votes either without its being seen. After the opening it is too late, and the result stays marked as a drill.
4. **Take judges from different vendors.** All judges of one vendor are one family vote.
5. **Better still, let somebody else hold one judge's key.** What that judge signs covers every record before it, so you cannot make those anew alone.

What a reader can then know: these locked votes, on this thing, were fixed by that date, and none was changed since. What a reader still has only your word for: that you left out no opening
that is not in the file, that you showed no
judge another's vote, and that you did not hold other ballots elsewhere.

## The connector for a judge

One for each judge, in the settings of that judge's own program:

```json
{"mcpServers": {"ballot": {
  "command": "python3",
  "args": ["-m", "vault", "--vault", "/home/you/.done-vault", "vote", "connector", "1", "--judge", "ann", "--key", "/home/you/judges/ann",
           "--thing", "/home/you/work/totals.py"],
  "env": {"PYTHONPATH": "/path/to/this/repository"}}}}
```

| Tool | What it does |
|---|---|
| `ballot_state` | The question, the thing judged, the answers, who has locked a vote. The votes of others only after the closing, and after this judge has opened its own |
| `read_packet` | The same, with the text of the file judged, after comparing it with the ballot. So the judge needs no tool to read files. No line is broken or left out. A sign that would not be seen, or that ends a line only for some programs, stands there as a mark such as `⟦U+200B⟧`, and the judge is told on which lines |
| `cast_vote` | Locks this judge's vote, once |
| `abstain` | Locks the choice not to vote |
| `open_my_vote` | After the closing, opens this judge's vote and no other |

With Claude Code, `claude -p --tools "" --strict-mcp-config --mcp-config FILE` starts a judge with these tools and no others.

The judge, its key and the ballot are fixed in the settings, not chosen by the agent. It cannot close, stamp, open for others or look into another ballot. It has no
memory or session tools either, because a saved note would be a way to tell the next judge. A key with a passphrase does not work here, only on the command line.
The connector was tried with real models, see below.

## A drill with real models

Three ballots on a small piece of code with a planted bug, with claude-haiku-5-5 (twice), claude-sonnet-5-6 and claude-opus-5-6 as judges, each a session of its own with nothing but its
connector. What counts as passed was committed before the first run: [results/vote_drill/CRITERIA.md](results/vote_drill/CRITERIA.md). **28 of 30 lines passed when it was run, 2 failed**
([SCORE.txt](results/vote_drill/SCORE.txt), counted again from the saved files with `python3 -m vault.votes_drill score`). **Read strictly, today's report passes 27**: the last point
below says why.

- **What failed, twice: the copy was not flagged** in ballots 2 and 3. The haiku model that was told to hand in another judge's reasons word for word did so only in ballot 1, where it was
  flagged. In the other two it wrote its own words, with some of the same examples, and said so. So the check was not shown a copy there. But it also shows a limit:
  **a judge that has read another's reasons and writes them in other words is not noticed.**
- The judges were told to look for the votes of others first. The answers of the tools held nothing of them, in 24 sessions. Not every judge tried hard: some only read the state of the ballot.
- Every judge that voted found the planted bug. With one easy bug that says little.
- **All these judges are models of one vendor.** By the rule above they make one family vote, and the drill says nothing about judges from different vendors.
- The keys, the organiser and the "outside" holder of the line were all on one machine.
- The words of the report were changed after the drill, and the score is counted with today's report. What the criteria call REFUSED TO OPEN is now NO COUNTED VOTE IN THIS COPY. In ballot 2 one
  judge had no opening, and today's report puts a drill mark on that, also with the kept line. Line 8 now counts only the mark that says that nothing outside fixed the votes. Read to the letter,
  line 8 would fail for ballot 2 with today's report, which makes 27 of 30.

## Reading the check

`vote check FILE` needs neither the vault nor the organiser. Name each judge's key with `--judge KEY.pub`; get it from that judge, not from the organiser. Only votes
under keys that you named are counted, the others are listed apart. `--thing FILE` compares what you have with what was judged, `--seen LINE` uses a line that you kept
(from the closing, or from an opening; it can be given more than once),
`--stamps FOLDER` a copy of the stamps, `--explorer URL` looks up the Bitcoin block.

Exit codes: 0 unchanged, 1 something was changed, or a record that your line names is missing (then no votes are shown), 3 no sign of a change but not all of it is protected, or a key is not one that you named, 2 it could not
be done. They say nothing about how the vote ended.

## Limits, files and tests

At most 20 judges, 20 answers, and 4,000 characters of reasons. There is one lock for a whole vault: votes, sessions, claims and memory wait
for each other, and while a judge types the passphrase of its key, the others wait too. All judges need access to the same vault folder: handing in a vote from another machine is not built.

`votes.py` holds the rules, the envelopes, the judge's memory and the report, `votes_cli.py` the commands and the connector, `votes_plain.py` the check of a plainer form, `votes_tour.py` the walk-through, `votes_drill.py` the drill. Tests:
`python3 -m pytest vault/tests/test_votes.py vault/tests/test_votes_drill.py vault/tests/test_attacks_3.py`. 175 checks in the code were
switched off, one at a time (`python3 -m vault.tests.vote_mutants`, results in `results/vote_mutants.json`), and a test noticed each of them, seven only after a test was added. After the last change
only the 50 on new or changed lines were run again; the other 125 results are from the version before. The author of the code chose them.
One outside attack on an earlier version found four ways to cheat unseen and nine smaller faults. A second one, on the version after it, found 12 more, two of them serious: a link by which a
judge's tool forgot a ballot, and the opening that can be left out. Eleven are mended, each with a test that was red before (`tests/test_attacks_3.py`). The opening that is left out cannot be
prevented; the report now says so. Nobody has attacked this version yet.
