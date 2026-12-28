# python-mecab-ko 1.3.7

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

The readers are not certain of this one: treat it as a question, not a report.

## What a reader sees

The README shows the word for orthopaedics as one noun; the release splits it in two. This is the least certain entry in the list.

## Where it comes from

not known: python-mecab-ko 1.2.6 to 1.3.7 give the split with python-mecab-ko-dic 2.1.1.post2; 1.2.5 and older were not run. The sentence and its output are word for word those in KoNLPy's documentation (konlpy/tag/_mecab.py), so they may never have been this package's own output.

## Proposed change

````text
README.md
-['우리', '나라', '무릎', '치료', '정형외과']
+['우리', '나라', '무릎', '치료', '정형', '외과']
docs/index.md, docs/usage/basic.md (these use double quotes)
-["우리", "나라", "무릎", "치료", "정형외과"]
+["우리", "나라", "무릎", "치료", "정형", "외과"]
````

## How it was checked

The examples were run with python-mecab-ko 1.3.7 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for python-mecab-ko in `rerun/full/checked.jsonl`.
