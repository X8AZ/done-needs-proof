# prefixmaps 0.2.6

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

The README's first example returns None and not the published address; with the same call 98 of the 1,362 bioregistry.upper prefixes are missing, without a message.

## Where it comes from

this package: 0.1.7 gives the published answer, 0.2.0 and later give None (0.1.7 ran with curies 0.7.10, 0.2.0 with 0.15.11, but the cause was confirmed inside prefixmaps). Since 0.2.0 the bioregistry data lists alias rows such as FB -> http://identifiers.org/fb/ before the canonical FlyBase row; Context.combine adds rows in file order, so the namespace is already taken and FlyBase is stored as a namespace_alias with no canonical entry

## Proposed change

````text
src/prefixmaps/datamodel/context.py, Context.combine
-        for pe in context.prefix_expansions:
+        for pe in sorted(context.prefix_expansions, key=lambda pe: not pe.canonical()):
(tried: FlyBase and ENSEMBL expand again, missing prefixes go from 98 to 0, GEO and CHEBI unchanged; no prefix is lost or changed and 163 are gained; 8 of the project's 9 core tests were run and pass with and without the change, the ninth needs the network)
and docs/intro.md, four places:
->>> ctxt = load_multi_context(
+>>> context = load_multi_context(
and once, in the merged example (load_context is not imported on the page either):
->>> ctxt = load_context("merged")
+>>> from prefixmaps.io.parser import load_context
+>>> context = load_context("merged")
````

## How it was checked

The examples were run with prefixmaps 0.2.6 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for prefixmaps in `rerun/full/checked.jsonl`.
