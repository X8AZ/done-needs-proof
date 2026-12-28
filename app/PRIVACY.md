# Privacy note

This describes what the software does. Whoever runs it is responsible for it and must put their name and contact here
before letting others install it: **[operator's name and contact]**.

- **What it reads.** For each pull request in a repository that installed it: the two commits' files, the pull request's
  number, branches, author's login, and the logins and verdicts of its reviewers. It cannot change files, comment or merge.
- **What it keeps.** One database on the operator's machine: per run, the repository's name, the pull request's number,
  the two branch and commit names, the verdict, the counts of claims, the time taken, and which vendor and model reviewed it;
  a fingerprint of each delivery, to refuse replays; and the sealed history (next point). No code, no claim text, no output, no logins. Nothing is deleted
  automatically; the operator can delete the file. The machine's log has repository names, pull request numbers and error
  messages.
- **The sealed history.** For every try, a "started" row and a row with how it ended: time, repository, pull request number, commit,
  base commit and merged tree, verdict, counts, the kind of error if there was one, a random salt, and fingerprints of the report and
  of your agent's session log if a commit message names one. The log itself is never asked for, stored or sent. Rows cannot be taken
  out one by one without it showing; that is their purpose. To remove one repository's rows, the operator has to break or start over the
  history. If the operator gives a row to somebody, that person sees everything in that row, and nothing of any other row.
- **What it deletes.** The files it fetched, and the box they ran in, as soon as the run ends (after a crash: at the next
  start).
- **What it publishes.** The check run: claims, commands, the last lines of their output, who approved, and the number and
  fingerprint of the history's row. The number tells how many rows, of all repositories together, came before. Whoever can
  see the pull request can see it. If a claim's command prints something private, it is shown there.
- **Who else gets anything.** Nobody, with two exceptions, both off unless turned on.
  *The outside stamp.* If the operator has set `DONE_CHECK_STAMP`, then every few hours one 32-byte fingerprint goes to public
  OpenTimestamps servers. It is made from four things: the last row's number, the time, one combined fingerprint of the new rows, and how
  many there are. No name, code, verdict or log is in it, and it cannot be turned back into any. The servers also see the machine's
  internet address and the time. If a stamp is in no block after a day, the same fingerprint is sent again. The servers put a
  further fingerprint into the Bitcoin chain, **where it stays for ever**. Rows of private
  repositories are left out until the repository asks for it (`"stamp_history": true` in `.done-check.json` on its default branch). A
  public repository can refuse with `false` in the same place. What stands there when a check starts counts for that check, whichever
  branch it is about; if the file cannot be understood, that counts as a no. A refusal does not reach back: earlier rows stay in the
  stamped history, and a stamp cannot be called back.
  *The second-vendor review.* If the operator has set a reviewer key **and** the repository
  has asked for it (`"ai_review"` in `.done-check.json` on its base branch), the change, `claims.json` and the verdicts
  are sent to that vendor, at most 130,000 characters, under that vendor's terms. The check names the vendor and model. A
  repository that never asks is never sent.
- **No tracking, no analytics, no training.** There is no code here that does any of these.
