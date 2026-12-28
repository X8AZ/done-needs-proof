# pennylane 0.45.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The NumPy interface page uses argnum, which is now argnums (TypeError); one counts example lacks its shots, and two printed outputs are out of date.

## Where it comes from

this package: argnum was renamed to argnums, deprecated in v0.44 and removed in v0.45 according to its own deprecations page

## Proposed change

````text
doc/introduction/interfaces/numpy.rst
-specify which arguments are trainable via the ``argnum`` keyword.
+specify which arguments are trainable via the ``argnums`` keyword.
->>> minimize(cost, params, method='BFGS', jac=qp.grad(cost, argnum=0))
+>>> minimize(cost, params, method='BFGS', jac=qp.grad(cost, argnums=0))
doc/introduction/measurements.rst (last counts example)
+    @qp.set_shots(shots=1000)
     @qp.qnode(dev)
doc/introduction/interfaces.rst (hessian): one bracket level less, array([[-0.9316158 , ...], ..., [...]])
doc/introduction/compiling_circuits.rst
-[[Z(1), X(0) @ X(1)], [Y(0)]]
+[[Y(0), X(0) @ X(1)], [Z(1)]]
-[[0.97, 4.21], [1.43]]
+[[1.43, 4.21], [0.97]]
````

## How it was checked

The examples were run with pennylane 0.45.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pennylane in `rerun/full/checked.jsonl`.
