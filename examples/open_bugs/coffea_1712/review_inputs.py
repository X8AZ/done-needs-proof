"""coffea issue 1712: 15 more cases, written by the reviewing agent. Run: python review_inputs.py (exit 1 without the patch)."""
import os, random, sys, tempfile, types, warnings, importlib, json
import awkward as ak, dask, numpy as np, uproot
from unittest import mock
warnings.simplefilter("ignore")
from coffea.dataset_tools import DataGroupSpec, preprocess, apply_to_fileset, max_chunks, slice_chunks
from coffea.dataset_tools.preprocess import preprocess_legacy
from coffea.dataset_tools.filespec import ROOTFileSpec
from coffea.processor.executor import FileMeta
pp = importlib.import_module("coffea.dataset_tools.preprocess")
bad = 0
def show(name, ok, detail=""):
    global bad; bad += not ok
    print("ok   " if ok else "WRONG", name, detail)
def good(steps, n):
    e = 0
    for a, b in steps:
        if a != e or b <= a: return False
        e = b
    return e == n
def rec(f="f", o="Events", steps=None, uuid=None):
    return ak.Array([{"file": f, "object_path": o, "steps": steps, "num_entries": None, "uuid": uuid}])
def fake_root(n, s, **k):
    class F(dict): file = types.SimpleNamespace(uuid="u")
    with mock.patch.object(uproot, "open", lambda *a, **k: F(Events=types.SimpleNamespace(num_entries=n))):
        return pp.get_steps(rec(), step_size=s, **k)[0].steps.to_list()
def fake_pq(n, s):
    with mock.patch.object(ak, "metadata_from_parquet", lambda *a, **k: {"num_rows": n, "uuid": "u", "col_counts": [n]}):
        return pp.get_parquet_form_uuid_steps(rec(), step_size=s)[0].steps.to_list()
def chunks(n, s):
    m = FileMeta("d", "f", "Events", {"numentries": n, "uuid": b"u"})
    return [[w.entrystart, w.entrystop] for w in m.chunks(s, False)]
def old(n, s):
    import math
    k = max(round(n / s), 1); a = math.ceil(n / k)
    return [[i*a, min((i+1)*a, n)] for i in range(k)]
def t(name, f):
    try: r = f()
    except Exception as e: r = (False, f"{type(e).__name__}: {str(e)[:160]}")
    show(name, *r)
rng = random.Random(1712)
def x1():
    pairs = [(n, s) for n in range(41, 121, 3) for s in (1,2,3,4,5,6,7,8,9,11,13,n-1,n,n+1,10*n)]
    f = [p for p in pairs if fake_root(*p) != chunks(*p) or fake_pq(*p) != chunks(*p) or not good(fake_root(*p), p[0])]
    return not f, f"{len(pairs)} pairs vs FileMeta.chunks, differ: {len(f)} {f[:4]}"
t("1 same as the processor's own chunking", x1)
def x2():
    pairs = [(rng.randrange(1, 10**12), None) for _ in range(150)]
    pairs = [(n, rng.randrange(max(1, n // 900), n + 2)) for n, _ in pairs]
    f = [p for p in pairs if not good(fake_root(*p), p[0]) or not good(fake_pq(*p), p[0])]
    return not f, f"{len(pairs)} random sizes up to 1e12, bad: {len(f)} {f[:3]}"
t("2 huge files", x2)
def x3():
    pairs = [(rng.randrange(1, 500), rng.randrange(1, 60)) for _ in range(300)]
    f = [p for p in pairs if fake_root(*p) != [q for q in old(*p) if q[0] < p[0]]]
    return not f, f"300 random pairs, kept steps differ from old valid ones: {len(f)}"
t("3 kept steps are the old valid ones", x3)
t("4 float step 2.5, 21 entries", lambda: (good(r := fake_root(21, 2.5), 21), r))
t("5 numpy int step, 13 entries", lambda: (good(r := fake_root(13, np.int32(2)), 13) and good(fake_pq(13, np.int64(2)), 13), r))
t("6 step_size None", lambda: (fake_root(13, None) == [[0,13]] == fake_pq(13, None), ""))
def neg():
    try: z = fake_root(13, 0)
    except ZeroDivisionError: z = "ZeroDivisionError"
    return z == "ZeroDivisionError" and fake_root(13, -2) == [[0, 13]] == old(13, -2), f"0: {z}; -2: {fake_root(13,-2)} (old formula the same)"
t("7 step 0 and negative as before", neg)
def x15():
    r, e = 0, []
    for n in range(1, 41):
        for s in range(1, n + 2):
            st = fake_root(n, s)
            if good(st, n): continue
            try: ROOTFileSpec(object_path="Events", steps=st); e.append((n, s, st[-1]))
            except ValueError: r += 1
    return not r and not e, f"bad lists rejected by ROOTFileSpec: {r}; accepted: {e}"
t("15 bad lists that validation lets through, 860 pairs", x15)
with tempfile.TemporaryDirectory() as td:
    def w(n, tag=""):
        p = os.path.join(td, f"{n}{tag}.root")
        with uproot.recreate(p) as f: f.mktree("Events", {"x": np.int64}).extend({"x": np.arange(n)})
        return p
    p13, p40, p1, p0 = w(13), w(40), w(1), os.path.join(td, "0.root")
    with uproot.recreate(p0) as f: f.mktree("Events", {"x": np.int64})
    def snip():
        r = dask.compute(pp.get_steps(rec(p13), step_size=2, align_clusters=False, mode="graphed"))[0]
        s = r[0]["steps"].to_list(); ROOTFileSpec(object_path="Events", steps=s); return good(s, 13), s
    t("8 the issue's snippet", snip)
    def legacy(mode):
        out, _ = preprocess_legacy({"d": {"files": {p13: "Events", p40: "Events", p1: "Events", p0: "Events"}}}, step_size=2, scheduler=None if mode == "graphed" else "sync", files_per_batch=3, save_form=True, mode=mode)
        s = {os.path.basename(k): v["steps"] for k, v in out["d"]["files"].items()}
        return good(s["13.root"], 13) and good(s["40.root"], 40) and s["1.root"] == [[0,1]] and s["0.root"] == [[0,0]], str(s)[:150]
    t("9 preprocess_legacy, 4 files, dask", lambda: legacy("dask"))
    t("10 preprocess_legacy, 4 files, graphed", lambda: legacy("graphed"))
    def e2e():
        out, _ = preprocess(DataGroupSpec({"d": {"files": {p13: "Events", p40: "Events"}}}), step_size=2, scheduler="sync")
        from coffea.nanoevents import BaseSchema
        res = apply_to_fileset(lambda ev: (ak.num(ev.x, axis=0), ak.sum(ev.x)), out, schemaclass=BaseSchema)
        v = dask.compute(res, scheduler="sync")[0]["d"]
        return tuple(map(int, v)) == (53, 78 + 780), v
    t("11 end to end, entries counted once", e2e)
    def e2e3():
        out, _ = preprocess(DataGroupSpec({"d": {"files": {p40: "Events"}}}), step_size=3, scheduler="sync")
        sp = next(iter(out["d"].files.values())); 
        last = next(iter(slice_chunks(out, slice(-1, None))["d"].files.values())).steps
        return sp.num_selected_entries == 40 and last == [[36, 40]], f"selected {sp.num_selected_entries}, last chunk {last}"
    t("12 selected entries and last chunk, 40 at 3", e2e3)
    def realign():
        r = pp.get_steps(rec(p13), step_size=2, align_clusters=True)[0].steps.to_list()
        return good(r, 13), r
    t("13 align_clusters path untouched", realign)
    def saved():
        u = str(uproot.open(p13).file.uuid)
        r = pp.get_steps(rec(p13, steps=old(13, 2), uuid=u), step_size=2)[0].steps.to_list()
        r2 = pp.get_steps(rec(p13, steps=old(13, 2), uuid=u), step_size=2, recalculate_steps=True)[0].steps.to_list()
        return r[-1] == [15, 13] and good(r2, 13), f"kept {r[-1]}; recalculated {r2[-1]}"
    t("14 saved bad steps kept unless recalculated", saved)
sys.exit(bool(bad))
