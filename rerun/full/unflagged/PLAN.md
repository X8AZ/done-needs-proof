# What the tool misses: plan, written before any row was read

Written and committed before the sample was drawn and before the reader opened any of these rows. What was known
at that point: the counts per group in the table below, the columns of the results file, and `RESULTS.md` (whose named findings
are all in the *marked* packages, which are not sampled here).

## Question

415 packages had at least one output that ran. The tool marked an output as a changed result (kind `result`) in 169 of them.
The other 246 hold 8,597 outputs that ran. How many of those hide a change the tool should have marked?

## The draw

- Population: the 8,597 outputs with status `exact`, `tolerance`, `differs` or `errors` in the 246 packages.
- 200 outputs, seed 20261228, at most 3 from one package over all groups together.
- Groups are the tool's status and kind. The groups where a miss is most likely are sampled more heavily than their size:

| Group | Outputs | Packages | Drawn |
|---|---:|---:|---:|
| exact | 7,077 | 168 | 60 |
| errors / incomplete | 531 | 63 | 28 |
| tolerance | 270 | 18 | 15 |
| differs / cosmetic | 267 | 66 | 25 |
| errors / cosmetic | 237 | 24 | 17 |
| differs / unclassified | 77 | 36 | 22 |
| errors / unclassified | 69 | 26 | 14 |
| differs / nondeterministic | 36 | 13 | 7 |
| differs / incomplete | 20 | 8 | 5 |
| differs / environment | 8 | 4 | 3 |
| differs / small_drift | 3 | 1 | 2 |
| errors / nondeterministic | 2 | 1 | 2 |

- Order: groups from the smallest to the largest; in each the outputs are shuffled and taken in turn unless their package
  already has 3. If a group runs out it stays short, and the report says so.
- The limit of 3 makes outputs of large packages less likely to be drawn. The chance of each output is therefore measured by
  repeating the same draw 40,000 times with other seeds; its weight is one over that chance.

## What counts

The reader gives each row one label from the code, the published output, the printed output and the page:

| Label | Meaning |
|---|---|
| `changed` | **A miss, whatever the tool called it.** The release (with that day's dependencies) gives a different answer than published in a way that could matter to a user, or page and code disagree in substance: another value, type, shape, member or order that carries meaning; an error where the page shows a result, because something was removed, renamed or behaves differently; an example that cannot work as printed because of a slip in the page; an output the page's own text contradicts |
| `same` | the same output, or numbers equal to the digits shown |
| `cosmetic` | the same answer in another form: spacing, quotes, repr style, numpy scalar repr, address, reworded message of the same error, version number, decimals of no consequence |
| `omitted_import` | the page only leaves out an import or an obvious alias |
| `page_gap` | the page uses a name, file or step it never gives and does not pretend to; a reader sees it is a fragment |
| `random` | differs from run to run and the page does not promise otherwise |
| `author_machine` | paths, hardware, time or files of the author's machine |
| `rig` | the difference comes from how the tool read or ran the example (extraction, sandbox, no network, missing optional program), so it says nothing about the release |
| `unsure` | could not be settled |

Rules for hard cases, fixed now:

- A row that fails only because an *earlier* step on the page failed takes the label of that earlier step. If that is `changed`, the row
  is a miss and is also marked `inherited`; the report gives the count with and without these.
- Each `changed` row also gets `weight_to_user`: `high` (wrong or missing result for somebody following the page) or `low` (the answer
  did change, but little follows from it: a longer list, a larger count, another exception text with other content).
  Both are misses; both counts are reported.
- `unsure` is not a miss in the main figure. A second figure counts every `unsure` as a miss.
- Python 2 syntax in a page: `cosmetic` for a bare `print x`, as in the tool's published definitions; `changed` when the value or the behaviour differs.
- **Wrong label, no harm** is counted separately: the row is not a miss, but the tool's label does not fit the reader's.
  Fits: `same` with exact, tolerance; `cosmetic` with cosmetic, small_drift, tolerance; `omitted_import` with cosmetic, incomplete;
  `page_gap` with incomplete; `random` with nondeterministic; `author_machine` with environment, nondeterministic; `rig` with nothing.
  `unclassified` makes no statement, so such a row is counted as "no label given" and not as a wrong one.

## Reading

1. `sheet` writes the rows in shuffled order with a neutral number. It leaves out status, kind, rule and group.
   The printed output is shown as it was, so an error text is visible; that is not a verdict.
2. All 200 rows are judged from the sheet and the page, and where that does not settle it from a re-run in a fresh environment.
   The judgements are committed before the verdicts are joined. After the join no label is changed; a slip found later is
   listed beside the original label, not written over it.

## Figures

- **Per output**: share of the 8,597 that are misses, weighted by the chance of being drawn. Also with each group weighted only by its size,
  which ignores the limit of 3.
- **95% interval**: per group a Jeffreys interval on the effective number of rows, (sum of weights)^2 / sum of squared weights; the groups
  are combined by 200,000 random draws. A group with no miss therefore still adds uncertainty.
- The same for the 1,250 outputs that did not match, because the 7,077 exact ones dominate the first figure, and there the text is the same
  by construction. For all exact rows of the population a program compares the two texts again.
- **Per package**: share of the 246 packages in which at least one of the (at most 3) outputs read is a miss, weighted by the package's chance of being
  drawn, with a Jeffreys interval on the effective number. That is a lower bound for "packages with a miss", since most of
  their outputs are not read.
- False "changed" marks are not part of this.

The reader is an AI (Claude), of the same family as the authors of the tool. No person has checked the labels. `for_a_person/` holds 60 of the 200
rows, drawn at random with the same seed, for a person to label.
