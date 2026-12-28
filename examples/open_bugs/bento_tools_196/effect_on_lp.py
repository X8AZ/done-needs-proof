"""What the patch changes further down: bento.tl.lp on the project's own sample data, with spans cut to whole numbers
(as before the patch) and with exact spans (as after it). Run it with the PATCHED bento-tools; prints counts.

tl.lp keeps a span column that is already there, so the old behaviour is made by writing that column first.
"""

import warnings

warnings.filterwarnings("ignore")

import numpy as np

import bento

CELL, NUCLEUS = "cell_boundaries", "nucleus_boundaries"
RIPLEY = ["l_max", "l_max_gradient", "l_min_gradient", "l_monotony", "l_half_radius"]
PATTERNS = ["cell_edge", "cytoplasmic", "none", "nuclear", "nuclear_edge"]


def main():
    features, labels = {}, {}
    for run in ("whole", "exact"):
        sdata = bento.ds.sample_data()
        bento.tl.span(sdata, CELL)
        spans = sdata.shapes[CELL][f"{CELL}_span"]
        if run == "whole":
            assert (spans % 1 != 0).any(), "this bento-tools is not patched"
            sdata.shapes[CELL][f"{CELL}_span"] = np.floor(spans)
            print(f"cells: {len(spans)}, exact span {spans.min():.2f} to {spans.max():.2f}")
            print(f"largest part cut off: {(1 - np.floor(spans) / spans).max():.2%} of the span")
        bento.tl.lp(sdata, instance_key=CELL, nucleus_key=NUCLEUS, groupby="feature_name")
        uns = sdata.tables["table"].uns
        key = [CELL, "feature_name"]
        features[run] = uns[f"{CELL}_feature_name_features"].set_index(key).sort_index()
        labels[run] = uns["lp"].set_index(key).sort_index()[PATTERNS]

    a, b = features["whole"], features["exact"]
    assert a.index.equals(b.index) and labels["whole"].index.equals(labels["exact"].index)
    print(f"cell and gene pairs: {len(a)}")
    for name in a.columns:
        if a[name].dtype.kind != "f":
            continue
        differs = ~np.isclose(a[name], b[name], rtol=1e-9, atol=0, equal_nan=True)
        if differs.any() or name in RIPLEY:
            print(f"  {name}: differs in {differs.sum()}, median change {np.nanmedian(abs(a[name] - b[name])):.4g}")
    changed = labels["whole"] != labels["exact"]
    print(f"pairs whose pattern labels change: {changed.any(axis=1).sum()}")
    print("labels that change, by pattern:", ", ".join(f"{p} {changed[p].sum()}" for p in PATTERNS))
    print("pairs carrying each label, before -> after:",
          ", ".join(f"{p} {int(labels['whole'][p].sum())} -> {int(labels['exact'][p].sum())}" for p in PATTERNS))


if __name__ == "__main__":  # tl.lp starts worker processes
    main()
