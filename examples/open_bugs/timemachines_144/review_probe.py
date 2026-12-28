"""The reviewer's extra inputs. Run it with PYTHONPATH set to a patched or
unpatched src folder. Needs numpy; uses pandas if installed."""
import random,warnings,pickle,datetime
from decimal import Decimal; from fractions import Fraction
import numpy as np
try: import pandas as pd
except ImportError: pd=None
from timemachines import wald,mahalanobis,laplace,zbank
warnings.simplefilter("always")
r=random.Random(9); base=[r.gauss(100,10) for _ in range(40)]
def run(v,mk=lambda:wald(k=2)):
    f,s,p=mk(),None,[]
    for y in v: d,s=f(y,s); p.append(s["pvalue"])
    return p,s
warnings.simplefilter("ignore"); sg={"nan16":np.float16("nan"),"bool":True,"np.bool_":np.bool_(True),"Decimal":Decimal("101"),"DecNaN":Decimal("nan"),"DecsNaN":Decimal("snan"),
"Fraction":Fraction(201,2),"bigFraction":Fraction(10**400),"int10**400":10**400,"complex64":np.complex64(100+5j),"complex128":np.complex128(100+5j),"1-elem array":np.array([100.]),"0-d":np.array(100.),
"longdouble 1e4000":np.longdouble("1e4000"),"timedelta64[s]":np.timedelta64(100,"s"),"timedelta NaT":np.timedelta64("NaT"),"datetime64":np.datetime64("2026-01-01"),
"uint64 max":np.uint64(2**64-1),"f32 max":np.finfo(np.float32).max,"f32 subnormal":np.float32(1e-45),"masked":np.ma.masked,"date":datetime.date(2026,1,1),"int8 -128":np.int8(-128)}
sg["timedelta64 generic"]=np.timedelta64(100)
if pd: sg.update({"pd.NA":pd.NA,"NaT":pd.NaT,"Timedelta":pd.Timedelta(1,"s"),"Timestamp":pd.Timestamp("2026-01-01")})
for n,y in sg.items():
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try: p,s=run(base+[y]); o=f"skip={s['skipped']} p={p[-1]}"
        except Exception as e: o=f"RAISES {type(e).__name__}: {e}"[:90]
    print(f"{n:20}",o,{x.category.__name__ for x in w} or "")
L=[r.gauss(100,10) for _ in range(150)]; L[60]=float("nan"); L[120]=300.
f32=np.array(L,dtype=np.float32); py=[float(x) for x in f32]
for n,mk in {"shrink":lambda:mahalanobis(laplace(2),k=2,scatter="shrink"),"zbank":lambda:mahalanobis(zbank(k=3),k=len(zbank(k=3)(0.0,None)[1]["z"])),"k=1":lambda:wald(k=1),"k=4":lambda:wald(k=4)}.items():
    a,s=run(f32,mk);b,t=run(py,mk); print("head",n,"same",a==b,"skipped",s["skipped"],t["skipped"])
mix=[(np.float32,float,np.float64)[i%3](v) for i,v in enumerate(f32)]
print("mixed types same",run(mix)[0]==run(py)[0])
_,s=run(f32); print("pickle/no numpy left in state", b"numpy" not in pickle.dumps(s))
if pd: print("pandas f32 series same",run(pd.Series(f32))[0]==run(py)[0]); q=pd.Series([1,2,None,4]*20,dtype="Int64"); p,s=run(q); print("Int64 w/ NA skipped",s["skipped"])
