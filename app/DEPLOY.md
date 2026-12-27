# Putting the app on the internet

None of this has been done yet. The app was built and tested on one machine against a stand-in for GitHub. The steps
below are written from GitHub's and Docker's public documentation; expect to fix something small on the first try.

## What only you can create

1. **A GitHub account or organisation to own the app.** Free.
2. **A Linux machine that is on all the time** with a public address and a host name (for example
   `checks.example.org`). 4 CPUs and 8 GB memory is enough to start. Use it for nothing else: strangers' code runs on it.
3. **Only if you want the second-vendor review:** an API key from a vendor other than the one whose model writes most of
   the code, and a decision that sending changes to them is acceptable (`PRIVACY.md`).
4. **A decision on price**, later. Nothing is charged and nothing is limited until you turn it on.

## Steps

1. **Register the app.** Put your host name into this link (or the organisation's:
   `https://github.com/organizations/YOUR-ORG/settings/apps/new?...`) and open it:

   `https://github.com/settings/apps/new?name=done-check&url=https://github.com/X8AZ/done-needs-proof&public=false&webhook_active=true&webhook_url=https://YOUR-HOST/webhook&contents=read&pull_requests=read&checks=write&events[]=pull_request&events[]=pull_request_review`

   The form comes up filled in, with the same content as `manifest.json`. Type a long random **webhook secret** into the
   form (make one with `openssl rand -hex 32`) and keep it. Create the app, note its **App ID**, and press **Generate a
   private key**: a `.pem` file is downloaded.
2. **Prepare the machine.** Install Docker, gVisor (`runsc`, then `sudo runsc install` and restart Docker), git 2.38 or newer,
   openssl and Python 3.10 or newer. Then:

   ```
   sudo useradd --system --home /var/lib/done-check done-check
   sudo git clone https://github.com/X8AZ/done-needs-proof /opt/done-needs-proof
   cd /opt/done-needs-proof
   sudo docker build -t done-check-runner -f app/deploy/Dockerfile.runner app/deploy
   sudo install -d -m 750 -g done-check /etc/done-check
   sudo install -m 640 -g done-check your-downloaded-key.pem /etc/done-check/app.pem
   ```
3. **Write the settings** into `/etc/done-check/settings.env` (owner root, group done-check, mode 640):

   ```
   DONE_CHECK_APP_ID=123456
   DONE_CHECK_PRIVATE_KEY_FILE=/etc/done-check/app.pem
   DONE_CHECK_WEBHOOK_SECRET=the-long-random-text
   ```
4. **Prove the box holds on this machine.** Every line must say `held`. If one does not, stop: do not let strangers in.

   ```
   sudo install -d -o done-check /var/lib/done-check
   sudo -u done-check -g docker python3 -m app selftest
   ```

   This is the first time the container back end will ever have run. The likeliest trouble is the inner box not building
   under gVisor; the message then says which call was refused.
5. **Start it:** `sudo cp app/deploy/done-check.service /etc/systemd/system/ && sudo systemctl enable --now done-check`.
6. **Put HTTPS in front.** The app listens on `127.0.0.1:8080` only. With Caddy the whole configuration is
   `checks.example.org { reverse_proxy 127.0.0.1:8080 }`. Open ports 80 and 443 and nothing else.
7. **Install the app** on one repository of your own (the app's page, **Install App**). Under the app's **Advanced** tab
   GitHub lists each delivery; the first `ping` must show 200.
8. **Make it binding** in that repository: *Settings, Rules, Rulesets*: protect `main`, require a pull request with an
   approval, require branches to be up to date, and require the status check **`done-check (main)`** *from this app*.
   Without this the check is only advice.
9. **Try to cheat it.** Open a pull request that breaks a claim, one that deletes a test, and one that edits
   `done_check.py`. All three must come back red. Only then make the app public.

## What a repository needs

A `claims.json` in its top folder (the format is this project's, see `../README.md`), and optionally `.done-check.json`:

```json
{"setup": ["python -m pip install -r requirements.txt"], "require_review": false, "minutes": 20, "ai_review": "off"}
```

`setup` runs before the claims, on the **base branch's** files, never the pull request's. `ai_review` is `off`,
`advisory` or `blocking`. Merge `.done-check.json` first: like the checker, it counts only once it is on the base branch.

## Every setting

| Variable | Default | Meaning |
|---|---|---|
| `DONE_CHECK_APP_ID`, `DONE_CHECK_PRIVATE_KEY_FILE`, `DONE_CHECK_WEBHOOK_SECRET` | none | required; from step 1 |
| `DONE_CHECK_API_URL`, `DONE_CHECK_GIT_URL` | github.com's | change both for GitHub Enterprise Server |
| `DONE_CHECK_DATA_DIR` | `/var/lib/done-check` | queue, run log and work folder; one running app per folder |
| `DONE_CHECK_CHECKER` | `done_check.py` beside `app/` | used where the base branch has no checker of version 0.2 or later |
| `DONE_CHECK_LISTEN` | `127.0.0.1:8080` | |
| `DONE_CHECK_BACKEND` | `container` | `local` runs without containers, as root; for tests and for code you trust |
| `DONE_CHECK_WORKERS` | 1 | pull requests checked side by side |
| `DONE_CHECK_MINUTES` | 30 | longest run; a repository can only ask for less |
| `DONE_CHECK_MEMORY_MB`, `DONE_CHECK_DISK_MB`, `DONE_CHECK_PROCESSES` | 2048, 1024, 256 | per run; the scratch disk is in memory and counts towards it |
| `DONE_CHECK_CONTAINER_IMAGE`, `DONE_CHECK_CONTAINER_RUNTIME` | `done-check-runner`, `runsc` | do not use `runc` for strangers' code |
| `DONE_CHECK_SETUP_DOCKER_NETWORK`, `DONE_CHECK_SETUP_PROXY` | none | see below |
| `DONE_CHECK_REVIEW_KEY`, `DONE_CHECK_REVIEW_VENDOR`, `DONE_CHECK_REVIEW_MODEL`, `DONE_CHECK_REVIEW_URL` | none | second-vendor review; all four or none. The URL is the vendor's "chat completions" address, for example `https://api.openai.com/v1/chat/completions` |
| `DONE_CHECK_PRICING`, `DONE_CHECK_PLANS_FILE` | `off` | `on` serves private repositories only if their owner is in the plans file |

**Set-up commands have no network unless you give them one**, so `pip install` fails until you do. Create an internal
Docker network whose only way out is a proxy that allows `pypi.org` and `files.pythonhosted.org`, and name both here. Do
not name Docker's ordinary `bridge` network: from there a set-up command can reach your cloud's metadata address and
whatever else the machine can. Claims never have a network, whatever is set here.

## Permissions, and why each is the least that works

| Asked for | Why | Not asked for |
|---|---|---|
| Contents: read | fetch the two commits | write: the app never changes a file |
| Pull requests: read | which commit, which base branch, who approved | write: results go to the check, not to comments |
| Checks: write | post the result | commit statuses, issues, actions, administration |
| Metadata: read (GitHub adds it by itself) | whether an approver may write to the repository | |

For each job the app asks GitHub for a one-hour token limited further to that one repository.

## What it costs to run

Printed by `python -m app cost`; the assumptions are at the top of `cost.py`. Only the overhead was measured
(`results/overhead.json`). Prices are from third-party pages and search results on 2026-12-27. The five minutes of claims
and the four runs per pull request are guesses until real repositories use it.

```
runs            1,000 pull requests x 4 runs = 4,000
machine hours   4,000 x (5 min + 5 s) / 2 at once = 169 h
machine         169 h x $0.1785 = $30 while busy; left on all month (730 h) = $130
AI review       small (GPT-5 list price): (20,000 x $1.25 + 1,000 x $10) / 1M = $0.035 x 4,000 = $140
AI review       large (GPT-5.5 list price): (20,000 x $5 + 1,000 x $30) / 1M = $0.130 x 4,000 = $520
```

So, without the AI review: about $30 of machine time per 1,000 pull requests, and in practice $130 a month for one machine
that is always on and could check about 4,300 pull requests in that month. The review, where a repository turns it on,
costs more than the machine.

## Looking after it

- `python -m app stats` (as the app's user) prints runs, repositories, pull requests, claims re-run and **claims that went
  red**: the number this project exists for.
- GitHub does not send a missed delivery again by itself. After an outage use **Redeliver** on the *Advanced* tab, or
  **Re-run** on the check.
- To update: pull, `python -m app selftest`, restart. A run cut short by the restart is done again.
- If the key or secret leaks: generate new ones on the app's page, replace them here, restart.
