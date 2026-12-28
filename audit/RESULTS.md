# What public agent instruction files say about proof

An audit of 129,100 repositories, out of 137,777 listed. Read on 27 and 28 December 2026 (UTC).

Many public repositories now carry a file that tells AI coding agents how to work there: `AGENTS.md`, `CLAUDE.md`,
`.github/copilot-instructions.md` and others. We counted how many of those files ask an agent to prove its work.

**In short**

- 14,023 of the 129,100 repositories we could read have such a file: 11.5% of research software and 9.6% of general software.
- Most of these files mention tests. Fewer ask for proof: 53.1% of research and 48.3% of general repositories with a file ask for at
  least one of five kinds (rules B to F below) as sorted by our classifier. Corrected for its measured errors, that is 59.3 or 60.9%
  (interval 52.5 to 66.1) and 55.3 or 57.6% (48.6 to 63.6). The most common kind is "run the tests before calling it done".
- The clearest difference between the groups is checking results against known or independent values: 19.0% of research
  and 9.7% of general repositories as sorted; corrected, 21.8 or 23.9% (14.4 to 30.7) and 13.2 or 16.9% (8.0 to 25.3).
  Part of it is [one template that 146 Julia packages share](#one-template-in-146-repositories); without those, research stands at 17.8% as sorted.

"Corrected" comes in two values on purpose; [the reason is below](#why-there-are-two-corrected-values).
The labels for B to F, and both readings that all labels were checked against, came from a language model (A and A_CMD were sorted by
keywords). No person has checked them.

## The question

Of the public repositories that have instructions for AI agents, in how many do those instructions:

| | Rule |
|---|---|
| A | mention tests at all |
| A_CMD | give a command that runs the tests |
| B | tell the agent to run the tests before calling the work done |
| C | tell it to show what was run, or never to claim a pass without running it |
| D | forbid weakening, skipping or deleting tests to get a pass |
| E | require a review by someone other than the author |
| F | ask for checks against known or independent values, not against the code's own output |

[RULES.md](RULES.md) defines each one, with examples that count and examples that do not. A repository meets a rule if any of its
instruction files does. We measured what the files say, not whether agents obey them or whether the projects' own practice is good.

## How the repositories were found

The list was put together from public registries, not from memory.

- **Research software** (92,795 listed): JOSS papers, rOpenSci, pyOpenSci, Bioconductor, Bioconda, the scientific part of
  conda-forge, CRAN, R-universe and the Julia General registry, PyPI packages that declare a science classifier, and the
  NumFOCUS and Scientific Python project lists.
- **General software** (44,982 listed): repositories high in GitHub star rankings or in the download rankings of PyPI,
  npm, crates.io, Packagist, Hex, pub.dev and RubyGems, plus the conda-forge, R and Julia packages with no sign of being scientific.
- A repository found in both groups counts as research, also when each group lists it under a different name.

For each one we noted its current commit, listed every path at that commit, and downloaded the files that agent tools read, nested
ones included ([README.md](README.md) has the paths), up to 80 per repository. Skill and command files, which are loaded only on demand, are in the data but
not in the rates.

<!-- recount:coverage -->
|  | Research | General | Both |
|---|---|---|---|
| Listed | 92,795 | 44,982 | 137,777 |
| Gone or private | 6,087 | 483 | 6,570 |
| Empty, or not readable | 83 | 5 | 88 |
| Second name of one already counted | 1,130 | 889 | 2,019 |
| **Read, each counted once** | 85,495 | 43,605 | 129,100 |
| Only skill or command files (not counted below) | 322 | 136 | 458 |
| **With at least one instruction file** | 9,824 | 4,199 | 14,023 |
| Share with a file | 11.5% (11.3-11.7) | 9.6% (9.4-9.9) | 10.9% (10.7-11.0) |
| Repositories with exactly one distinct text | 6,432 | 2,625 | 9,057 |
| Instruction files counted | 20,351 | 13,148 | 33,499 |
| Distinct texts (one can be in both groups) | 17,402 | 10,970 | 28,291 |
<!-- /recount -->

Percentages carry 95% intervals in brackets. "Second name" means that two listed names lead to the same commit: a renamed repository, a
mirror or an unchanged fork.

## Answers

"As sorted" is what the classifier said; its interval covers chance only. "Corrected" allows for the classifier's measured
errors. The two values are the two ways those errors can fall (next section but one), and the interval covers both.

<!-- recount:main -->
| Percent of repositories with a file | Research, as sorted (n=9,824) | Research, corrected | General, as sorted (n=4,199) | General, corrected |
|---|---|---|---|---|
| A. Mentions tests | 91.7% (91.1-92.2) | 86.5 / 87.5 (79.7-90.8) | 90.8% (89.9-91.7) | 85.7 / 86.9 (79.1-90.2) |
| A_CMD. Gives a test command | 75.0% (74.1-75.8) | 75.7 / 77.7 (67.2-82.7) | 70.2% (68.8-71.5) | 72.0 / 74.8 (63.7-80.1) |
| B. Run the tests before calling it done | 34.7% (33.8-35.7) | 43.6 / 46.4 (36.6-53.9) | 34.7% (33.3-36.2) | 43.5 / 47.2 (36.6-54.8) |
| C. Show what was run, or claim no pass without running | 20.4% (19.6-21.2) | 22.5 / 23.5 (18.4-29.6) | 17.8% (16.7-19.0) | 20.0 / 21.8 (16.1-29.0) |
| D. Do not weaken or skip tests | 10.9% (10.3-11.6) | 12.1 / 12.6 (9.2-18.5) | 9.5% (8.7-10.4) | 10.8 / 11.6 (7.8-18.6) |
| E. A reviewer other than the author | 9.8% (9.2-10.4) | 12.0 / 13.3 (8.0-20.2) | 8.6% (7.8-9.5) | 10.9 / 13.3 (7.4-21.3) |
| F. Check against known or independent values | 19.0% (18.3-19.8) | 21.8 / 23.9 (14.4-30.7) | 9.7% (8.8-10.6) | 13.2 / 16.9 (8.0-25.3) |
| At least one of B to F | 53.1% (52.1-54.1) | 59.3 / 60.9 (52.5-66.1) | 48.3% (46.8-49.8) | 55.3 / 57.6 (48.6-63.6) |
<!-- /recount -->

Rules B to F together are rare: 157 research repositories (1.6%) and 27 general ones (0.6%) meet all five, as sorted. Of the 157, 106 share
one template (see below).

The same per distinct text, where each text counts once however many repositories carry it. Only exact copies are merged: a template with
a few words changed counts once per version. Here there is only one corrected value.

<!-- recount:texts -->
| Percent of distinct texts | Research, as sorted (n=17,402) | Research, corrected | General, as sorted (n=10,970) | General, corrected |
|---|---|---|---|---|
| A. Mentions tests | 77.4% (76.8-78.0) | 73.0 (67.8-77.5) | 73.3% (72.5-74.1) | 69.2 (64.2-73.9) |
| A_CMD. Gives a test command | 52.3% (51.6-53.1) | 58.4 (51.0-65.2) | 41.2% (40.3-42.2) | 49.8 (42.6-58.0) |
| B. Run the tests before calling it done | 22.6% (22.0-23.2) | 33.1 (26.5-40.6) | 18.2% (17.5-19.0) | 29.3 (22.7-37.3) |
| C. Show what was run, or claim no pass without running | 13.5% (13.0-14.0) | 15.6 (12.5-20.4) | 9.1% (8.5-9.6) | 11.3 (8.7-16.5) |
| D. Do not weaken or skip tests | 6.8% (6.4-7.2) | 7.9 (5.9-12.0) | 4.4% (4.0-4.8) | 5.5 (3.8-9.8) |
| E. A reviewer other than the author | 6.2% (5.8-6.5) | 8.4 (5.5-13.4) | 3.8% (3.4-4.2) | 6.2 (3.8-11.4) |
| F. Check against known or independent values | 12.8% (12.3-13.3) | 16.1 (10.5-21.3) | 5.4% (5.0-5.9) | 9.3 (5.4-15.1) |
| At least one of B to F | 37.7% (37.0-38.4) | 46.0 (39.6-52.4) | 28.6% (27.8-29.5) | 38.1 (31.7-45.8) |
<!-- /recount -->

### Research against general

<!-- recount:differences -->
| Research minus general, points | Misses go together | Misses independent | Together, without the template | Independent, without the template |
|---|---|---|---|---|
| B. Run the tests before calling it done | +0.0 (-1.9 to +1.8) | -0.7 (-2.6 to +1.0) | -0.8 (-2.6 to +1.0) | -1.5 (-3.4 to +0.2) |
| C. Show what was run, or claim no pass without running | +2.4 (+0.8 to +3.8) | +1.7 (-0.4 to +3.1) | +1.3 (-0.3 to +2.7) | +0.5 (-1.4 to +2.0) |
| D. Do not weaken or skip tests | +1.3 (+0.1 to +2.4) | +1.0 (-0.9 to +2.0) | -0.0 (-1.2 to +1.1) | -0.3 (-2.1 to +0.7) |
| E. A reviewer other than the author | +1.1 (-0.3 to +2.2) | -0.0 (-2.0 to +1.2) | +0.2 (-1.0 to +1.3) | -0.9 (-2.8 to +0.4) |
| F. Check against known or independent values | +8.6 (+5.2 to +9.8) | +7.0 (+3.0 to +8.7) | +7.4 (+4.2 to +8.7) | +5.9 (+2.0 to +7.6) |
| At least one of B to F | +4.1 (+1.9 to +5.7) | +3.3 (+1.1 to +4.9) | +3.4 (+1.4 to +5.1) | +2.7 (+0.6 to +4.4) |
<!-- /recount -->

Only F and "at least one of B to F" differ clearly under both assumptions, with or without the template explained below. The interval supposes
that the classifier errs alike in both groups, which 319 files cannot confirm. F may also differ because of subject: a solver has exact
solutions to compare with and a web library often does not. Some of the gaps come from organisations that carry one text into many
repositories. Counting each owner once keeps the gap in F and leaves little or none in C, D and E:

<!-- recount:owners -->
| As sorted | Counted | B | C | D | E | F | Any of B to F |
|---|---|---|---|---|---|---|---|
| Research, each repository once | 9,824 | 34.7 | 20.4 | 10.9 | 9.8 | 19.0 | 53.1 |
| Research, each owner once | 7,258 | 34.5 | 19.6 | 9.7 | 9.0 | 16.5 | 52.4 |
| General, each repository once | 4,199 | 34.7 | 17.8 | 9.5 | 8.6 | 9.7 | 48.3 |
| General, each owner once | 2,990 | 36.0 | 19.1 | 9.3 | 8.7 | 8.8 | 49.5 |
<!-- /recount -->

### One template in 146 repositories

146 research repositories, nearly all of the SciML and JuliaSymbolics organisations, carry an `AGENTS.md` made from one template, with details changed
per package. It asks for B, C, D and F, and mostly for E too. For those projects that is a sound way to work. For this count it
means that one decision appears 146 times:

<!-- recount:template -->
| As sorted | With a file | B | C | D | E | F | Any of B to F | All five (count) |
|---|---|---|---|---|---|---|---|---|
| Research | 9,824 | 34.7 | 20.4 | 10.9 | 9.8 | 19.0 | 53.1 | 157 |
| Research, without the shared template | 9,678 | 33.7 | 19.2 | 9.6 | 8.9 | 17.8 | 52.4 | 51 |
| Research in the Julia registry | 633 | 43.9 | 34.8 | 30.6 | 18.6 | 40.0 | 58.5 | 107 |
| The same, without the shared template | 488 | 27.3 | 15.4 | 10.0 | 2.7 | 22.1 | 46.1 | 2 |
| General (none has the template) | 4,199 | 34.7 | 17.8 | 9.5 | 8.6 | 9.7 | 48.3 | 27 |
<!-- /recount -->

So the small lead of research on D is almost entirely this template, about half the lead on C is too, and the high rates in the Julia row of the
next table describe one community rather than Julia packages in general. The lead on F shrinks from 9.3 to 8.1 points and stays.
[data/shared_template.tsv](data/shared_template.tsv) lists the files. Other copied templates exist, but we found none that moves B to F this much.

### The groups are mixtures

As sorted, not corrected:

<!-- recount:parts -->
| Part (a repository can be in several) | Read | With a file | B | C | D | E | F | Any of B to F |
|---|---|---|---|---|---|---|---|---|
| All research | 85,495 | 9,824 (11.5%) | 34.7 | 20.4 | 10.9 | 9.8 | 19.0 | 53.1 |
| Research without PyPI packages filed under artificial intelligence only | 72,797 | 7,166 (9.8%) | 34.3 | 20.6 | 12.0 | 9.9 | 22.0 | 54.1 |
| PyPI packages filed under artificial intelligence only | 12,698 | 2,658 (20.9%) | 35.9 | 19.9 | 8.2 | 9.4 | 11.0 | 50.5 |
| JOSS (published), rOpenSci, pyOpenSci | 4,272 | 288 (6.7%) | 34.0 | 19.8 | 10.8 | 12.5 | 14.9 | 53.8 |
| Bioconductor, Bioconda | 7,965 | 334 (4.2%) | 29.6 | 12.0 | 9.0 | 6.0 | 18.9 | 45.2 |
| Research on CRAN or R-universe | 16,338 | 920 (5.6%) | 23.4 | 15.0 | 7.8 | 7.8 | 19.8 | 43.6 |
| Research in the Julia registry | 6,976 | 633 (9.1%) | 43.9 | 34.8 | 30.6 | 18.6 | 40.0 | 58.5 |
| All general | 43,605 | 4,199 (9.6%) | 34.7 | 17.8 | 9.5 | 8.6 | 9.7 | 48.3 |
| General: popular projects (stars, downloads) | 20,718 | 2,794 (13.5%) | 36.9 | 19.8 | 10.5 | 9.6 | 8.9 | 50.4 |
| General: other conda-forge, R and Julia packages | 22,887 | 1,405 (6.1%) | 30.3 | 13.9 | 7.5 | 6.5 | 11.2 | 44.1 |
| Research, also on the list of agent-tool repositories | 3,731 | 1,275 (34.2%) | 38.1 | 22.9 | 9.0 | 11.4 | 14.5 | 53.8 |
| General, also on the list of agent-tool repositories | 924 | 598 (64.7%) | 51.5 | 29.3 | 17.4 | 15.2 | 13.9 | 64.9 |
<!-- /recount -->

## How good the sorting is

A and A_CMD were sorted by keywords. B to F were sorted by a language model (claude-haiku-5-5), which read each distinct text of 40
characters or more and had to quote its evidence; a yes whose quote was not in the file was counted as no.

To measure its errors, 320 texts were drawn with known chances and each was labelled twice, by two readers who saw neither each other's
answers nor the classifier's. **Both readers, and the referee who settled their differences, were runs of one language model, not
people.** The classifier is a smaller model from the same family. A misreading they all share would not show up here.

The two readers agreed with each other on at least 97% of texts for every rule:

<!-- recount:readers -->
| Question | Both yes | Only one yes | Both no | Agree | Cohen's kappa |
|---|---|---|---|---|---|
| A. Mentions tests | 256 | 3 | 61 | 99.1% | 0.97 |
| A_CMD. Gives a test command | 190 | 1 | 129 | 99.7% | 0.99 |
| B. Run the tests before calling it done | 125 | 4 | 191 | 98.8% | 0.97 |
| C. Show what was run, or claim no pass without running | 92 | 6 | 222 | 98.1% | 0.96 |
| D. Do not weaken or skip tests | 54 | 4 | 262 | 98.8% | 0.96 |
| E. A reviewer other than the author | 51 | 3 | 266 | 99.1% | 0.97 |
| F. Check against known or independent values | 38 | 8 | 274 | 97.5% | 0.89 |
<!-- /recount -->

That shows the rules can be applied the same way twice. It does not show that a person would agree.

Against the settled labels (319 texts; one of 1.5 million characters is left out):

<!-- recount:sorting -->
| Question | Sorted by | True cases found | Wrong among its yes answers | Found, weighted | Right among yes, weighted |
|---|---|---|---|---|---|
| A. Mentions tests | keywords | 256 of 257 | 13 of 269 | 100% | 94% |
| A_CMD. Gives a test command | keywords | 172 of 190 | 7 of 179 | 82% | 95% |
| B. Run the tests before calling it done | model | 98 of 127 | 3 of 101 | 75% | 99% |
| C. Show what was run, or claim no pass without running | model | 83 of 97 | 2 of 85 | 86% | 98% |
| D. Do not weaken or skip tests | model | 45 of 59 | 0 of 45 | 84% | 100% |
| E. A reviewer other than the author | model | 42 of 53 | 2 of 44 | 69% | 97% |
| F. Check against known or independent values | model | 37 of 52 | 7 of 44 | 57% | 93% |
| At least one of B to F | model | 165 of 188 | 6 of 171 | 82% | 99% |
<!-- /recount -->

Apart from F, the classifier seldom invents a rule; it misses one more often, so for B to F the raw rates are too low. For A it is the other way round:
keywords sometimes fire on a file that does not mean the project's tests. "Weighted" lets each text stand for the texts it was
drawn from, and so speaks for the whole set.

By group the counts are small. General software has the weakest result: 4 of the classifier's 13 yes answers for F were wrong.

<!-- recount:sorting_by_group -->
| Question | Research: found | Research: wrong yes | General: found | General: wrong yes |
|---|---|---|---|---|
| B. Run the tests before calling it done | 59 of 77 | 0 of 59 | 39 of 50 | 3 of 42 |
| C. Show what was run, or claim no pass without running | 52 of 60 | 2 of 54 | 31 of 37 | 0 of 31 |
| D. Do not weaken or skip tests | 31 of 39 | 0 of 31 | 14 of 20 | 0 of 14 |
| E. A reviewer other than the author | 30 of 34 | 1 of 31 | 12 of 19 | 1 of 13 |
| F. Check against known or independent values | 28 of 39 | 3 of 31 | 9 of 13 | 4 of 13 |
<!-- /recount -->

## Why there are two corrected values

The 320 texts tell us how often the classifier is wrong about *a text*. A repository can hold many texts, and it meets a rule if any one
of them does. To go from texts to repositories we would have to know whether the errors inside one repository come together, and
the sample is too thin to tell: only 70 of its 319 texts share a repository with another one.

- **First value: errors go together.** Reading ten files of one repository gives no more chances to have missed a rule than reading one.
- **Second value: errors are independent.** Every further file is one more chance that a rule was missed, so the rate goes up.

For a repository with one text the two are the same. They part as the number of texts grows, shown here for rule B in both groups:

<!-- recount:two_values -->
| Distinct texts in the repository | Repositories | B, as sorted | B, misses together | B, misses independent |
|---|---|---|---|---|
| one | 9,057 | 27.8 | 37.6 | 37.6 |
| 2 to 9 | 4,591 | 45.0 | 52.4 | 60.3 |
| 10 or more | 375 | 76.3 | 78.9 | 96.9 |
<!-- /recount -->

The truth probably lies between them, since files of one project share authors and style without being copies. We have no measurement that favours
either, so we give both, and the interval runs from the low end of the first to the high end of the second. Please quote both, or the interval.

The size of the correction also depends on how the 320 texts are weighted. They were drawn when 18,641 of the repositories had been fetched,
and repositories on a list of agent tools had been fetched first. The weights we use make up for that, and were chosen before there was
any full result to look at (commit `b922465`). The other choice, weights for only the texts fetched by then, mostly gives lower rates, and for F
clearly lower ones (16.0 or 17.7% of research, 9.1 or 11.9% of general):

<!-- recount:weights -->
| Corrected percent of repositories | Research, weights used | Research, other weights | General, weights used | General, other weights |
|---|---|---|---|---|
| A. Mentions tests | 86.5 / 87.5 (79.7-90.8) | 86.8 / 87.7 (82.6-90.1) | 85.7 / 86.9 (79.1-90.2) | 86.0 / 87.1 (81.7-89.4) |
| A_CMD. Gives a test command | 75.7 / 77.7 (67.2-82.7) | 73.9 / 75.8 (68.5-79.3) | 72.0 / 74.8 (63.7-80.1) | 70.0 / 72.6 (64.7-76.5) |
| B. Run the tests before calling it done | 43.6 / 46.4 (36.6-53.9) | 38.1 / 40.3 (33.7-45.1) | 43.5 / 47.2 (36.6-54.8) | 38.2 / 40.9 (33.6-46.0) |
| C. Show what was run, or claim no pass without running | 22.5 / 23.5 (18.4-29.6) | 20.7 / 21.3 (17.8-24.5) | 20.0 / 21.8 (16.1-29.0) | 18.4 / 19.4 (15.5-23.2) |
| D. Do not weaken or skip tests | 12.1 / 12.6 (9.2-18.5) | 12.8 / 13.7 (10.4-17.2) | 10.8 / 11.6 (7.8-18.6) | 11.5 / 12.9 (9.0-17.2) |
| E. A reviewer other than the author | 12.0 / 13.3 (8.0-20.2) | 10.3 / 11.6 (7.1-16.2) | 10.9 / 13.3 (7.4-21.3) | 9.5 / 11.8 (6.6-17.1) |
| F. Check against known or independent values | 21.8 / 23.9 (14.4-30.7) | 16.0 / 17.7 (11.0-22.7) | 13.2 / 16.9 (8.0-25.3) | 9.1 / 11.9 (5.8-17.3) |
| At least one of B to F | 59.3 / 60.9 (52.5-66.1) | 55.1 / 56.5 (50.7-60.2) | 55.3 / 57.6 (48.6-63.6) | 51.0 / 53.0 (46.7-57.1) |
<!-- /recount -->

## Good instructions, quoted

One example for each of B to F, each checked by opening the file at the commit we read. Line breaks may differ. They are examples of clear
wording, not a ranking.

**B. Run the tests before calling it done**

> Before committing or reporting back to the user, run locally every unit test that exercises the modified code, not just new ones. Check pytest's skip summary: a skipped test did not run. Install what it needs, or report it as unverified.

[deepspeedai/DeepSpeed, `AGENTS.md`](https://github.com/deepspeedai/DeepSpeed/blob/f0a9f58c991130c9d6a7370dba37056383c236b0/AGENTS.md#L88)

**C. Claim no pass without running**

> Do not report a check as passed unless you ran it and saw it pass. Do not call a failure pre-existing unless you saw it fail without your change.

[bokeh/bokeh, `AGENTS.md`](https://github.com/bokeh/bokeh/blob/6d4609ea210eb714d46195a4b3164810cad0a3b4/AGENTS.md#L26)

**D. Do not weaken tests**

> Never remove, skip or weaken a failing test (`ignore`, `assume(false)`, `@unittest.skip`, or an expected value or golden file updated just to match), or mock the code under test, unless asked.

[apache/spark, `AGENTS.md`](https://github.com/apache/spark/blob/2680b507cf924b6d6b71e41d633e58a485df821f/AGENTS.md#L49)

**E. A reviewer other than the author**

> Before handing back, launch a review subagent on a different model (the Agent tool takes a `model` override, e.g. Sonnet when you're on Opus) to check the diff for correctness and cases you missed. Fold in what holds up. A fresh model catches what the author misses.

[plotly/dash, `CLAUDE.md`](https://github.com/plotly/dash/blob/c9219b6d974ce070eddf738cab3c347a68dabd3b/CLAUDE.md#L35)

**F. Check against independent values**

> Test a fix with one focused test of the failing workflow. It should fail without the fix, take its expected value from an independent source such as a reference implementation or a hand calculation, and sit next to the existing tests for that function.

[arviz-devs/arviz-stats, `AGENTS.md`](https://github.com/arviz-devs/arviz-stats/blob/cf110c276f921d6ea1a0ce4f7c8db7c35df026ad/AGENTS.md#L59)

## Limits

- **No person has read the sample.** This is the largest gap. A few hundred texts labelled by people would close it.
- **The second read is small and leans on agent tools.** 220 of its 320 texts come from repositories that are also on a list of agent
  tools, against 1,873 of the 14,023 repositories with a file. The other 100 texts carry most of the weight, which is why the corrected
  intervals are wide. The rules were also reworded on some of the texts the classifier was then scored on.
- **"Research" is broad.** Science classifiers on PyPI are chosen by the package's author, and 2,658 of the 9,824 research repositories with a file are
  PyPI packages filed under artificial intelligence and nothing else. The table of parts gives the rates without them.
- **"General" holds some research software.** The language model that wrote the grouping rules checked them on 200 repositories, by name and summary:

<!-- recount:groups -->
| List | Put in group | Checked | Right | Unclear | Wrong |
|---|---|---|---|---|---|
| Julia registry | general | 20 | 11 | 2 | 7 |
| Julia registry | research | 20 | 18 | 1 | 1 |
| R packages | general | 20 | 16 | 3 | 1 |
| R packages | research | 20 | 20 | 0 | 0 |
| conda-forge | general | 60 | 42 | 2 | 16 |
| conda-forge | research | 60 | 52 | 3 | 5 |
<!-- /recount -->

- **The list is not complete.** It holds only repositories on GitHub that a registry links to. Requests to PyPI were cut off after about 55% of the
  names outside its top 15,000; those were read in random order. The share of repositories with a file is a share of
  this list, not of all public software.
- **Private and deleted repositories look the same** from outside, so 6,570 are reported as "gone or private".
- **What a file says is all we saw.** A project may keep its rules in a contributor guide or in CI. A "no" here is not a verdict
  on a project, and any single label can be wrong: use the data for rates, not to judge one repository.
- **Forks with commits of their own count as separate repositories.** We cannot see from a commit alone that one repository was forked from
  another. Among the 14,023 with a file there are 18 pairs with the same name, different owners and a shared text of 300 characters or more.
- **24 repositories were cut short.** They hold more instruction files than the 80 we read, so a rule may have been missed there.
- **As-sorted intervals treat repositories as unrelated.** Many share an owner or a copied text, so those intervals are somewhat too narrow.

## Earlier work

- *Agent READMEs: An Empirical Study of Context Files for Agentic Coding* (2025, [arXiv:2511.12884](https://arxiv.org/abs/2511.12884)) studied 2,303 files
  from 1,925 repositories and reports, among other things, that security and performance are rarely covered.
- *Toward an Evidence-Based Template for Agent Instruction Files* (2026, [arXiv:2611.02383](https://arxiv.org/abs/2611.02383)) studied 3,387 files from 1,000 repositories.

We could not open either paper from the machine used here and know them only from search results, so we compare no figures with theirs.
Our own first trial, 353 well-known repositories sorted by keywords, is replaced by this audit; its figures should not be quoted.

## Count it again

```
python3 audit/recount.py headline     # the raw counts
python3 audit/recount.py corrected    # the corrected rates
python3 audit/recount.py check        # every table on this page against the data
python3 audit/recount.py quotes       # needs the network: the five quotes against their files
python3 done_check.py                 # the same headline figures as claims
```

`audit/data/` holds every repository with its commit, every file with its path and git hash, and every label. It holds no file contents.
[publish.py](publish.py) describes the columns. The files stay with their owners and can be opened at `https://github.com/<repository>/blob/<commit>/<path>`.
Five things on this page cannot be re-counted from that folder: the 55% of PyPI, the order in which repositories were fetched, the 24 repositories cut at
80 files, the search for other templates (it needs the texts), and the first trial.
The scripts that built the lists are not published yet; the lists are.

## Next run

We suggest **28 June 2027**, six months after this one, over the same repositories:
`python3 audit/publish.py lists --out LISTS` writes them out for `fetch.py`. Use the same rules and classifier for a fair comparison, and add newly
registered repositories as a separate group.

## How to cite

> done-needs-proof project. *What public agent instruction files say about proof: an audit of 129,100 repositories.* December 2026.
> https://github.com/X8AZ/done-needs-proof, `audit/RESULTS.md`. Please give the commit you read.
