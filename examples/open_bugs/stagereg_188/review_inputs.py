"""Inputs tried by the reviewer, a second agent that did not write the patch. All go through the public API.

Lines marked ok/FAIL have one right answer. Lines marked note only record what happens; they do not count as a failure.
"""

import sys

import jax
import jax.numpy as jnp
import numpy as np
import optax
import stagereg
from flax import nnx
from stagereg.core import Batch, NegativeLogLikelihoodLoss, ParameterRole, StageState, TrainingState
from stagereg.jax import GammaHead, GammaVarianceStage, SupervisedStageOptions, create_optimizer, make_supervised_loss

fails = 0


class Zero(nnx.Module):
    def __init__(self, out):
        self.out = out

    def __call__(self, x):
        return jnp.zeros((*x.shape[:-1], self.out))


def b(targets, weight=None, inputs=None):
    t = jnp.asarray(targets, dtype=jnp.float32)
    x = jnp.linspace(-1, 1, int(np.prod(t.shape[:-1]))).reshape(*t.shape[:-1], 1) if inputs is None else inputs
    return Batch(inputs=x, targets=t, sample_weight=weight)


def stage_for(batches, *, epochs=1, val=None, head=None, **kw):
    out = batches[0].targets.shape[-1]
    state = TrainingState(rng_state=jax.random.key(0), lifecycle_state=StageState.MEAN_READY)
    state.register_component("mean_model", Zero(out))
    state.parameter_roles["mean_model"] = ParameterRole.MEAN
    head = head or GammaHead(1, out, rngs=nnx.Rngs(0))
    stage = GammaVarianceStage(
        model=head,
        optimizer=create_optimizer(head, optax.sgd(0.05)),
        source_loader=lambda *, split, epoch: batches if split == "train" else val,
        options=SupervisedStageOptions(epochs=epochs),
        splits=("train",) if val is None else ("train", "validation"),
        **kw,
    )
    stage.prepare(state)
    return stage, state


def scale(batches, **kw):
    return float(stage_for(batches, **kw)[0].model.residual_scale.get_value())


def check(name, got, want, tol=1e-5):
    global fails
    good = bool(np.all(np.abs(np.asarray(got) / np.asarray(want) - 1) < tol))
    fails += not good
    print(f"{'ok  ' if good else 'FAIL'} {name}: got {np.round(got, 5)}, expected {np.round(want, 5)}")


def note(name, f):
    try:
        print(f"note {name}: {f()}")
    except Exception as e:
        print(f"note {name}: {type(e).__name__}: {e}")


rng = np.random.default_rng(7)

# 1. Padded sequences, targets (B, T, 1), weights (B, T, 1): the case the issue is about.
t = rng.normal(size=(5, 8, 1)) * 0.03
m = (np.arange(8)[None, :] < np.array([8, 5, 3, 1, 6])[:, None]).astype(np.float32)[..., None]
check("1 padded sequences (B,T,1)", scale([b(np.where(m > 0, t, 9.0), jnp.asarray(m))]), (t**2)[m > 0].mean())

# 2. The same mask over three outputs, in two batches of different length.
t2 = rng.normal(size=(5, 8, 3))
want = np.concatenate([(t2[:2] ** 2)[m[:2, :, 0] > 0].ravel(), (t2[2:, :6] ** 2)[m[2:, :6, 0] > 0].ravel()]).mean()
bad = np.where(m > 0, t2, 50.0)
check("2 one mask, three outputs, two batches", scale([b(bad[:2], jnp.asarray(m[:2])), b(bad[2:, :6], jnp.asarray(m[2:, :6]))]), want)

# 3. A whole batch of padding beside a real one.
check("3 one batch entirely padding", scale([b([[2.0], [2.0]], jnp.ones(2)), b([[90.0], [90.0]], jnp.zeros(2))]), 4.0)

# 4. Weight 3 is the same as repeating the row three times.
check("4 weight 3 equals three copies", scale([b([[1.0], [5.0]], jnp.array([3.0, 1.0]))]), scale([b([[1.0], [1.0], [1.0], [5.0]])]))

# 5. Weights far from 1: 1e-20 and 1e20.
for f in (1e-20, 1e20):
    check(f"5 weights times {f:g}", scale([b([[1.0], [3.0]], jnp.array([3.0, 1.0]) * f)]), 3.0)

# 6. NumPy weights, small integer types.
check("6 int8 NumPy weights, 300 rows of weight 100", scale([b(np.r_[np.ones(300), 7.0][:, None], np.r_[np.full(300, 100), 0].astype(np.int8))]), 1.0)

# 7. Only the training split sets the scale; validation weights, even all zero, do not matter.
check("7 all-zero validation weights", scale([b([[2.0], [2.0]], jnp.ones(2))], val=[b([[9.0]], jnp.zeros(1))]), 4.0)

# 8. 20 million equal weights: the float32 sum of the weights must not drift.
big = jnp.full((20_000_000, 1), 0.5)
check("8 20 million rows of weight 1", scale([b(big, jnp.ones(20_000_000), inputs=jnp.zeros((20_000_000, 1)))]), 0.25)
del big


# 9. After training: with a summed loss, a padded batch and the same batch without padding must give the same variance.
def trained(batches):
    loss = make_supervised_loss(NegativeLogLikelihoodLoss(target_transform=lambda y: y + 1e-6), reduction=jnp.sum)
    stage, state = stage_for(batches, epochs=100, loss=loss)
    stage.train(state)
    return np.asarray(stage.model(jnp.array([[-1.0], [0.0], [1.0]])).mean())[:, 0]


x = jnp.linspace(-1, 1, 6)[:, None]
y = np.array([0.02, -0.03, 0.05, 0.01, -0.04, 0.03])[:, None]
real = b(y, inputs=x)
pad = b(np.r_[y, [[30.0], [30.0]]], jnp.r_[jnp.ones(6), jnp.zeros(2)], inputs=jnp.r_[x, jnp.zeros((2, 1))])
check("9 variance after 100 epochs, padded or not", trained([pad]), trained([real]), 1e-3)

# 10 on: no single right answer, or not the patch's job.
note("10 all-zero weights, head without residual scale", lambda: stage_for([b([[1.0]], jnp.zeros(1))], head=GammaHead(1, 1, residual_scaling=False, rngs=nnx.Rngs(0))) and "prepared")
note("11 all-zero training weights", lambda: scale([b([[1.0]], jnp.zeros(1))]))
note("12 weights 1 and -1", lambda: scale([b([[1.0], [2.0]], jnp.array([1.0, -1.0]))]))
note("13 weights 2 and -1", lambda: scale([b([[1.0], [1.2]], jnp.array([2.0, -1.0]))]))


# 14. A custom loss that averages over the outputs first, so weights (B, T) fit it but not the targets (B, T, 3).
def per_step(model, inputs, targets, sample_weight, key, training):
    return jnp.mean(-model(inputs).log_prob(targets + 1e-6).mean(axis=-1) * sample_weight)


def custom():
    stage, state = stage_for([b(t2, jnp.asarray(m[..., 0]))], loss=per_step)
    stage.train(state)
    return f"trained, scale {float(stage.model.residual_scale.get_value()):.4f}"


note("14 own loss, weights (B,T), targets (B,T,3)", custom)
print("stagereg from", stagereg.__file__)
sys.exit(1 if fails else 0)
