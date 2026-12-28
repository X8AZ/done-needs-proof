# Putting the app on the internet

None of this has been done yet. The app was built and tested on one machine against a stand-in for GitHub. The steps
below are written from GitHub's, Docker's, gVisor's and Caddy's public documentation; expect to fix something small on the
first try.

**Who can do this.** The commands are meant to be pasted one block at a time into a terminal on a rented server. If you have
never done that, ask someone who has: with this page they need about half a day (a guess; nobody has done it yet). What they
must not skip is step 5, and what only you can decide is in the next section.

**Do not open the app to strangers until step 5 and step 10 have both come out right.** Until then keep it private and
install it only on a repository of your own.

## What only you can create

1. **A GitHub account or organisation to own the app.** Free.
2. **A Linux machine that is on all the time**: a rented virtual machine with Ubuntu 24.04, 4 CPUs and 8 GB memory (about
   $130 a month, see *What it costs to run*), used for nothing else, because strangers' code runs on it. Not "container" or
   "app" hosting: the app must be able to start containers of its own.
3. **A name for that machine**, for example `checks.example.org`: at the company where you bought your domain, add an
   "A record" that points the name to the machine's public address. Without a name there is no HTTPS.
4. **A name and address for the privacy note**: the marked place in `PRIVACY.md`, before anyone else installs the app.
5. **Only if you want the second-vendor review:** an API key from a vendor other than the one whose model writes most of
   the code, and a decision that sending changes to them is acceptable (`PRIVACY.md`).
6. **A decision on price**, later. Nothing is charged and nothing is limited until you turn it on.

## Steps

In every block, replace `checks.example.org` with your machine's name. Check first that the `app/` folder is on the `main`
branch of the repository: step 3 downloads that branch.

1. **Make the webhook secret** (the password by which the app knows that a message is from GitHub): run
   `openssl rand -hex 32` and keep the line it prints in your password manager.
2. **Register the app.** Put your machine's name into this link in place of `YOUR-HOST` (for an organisation the start is
   `https://github.com/organizations/YOUR-ORG/settings/apps/new?...`) and open it:

   `https://github.com/settings/apps/new?name=done-check&url=https://github.com/X8AZ/done-needs-proof&public=false&webhook_active=true&webhook_url=https://YOUR-HOST/webhook&contents=read&pull_requests=read&checks=write&events[]=pull_request&events[]=pull_request_review`

   The form comes up filled in, with the same content as `manifest.json`. If the name is taken, choose another. Paste the
   secret from step 1 into **Webhook secret**, create the app, note its **App ID** (a number), and press **Generate a
   private key**: your browser downloads a file that ends in `.pem`. Whoever has this file can act as the app: do not mail it.
3. **Prepare the machine.** First copy the key file to it, from your own computer:
   `scp Downloads/your-downloaded-key.pem YOU@checks.example.org:app.pem`. Then, on the machine:

   ```
   sudo apt-get update && sudo apt-get install -y docker.io git openssl python3 curl gnupg ca-certificates caddy
   curl -fsSL https://gvisor.dev/archive.key | sudo gpg --dearmor -o /usr/share/keyrings/gvisor-archive-keyring.gpg
   echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/gvisor-archive-keyring.gpg] https://storage.googleapis.com/gvisor/releases release main" | sudo tee /etc/apt/sources.list.d/gvisor.list
   sudo apt-get update && sudo apt-get install -y runsc
   sudo runsc install && sudo systemctl restart docker
   sudo docker run --rm --runtime=runsc hello-world
   ```

   The last line must greet you from Docker. gVisor (`runsc`) is the wall between strangers' code and this machine; do not go
   on without it. Then the app itself (it needs git 2.38 and Python 3.10 or newer, which Ubuntu 24.04 has):

   ```
   sudo useradd --system --home /var/lib/done-check done-check
   sudo git clone https://github.com/X8AZ/done-needs-proof /opt/done-needs-proof
   cd /opt/done-needs-proof
   sudo docker build -t done-check-runner -f app/deploy/Dockerfile.runner app/deploy
   sudo install -d -m 750 -g done-check /etc/done-check
   sudo install -m 640 -g done-check ~/app.pem /etc/done-check/app.pem && rm ~/app.pem
   sudo install -d -m 700 -o done-check /var/lib/done-check
   ```
4. **Write the settings.** Create the file, then open it with `sudo nano /etc/done-check/settings.env`:

   ```
   sudo install -m 640 -g done-check /dev/null /etc/done-check/settings.env
   ```

   and give it these three lines, with your App ID and the secret from step 1:

   ```
   DONE_CHECK_APP_ID=123456
   DONE_CHECK_PRIVATE_KEY_FILE=/etc/done-check/app.pem
   DONE_CHECK_WEBHOOK_SECRET=the-long-random-text
   ```
5. **Prove the box holds on this machine.** Every line must say `held`. If one does not, stop: do not let strangers in.

   ```
   cd /opt/done-needs-proof
   sudo -u done-check -g docker env DONE_CHECK_PRIVATE_KEY_FILE=/etc/done-check/app.pem python3 -m app selftest
   ```

   This is the first time the container back end will ever have run. The likeliest trouble is the inner box not building
   under gVisor; the message then says which call was refused. That needs an engineer. Changing `runsc` to `runc` makes the
   message go away and takes the wall away with it: do not.
6. **Start it:**

   ```
   sudo cp app/deploy/done-check.service /etc/systemd/system/ && sudo systemctl enable --now done-check
   curl http://127.0.0.1:8080/healthz
   ```

   The second line must print `ok`. If not, `sudo journalctl -u done-check -n 50` says why.
7. **Put HTTPS in front.** The app listens only inside the machine; Caddy passes GitHub's messages on and gets the
   certificate by itself. `sudo nano /etc/caddy/Caddyfile`, replace everything in it with

   ```
   checks.example.org {
       request_body {
           max_size 5MB
       }
       reverse_proxy 127.0.0.1:8080
   }
   ```

   then `sudo systemctl reload caddy`. In the hosting company's firewall page allow port 443 and port 80 from everywhere,
   **port 22 from your own address (without it you lock yourself out)**, and nothing else. In a browser,
   `https://checks.example.org/healthz` must now show `ok`.
8. **See that GitHub gets through.** On the app's settings page open **Advanced**. The first delivery, `ping`, was sent when
   you registered the app and failed, because nothing was listening yet. Press **Redeliver**: it must now show **202**.
   401 means that the secret in step 4 is not the one in the form.
9. **Install the app** on one repository of your own (the app's page, **Install App**, *Only select repositories*) and
   **make it binding** there: *Settings, Rules, Rulesets*: protect `main`, require a pull request with an approval, require
   branches to be up to date, and require the status check **`done-check (main)`** with *this app* as its source, not "any
   source". GitHub offers the check's name once it has run, so open a small pull request first. Without this step the
   check is only advice.
10. **Try to cheat it.** Open a pull request that breaks a claim, one that deletes a test, and one that edits
    `done_check.py`. All three must come back red. Only then, if you want strangers in: fill in `PRIVACY.md`, and on the
    app's **Advanced** tab choose **Make public**.

**To stop everything** at any time: `sudo systemctl stop done-check`. Pull requests then wait for a check that does not come;
to let people merge, take the required check out of the ruleset from step 9.

## What a repository needs

A `claims.json` in its top folder (the format is this project's, see `../README.md`), and optionally `.done-check.json`:

```json
{"setup": ["python -m pip install -r requirements.txt"], "require_review": false, "minutes": 20, "ai_review": "off", "stamp_history": false}
```

`setup` runs before the claims, on the **base branch's** files, never the pull request's. `ai_review` is `off`,
`advisory` or `blocking`. `stamp_history` says whether this repository's rows may be covered by the outside stamp, where the operator has
one; left out, it is yes for a public repository and no for a private one. Merge `.done-check.json` first: like the checker, it counts only once it is on the base branch.
`stamp_history` is about the whole repository, so it is read from the **default branch** only, for every pull request, and counts for every
check that starts after it was merged there.

## Every setting

| Variable | Default | Meaning |
|---|---|---|
| `DONE_CHECK_APP_ID`, `DONE_CHECK_PRIVATE_KEY_FILE`, `DONE_CHECK_WEBHOOK_SECRET` | none | required; from step 1 |
| `DONE_CHECK_API_URL`, `DONE_CHECK_GIT_URL` | github.com's | change both for GitHub Enterprise Server |
| `DONE_CHECK_DATA_DIR` | `/var/lib/done-check` | queue, run log and work folder; one running app per folder: a second one does not start |
| `DONE_CHECK_CHECKER` | `done_check.py` beside `app/` | used where the base branch has no checker of version 0.2 or later |
| `DONE_CHECK_LISTEN` | `127.0.0.1:8080` | |
| `DONE_CHECK_BACKEND` | `container` | `local` runs without containers, as root; for tests and for code you trust |
| `DONE_CHECK_WORKERS` | 1 | pull requests checked side by side |
| `DONE_CHECK_MINUTES` | 30 | longest run; a repository can only ask for less |
| `DONE_CHECK_MEMORY_MB`, `DONE_CHECK_DISK_MB`, `DONE_CHECK_PROCESSES` | 2048, 1024, 256 | per run; the scratch disk is in memory and counts towards it |
| `DONE_CHECK_CONTAINER_IMAGE`, `DONE_CHECK_CONTAINER_RUNTIME` | `done-check-runner`, `runsc` | do not use `runc` for strangers' code |
| `DONE_CHECK_SETUP_DOCKER_NETWORK`, `DONE_CHECK_SETUP_PROXY` | none | see below |
| `DONE_CHECK_REVIEW_KEY`, `DONE_CHECK_REVIEW_VENDOR`, `DONE_CHECK_REVIEW_MODEL`, `DONE_CHECK_REVIEW_URL` | none | second-vendor review; all four or none. The URL is the vendor's "chat completions" address, for example `https://api.openai.com/v1/chat/completions` |
| `DONE_CHECK_STAMP` | `off` | `opentimestamps` stamps the history outside; any other value is off. See the next section |
| `DONE_CHECK_STAMP_HOURS` | 6 | how long new rows may wait for a stamp, from 1 to 24 |
| `DONE_CHECK_STAMP_CALENDARS` | the library's public list | other OpenTimestamps servers, separated by commas |
| `DONE_CHECK_STAMP_DIR` | `stamps` in the data folder | copies of the stamps; the systemd unit lets the app write only inside the data folder |
| `DONE_CHECK_PRICING`, `DONE_CHECK_PLANS_FILE` | `off` | `on` serves private repositories only if their owner is in the plans file |

**Set-up commands have no network unless you give them one**, so `pip install` fails until you do. Create an internal
Docker network whose only way out is a proxy that allows `pypi.org` and `files.pythonhosted.org`, and name both here. Do
not name Docker's ordinary `bridge` network: from there a set-up command can reach your cloud's metadata address and
whatever else the machine can. Claims never have a network, whatever is set here.

## The outside stamp (off until you turn it on)

The history of checks (`README.md`, *The sealed history*) is always kept. Without an outside stamp you, who run the machine, could still
rewrite it, and nobody has to believe you did not. **Decide first:** turning it on sends one fingerprint every six hours to public
servers and from there into the Bitcoin chain for ever (`PRIVACY.md` says what is in it). It costs nothing and needs no account. This has
been tried only against a stand-in for those servers.

1. Install the library: `sudo apt-get install -y python3-pip && sudo python3 -m pip install --target /opt/done-check-lib -r app/requirements-stamp.txt`
2. Add two lines to `/etc/done-check/settings.env`, then `sudo systemctl restart done-check`:

   ```
   DONE_CHECK_STAMP=opentimestamps
   PYTHONPATH=/opt/done-check-lib
   ```
   The machine must be able to reach `*.opentimestamps.org`, `*.eternitywall.com` and `*.catallaxy.com` by HTTPS.
3. **Have someone else keep a copy of the stamps.** `/var/lib/done-check/stamps` holds two small files per stamp and names no
   repository (only how many rows there were, and when). Copy it regularly to a place that you cannot change afterwards: a colleague's
   machine, or a public page. Without that, the stamps show much less; the table in `README.md` says how much.
4. A day later, and then once a month, check everything against such a copy:

   ```
   cd /opt/done-needs-proof
   sudo -u done-check env PYTHONPATH=/opt/done-check-lib python3 -m app.verify history --stamps COPY --explorer https://blockstream.info/api
   ```
   The explorer is asked for block numbers only. Instead of it, `--headers FILE` takes block headers you got elsewhere. The answer is
   one of these:
   - "NOT YET" for the newest rows, and "NO PROOF" for those of private repositories: always there, and normal.
   - "LATE": after an outage of a few days this is honest.
   - "FAULTY": a date or a stamp is false. This machine's clock may have been wrong, a calendar may have named a wrong block, or a file is
     damaged; but a cheat looks the same. Find out which, put the clock right, and tell your users.
   - "CHANGED": rows were changed or are gone. The app never causes that by itself; a backup that you put back does, and so does a damaged
     disk. Say so to your users, because it cannot be told apart from a cheat.

   After you put back a backup, the app's log says every hour that there are stamps of a history it does not have. Move those files out of
   the stamps folder, but keep them, and keep them for others to see: they are the only trace of the rows you lost.
5. When a team asks for its proof, once the stamp is in a block (normally a day after the check; if a calendar loses the stamp, the app sends
   it again after a day, then after two, four and so on, and the proof comes later and says "LATE"):
   `python3 -m app receipt FOLDER ROW ROW`, with the two row numbers from the last lines of its check. Send all four files, and tell the team where the copy of the stamps from step 3 is, for `--stamps`: without it, or the last line of
   its check, the team cannot see whether you showed it a second history. The files contain only what concerns that check. The report on GitHub is the evidence, and GitHub
   does not promise to keep it for ever: a team that wants to prove it later must save it.

## Permissions, and why each is the least that works

| Asked for | Why | Not asked for |
|---|---|---|
| Contents: read | fetch the two commits; read `.done-check.json` on the default branch | write: the app never changes a file |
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

- **How many false "done"s it caught:** `cd /opt/done-needs-proof && sudo -u done-check python3 -m app stats` prints runs,
  repositories, pull requests, claims re-run and **claims that went red**: the number this project exists for.
- **Is it working?** `sudo systemctl status done-check`, and `sudo journalctl -u done-check -n 50` for the last messages.
- GitHub does not send a missed delivery again by itself. After an outage use **Redeliver** on the *Advanced* tab, or
  **Re-run** on the check.
- **To update the app:** `cd /opt/done-needs-proof && sudo git pull`, step 5 again, then `sudo systemctl restart done-check`. A
  run cut short by the restart is done again.
- **Once a month, for security:** `sudo apt-get update && sudo apt-get upgrade -y && sudo reboot` (this also updates gVisor),
  build the runner image again (the `docker build` line of step 3), and step 5 again.
- **If the key or secret leaks:** make new ones on the app's page, delete the old key there, put the new ones in place as in
  steps 3 and 4, `sudo systemctl restart done-check`.
- The app's user may start containers, and on Linux that is as good as being the administrator. So the machine holds
  nothing else, and its only valuable is the app's key.
