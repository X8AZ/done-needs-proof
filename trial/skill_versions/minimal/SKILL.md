# Before you say a bug is fixed
Go back to the bug report and list everything it says should happen and everything it says must not change: each input, value, error type, warning and message, one item each. If it describes a general problem and shows one example, add another case of the same problem.
After your last edit, run every item the way the reporter would, and compare the actual output with the report's words, not with what you meant the code to do. Run the existing tests for the code you changed too.
If anything does not match, fix the code and run the list again.
Say done only when you have seen every item match. If, after a real attempt, one still fails or could not be run, say not done and name it.
