You are writing a bug report for the open-source Python library `{package}` ({repo}), the way a user of the
library would file it on the project's issue tracker BEFORE the bug was fixed.

For your eyes only, you are shown how the maintainers later fixed it: the commit message, the change to the
library source, and the tests that were added or changed. Another engineer will later be asked to fix the bug
given ONLY your report and the unfixed code. Their fix will be judged by those tests, which they cannot see.
Your report has to make that a fair check without doing the work for them.

Write the report so that:

1. It describes the symptom as a user meets it: what they did, what happened, what they expected instead.
2. It has a short, self-contained way to reproduce the problem (a few lines of Python that use the library's
   public interface), with the actual result and the expected result. Take the inputs and expected values from
   what the tests check, written the way a user would write them, not copied as test code.
3. If the tests check several distinct behaviours (several kinds of input, an exception type, a warning
   category, an exact message or output format, a value that must stay unchanged), state each one in plain
   words as expected behaviour, so that none of them is a surprise to someone who only has your report.
4. It names only things a user of the unfixed library could know: public functions, classes, arguments, error
   messages, documented behaviour.

The report must NOT:

- contain, quote or paraphrase the corrected code, say how to fix the problem, or say where in the source the
  problem is (no source file names or paths, no private helper names, no line numbers);
- use any name the fix introduces that the tests do not need (new helpers, new private attributes);
- mention tests in any way: not their names, not their files, not that tests exist or will be used;
- mention the fixing commit, a pull request, or the maintainers' discussion;
- include a traceback or output you have not been shown and cannot derive with certainty.

If the change is not something a user could report as a bug or as wrong behaviour (a pure refactoring with no
visible effect, a change to tests or documentation only), answer with the single line
`NOT_A_BUG_REPORT: <one-sentence reason>` and nothing else.

Otherwise answer in exactly this format and nothing else:

TITLE: <one line, as a user would title the issue>
BODY:
<the report in Markdown, 80 to 350 words plus code>

{feedback}
----- COMMIT MESSAGE -----
{commit_message}

----- CHANGE TO THE LIBRARY SOURCE (the fix; never reveal it) -----
{source_diff}

----- TESTS ADDED OR CHANGED WITH THE FIX (the later check; never mention them) -----
{test_diff}
