# vega-datasets 0.9.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README's lists of data sets lack those added since, and iris columns print in another order.

## Where it comes from

this package for the lists: iowa-electricity and la-riots are in 0.5.0, the other five in 0.8.0 and not in 0.7.0; a dependency for the column order: iris.json is sepal-first in all eight releases looked at (0.2.0 to 0.9.0), and pandas 0.25.0 states that it began to keep the key order of a list of dicts (0.25.3 prints the file's order; an older pandas was not run)

## Proposed change

````text
README.md: replace the printed list with the present output of data.list_datasets(); replace the local_data list with ['airports', 'anscombe', 'barley', 'burtin', 'cars', 'crimea', 'driving', 'iowa-electricity', 'iris', 'la-riots', 'ohlc', 'seattle-temps', 'seattle-weather', 'sf-temps', 'stocks', 'us-employment', 'wheat']; and show the df.head() block with columns in the order sepalLength, sepalWidth, petalLength, petalWidth, species
````

## How it was checked

The examples were run with vega-datasets 0.9.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for vega-datasets in `rerun/full/checked.jsonl`.
