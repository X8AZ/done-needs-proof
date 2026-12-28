"""Call many np functions on ten kinds of Fxp and print one line per result; check_patch.py --more compares the lines."""

import warnings

import numpy as np
from fxpmath import Fxp

warnings.simplefilter("ignore")


def show(r):
    if isinstance(r, Fxp):
        return "Fxp " + repr(r).replace(chr(10), "")
    if isinstance(r, (tuple, list)):
        return type(r).__name__ + "[" + "; ".join(show(i) for i in r) + "]"
    return f"{type(r).__name__} {getattr(r, 'dtype', '')} {r!r}".replace("\n", "")


def mk(k):
    if k == "int":
        return Fxp([0, 3, 0, 2], True, 16, 0)
    if k == "frac":
        return Fxp([1.25, -0.5, 0, 2.5], True, 16, 2)
    if k == "ext":
        return Fxp([1.25, -0.5, 0, 2.5], True, 100, 40)
    if k == "cplx":
        return Fxp([1.25 + 1j, -0.5, 0, 2.5], True, 16, 2)
    if k == "scalar":
        return Fxp(1.5, True, 16, 2)
    if k == "2d":
        return Fxp([[1.25, -0.5], [0, 2.5]], True, 16, 2)
    x = Fxp([1.25, -0.5, 0, 2.5], True, 16, 2)
    if k == "raw":
        x.config.array_op_method = "raw"
    if k == "array":
        x.config.array_output_type = "array"
    if k == "out":
        x.config.array_op_out = Fxp([0, 0, 0, 0.0], True, 32, 4)
    if k == "like":
        x.config.array_op_out_like = Fxp(0, True, 32, 4)
    return x


F = dict(
    where1=np.where,
    where3=lambda x: np.where([True] * len(x), x, 0),
    shape=np.shape,
    size=np.size,
    ndim=np.ndim,
    any=np.any,
    all=np.all,
    argmax=np.argmax,
    argmin=np.argmin,
    nanargmax=np.nanargmax,
    nanargmin=np.nanargmin,
    argsort=np.argsort,
    argpartition=lambda x: np.argpartition(x, 1),
    argwhere=np.argwhere,
    flatnonzero=np.flatnonzero,
    count_nonzero=np.count_nonzero,
    searchsorted=lambda x: np.searchsorted(x, 1),
    digitize=lambda x: np.digitize(x, [0, 1]),
    lexsort=lambda x: np.lexsort((x,)),
    bincount=lambda x: np.bincount(x),
    isnan=np.isnan,
    signbit=np.signbit,
    isfinite=np.isfinite,
    greater=lambda x: np.greater(x, 1),
    eq=lambda x: np.equal(x, x),
    lnot=np.logical_not,
    land=lambda x: np.logical_and(x, x),
    isclose=lambda x: np.isclose(x, x),
    allclose=lambda x: np.allclose(x, x),
    array_equal=lambda x: np.array_equal(x, x),
    isin=lambda x: np.isin(x, [1.25]),
    iscomplexobj=np.iscomplexobj,
    isreal=np.isreal,
    modf=np.modf,
    divmod=lambda x: np.divmod(x, 1),
    frexp=np.frexp,
    unique=np.unique,
    unique_i=lambda x: np.unique(x, return_index=True),
    meshgrid=lambda x: np.meshgrid(x, x),
    histogram=lambda x: np.histogram(x, 2),
    split=lambda x: np.split(x, 2),
    array_split=lambda x: np.array_split(x, 2),
    broadcast_arrays=lambda x: np.broadcast_arrays(x, x),
    mean=np.mean,
    floor=np.floor,
    round=np.round,
    maximum=lambda x: np.maximum(x, 0),
    sign=np.sign,
    abs=np.abs,
    sqrt=lambda x: np.sqrt(np.abs(x)),
    concat=lambda x: np.concatenate([x, x]),
    stack=lambda x: np.stack([x, x]),
    ravel=np.ravel,
    diff=np.diff,
    zeros_like=np.zeros_like,
    median=np.median,
    ptp=np.ptp,
    add_reduce=lambda x: np.add.reduce(x),
    lor_reduce=lambda x: np.logical_or.reduce(x),
    array_repr=np.array_repr,
    array2string=np.array2string,
    array_str=np.array_str,
    result_type=lambda x: np.result_type(x, 1.0),
    can_cast=lambda x: np.can_cast(x, float),
    min_scalar=np.min_scalar_type,
    common=np.common_type,
    copyto=lambda x: np.copyto(np.zeros(4), x),
    may=lambda x: np.may_share_memory(x, x),
    put=lambda x: np.put(np.zeros(4), [0], x),
    nonzero=np.nonzero,
    take=lambda x: np.take(x, [0]),
    apply=lambda x: np.apply_along_axis(sum, 0, x),
    cov=np.cov,
    polyfit=lambda x: np.polyfit(x, x, 1),
    eig=lambda x: np.linalg.eig(x),
    slogdet=lambda x: np.linalg.slogdet(x),
    matrix_rank=lambda x: np.linalg.matrix_rank(x),
    m_any=lambda x: x.any(),
    m_all=lambda x: x.all(),
    m_argmax=lambda x: x.argmax(),
    m_argmin=lambda x: x.argmin(),
    m_argsort=lambda x: x.argsort(),
    m_nonzero=lambda x: x.nonzero(),
    op_gt=lambda x: x > 1,
    x_any_out=lambda x: np.any(x, out=Fxp(0, True, 8, 0)),
    argmax_out=lambda x: np.argmax(x, out=Fxp(0, True, 8, 0)),
    add_c=lambda x: np.add(x, 0.3),
)
KINDS = ["int", "frac", "ext", "cplx", "scalar", "2d", "raw", "array", "out", "like"]


def run(f, x):
    try:
        return show(f(x))
    except Exception as e:
        return f"!{type(e).__name__} {str(e)[:70]}"


if __name__ == "__main__":
    for k in KINDS:
        for n, f in F.items():
            print(f"{k:7}{n:16}{run(f, mk(k))}")
