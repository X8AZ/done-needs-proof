"""Run in a pynlme checkout: PYTHONPATH=src:. python project_data_probe.py. FO/FOCE fits of the test suite's orange and theoph data;
prints the log-likelihood for no TolFun, 1e-8, 1e-6 and 1e-4. Compare the output before and after the patch.
"""
import sys,numpy as np,warnings,json
warnings.simplefilter("ignore")
from tests.validation.cases import orange,theoph
from pynlme import nlmefit
for c in (orange(),theoph()):
  for ap in ("FO","FOCE"):
    for em in ("constant","proportional","combined","exponential"):
      kw={**c.kwargs,"ApproximationType":ap,"ErrorModel":em}; row=[]
      for e in ({},{"TolFun":1e-8},{"TolFun":1e-6},{"TolFun":1e-4}):
        try:
          r=nlmefit(c.X,c.y,c.group,c.V,c.modelfun,c.beta0,**kw,**({"Options":e} if e else {}))
          row.append(repr(float(r[2].logl)) if e else (repr(float(r[2].logl)),r[0].tobytes().hex(),r[1].tobytes().hex(),r[3].tobytes().hex()[:64]))
        except Exception as x: row.append(repr(x)[:80])
      print(ap,em,row)
