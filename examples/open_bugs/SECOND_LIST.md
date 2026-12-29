# The second list: 51 more fixes

Worked on 28 and 29 December 2026 from `candidates_2.jsonl` (82 bugs, mostly in smaller projects). An AI wrote every
patch and a second agent of the same model tried to break it. No programmer has reviewed them.

| | Bugs |
|---|---|
| On the list | 82 |
| Not started, because the goal of 50 was reached | 23 |
| Worked on | 59 |
| Dropped by the fixing agent | 5 |
| Rejected by the second agent | 3 |
| Kept | 51 |

All 51 are marked "corrected": the second agent put something right in the folder (the note, the evidence or the patch).
Each folder's `result.json` says what.

**Dropped:** mpqp #258, graphqomb #250 and spatialdata #1232 (the fix breaks an existing test, so the maintainers must
decide), archimedes #167 (the project takes no pull requests), gwrefpy #148 (does not happen on the default branch).
**Rejected:** PySeismoSoil #102, pkynetics #123 and time-stream #177: somebody had already sent a fix.

**Sent:** five, on 28 December 2026, by the owner of this repository. On 29 December all five were open and none had a
review. Whether a maintainer accepts them is the score that counts, and it is not known yet.

| Project and issue | What was wrong | Sent |
|---|---|---|
| [microprediction/allocation #101](allocation_101/) | `StreamingRiskParity` gives a name another name's risk budget | no |
| [MannLabs/alpharaw #139](alpharaw_139/) | `filter_hills` removes the wrong hills | no |
| [ifsm/apollon #31](apollon_31/) | `bandpass_filter` filters along the wrong axis and blows up at low cut-offs | no |
| [YeoLab/bento-tools #196](bento_tools_196/) | `tl.span` cuts diameters down to whole numbers | no |
| [reneshbedre/bioinfokit #74](bioinfokit_74/) | the paired t-test counts incomplete pairs | [#75](https://github.com/reneshbedre/bioinfokit/pull/75), open |
| [neuromechanist/biosigio #175](biosigio_175/) | a channel labelled `BDF Annotations` gives a BDF file that cannot be opened | no |
| [bnelair/brainmaze-eeg #33](brainmaze_eeg_33/) | `channel_data_rate_thresholding` drops a channel exactly at the threshold and changes its input | no |
| [carla-recourse/CARLA #208](carla_208/) | `sample_true_m2` cannot be used as a `sampler_handle` | no |
| [campagnola/coorx #64](coorx_64/) | `CompositeTransform.dims` reports its endpoints in the wrong order | no |
| [nanograv/discovery #268](discovery_268/) | `hd_orfa` is NaN for coincident pulsars, and one pair's value depends on the others | no |
| [easyscience/dynamics-lib #359](dynamics_lib_359/) | `evaluate` ignores the units of a component's parameters | no |
| [Edelweiss-Numerics/EdelweissFE #321](edelweissfe_321/) | von Mises in plane stress never yields | no |
| [FireDynamics/fdsvismap #73](fdsvismap_73/) | the two visibility answers disagree | no |
| [FireDynamics/fdsvismap #80](fdsvismap_80/) | a sign on a wall face is invisible from everywhere | no |
| [francof2a/fxpmath #113](fxpmath_113/) | `np.where`, `np.any`, `np.argmax` and others fail or return an `Fxp` | no |
| [jejjohnson/geophysix #64](geophysix_64/) | `initial_azimuth` has a NaN gradient where its two points coincide | no |
| [Washington-University/gradunwarp #28](gradunwarp_28/) | the default intensity correction mixes up the x and y derivatives | [#31](https://github.com/Washington-University/gradunwarp/pull/31), open |
| [saeyslab/harpy #302](harpy_302/) | `bin_counts` fails on labels with at most 255 instances | no |
| [zincware/IPSuite #476](ipsuite_476/) | the SVCR barostat adds the kinetic pressure twice | no |
| [jorenham/Lmo #406](lmo_406/) | `GMMResult.j_test` reports the wrong tail, and AIC picks the wrong model | [#407](https://github.com/jorenham/Lmo/pull/407), open |
| [astronomy-commons/lsdb-rubin #103](lsdb_rubin_103/) | a tract or patch across RA=0 returns the wrong side of the sky | no |
| [ryan112358/mbi #250](mbi_250/) | AIM can spend more privacy budget than it was given | no |
| [jgreathouse9/mlsynth #693](mlsynth_693/) | `GEOX` given a plain dict fails with an unrelated `AttributeError` | no |
| [openghg/openghg_inversions #856](openghg_inversions_856/) | registering the same coordinates twice fails when a value is missing | no |
| [microprediction/precise #92](precise_92/) | `OASCovariance` takes 5 observations for 100 | no |
| [danieljfarrell/pvtrace #63](pvtrace_63/) | `Distribution` ignores the spacing of `x`, so sampling is wrong on uneven grids | no |
| [IFCA-Advanced-Computing/pycanon #139](pycanon_139/) | wrong privacy levels when the table's row index is not 0, 1, 2, ... | [#146](https://github.com/IFCA-Advanced-Computing/pycanon/pull/146), open |
| [quants-net/PyFENG #237](pyfeng_237/) | `BsmDisp.theta` has the wrong sign and size | [#238](https://github.com/quants-net/PyFENG/pull/238), open |
| [quantum-programming/pygridsynth #33](pygridsynth_33/) | an X before the first T gives a wrong normal form, and wrong one-qubit circuits | no |
| [aatmdelissen/pyMOTO #34](pymoto_34/) | slicing a `DyadicMatrix` with `np.ix_`, and slicing an empty one | no |
| [willov/pynlme #7](pynlme_7/) | FO/FOCE accept any `OptimFun` and ignore `TolFun` | no |
| [qclib/qclib #221](qclib_221/) | `LdMcSpecialUnitary` with no control qubits | no |
| [qiskit-community/qiskit-algorithms #286](qiskit_algorithms_286/) | `UMDA` reports fewer objective evaluations than it makes | no |
| [qiskit-community/qiskit-ionq #293](qiskit_ionq_293/) | transpiling `U` to native gates drops the global phase | no |
| [Raunakg2005/qscope #27](qscope_27/) | `StochasticNoiseSampler` on more than one qubit | no |
| [microprediction/randomcov #31](randomcov_31/) | Matern `kernel_corr` returns NaN for tiny positive length scales | no |
| [rappdw/redblackgraph #74](redblackgraph_74/) | `transitive_closure_squaring` returns a result for a graph with a cycle | no |
| [FZJ-IEK3-VSA/RESKit #406](reskit_406/) | weather sources stop at the ±180° meridian | no |
| [rtc-tools/rtc-tools #1958](rtc_tools_1958/) | a variable named `p q` or `p+q` makes the exported LP file wrong | no |
| [Thakar-Lab/scBONITA #50](scbonita_50/) | genes without regulators do not keep their value in the simulation | no |
| [alejandrofdez-us/similarity-ts #5](similarity_ts_5/) | `kl_divergence` returns nan for finite data with duplicate samples | no |
| [oliverrdz/softpotato #129](softpotato_129/) | `simulate_sweep` refuses a NumPy array of `values` | no |
| [scverse/spatialdata #1227](spatialdata_1227/) | exclusive joins crash in `match_sdata_to_table` and `filter_by_table_query` | no |
| [GroupiSP/stagereg #188](stagereg_188/) | the residual scale of `GammaVarianceStage` ignores `sample_weight` | no |
| [oscarhiggott/stimbposd #14](stimbposd_14/) | the decoder keeps the wrong observables when two errors flip the same detectors | no |
| [microprediction/timemachines #144](timemachines_144/) | `wald` skips every float32 or integer numpy value | no |
| [SCIInstitute/UncertainSCI #127](uncertainsci_127/) | `LinAlgError` when a PCE is built from fewer samples than basis functions | no |
| [BoothGroup/Vayesta #225](vayesta_225/) | kernel_moms ignores alpha | no |
| [BoothGroup/Vayesta #226](vayesta_226/) | compress_low_rank changes the matrix it should compress | no |
| [musevlt/zap #19](zap_19/) | on part of an AO cube, the notch filter mask lands on the wrong slices | no |
| [zincware/ZnH5MD #195](znh5md_195/) | with `store="time"`, `step` and `time` miss the last batch | no |
