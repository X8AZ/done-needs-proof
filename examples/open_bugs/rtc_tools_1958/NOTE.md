# rtc-tools #1958: a variable named `p q` or `p+q` makes the exported LP file wrong

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with casadi==3.8.1 --with highspy==1.14.0 --with numpy --with scipy --with pymoca==0.9.3 --with rtc-tools-channel-flow --with rtc-tools-standard-library --with defusedxml python check_patch.py

It fetches `master` at `8430a859bfc1`, runs the report's example, applies `patch.diff` and runs it again. RTC-Tools
finds 3.2615; HiGHS should find the same from the exported file:

| Variable name | HiGHS before | HiGHS after | Written as |
|---|---|---|---|
| `p q` | 2.2615, "Optimal" | 3.2615 | `p_q` |
| `p+q` | cannot read the file | 3.2615 | `p_q` |

With `--more` it tries all 21 characters you already replace in row names, and three pairs of names that become equal.
The same files were also given to Gurobi and CPLEX:

| Files that give the right optimum | Before | After |
|---|---|---|
| HiGHS 1.14.0 | 7 of 24 | 24 of 24 |
| Gurobi 14.0.0 | 15 of 24 | 24 of 24 |
| CPLEX 22.2 | 12 of 24 | 24 of 24 |

**The project's own tests**, the whole suite on Python 3.13 with your `uv.lock`:

| Before | After |
|---|---|
| 456 passed, 0 failed, 76 skipped | 457 passed, 0 failed, 76 skipped |

No test changed outcome. The extra pass is the new test, which fails for both names without the fix.
`python compare.py` recounts this from the outcome of every test.

## Cause and fix

Row names already have the characters LP readers reject replaced by `_`. Variable names had only `[` and `]` replaced.
So `3 p q` was read as `3 p + q`, two variables, and the solver reported an optimum for a different problem.

The patch uses the same list of characters for variable names, except parentheses. Names that end up equal get the
`__d1` suffix they already got. In the code it is 10 lines added and 3 removed; the documentation page on LP files and
one test are updated too.

## What to know before merging

- **Parentheses stay in variable names**, unlike in row names. The first version replaced them too, and your test
  `test_lp_export_success` failed: it expects `initial_der(x)` in the file. HiGHS, Gurobi and CPLEX all read them.
- **Your choice: which characters to replace.** The issue offers two lists: the row-name list, which it says breaks a
  test, or that list without `( ) ' " #`. The patch is in between: it leaves out only the parentheses. So names with
  `'`, `"` or `#` are now written with `_`, although all three solvers read them correctly before. For the issue's
  second list, change `"()"` to `"()'\"#"` in the patch: the 24 cases are then also right in all three solvers, and
  `test_export_lp.py` and `test_constraint_names.py` pass.
- With both `p q` and `p_q` in a model, the first one is written as `p_q` and the other as `p_q__d1`. The existing
  "Renamed ... LP variable names" log message now also covers replaced characters, but it lists only five examples.
- Some characters are not on your list, and the patch leaves them alone: HiGHS cannot read a name that starts with `;`,
  CPLEX cannot read `p|q`, and a vertical tab or form feed still gives a wrong optimum in HiGHS. Gurobi cannot read a name of
  400 characters.

## What this does not show

- 76 tests were skipped, so they check nothing here: 74 need OpenModelica, one needs Python 3.15, and one is marked
  not implemented.
- Anything on Windows or macOS, or the reporter's CPLEX 12.8. The documentation was not built.
- The Gurobi and CPLEX runs were done once by hand (`other_solvers.py`, output in `other_solvers.txt`).
- The fix was written from a summary of the issue, without its suggested fix. The reviewer read that suggestion later,
  also through a summary of the page.
- The reviewer's 42 further names and models (binary, integer, path and ensemble variables among them) were run by hand:
  `review_inputs.py` and `review_solvers.py`, output in `review_inputs.txt`. Right before and after: HiGHS 17 and 39,
  Gurobi 18 and 39, CPLEX 32 and 40. The ones still wrong are those listed above.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. A second AI agent re-ran the example and the whole suite
and corrected this note. No person has reviewed it, and nothing has been sent to the project.

`CONTRIBUTING.md` allows AI tools if the contributor says which ones and what for, understands every change, has run the
tests personally and writes their own replies. It says: "We do not accept pull requests that an AI agent opened on its
own." It also asks contributors to describe how they use RTC-Tools, to sign off each commit (`git commit -s`), and to
use a Conventional Commits message, such as `fix(optimization): ...`. So a person has to take this over before it can
be sent.
