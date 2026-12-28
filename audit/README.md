# Audit of public agent instruction files: tools

What do the instruction files that public repositories give to AI coding agents (`AGENTS.md`, `CLAUDE.md`,
`.github/copilot-instructions.md`, `.cursor/rules/`, ...) say about proof? Seven yes/no questions per file,
defined in [RULES.md](RULES.md). **The results are in [RESULTS.md](RESULTS.md).** This folder holds the tools, the checks and the
compact data; the text of the fetched files is not committed.

| File | What it does |
|---|---|
| `fetch.py` | For each listed repository: resolve HEAD, list every path at that commit, download the instruction files |
| `RULES.md` | The seven rules, each with examples that count and examples that do not |
| `classify.py` | Stage 1 keywords; stage 2 a model reads each distinct text against RULES.md and must quote its evidence |
| `report.py` | Every headline rate by group, with intervals, per repository and per distinct text; the strongest files |
| `RESULTS.md` | The results of the full run: 137,777 repositories listed, 129,100 read, December 2026 |
| `data/` | Every repository with its commit, every file with its git hash, every label, and the files that share one template; no file contents. `publish.py` describes the columns |
| `publish.py` | Writes `data/` from a finished run, turns it back into input for `report.py`, or lists the repositories for a re-run |
| `recount.py` | Counts every figure of `RESULTS.md` again from `data/` and `validation/` |
| `agreement.py` | Agreement between hand labels and the classifier, per rule |
| `validation/` | First check: the 40 hand-labelled files (which, not their text), the hand labels, the classifier's answers, a precision check |
| `validation/second_read/` | Second check: 320 texts (which, not their text) labelled by two readers, the rulings on their disagreements, the settled labels, each classifier's answers |
| `validation/*.py` | `reader_agreement.py`, `settle.py`, `classifier_accuracy.py`, `compare_plans.py`: every figure of the second check |
| `tests/` | Tests of the deterministic parts: `python -m pytest -q audit/tests` |

## Run it

```
python3 audit/fetch.py --out DATA --workers 16 [--only-groups research,general] LISTS/a.jsonl LISTS/b.jsonl ...
python3 audit/classify.py --data DATA --lists LISTS/a.jsonl LISTS/b.jsonl ... --model claude-haiku-5-5 --workers 8
python3 audit/report.py --data DATA --out DATA/report.md --json DATA/report.json --examples DATA/strong_examples.tsv \
    --accuracy audit/validation/second_read/accuracy.json --accuracy-weights weight_to_full_lists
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

## First check and speed (2026-12-27, trial of 892 well-known repositories and a 2,400-repository draw from the real lists)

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

## Second check: 320 texts, two readers, and what the classifiers get wrong

320 texts from 282 repositories, half picked because they contain rule-like words and half at random, each with
the inverse of its chance of being drawn as a weight. Two readers labelled all of them from RULES.md without seeing each other's
labels or a classifier's. **Both readers, and the referee who settled their differences, are runs of a language model,
not people**, and the classifiers come from the same family: a mistake they all share does not show up here.

**Agreement of the two readers** (`reader_agreement.py`, first wording of the rules):

| Rule | Both yes | One only | Agree | Cohen's kappa (95%) |
|---|---|---|---|---|
| A | 256 | 3 | 99.1% | 0.97 (0.93-1.00) |
| A_CMD | 190 | 1 | 99.7% | 0.99 (0.98-1.00) |
| B | 125 | 4 | 98.8% | 0.97 (0.95-0.99) |
| C | 92 | 6 | 98.1% | 0.96 (0.91-0.99) |
| D | 54 | 4 | 98.8% | 0.96 (0.91-0.99) |
| E | 51 | 3 | 99.1% | 0.97 (0.92-1.00) |
| F | 38 | 8 | 97.5% | 0.89 (0.80-0.96) |

The 29 disagreements were settled by reading the file again (`rulings.jsonl`): reader A was right in 15, reader B in 14.
In 18 the wording was at fault, and RULES.md now has a line for each. Those lines also cover 9 texts on
which both readers had said no under the first wording (8 for F, 1 for D); these were changed and are listed in
`recheck.jsonl`. They were looked for with text searches over the files both readers had refused, but some came to
light only because Sonnet said yes, which favours Sonnet on F. With the labels from before this step, F reads: Haiku
32 of 44 found and 12 of 44 wrong, Sonnet 42 of 44 and 15 of 57 (`classifier_accuracy.py --before-recheck`).
`--without-reworded` leaves out all 25 texts that led to new wording or were re-checked.

**Classifiers against the settled labels** (`classifier_accuracy.py`; 319 files). "Found" and "wrong" are counts in
the sample. "Weighted" speaks for the 8,762 texts fetched when the sample was drawn; one case missed in the random half stands
for about 54 texts, so those intervals are wide.

| Rule | Classifier | True cases found | Wrong among its yes answers | Weighted: found | Weighted: right among yes |
|---|---|---|---|---|---|
| A | keywords | 256 of 257 (98-100%) | 13 of 269 (3-8%) | 100 (100-100) | 95 (90-98) |
| A_CMD | keywords | 172 of 190 (86-94%) | 7 of 179 (2-8%) | 83 (74-91) | 94 (87-98) |
| B | keywords | 60 of 127 (39-56%) | 6 of 66 (4-18%) | 37 (25-51) | 83 (65-99) |
| B | Haiku | 98 of 127 (69-84%) | 3 of 101 (1-8%) | 75 (62-86) | 94 (81-100) |
| B | Sonnet | 124 of 127 (93-99%) | 10 of 134 (4-13%) | 97 (92-100) | 90 (79-99) |
| C | keywords | 49 of 97 (41-60%) | 6 of 55 (5-22%) | 25 (16-39) | 90 (81-97) |
| C | Haiku | 83 of 97 (77-91%) | 2 of 85 (1-8%) | 90 (78-97) | 91 (76-100) |
| C | Sonnet | 92 of 97 (88-98%) | 4 of 96 (2-10%) | 94 (85-100) | 90 (77-100) |
| D | keywords | 38 of 59 (52-75%) | 23 of 61 (27-50%) | 46 (30-72) | 64 (51-76) |
| D | Haiku | 45 of 59 (64-85%) | 0 of 45 (0-8%) | 69 (47-92) | 100 (100-100) |
| D | Sonnet | 56 of 59 (86-98%) | 0 of 56 (0-6%) | 88 (69-100) | 100 (100-100) |
| E | keywords | 30 of 53 (43-69%) | 11 of 41 (16-42%) | 14 (8-28) | 64 (47-83) |
| E | Haiku | 42 of 53 (67-88%) | 2 of 44 (1-15%) | 62 (35-92) | 84 (56-100) |
| E | Sonnet | 51 of 53 (87-99%) | 5 of 56 (4-19%) | 79 (54-100) | 85 (62-99) |
| F | keywords | 29 of 52 (42-68%) | 14 of 43 (20-47%) | 21 (11-40) | 66 (49-82) |
| F | Haiku | 37 of 52 (58-82%) | 7 of 44 (8-29%) | 55 (30-81) | 68 (39-94) |
| F | Sonnet | 50 of 52 (87-99%) | 7 of 57 (6-23%) | 98 (93-100) | 92 (82-97) |

Left out: T001, a list of known gaps 1.5 million characters long. Sonnet was not run on it, and its labels rest on a
keyword search, not a full reading.

**What a full run would cost and how sure the corrected rates would be** (`compare_plans.py`: a projection for 30,000 texts
with the make-up of the weighted sample; percent of texts meeting the rule, 95% interval):

| Plan | US dollars | B | C | D | E | F |
|---|---|---|---|---|---|---|
| Keywords | 0 | 20.1-31.8 | 9.2-17.8 | 3.8-9.3 | 3.1-9.8 | 3.5-9.9 |
| Haiku | 45 | 21.7-29.7 | 10.8-15.2 | 4.3-8.2 | 3.9-8.8 | 3.9-9.1 |
| Haiku, then Sonnet on every text with any yes | 309 | 22.1-29.1 | 11.2-14.9 | 4.4-8.0 | 3.9-8.9 | 4.7-8.4 |
| Sonnet | 588 | 22.7-28.2 | 10.9-15.1 | 4.7-7.7 | 4.0-8.2 | 4.8-7.5 |

**Recommendation.** Keywords for A and A_CMD; Haiku for B to F, always published with the correction. Once corrected, Sonnet
costs 13 times as much and hardly narrows C, D and E, because what limits them is the size of the second read, not the
classifier. Sonnet is worth its price only where F has to be known closely (its interval is about half as wide)
or where a statement is made about one named repository; for the second, a Sonnet or human look at just those files is cheaper.
Reading more files for the second check would narrow every rule.

**How the correction works** (`report.py --accuracy`). Texts are sorted by the classifier's answer and the keyword answer, four
cells per rule. In each cell the weighted sample says what share truly meets the rule; the corrected rate is the
average of those shares over the texts being reported. The interval includes the uncertainty of the shares. Use
`--accuracy-weights weight` for the texts fetched when the sample was drawn and `weight_to_full_lists` for the finished
set, whose mix of lists is different. Per repository two corrected values are given, because the sample does not say whether errors in
one repository go together. The report refuses to correct labels made by a model or prompt that was not measured:
**any edit to the definitions in RULES.md changes the prompt and the accuracy must be measured again.**

Limits: the correction supposes that the classifier errs alike in every group, so a small corrected difference between groups
is not proof of one; rates for root-level files alone are not corrected; the definitions were tightened on the same files the
classifiers were then scored on. Cost of this check: 8.76 US dollars (Haiku 0.76, Sonnet 8.00).

## Known weaknesses

- F is the hardest rule: the two readers agreed least on it, and Haiku finds 37 of 52 true cases with 7 of its 44 yes answers wrong.
- Haiku misses true cases of B, D and E more often than it invents them, so its uncorrected rates for these are too low.
- Haiku is not stable on such passages: between its two runs on the sample (first and current prompt) 5 of
  266 labels changed, 3 of them in rules E and F.
- A repository that does not exist and a private one are indistinguishable (both HTTP 401).
- Only github.com has been exercised at scale; gitlab.com is handled the same way but was slow in the one test.
  Other hosts are recorded as `unsupported_host`.
- Repositories with more than 80 matching files are cut at 80 (core files first); the record says how many
  were left out.
