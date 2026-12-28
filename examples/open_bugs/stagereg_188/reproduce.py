"""GroupiSP/stagereg issue 188: the residual scale of GammaVarianceStage ignores sample_weight.

The report's case (one real row, one padded row of weight 0), then the same rows through the public API. The expected
scale is the squared residual of the real row alone, 1.0. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import jax
import jax.numpy as jnp
import optax
import stagereg
from flax import nnx
from stagereg.core import Batch, ParameterRole, StageState, TrainingState
from stagereg.jax import GammaHead, GammaVarianceStage, SupervisedStageOptions, create_optimizer
from stagereg.jax.supervised_staged import _mean_squared_residual, materialize_residual_loader


class Zero(nnx.Module):
    def __call__(self, x):
        return jnp.zeros_like(x)


def prepared_head(batch):
    """Return a Gamma head after GammaVarianceStage.prepare; the mean model predicts zero."""
    state = TrainingState(rng_state=jax.random.key(0), lifecycle_state=StageState.MEAN_READY)
    state.register_component("mean_model", Zero())
    state.parameter_roles["mean_model"] = ParameterRole.MEAN
    head = GammaHead(1, 1, rngs=nnx.Rngs(0))
    GammaVarianceStage(
        model=head,
        optimizer=create_optimizer(head, optax.sgd(0.1)),
        source_loader=lambda *, split, epoch: [batch],
        options=SupervisedStageOptions(epochs=1),
        splits=("train",),
    ).prepare(state)
    return head


targets = jnp.array([[1.0], [10.0]])
padded = Batch(inputs=targets, targets=targets, sample_weight=jnp.array([1.0, 0.0]))
real_only = Batch(inputs=targets[:1], targets=targets[:1])

loader = materialize_residual_loader(Zero(), lambda *, split, epoch: [padded], splits=("train",))
report = _mean_squared_residual(loader)
head, reference = prepared_head(padded), prepared_head(real_only)
scale = float(head.residual_scale.get_value())
ratio = float((head(targets[:1]).mean() / reference(targets[:1]).mean())[0, 0])

ok = True
for name, value in {
    "report's call": report,
    "scale set by GammaVarianceStage.prepare": scale,
    "head's starting variance, padded / not padded": ratio,
}.items():
    good = abs(value - 1.0) < 1e-6
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {value:.4f}, expected 1.0000")

print("stagereg from", stagereg.__file__)
sys.exit(0 if ok else 1)
