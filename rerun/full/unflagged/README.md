# What the tool misses

200 outputs from the 246 packages the tool did not mark, read without its verdict. The result is in `../../RESULTS.md`, section "What the tool misses".
**A row here is one AI reader's judgement, not a finding.** No second reader and no person has checked it, and nothing has been sent to any project.

| File | What it is |
|---|---|
| `PLAN.md` | the draw and the definition of a miss; committed before the draw |
| `sample.jsonl` | the 200 rows, their group, and the chance each had of being drawn |
| `judgements.jsonl` | the reader's label per row, how it was settled (`sheet`, `page`, `source`, `re-run`) and why; committed before the verdicts were joined |
| `joined.jsonl` | the two together, with the outcome |
| `exact_check.json` | the second comparison of all outputs called exact |
| `for_a_person/` | 60 of the rows, without verdicts, for a person to label |

`python3 rerun/unflagged.py count` counts every figure from `joined.jsonl`. `draw`, `sheet` and `join` need the uncut results, which are not in the repository.
