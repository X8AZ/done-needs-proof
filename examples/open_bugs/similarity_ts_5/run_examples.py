"""Run each script in usage_examples with numpy seed 0: python run_examples.py CLONE OUT.json (one run per version)."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
root=Path(sys.argv[1]).resolve(); out={}
env={**os.environ,'PYTHONPATH':f"{root/'src'}:{root/'usage_examples'}",'MPLBACKEND':'Agg','OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'}
code="import runpy,sys,numpy as np; np.random.seed(0); runpy.run_path(sys.argv[1],run_name='__main__')"
for f in sorted((root/'usage_examples').glob('*.py')):
    with tempfile.TemporaryDirectory() as d:
        p=subprocess.run([sys.executable,'-c',code,str(f)],cwd=d,env=env,capture_output=True,text=True,timeout=900)
        figs=len(list(Path(d).rglob('*.pdf')))
    warns=sorted({l.split('Details:')[-1].strip() for l in p.stderr.splitlines() if 'could not be' in l or 'Error' in l})
    out[f.name]={'exit':p.returncode,'stdout_lines':len(p.stdout.splitlines()),'stdout_sha256':hashlib.sha256(p.stdout.encode()).hexdigest(),'figures':figs,'errors':warns}
    print(f.name,out[f.name],flush=True)
json.dump(out,open(sys.argv[2],'w'),indent=1)
