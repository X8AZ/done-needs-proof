# 60 rows to label by hand (under an hour)

Each row in `rows.md` shows one example from a package's own page: what the page says, and what the latest release did.
The question is always the same: **would somebody who relies on this page be told something untrue about the release?**

1. Open `rows.md` and `labels.csv` side by side. The `row` number in both is the same.
2. Read `PUBLISHED` (the page's answer) and `PRINTED` (what came out). If you need more, read `PAGE`, then `before` (earlier steps; `!!` is the error a step gave).
3. Put one letter in the `label` column, and a few words in `note` if you like:

| Letter | Use it when |
|---|---|
| S | the same answer, also if only the layout, spacing, quotes, last decimals or a memory address differ |
| C | the answer or the behaviour is different in a way that could matter, or the page itself is wrong |
| P | it did not run because the page leaves something out: an import, a file, a server, a login |
| R | it differs because of chance, the clock, somebody's own computer, or because the example was read or run in a wrong way |
| ? | you cannot tell within a minute |

Do not look anything up, do not run anything, and leave `../joined.jsonl` and `../judgements.jsonl` closed until you are done: they hold the
AI reader's labels and the tool's verdicts. A minute per row is enough; many take five seconds.

To compare afterwards: S = `same` or `cosmetic`; C = `changed`; P = `omitted_import` or `page_gap`; R = `random`, `author_machine` or `rig`.
