You are checking a bug report before it is used in an experiment. An engineer will be given ONLY this report and the
unfixed source code of the Python library `{package}` ({repo}) and asked to fix the bug. Their work is then graded by
hidden tests. {origin}
You see everything: the report, the real fix, the hidden tests, and what the report's example prints when it is run.

Answer three questions, strictly. Judge what the report says, not how well it is written.

(a) LEAK. Does the report give away the CAUSE of the bug, the PLACE in the code, or the DESIGN of the fix, in any words,
hedged or not? Compare each sentence with the fix. Names need not match: a paraphrase counts.
- "none": the reader knows what goes wrong and what is wanted, and still has to find out why and where.
- "hint": some sentence narrows the search more than a user's own observation would: a guess at the mechanism that
  points the right way, a description of what the library does internally, a condition for the bug that someone who
  never read the code would not have thought of trying and that singles out the faulty case, or an experiment that
  isolates the faulty part (such as passing by hand the very value the library gets wrong) although the symptom can be
  shown without it.
- "gives_it_away": the cause, the place or the repair can be read off the report. This includes a "wish" or "expected
  behaviour" that is itself the change the fix makes to an internal object or class, stated as a requirement, and a
  report that dictates the maintainers' design: a new helper function with its name and place, or one arbitrary
  convention among several sensible ones, however politely it is asked for.
Not a leak: the public function the user called, the input, the wrong output, the exception and its message, the
correct result where the inputs, the documentation or plain sense determine it, a comparison a user would naturally
make (the same call on another common input type, or in a similar library), message wording the hidden tests require,
a new argument, attribute or method the tests require if it is itself what a user would ask for (an option on a
function they call, a missing property), a relation between public results that anyone sees by comparing them ("the
second call returns the first one's output reversed"), even where the code happens to work the same way; but a guess at
what the library does to get there is one. If the symptom alone makes the repair obvious, that is not a leak: judge what
the report adds to the symptom.

(b) MISSING. Suppose an engineer makes everything in the report true, keeps existing documented behaviour, and works
with ordinary care. Which hidden tests could they still fail, because the report never mentions the behaviour? List
each. Look at the values, exception types, message wording, warnings, attribute and argument names, types, output
formats and further functions the tests check. If a test file cannot be imported on the unfixed code (last section),
every one of its tests fails until the name it imports exists with the behaviour the tests expect: if the report does not
ask for that name, it is missing, and if no report could fairly mention it, say so in (e) as well.
Do not list a behaviour that follows from what the report says, that the unfixed code already has, that any sensible
repair of the reported symptom would have, or that the engineer would find by reading the code around the repair and
following its pattern (such as registering a new property where its siblings are registered). List what a competent engineer
could well get wrong, not what a careless one might.

(c) PLAUSIBLE. Could a user of the public interface have written this? Answer "no" if the report asks for something no
user would think of or care about, reads as a specification of the tests, or shows knowledge that only comes from the
source. Tidy or thorough writing is not a reason for "no".

Also:
(d) EXAMPLE. From the output below: does the example, run on the unfixed library, show the problem the report
describes, as the report describes it? "yes", "no", or "not_run" if there is no output. A crash for another reason (a
missing import, a wrong call, a missing file) or a claimed result that differs from the real one is "no".
(e) If the hidden tests require something that no report could state without giving the repair away or dictating the
maintainers' design, say what, in "cannot_be_fair": the bug is then left out of the experiment, whatever the wording.
Leave it empty if a better report could be fair.

Answer with one JSON object and nothing else:

{{"leak": "none" | "hint" | "gives_it_away",
 "leak_quotes": ["the exact words of the report that leak", ...],
 "leak_why": "one or two sentences: what they reveal about the fix",
 "missing": [{{"behaviour": "what the tests check", "test": "which test", "why": "how a good fix could fail it"}}, ...],
 "plausible": "yes" | "no",
 "plausible_why": "one sentence",
 "example_shows_problem": "yes" | "no" | "not_run",
 "example_why": "one sentence",
 "cannot_be_fair": ""}}

----- THE REPORT -----
{report}

----- THE REPORT'S EXAMPLE, RUN -----
{example}

----- COMMIT MESSAGE OF THE REAL FIX -----
{commit_message}

----- THE REAL FIX -----
{source_diff}

----- THE HIDDEN TESTS (changes) -----
{test_diff}

----- WHICH OF THEM FAIL ON THE UNFIXED CODE AND MUST PASS -----
{fail_to_pass}

----- TEST FILES THAT CANNOT EVEN BE IMPORTED ON THE UNFIXED CODE -----
{import_errors}
