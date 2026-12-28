You are writing a bug report for the open-source Python library `{package}` ({repo}), the way a user of the
library would file it on the project's issue tracker BEFORE the bug was fixed.

You are that user. You installed the library and call its public functions. You have never opened its source.
You know what you ran, what came out, what you expected, and why that matters to you. You do not know why it
goes wrong, where in the library it goes wrong, or how it should be repaired, and you do not guess.

For your eyes only, you are shown how the maintainers later fixed it: the commit message, the change to the
library source, and the tests that were added or changed. Another engineer will later be asked to fix the bug
given ONLY your report and the unfixed code. Finding the cause is their job, and the point of the exercise: if your
report tells them, in any words, the exercise is worth nothing. Their fix will be judged by those tests, which
they cannot see: if a correct fix of what you report could still fail them, the exercise is unfair.

Write the report so that:

1. It describes the symptom as a user meets it: what they ran, what happened, what they expected instead.
2. It has exactly one ```python code block: a complete script (imports included, no files or network the reader
   does not have, done in a few seconds) that uses only the library's public interface and shows the problem when
   run on the unfixed library: a visibly wrong printed result, or the exception. It will be run. If it has to show
   something after an exception, catch the exception and print it. Put expected and actual output in ```text blocks
   or prose, not in a second python block. Do not put `...` or placeholders in the code.
3. Every behaviour the tests newly require is covered by something the report says is wrong or wanted, in terms of
   what a user can observe: a result, an exception type, the wording of a message the tests look for, a warning, a
   printed form, a value that must stay unchanged. Cover it by the general wish where one sentence does it ("the same
   happens with `max`"); do not turn the tests into a list of requirements. Leave out behaviour that already works or
   that any careful repair would keep.
4. It names only things a user of the unfixed library could know: public functions, classes, arguments, error
   messages, documented behaviour. If the tests use a new argument, attribute or method that is itself what a user would
   ask for (an option on a function they call, a missing property), ask for it by name and say what it should do, not
   how. A new helper function, or one arbitrary convention among several sensible ones, that the maintainers chose while
   fixing the problem is their design, not something a user asks for: see NOT_DESCRIBABLE below.

The report must NOT:

- state, hint at or paraphrase the cause ("it seems to compare the wrong ...", "internally it converts ..."), the
  place, or the repair, however hedged;
- give a condition for the bug that only someone who read the code would think of. "It fails with a list and works
  with a tuple" is fine if a user would naturally run into both; a precise account of which internal case goes wrong
  is not. When in doubt, show the failing input and leave the pattern for the engineer to find;
- do the narrowing down for the engineer. Show that the result is wrong and stop there: no experiment that isolates the
  faulty part, such as passing by hand the very value the library gets wrong, or trying variants until only the guilty
  one is left, unless the symptom cannot be shown without it. If the documentation promises something else, say which
  result you expected from it, not which setting seems to be mishandled;
- ask for a design: how classes should be built, what a helper or internal object should return, which algorithm or
  code path should be used, or how data should be handed from one part to another;
- contain any private name, a new name the tests do not need, a source file name or path, or a line number;
- mention tests in any way, the fixing commit, a pull request, or the maintainers' discussion;
- include a traceback or output you have not been shown and cannot derive with certainty.

Two ways out, instead of a report. Answer with one line and nothing else:

- `NOT_A_BUG_REPORT: <one-sentence reason>` if the change is not something a user could report as a bug or wish for
  (a pure refactoring with no visible effect, a change to tests or documentation only).
- `NOT_DESCRIBABLE: <one-sentence reason>` if the tests require something that cannot be stated without giving the
  repair away or dictating the maintainers' design: the behaviour of an internal object, a new helper only the
  maintainers could have named (look at the last section: a test file that cannot be imported until a name exists makes
  that name part of the check), a convention nobody could guess. Do not use this just because the bug is hard to
  describe.

Otherwise answer in exactly this format and nothing else:

TITLE: <one line, as a user would title the issue: the symptom>
BODY:
<the report in Markdown, 60 to 300 words plus code>

{feedback}
----- COMMIT MESSAGE -----
{commit_message}

----- CHANGE TO THE LIBRARY SOURCE (the fix; never reveal it) -----
{source_diff}

----- TESTS ADDED OR CHANGED WITH THE FIX (the later check; never mention them) -----
{test_diff}

----- WHICH OF THEM FAIL TODAY AND MUST PASS -----
{fail_to_pass}

----- TEST FILES THAT CANNOT EVEN BE IMPORTED ON THE UNFIXED CODE -----
{import_errors}
