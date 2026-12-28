# pronouncing 0.3.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The tutorial's lists of search hits lack a few words the release finds.

## Where it comes from

this package: 0.1.1 and 0.1.5 bundled the file cmudict-0.7b and print the three published lists exactly; 0.2.0 dropped it for the cmudict package (its change log says so), whose word list has the extra words in every version tried with 0.3.0 (0.4.0, 0.4.4, 1.0.0, 1.1.3)

## Proposed change

````text
docs/tutorial.rst:
['biddle', 'criddle', 'diddle', 'fiddle', 'friddle']
["bruce's", 'juices', 'medusas', 'produces', 'reduces']
['abuses', 'cabooses', 'disabuses', 'excuses', "goose's"]
````

## How it was checked

The examples were run with pronouncing 0.3.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pronouncing in `rerun/full/checked.jsonl`.
