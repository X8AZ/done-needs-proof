"""First score of each planted set, by the detector as it was in the commit made before that set was looked at.
Run: python3 vault/results/rescore.py   (needs the git history of the branch claude/locked-memory). Rewrites blind_scores.json."""
import json
import pathlib
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
W = pathlib.Path(tempfile.mkdtemp())
code = """import sys,json,gzip
sys.path.insert(0,sys.argv[1])
from vault.redact import Cleaner
import importlib.util
src=open(sys.argv[2]).read().replace('from vault.memory import Memory, ssh_keygen','').replace('from vault.sessions import PIECE, Vault, lines_of','PIECE=0')
ns={'__name__':'m'}; exec(compile(src,'measure','exec'),ns)
print(json.dumps(ns['secrets']([sys.argv[3]],True)[sys.argv[3]]))"""
out = {}
for q,c,w in (('a','f4fd5a0','claude-sonnet-5-6'),('b','28eecec','claude-fable-5-2'),('c','c396608','claude-opus-5-6'),('d','aec2657','claude-opus-5-6'),('e','03d9b88','claude-fable-5-2')):
    d=W/'old'/c/'vault'; d.mkdir(parents=True,exist_ok=True); (d/'__init__.py').write_text('')
    (d/'redact.py').write_text(subprocess.run(['git','show',f'{c}:vault/redact.py'],cwd=R,capture_output=True,text=True,check=True).stdout)
    r=subprocess.run([sys.executable,'-I','-c',code,str(d.parent),str(R/'vault/measure.py'),str(R/f'vault/results/planted_{q}.json.gz')],capture_output=True,text=True,check=True)
    out[q]={'written by':w,'detector as in commit':c,**json.loads(r.stdout)}
    print(q,{k:v for k,v in out[q].items() if k not in('missed','wrongly removed')})
json.dump(out,open(R/'vault/results/blind_scores.json','w'),indent=1)
