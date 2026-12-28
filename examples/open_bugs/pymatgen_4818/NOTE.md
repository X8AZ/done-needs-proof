# pymatgen #4818: the MP2020 correction of PdH depends on the order of its elements

**Check it** (needs `uv`, `git` and github.com; took under a minute here):

    uv run --no-project --python 3.12 --with pymatgen-core==2026.12.15 --with networkx==3.7 --with numpy==2.5.5 python check_patch.py

It fetches `master` (`349ab92fdd81`), computes corrections with the elements in every order, applies `patch.diff` and
does it again.

| Compound | Before, by element order | After, any order |
|---|---|---|
| PdH (the report) | **-0.179 or 0.000 eV** | -0.179 eV |
| Li + H + Ru, Pd, Os, Ir, At or Rn, one atom each | **-0.179 or 0.000 eV** | -0.179 eV |
| Li + C + Se | **-0.472 or 0.000 eV** | -0.472 eV |
| Li + Tc + Si | **0.071 or 0.000 eV** | 0.071 eV |
| Formulas in the `exp_compounds.json.gz` pymatgen ships | 3 of 2135 depend on the order: Re2Si, Re5Si3, ReSi2 | 0 of 2135 |
| The 2130 of those without a tie at the top | | corrections unchanged |

**Not fixed:** compounds with an element that has no electronegativity (He, Ne, Ar and Rf to Og). H + Ar still gives
-0.179 or 0.000 eV by order. pymatgen stores "not a number" for these, which breaks the sort in a different way.

**The project's own tests** (all of `tests/`): 1573 passed, 5 failed, 124 skipped before; 1581 passed, the same 5
failed, 124 skipped after. No test changed outcome. The eight extra are the new test's cases, and all eight fail without
the fix. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`MaterialsProject2020Compatibility.get_adjustments` sorts the elements by electronegativity and takes the last as the
most electronegative. H and Pd both have 2.20, so whichever was written last won. This matters only when pymatgen has no
negative charge for the anion, usually because it could not guess the charges.

On a tie, the patch puts the element that has an anion correction last. It is one sort key in
`src/pymatgen/analysis/compatibility/__init__.py` (5 lines added, 2 removed, comment included), plus an 18-line test.

## For the maintainer to decide

**Which value is right for a tie is a scientific choice; the patch makes one.** Some energies will change: any tied
entry whose elements were listed the other way now gets the correction. pymatgen's own sorted order puts H before Ru,
Pd, Os and Ir, so a PdH structure sorted by pymatgen goes from 0.000 to -0.179 eV.

- **For this choice:** when pymatgen can guess the charges it already treats these elements as the anion. PdH2 gets the
  H correction in either order, before and after. H, Si and Se are treated alike with every partner.
- **The alternative** is to break ties by symbol, as pymatgen's own `Element` ordering does. That also removes the
  order dependence, and it keeps the value a structure sorted by pymatgen gets today. But PdH then gets 0.000 eV, and
  Si is corrected next to Re but not next to Tc. It was tried once.
- **Where this choice is weakest:** if pymatgen guesses that the *other* tied element is the anion. For CSe3 it guesses
  C -2 and Se +2/3, and Se still gets its correction (-1.416 eV). Before, that depended on the order. The cause is
  older than this patch: a comment in the code says the electronegativity rule is for unknown charges, but the code
  also uses it when the anion's charge is known and not negative.

## What this does not show

- That the corrected energies are closer to experiment. The tied compounds in the shipped experimental data (Cu3Si and
  four Re silicides) have no computed entry beside them, so this was not tested.
- How many Materials Project or WBM entries change. The report's figure of up to 0.119 eV/atom was not checked.
- The 124 skipped tests need optional packages, programs, an API key or websites this machine could not reach. The 5
  failures look for test files that the installed `pymatgen-core` does not ship.
- Python 3.12 on Linux only. `mypy`, `pyright` and `codespell` were not run; `ruff` reports nothing.
- The issue was read through a page-reading model's summary, not the page itself.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. A second agent of the same model re-ran the tests both
ways and tried 27 more inputs and 34515 two-element compounds (`review_inputs.py`); it changed a code comment and this
note, not the behaviour. No person has reviewed it, and nothing has been sent to the project.

The Materials Project's AI policy says: "The MP forbids explicitly the contributions of autonomous AI agents." It wants
a verifiable human behind every issue and pull request, writing in their own words. **So this must not be sent as it
is.** A person would have to check the patch, agree with the tie rule, and write the pull request themselves. The
project also requires unit tests (included), and an automatic check on each pull request looks at the account's age and
its share of merged pull requests.
