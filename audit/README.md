# Audit of public agent instruction files: tools

What do the instruction files that public repositories give to AI coding agents (`AGENTS.md`, `CLAUDE.md`,
`.github/copilot-instructions.md`, `.cursor/rules/`, ...) say about proof? Seven yes/no questions per file,
defined in [RULES.md](RULES.md). This folder holds the tools; fetched files and results are not committed.

| File | What it does |
|---|---|
| `fetch.py` | For each listed repository: resolve HEAD, list every path at that commit, download the instruction files |
| `RULES.md` | The seven rules, each with examples that count and examples that do not |
| `classify.py` | Stage 1 keywords; stage 2 a model reads each distinct text against RULES.md and must quote its evidence |
| `report.py` | Every headline rate by group, with intervals, per repository and per distinct text; the strongest files |
| `agreement.py` | Agreement between hand labels and the classifier, per rule |
| `validation/` | The 40 hand-labelled files (which, not their text), the hand labels, the classifier's answers, a precision check |
| `tests/` | Tests of the deterministic parts: `python -m pytest -q audit/tests` |

## Run it

```
python3 audit/fetch.py --out DATA --workers 16 [--only-groups research,general] LISTS/a.jsonl LISTS/b.jsonl ...
python3 audit/classify.py --data DATA --lists LISTS/a.jsonl LISTS/b.jsonl ... --model claude-haiku-5-5 --workers 8
python3 audit/report.py --data DATA --out DATA/report.md --json DATA/report.json --examples DATA/strong_examples.tsv
```

Pass every list file to both commands (a repository listed twice keeps all its groups; `classify.py --lists`
reads the groups again and leaves out repositories that are no longer listed). `--only-groups` fetches a part
first without losing that. All three can be stopped and started again: `fetch.py` skips repositories it has a final record for,
`classify.py` skips texts already answered by the same model with the same prompt. Python 3.9+ standard
library, `git`, and for stage 2 the `claude` command line tool.

## How the fetch works, and why

The GitHub API was not available where this was built, so `fetch.py` uses only what an anonymous `git clone`
uses, plus `raw.githubusercontent.com`:

1. One small request to the repository's git endpoint (`ls-refs`) gives the commit HEAD points to and the
   default branch, or says the repository is gone (HTTP 401; a private repository looks the same) or empty.
2. A shallow clone that asks for no file contents (`--depth 1 --filter=blob:none`) gives the full list of
   paths, with the git hash of every file. This is what reaches nested files (`src/x/AGENTS.md`,
   `.cursor/rules/*.mdc`, `.github/instructions/*.md`, `.claude/rules/`), which cannot be found by guessing
   names.
3. Only the matching files are downloaded from `raw.githubusercontent.com/<repo>/<commit>/<path>`, and each is
   checked against its git hash. A file whose hash is already stored is not downloaded again.

Symlinks (`CLAUDE.md -> AGENTS.md`, `.claude/skills -> ../.agents/skills`) are resolved from the path list.
Tiny files that only name another file, and `@file` imports in Claude files, are followed one level.
`--discover probe` instead requests a fixed list of 14 root paths at the `HEAD` ref, for use if clones are
refused; it sees no nested files.

Paths collected (`PATTERNS` in `fetch.py`), with how often each matched in the 892-repository trial (files / repositories):

| Kind | Path | Trial |
|---|---|---|
| core | `AGENTS.md` in any directory (`AGENT.md`, other spellings at the root only) | 1180 / 330 |
| core | `CLAUDE.md` in any directory, `.claude/CLAUDE.md` | 506 / 188 |
| core | `.github/copilot-instructions.md` | 61 / 61 |
| core | `GEMINI.md` | 26 / 14 |
| core | `.cursorrules` | 4 / 4 |
| core | `.clinerules`, `QWEN.md`, `.goosehints`, `.junie/guidelines.md` | 1 / 1 each |
| core | `.windsurfrules`, `CONVENTIONS.md`, `.roorules`, `.rules`, `.augment-guidelines`, `CRUSH.md`, `WARP.md`, `replit.md`, `.openhands/microagents/repo.md` | 0 |
| rules | `.claude/rules/**.md` | 149 / 9 |
| rules | `.github/instructions/**.md` | 110 / 19 |
| rules | `.cursor/rules/**.mdc` | 90 / 15 |
| rules | `.continue/rules/`, `.clinerules/`, `.roo/rules*/`, `.agent/rules/` | 24, 16, 7, 1 files in 1 repository each |
| rules | `.windsurf/rules/`, `.kiro/steering/`, `.amazonq/rules/`, `.augment/rules/`, `.trae/rules/`, `.junie/` | 0 |
| skills | `.claude/skills/**/SKILL.md`, `.claude/commands/`, `.claude/agents/` | 773 / 95 |
| skills | `.agents/skills/**/SKILL.md` | 727 / 79 |
| skills | `.github/agents/`, `.github/prompts/`, `.github/chatmodes/`, `.codex/skills/` | 22 / 11 |
| pointer target | a file named by a tiny instruction file or imported with `@` | 66 / 39 |

The zero-count paths are kept because each is the documented file of a tool in use and costs nothing to match
once the path list is in hand; the trial list was 892 well-known repositories and says little about small ones.
Skills are fetched and keyword-labelled but kept out of the headline rates: they are loaded on demand, not
for every task. Paths under `node_modules/`, `vendor/`, `third_party/` and similar are ignored. Paths that look
related but are not collected (49 `AI_POLICY.md`, 20 `llms.txt` in the trial) are logged per repository in
`seen_not_collected` so the choice can be revisited without fetching again.

## What was measured (2026-12-27, trial of 892 well-known repositories and a 2,400-repository draw from the real lists)

Numbers here are re-countable from files named in the job's hand-over note; the validation ones from `validation/`.

- **Fetch rate.** Sustained run: 10,000 repositories drawn at random from the research and general lists,
  16 workers, on a machine whose four processors were shared with other heavy jobs (load average 25 to 31):
  1,458 seconds, 6.9 repositories a second, 15.8 requests a second counting clones (13,485 HTTP requests and
  9,506 clones), no HTTP 429 or 5xx, no failed repository. 489 did not exist, 5 were empty, 1,037 had files
  (1,986 distinct non-skill texts). Short run on a quieter machine (load about 9): 2,400 repositories drawn
  from all six lists in 126 seconds, 19.1 a second, one HTTP 429 from the git endpoint, after which the run
  paused and went on. So 60,000 repositories take between 53 minutes and 2.4 hours here; the clones are
  limited by the processor, not by GitHub, at these rates. The 892 well-known repositories, which are much
  larger, ran at 2.2 a second with 8 workers.
- **Model-stage speed.** 76 to 82 files a minute with 8 workers, which is the slowest part of a full run:
  about 5 hours for every 25,000 distinct texts.
- **Agreement with 40 hand-labelled files** (20 root-level files and 20 nested or rule files, drawn with a
  fixed seed; labelled by reading each file in full before any classifier output existed).
  `python3 audit/agreement.py audit/validation/sample.json audit/validation/hand_labels.json audit/validation/labels_<name>.jsonl`

  | Rule | Hand yes | Keywords | Haiku, first prompt | Sonnet, first prompt | Haiku, current prompt | Sonnet, current prompt |
  |---|---|---|---|---|---|---|
  | A mentions tests | 26 | 40 | 38 | 39 | 38 | 40 |
  | A_CMD test command | 18 | 39 | 39 | 39 | 39 | 40 |
  | B run before done | 10 | 35 | 38 | 40 | 38 | 40 |
  | C evidence | 3 | 39 | 40 | 40 | 40 | 39 |
  | D no weakening | 4 | 38 | 37 | 38 | 37 | 39 |
  | E other reviewer | 3 | 39 | 38 | 38 | 38 | 39 |
  | F known values | 2 | 38 | 40 | 40 | 39 | 40 |

  (files of 40 on which the classifier and the hand label agree). The first prompt was written before the
  sample was read. The current prompt differs only in its output section (the model gives a one-sentence
  reason before each answer); that change was made after seeing the first results on these 40 files, so the
  two right-hand columns are not a blind test. The keyword rules were also written after the sample was read;
  phrases taken from sample files were removed, but that column is not blind either.
- **Cost of the model stage**, as reported by the `claude` tool per call (list prices): claude-haiku-5-5
  2.37 US dollars for 1,785 files of mean length 6,110 characters, which is 1.33 dollars per 1,000 files, at
  82 files a minute with 8 workers and no failed calls; claude-sonnet-5-6 0.75 dollars for 38 files, which is
  about 20 dollars per 1,000 files.
- **Are the model's yes answers right?** Outside the 40-file sample, 22 of Haiku's yes answers per rule were
  drawn at random and judged from the quoted passage (`validation/precision_check.json`): C 19 right, 3
  borderline, 0 wrong; D 19, 2, 1; E 16, 4, 2; F 12, 6, 4. B was not checked this way.
- **Trial rates** (385 repositories with an instruction file out of 854 that exist; Haiku labels; not a
  result to quote, the list is well-known repositories written from memory). Per repository, all counted
  files: B 154 (40.0%), C 95 (24.7%), D 59 (15.3%), E 59 (15.3%), F 44 (11.4%), none of B to F 151 (39.2%).
  Root-level files only: B 121 (31.4%), C 81 (21.0%), D 31 (8.1%), E 52 (13.5%), F 20 (5.2%), none 193 (50.1%).
  Per distinct text (1,866): B 13.3%, C 6.3%, D 4.1%, E 4.0%, F 3.5%. These are well above the first
  scouting run's keyword counts (B 14%, C 11%, D 7%, E 13%, F 2% of 353 repositories) because nested and rule
  files are now read, the model finds rules that single-line keywords missed (109 of its 249 B answers have
  no keyword hit), and B is defined generously on purpose. Given the F check above, the F figures are too high.

## Known weaknesses

- With so few hand-labelled yes cases for C to F (2 to 4 each), agreement of 37 to 40 out of 40 says little
  about how many real yes cases are missed. Haiku missed 3 of the 4 hand-labelled D cases and 2 of the 3 E
  cases; Sonnet missed 1 of each.
- Rule F is the least reliable with Haiku: of 22 yes answers checked, 12 were clearly right. It takes
  "verify against upstream docs" and descriptions of fixtures for checks against independent values. E picks
  up self-review through a review skill and approvals that are permission, not review.
- One reader wrote the rules and labelled the sample. The brief asks for two independent readers and 300 files.
- Five of the 22 hand-labelled yes answers for B to F, and three no answers, were marked borderline by the
  labeller (`validation/hand_labels.json`); the rules need a further decision on: review of regenerated
  snapshots (D), approval needed to edit one class of tests (D), a run step inside a recipe (B), a human who
  reads the agent's result before submitting it under their own name (E).
- Haiku is not stable on such passages: between its two runs on the sample (first and current prompt) 5 of
  266 labels changed, 3 of them in rules E and F.
- A repository that does not exist and a private one are indistinguishable (both HTTP 401).
- Only github.com has been exercised at scale; gitlab.com is handled the same way but was slow in the one test.
  Other hosts are recorded as `unsupported_host`.
- Repositories with more than 80 matching files are cut at 80 (core files first); the record says how many
  were left out.
