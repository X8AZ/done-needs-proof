# Privacy note

This describes what the software does. Whoever runs it is responsible for it and must put their name and contact here
before letting others install it: **[operator's name and contact]**.

- **What it reads.** For each pull request in a repository that installed it: the two commits' files, the pull request's
  number, branches, author's login, and the logins and verdicts of its reviewers. It cannot change files, comment or merge.
- **What it keeps.** One database on the operator's machine: per run, the repository's name, the pull request's number,
  the two branch and commit names, the verdict, the counts of claims, the time taken, and which vendor and model reviewed it;
  and a fingerprint of each delivery, to refuse replays. No code, no claim text, no output, no logins. Nothing is deleted
  automatically; the operator can delete the file. The machine's log has repository names, pull request numbers and error
  messages.
- **What it deletes.** The files it fetched, and the box they ran in, as soon as the run ends (after a crash: at the next
  start).
- **What it publishes.** The check run: claims, commands, the last lines of their output, and who approved. Whoever can
  see the pull request can see it. If a claim's command prints something private, it is shown there.
- **Who else gets anything.** Nobody, with one exception. If the operator has set a reviewer key **and** the repository
  has asked for it (`"ai_review"` in `.done-check.json` on its base branch), the change, `claims.json` and the verdicts
  are sent to that vendor, at most 130,000 characters, under that vendor's terms. The check names the vendor and model. A
  repository that never asks is never sent.
- **No tracking, no analytics, no training.** There is no code here that does any of these.
