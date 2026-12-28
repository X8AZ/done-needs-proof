# thermo 0.6.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

The README's density of toluene vapour is 4.032 kg/m3 and the release gives 3.766, because the simple interface now uses the ideal gas law by default; at high pressure the gap is larger.

## Where it comes from

this package for the gas density (row #45): the 0.2.20 and 0.2.21 source archives default to EOS; the 0.2.21 wheel and the later releases read (0.2.22, 0.3.0, 0.4.2, 0.6.1, and the default branch) list IDEAL first in VolumeGas.ranked_methods_P. The constants come from the dependency chemicals: old in 1.1.1 and 1.1.2, new in 1.1.5

## Proposed change

````text
Documentation (safe either way): regenerate the README outputs, tol.rhog, tol.Cpg, tol.kg, tol.mug -> (3.76607, 1126.47, 0.00935604, 6.97268e-06), say in the README and in the VolumeGas docstring that the default gas volume is the ideal gas law and that c.VolumeGas.method_P = 'EOS' gives Peng-Robinson, and correct the rhog docstring.
Only if the maintainer wants Peng-Robinson back as the default: do NOT just move IDEAL to the end of ranked_methods_P. That gives no density at all (None) for hydrogen, helium and neon gas, and fails 2 of the project's tests, one of them a regression test (test_chemical_issue96). thermo/volume.py would need both the reordering and, in VolumeGas.calculate_P:
-            Vm = PR(T=T, P=P, Tc=self.Tc, Pc=self.Pc, omega=self.omega).V_g
+            eos = PR(T=T, P=P, Tc=self.Tc, Pc=self.Pc, omega=self.omega)
+            if hasattr(eos, 'V_g'):
+                Vm = eos.V_g
+            else:
+                Vm = eos.V_l if T >= self.Tc else ideal_gas(T, P)
(tried as a patch at run time: toluene 4.03256, methane 77.13, hydrogen 7.81, helium 15.69; of 62 tests in four test files only the one that pins the ideal value fails)
````

## How it was checked

The examples were run with thermo 0.6.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for thermo in `rerun/full/checked.jsonl`.
