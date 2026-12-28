# Re-running the published examples of 2,000 research packages

Many packages print results in their README and documentation: type this, see that. This job took 2,000 packages, ran every
such example it could read against the latest release, and compared the output with the page.

**In short**

- Only about a quarter of the packages (501 of 2,000) state an output in a form the tool can read.
- Of the outputs that ran, 69.8% match. That is a share of the outputs that ran, not of all stated outputs: 27% could not be run.
  A few large manuals weigh heavily in it; in the middle package only 45.5% match, and many
  of the misses are harmless: one omitted import or one failed step can fail the rest of its page.
- **The tool alone is not reliable enough to report anyone. Of the 125 packages with a marked output that were read by hand,
  51 (40.8%) were false alarms.**
- **The tool also misses changes.** In the 246 packages it did not mark, an estimated 12.8% of the outputs that did not match (95% interval 7.8 to 26.5%)
  hide a change it did not report, about 160 outputs. An AI read 200 of them; no person has checked its labels.
- 70 packages have a finding on which two readers agree: 12 real ones, and 58 where the software is right and the page is not.
- None of this has been sent to any project.

Most of these are stale pages, not broken science. Software moves on, and a printed number in a manual does not move with it.
Several of the 12 real ones come from a deliberate, documented change (pyproj, sacrebleu) or from a dependency (ibis-substrait, mxnet).
A project appears here because it published something that can be checked, which three quarters of the list did not.

## The figures

Rates use the outputs that actually ran as their base. "Ran" includes examples that stopped with an error; it leaves out
those that need the network, a file that is not shipped, a missing program, or more time or memory than allowed.

<!-- figures:start -->
| Figure | Value |
|---|---:|
| Packages in the list | 2,000 |
| Packages that state an output the tool can read | 501 |
| &nbsp;&nbsp;as a share of the list, % | 25.1 |
| Outputs those packages state | 27,372 |
| Outputs that could not be run | 7,395 |
| &nbsp;&nbsp;as a share of the stated outputs, % | 27.0 |
| Outputs that ran (the base of the rates below) | 19,977 |
| Outputs that match, exactly or within the tolerance | 13,945 |
| &nbsp;&nbsp;as a share of those that ran, % | 69.8 |
| &nbsp;&nbsp;the same, counting the harmless differences (first line of the list below) as a match, % | 80.6 |
| Outputs that ran and do not match | 6,032 |
| &nbsp;&nbsp;harmless: print format, an import the page omits, a Python 2 print | 2,164 |
| &nbsp;&nbsp;the page leaves out a name or a step | 1,158 |
| &nbsp;&nbsp;marked by the tool as a changed result | 1,443 |
| &nbsp;&nbsp;text changed, the tool cannot say how | 948 |
| &nbsp;&nbsp;changes from run to run | 285 |
| &nbsp;&nbsp;shows the author's own machine | 25 |
| &nbsp;&nbsp;last decimals | 9 |
| Packages with at least one output that ran | 415 |
| Packages where every output that ran matches | 82 |
| &nbsp;&nbsp;of these, packages where every stated output also ran | 56 |
| Match rate of the middle package (median), % | 45.5 |
| Packages with an output the tool marked as a changed result | 169 |
| &nbsp;&nbsp;read by hand: the mark is on an output of its own | 125 |
| &nbsp;&nbsp;outputs so marked in the packages read | 530 |
| &nbsp;&nbsp;not read by hand: every mark follows from an earlier failed step | 44 |
| False alarms among the packages read | 51 |
| &nbsp;&nbsp;as a share of the packages read, % | 40.8 |
| &nbsp;&nbsp;of these, confirmed by the second reader | 26 |
| &nbsp;&nbsp;marked outputs in those packages | 181 |
| Packages read by both readers | 100 |
| Packages with a finding on which both readers agree | 70 |
| &nbsp;&nbsp;real: the release does something other than its page promises | 12 |
| &nbsp;&nbsp;docs only: the release is fine, the page is out of date or has a slip | 58 |
| Packages on which the readers disagree (not named) | 4 |
| Packages read whose finding rests on something the tool had not marked | 7 |
| Fixes written, one file per confirmed package | 70 |
<!-- figures:end -->

Each figure is a claim in `claims.json` and is counted again by `python3 rerun/full_counts.py`.

## How often the tool's first verdict was wrong

- **False alarms:** see the table: about four in ten packages read. The usual causes were a file, optional package, graphics card or
  network connection the example needs, random numbers, the author's own settings, and steps the tool read in the wrong way.
  Packages with a true finding also held harmless marked outputs, so the share of marked *outputs* that were wrong is higher than the
  outputs counted there; it was not counted exactly.
- **Misses:** in seven of the packages read, the finding rests on something the tool had *not* marked as a changed result of its own.
  They were found only because a reader had the page open. Packages that were not read hide more of these (next section), so 70 is a count of what was
  confirmed, not an estimate of how many packages have a problem.
- **The readers:** the second changed the first's label on 4 of the 100 packages both read. Those 4 are not named here.
  Far more often the label stood but the proposed fix was wrong or incomplete; the fixes below are the corrected ones.

## What the tool misses

The packages the tool did *not* mark were measured separately: 200 outputs, drawn at random from the 8,597 that ran in those 246 packages, at most 3 per
package, judged from the page, the code and the two outputs before the tool's verdict was shown. A miss is an output where the release gives a different answer than
published in a way that could matter to a user, or where page and code disagree in substance. The [plan](full/unflagged/PLAN.md) was committed before the draw.

**The reader is an AI (Claude), from the same family as the authors of the tool. No person has checked its labels**, so a blind spot they share would not show.
[60 of the rows](full/unflagged/for_a_person/README.md) are laid out for a person to label in under an hour.

- **All 20 misses are in outputs the tool had seen not to match and then called something harmless, incomplete or unclassified.** None of the 75 outputs read that it
  called a match was a miss. That does not prove there are none.
- The label "unclassified" hides the most: 11 of the 36 read. "Incomplete" hid 5 of 33, "cosmetic" 3 of 42, and "shows the author's own machine" 1 of 3.
- 8 of the 20 are of consequence, for example an error where the page shows a result, or money read as weight. The other 12 are small: a longer list, bytes for text.
- Three belong to an example that a slip in the page stops at an earlier step.
- In at least 15 of the 246 packages there is a miss. The weighted share below is a lower bound, because at most 3 outputs of a package were read.

<!-- unflagged:start -->
| Figure | Value |
|---|---:|
| Outputs that ran in the unmarked packages | 8,597 |
| Outputs read | 200 |
| Packages they come from | 105 |
| Misses among the outputs read | 20 |
| &nbsp;&nbsp;a wrong or missing result for somebody following the page | 8 |
| &nbsp;&nbsp;the answer changed, but little follows from it | 12 |
| &nbsp;&nbsp;of all misses: the cause is an earlier step on the page | 3 |
| Misses per output, weighted, % | 1.9 |
| &nbsp;&nbsp;95% interval | 1.6 to 12.5 |
| &nbsp;&nbsp;only those of consequence, % | 0.6 |
| &nbsp;&nbsp;without the inherited ones, % | 1.6 |
| &nbsp;&nbsp;weighted by group size only, ignoring the limit of 3 per package, % | 2.0 |
| &nbsp;&nbsp;95% interval of that | 1.6 to 5.9 |
| Outputs of the unmarked packages that did not match | 1,250 |
| &nbsp;&nbsp;read | 125 |
| &nbsp;&nbsp;misses among them | 20 |
| &nbsp;&nbsp;misses, weighted, % | 12.8 |
| &nbsp;&nbsp;95% interval | 7.8 to 26.5 |
| &nbsp;&nbsp;that is, outputs | 160 |
| &nbsp;&nbsp;95% interval of that | 98 to 331 |
| &nbsp;&nbsp;only those of consequence, % | 3.9 |
| &nbsp;&nbsp;95% interval of that | 2.8 to 15.5 |
| &nbsp;&nbsp;weighted by group size only, % | 13.7 |
| &nbsp;&nbsp;95% interval of that | 9.4 to 23.2 |
| Misses among the outputs read that the tool called a match | 0 |
| &nbsp;&nbsp;read | 75 |
| Packages read in which one of the at most 3 outputs is a miss | 15 |
| &nbsp;&nbsp;weighted, % of the unmarked packages (a lower bound) | 8.7 |
| &nbsp;&nbsp;95% interval | 1.2 to 30.1 |
| &nbsp;&nbsp;packages with a miss of consequence | 6 |
| &nbsp;&nbsp;weighted, % | 3.4 |
| &nbsp;&nbsp;95% interval of that | 0.2 to 22.1 |
| Wrong label, no harm, among the outputs read | 13 |
| &nbsp;&nbsp;weighted, % | 3.1 |
| &nbsp;&nbsp;95% interval | 2.4 to 13.6 |
| 'Unclassified' and harmless, among the outputs read | 25 |
| Outputs the reader could not settle | 0 |
| Of the 7,077 outputs called exact, those a second program finds to be the same text | 6,642 |

| What the tool said | Outputs | Read | Misses | Wrong label, no harm |
|---|---:|---:|---:|---:|
| exact | 7,077 | 60 | 0 | 0 |
| errors, incomplete | 531 | 28 | 5 | 6 |
| tolerance | 270 | 15 | 0 | 0 |
| differs, cosmetic | 267 | 25 | 3 | 1 |
| errors, cosmetic | 237 | 17 | 0 | 2 |
| differs, unclassified | 77 | 22 | 9 | 0 |
| errors, unclassified | 69 | 14 | 2 | 0 |
| differs, nondeterministic | 36 | 7 | 0 | 1 |
| differs, incomplete | 20 | 5 | 0 | 3 |
| differs, environment | 8 | 3 | 1 | 0 |
| differs, small_drift | 3 | 2 | 0 | 0 |
| errors, nondeterministic | 2 | 2 | 0 | 0 |
<!-- unflagged:end -->

How to read the intervals:

- For all outputs the interval (1.6 to 12.5%) is wide on its upper side almost only because 60 outputs stand for 7,077 exact ones, many of them in a few large packages. A second program
  compared those 7,077 texts again: 6,642 are the same text; the others were accepted for the author's own `...` or doctest marks, or because the error type and message agree. If a match is taken as a match,
  the misses are 98 to 331 outputs, 1.1 to 3.9% of all that ran.
- The method adds a little to every group, so its intervals lean upwards. For the misses of consequence among *all* outputs it even gave an interval (0.7 to 11.2%) that leaves out
  its own estimate of 0.6%; that interval is not used. The one among outputs that did not match is.
- What counts as mattering is a judgement. Four or five of the 12 small ones could be called harmless (for example a bytearray where the page shows bytes, or another module path in a printed class name).
- The reader knew the plan, the tool's published rules and how large each group is, and saw error texts. It did not see which row was in which group.
- 35 rows were settled by running the example again, 25 more by reading the whole page or the source, the rest from the sheet.

These rows are not confirmed findings: one reader, no second one. The packages are not named here for that reason; the [files](full/unflagged/README.md) hold the row ids so that the count can be checked.

## What was confirmed

<!-- findings:start -->
### Real: the release does something other than its page promises

| Package | What a reader of the page sees | Cause | Proposed change |
|---|---|---|---|
| [ansys-tools-common 0.5.4](fixes/ansys-tools-common.md) | raise AnsysTypeError("An invalid type was provided.") stops with an AttributeError about NoneType, not with the message the page shows. | The optional second argument defaults to None and the constructor then reads its name; the same since 0.1.0 | Give both arguments on the page; make the second required or handle None |
| [dask 2026.11.0](fixes/dask.md) | The array-overlap page's full workflow (periodic overlap, then trim_internal without boundary) returns a 44x44 array for a 40x40 input, with no message. | The default boundary became 'none' in 2022.3.0; the page was not changed | Pass boundary to trim_internal in the page's two calls |
| [ibis-substrait 4.0.1](fixes/ibis-substrait.md) | After a fresh install the package cannot be imported: 'substrait' has no attribute '__substrait_version__'. | substrait has no upper limit in the requirement, and 0.25.0 and later are not compatible | substrait <0.25 for a 4.0.x release; update the README line and two outputs |
| [mendeleev 1.4.0](fixes/mendeleev.md) | The electronegativity page gives Si 0.0002824 (Allred-Rochow), 0.18099 (Cottrell-Sutton) and 0.032759 (Gordy); the release gives 0.0003084, 0.18915 and 0.035776. | Since 0.7.0 these scales call zeff() without alle=True. Whether that was intended is for the author to say | alle=True in four places brings the published numbers back; or update the page |
| [mxnet 1.9.1](fixes/mxnet.md) | After a fresh install 'import mxnet' fails because numpy no longer has np.bool. | The requirement allows numpy versions that removed it (1.24 and later) | numpy <1.24 in two setup files; the project looks retired, so this may only help users |
| [numexpr 2.14.2](fixes/numexpr.md) | The guide says sum(1)*(-1) raises a RuntimeError that explains the rule; the release raises an internal AttributeError. Beside the page, sum(2.0) of a bare number returned wrong values. | A type check does not know Python 3's int | Use an array on the page; a small code change was tried |
| [prefixmaps 0.2.6](fixes/prefixmaps.md) | The README's first example returns None and not the published address; with the same call 98 of the 1,362 bioregistry.upper prefixes are missing, without a message. | Since 0.2.0 alias rows come before the canonical ones in the data, and Context.combine keeps the first | One line: take canonical rows first; five lines in docs/intro.md |
| [pyproj 3.8.0](fixes/pyproj.md) | The geodesic area of the example polygon with a hole is given as -944373881400.339 m2; the same code now returns a value 10% larger, because the hole is added. | Since 3.0.0 a hole must run the opposite way to the outer ring; deliberate and documented in the docstring | Turn the hole round in the example and say so |
| [pyteomics 5.0.2](fixes/pyteomics.md) | most_probable_isotopic_composition can return a composition that is not the most probable (for C60, one C13). The project has already corrected this on its master branch; no release has it yet. Numbers on the documentation page are out of date. | A misplaced bracket in the released code | Documentation numbers only; the code needs a release, not a report |
| [regex 2026.12.28](fixes/regex.md) | The README says timeout=2 stops a slow replacement function; on Linux it does not, because time spent sleeping or waiting is not counted. | The limit is measured with clock(), which is processor time on Linux | Say so in the README, or use a wall clock in the code (not tried) |
| [sacrebleu 2.6.0](fixes/sacrebleu.md) | The README says a missing reference may be None or ''; since 2.2.0 '' counts as a real, empty reference, and TER in the example is 56.00 and not 45.16. | Deliberate change in 2.2.0; README not updated | Use None in the text and the example |
| [thermo 0.6.1](fixes/thermo.md) | The README's density of toluene vapour is 4.032 kg/m3 and the release gives 3.766, because the simple interface now uses the ideal gas law by default; at high pressure the gap is larger. | The default changed around 0.2.21 and looks deliberate; other numbers follow updated property data | Regenerate the outputs and state the default |

### Docs only: the release is fine, the page needs a small change

| Package | What a reader of the page sees | Cause | Proposed change |
|---|---|---|---|
| [alchemlyb 2.5.0](fixes/alchemlyb.md) | The TI page shows an uncertainty of 0.016362 where the release computes 0.021568 (the release is right, checked by hand error propagation), and the convergence page shows A_c = 0.7085 where the release gives 0.6355. | The TI estimator's error was corrected in 0.3.0 and the page kept the old table; the A_c value matched none of the releases tried | New d_delta_f_ table; A_c 0.6355 |
| [altair 6.4.0](fixes/altair.md) | The page lists the registered data transformers as default, json and csv; the release also has vegafusion and returns the list sorted. | An entry was added in 5.1.0 | Print the present list |
| [anndata 0.14.0](fixes/anndata.md) | In both tabs of the file-format page, 'from anndata import write_elem' raises ImportError, and the Zarr tabs then call visititems, which zarr 3 groups do not have. | The import is a slip in the page; the other call went away with zarr 3 | Import from anndata.io; list members with members() |
| [archspec 0.2.9](fixes/archspec.md) | The page says the package knows 43 microarchitectures; the release knows 82. | Targets were added over the years | 43 becomes 82 |
| [art 6.5](fixes/art.md) | The README shows an older error message for an argument that is not text; the release gives a clearer one. | Message improved in 3.4 | Show the new message |
| [awkward 2.16.0](fixes/awkward.md) | The AwkwardForth page shows the compiled bytecodes as a nested list; the release returns one flat list with a separate bytecodes_offsets. | Layout changed in 2.0.0 | Seven outputs and one sentence updated |
| [biocypher 0.19.0](fixes/biocypher.md) | The docstring guide tells contributors that 'import biocypher as pd' is already done and then uses pd.to_datetime, which biocypher does not have. | The guide was adapted from the pandas guide by replacing the name | Put pandas back in four places |
| [bitmath 2.1.1](fixes/bitmath.md) | The README says parse_string_unsafe("1gb") equals GB(1); the release returns GiB(1), which is 7.4% larger. | A documented breaking change in 2.0.0; the README was not updated | Show parse_string(..., strict=False) and GiB |
| [blosc 1.11.4](fixes/blosc.md) | The tutorial's first two statements fail with a current NumPy, so the page cannot be followed; the outputs also predate Python 3. | NumPy no longer accepts a float count in linspace, nor tostring() | int(1e7), tobytes(), bytes outputs; sizes need measuring again |
| [bokeh 3.10.2](fixes/bokeh.md) | The page calls the Spectral6 palette a list; the release holds the same six colours in a tuple. | Already a tuple in 2.0.0 | Round brackets and the word tuple |
| [Cartopy 0.26.0](fixes/Cartopy.md) | The shapereader tutorial stops with KeyError 'pop_est': the Natural Earth file now downloaded has upper-case attribute names, and the page still uses Python 2 print. | The data set changed, not Cartopy | Upper-case names, print(), list(filter(...)), new lists |
| [contourpy 1.4.0](fixes/contourpy.md) | Three calls on three pages do not give the output shown: lines(0.1) for 0.01, chunk_count as 25 where it is (5, 5), and lines(0.5) with the output of lines(2). | Slips in the pages, the same since 1.0.0 | Correct one argument and two outputs |
| [coola 2.0.0](fixes/coola.md) | The page shows 'pathlib.Path'; on Python 3.13 only, the same call gives 'pathlib._local.Path'. | Python 3.13 reports that module name | Use a class whose module does not depend on the Python version |
| [DendroPy 5.1.3](fixes/DendroPy.md) | The first read() call on the page lacks a comma, so the example is a syntax error as printed. | Typing slip | Add the comma |
| [exchange_calendars 4.13.4](fixes/exchange_calendars.md) | The README's slice of calendar names ends in XBKK; the release ends in XBDA. | A calendar was added in 4.11.1 | XBKK becomes XBDA |
| [fortranformat 2.0.3](fixes/fortranformat.md) | The guide's last example shows [0, 1] while its own text says zeros are returned, and the release returns [0, 1, 0]; a setting from the section above also carries over. | Slip in the page; the code does what the text says | Add config.reset() and correct one output |
| [gala 1.13.0](fixes/gala.md) | Getting started builds the 'latest' Milky Way model but shows the numbers of 'v1'; the Hernquist acceleration shown does not follow from the parameters shown. | The numbers were not regenerated when 'latest' became v2; the Hernquist ones never matched | New numbers in three pages |
| [geomet 1.1.0](fixes/geomet.md) | The README's WKB bytes for 3D shapes use an old type code and lack a point count (geomet itself rejects them), and the SRID is shown as text where it is now an integer. | The release writes the ISO form; README not updated | Present outputs, b prefixes, integer SRID |
| [geopandas 1.2.1](fixes/geopandas.md) | The projections page shows to_epsg() returning 2163; it now returns None. | The PROJ database inside pyproj changed; EPSG:2163 is deprecated | Use a UTM string that gives 32633 with every pyproj tried |
| [h3 4.5.1](fixes/h3.md) | The API comparison page shows grid_ring returning a set; the release returns a list of the same cells. | Changed in 4.0.0b3; cell order changed in 4.3.0 | Lists in place of sets |
| [h5py 3.16.0](fixes/h5py.md) | The quick start creates mytestfile.hdf5 and then reopens mydataset.hdf5, so the lines that follow do not give the output shown. | Slip in the page | Correct the file name |
| [ligo.skymap 2.5.4](fixes/ligo.skymap.md) | The hidden test code behind the constellations page imports ligo.skymap.too, so the page's own test cannot pass; the shown output also lacks the header line. The probabilities shown were not checked. | Typing slip since 0.5.0 | Correct the import, write to a file, add the header |
| [multiprocess 0.70.19](fixes/multiprocess.md) | The README's last example uses xrange, which Python 3 does not have; two printed Condition objects differ by one bracket. | Left over from Python 2 | range; move the bracket |
| [nipype 1.12.0](fixes/nipype.md) | The developer guide reads rlgn.inputs.infile; the input is called in_files, so the line raises AttributeError. | The page has another name than the release | infile becomes in_files |
| [numdifftools 0.11.2](fixes/numdifftools.md) | The README says pip installs everything and then uses nd_algopy, which fails unless algopy is installed. | algopy is in the optional 'tools' extra | Name the extra next to the example |
| [numpy 2.5.5](fixes/numpy.md) | The multithreading page shows numbers from before the stream change of 1.19.0 and omits a fill(); one line on the subclassing page passes self twice (already corrected on main). | A documented change; two slips in the pages | Two numbers, one added line |
| [opensimplex 0.4.5.1](fixes/opensimplex.md) | The README outputs of noise2array, noise3array and noise4array do not come out of any release from 0.4 on; the array functions do agree with the scalar ones. | The page never matched | Present arrays |
| [pandas 3.1.2](fixes/pandas.md) | The contributing guide's example of a documented exception, to_datetime(["712-01-01"]), no longer raises in pandas 3. | The default time resolution changed in 3.0.0 | Add .as_unit("ns"), which raises the published message |
| [pennylane 0.45.1](fixes/pennylane.md) | The NumPy interface page uses argnum, which is now argnums (TypeError); one counts example lacks its shots, and two printed outputs are out of date. | Renamed in 0.45 after a deprecation | argnums, a set_shots line, two outputs |
| [poliastro 0.17.0](fixes/poliastro.md) | The quickstart shows the second Hohmann impulse as +1.42 km/s; the release gives -1.42 km/s, which is right. | The page never matched the code | Correct the sign |
| [pronouncing 0.3.0](fixes/pronouncing.md) | The tutorial's lists of search hits lack a few words the release finds. | The bundled word list was replaced by the cmudict package in 0.2.0 | Three present lists |
| [proxy.py 2.4.10](fixes/proxy.py.md) | The README shows a request without a User-Agent header; the release adds one unless no_ua=True is given. | Deliberate, since 2.4.0 | Pass no_ua=True; correct the POST example |
| [PuLP 4.4.0](fixes/PuLP.md) | The page's Python introduction uses Python 2 prints, and its class listing is not indented, so it cannot be run as printed. | Page not updated since Python 2 | print(), indentation, one output |
| [pydicom 3.0.2](fixes/pydicom.md) | Several pages show sizes of older sample images, and one tutorial warns of a KeyError that is now a warning. | Smaller sample files since 3.0.1; the error was gone by 2.1.0 | New sizes and a new lead-in sentence |
| [pymorphy3 2.0.6](fixes/pymorphy3.md) | Two design notes quote memory sizes of empty objects from an old Python, and one measures {} where it means set(). | Python itself changed; one slip | 40, and set() with 216 |
| [pyopenjtalk-plus 0.4.1.post11](fixes/pyopenjtalk-plus.md) | The README's labels show xx in a slot where the release prints 0 or 1. | The bundled OpenJTalk uses that slot for an exclamation mark since 0.3.4.post7 | Present labels and one line of explanation |
| [pyquaternion 0.9.9](fixes/pyquaternion.md) | The page calls elements() in three examples; elements is a property, so they raise TypeError. | The page never matched | Drop the brackets |
| [pytensor 3.4.1](fixes/pytensor.md) | The custom rewriter taught in graph_rewriting.rst stops with a TypeError about enforce_tracks; two other pages show older text forms. | The argument is passed to every rewriter since 2.33.0 | Add the argument; update the printed forms |
| [python-mecab-ko 1.3.7](fixes/python-mecab-ko.md) | The README shows the word for orthopaedics as one noun; the release splits it in two. This is the least certain entry in the list. | Not known; the example is word for word the one in KoNLPy's documentation | Present list of nouns |
| [pyts 0.14.2](fixes/pyts.md) | The SAXVSM score on the page is 0.76 and the release gives 0.9533; one shape differs by two, and shape is written as a call. | SAXVSM was reworked in 0.11.0 (in its change log); the shape comes from scikit-learn | Two numbers, one pair of brackets |
| [PyVISA-sim 0.7.1](fixes/PyVISA-sim.md) | The front page shows one resource; the default simulator lists 20, that one first. | Resources were added | Show the first ones and '...' |
| [quimb 1.16.0](fixes/quimb.md) | The page's random density matrix for seed 42 has other numbers than the release prints; the promise that a seed repeats holds. | Not known; four older releases do not give the page's numbers either | Present matrix, twice |
| [sciform 0.39.1](fixes/sciform.md) | The README's ndigits=2 is ignored by the release unless a round mode is given. | A documented breaking change in 0.38.0 | Add round_mode="sig_fig" to two calls |
| [scikit-image 0.26.0](fixes/scikit-image.md) | The user guide's rescale numbers and its statistics of the camera image are from older releases. | Smoothing by default since 0.15; new camera image in 0.18 | Four numbers; drop two old plugin lists |
| [scikit-learn 1.10.0](fixes/scikit-learn.md) | The guide says one gradient boosting example scores 0.8965 and it scores 0.9024; 0.812 appears twice where 0.816 is right. | A documented fix in 1.9.0; a typing slip | Three numbers |
| [scikit-posthocs 0.20.0](fixes/scikit-posthocs.md) | The tutorial's Nemenyi-Friedman p-values are older approximations (0.823993, now 0.844289), and two melted calls now need block_id_col. No conclusion at 0.05 changes. | More exact distribution since 0.10.0; stricter check since 0.11.0 | New table; one argument in two calls |
| [scipy 1.18.1](fixes/scipy.md) | Six small stale spots, for example 109 distributions where there are 110, and an ARPACK example that is said to fail and now converges. | Growth and improvement of the library; one missing line in the page | Present outputs |
| [scooby 0.12.1](fixes/scooby.md) | The README shows 'Could not import' where the release says 'Module not found'. | Text changed in 0.5.10 | Two places |
| [scrubadub 2.0.1](fixes/scrubadub.md) | The page says installing the package is all the TextBlob detector needs, but it stops until some NLTK data is downloaded. | The page omits the step; a current NLTK needs punkt_tab | Add one download command |
| [sktime 1.3.0](fixes/sktime.md) | The introduction computes smape with a class that now gives the plain percentage error by default, so the variable's name no longer fits. | Default changed in 0.11.0 (in its change log) | symmetric=True, and a fixed seed |
| [statsmodels 0.15.0](fixes/statsmodels.md) | The page prints dir() of three modules from an old release; five listed names are gone. | Page not updated | Present lists, or shortened ones |
| [tables 3.11.1](fixes/tables.md) | The tutorial still shows text where the release returns bytes, and one f-string lacks two brackets. The file-node page had the same kind of problem and release 3.12.0 has already corrected it. | Partly updated from Python 2 | Tutorial outputs only |
| [tmtools 0.3.0](fixes/tmtools.md) | The user-alignment example passes one alignment and shows the scores of another. | The numbers were copied from the example above | Correct the alignment and one RMSD |
| [torch 2.16.0](fixes/torch.md) | The page says torch.device(0) raises an error when no accelerator is detected; the standard Linux build returns a cuda device on a machine without a GPU. | The code asks what the build supports, not what the machine has | Reword one sentence and one comment |
| [torchrl 0.15.0](fixes/torchrl.md) | The page shows new items going to slots [3, 4]; the release reuses the consumed slots, as the page's next paragraph says. | The page never matched | One output, marked as varying |
| [traits 7.3.0](fixes/traits.md) | The manual's interface example raises KeyError 'first' because it passes name= where first= is meant. | Typing slip, in every version of the page looked at | One word, and print() |
| [uncertainties 3.2.3](fixes/uncertainties.md) | One README line is Python 2 syntax: on Python 3 it prints the wrong thing and raises AttributeError. | Left over from Python 2 | One pair of brackets |
| [vega-datasets 0.9.0](fixes/vega-datasets.md) | The README's lists of data sets lack those added since, and iris columns print in another order. | Data sets added in 0.5.0 and 0.8.0; pandas keeps the file's column order | Present lists |
<!-- findings:end -->

Each name links to a draft fix. In a few cases the project has already corrected all or part of it on its development branch (numpy, pyts,
pyteomics, tables, ibis-substrait); the draft says so.

## Limits

- **The two readers were AI agents** (Claude), not people, and not maintainers of these projects. The second reader worked after the first
  and saw the first's verdict and reasons. The plan asked for a second reader who had not seen them, so this is a review, not an
  independent repeat.
- **Not every marked package was read.** In 44 packages every mark follows from an earlier failed step on the page, and none of those was read. At
  least one confirmed finding (ibis-substrait) came from a failing step of just that kind, so some of the 44 may be real.
- The outputs the tool calls "unclassified" were not read as a group, only a sample of those in unmarked packages.
- 25 false alarms rest on one reader only.
- Of the stated outputs, 27% were not run: network, files that are not shipped, releases without a wheel, time and memory limits. Nothing is
  known about those.
- Not read at all: notebooks, outputs given in comments or running text, figures, docstrings, websites, linked papers. "States no output the
  tool can read" does not mean a package has no examples.
- "Latest release" is as of 27 December 2026, when the list was made. An output is compared under that release *and* that day's dependencies;
  a mismatch alone does not say which of them moved.
- One machine: Linux, no graphics card, mostly Python 3.13. The regex finding is about Linux; Windows was not tested.
- Nobody looked for existing issues or pull requests; those pages could not be reached from here. That has to be done before any fix is offered.
- Fixes were mostly tried statement by statement, not as whole rebuilt pages, and the projects' full test suites were not run. For
  ligo.skymap the published probabilities themselves were not checked, torchrl was decided by reading the code, and python-mecab-ko is uncertain.
- The packed rows leave out the text of matching outputs and cut long ones, so the text comparison itself can be repeated only from the
  uncut results, which are not in this repository. Repeated there, 16,152 of 16,178 grades came out the same; the other 26 had been set by
  a second run or by random numbers, which the text alone cannot show.
