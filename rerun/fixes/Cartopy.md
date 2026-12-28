# Cartopy 0.26.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The shapereader tutorial stops with KeyError 'pop_est': the Natural Earth file now downloaded has upper-case attribute names, and the page still uses Python 2 print.

## Where it comes from

a dependency: the Natural Earth 110m countries data, whose names are already upper case in its v4.0.0 (earlier versions could not be fetched), and Python 3 for the print statements

## Proposed change

````text
docs/source/tutorials/using_the_shapereader.rst: write 'pop_est', 'name_long', 'continent', 'abbrev' as 'POP_EST', 'NAME_LONG', 'CONTINENT', 'ABBREV' throughout, use print(...), "<class 'dict'>", and
-        african_countries = filter(is_african, countries_by_pop)
+        african_countries = list(filter(is_african, countries_by_pop))
least populated: 'French Southern and Antarctic Lands, Falkland Islands / Malvinas, Antarctica, Greenland, New Caledonia'; by letter: H Haiti, Z Zambia
````

## How it was checked

The examples were run with Cartopy 0.26.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for Cartopy in `rerun/full/checked.jsonl`.
