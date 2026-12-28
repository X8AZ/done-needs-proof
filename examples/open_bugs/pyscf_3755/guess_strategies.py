"""Which starting guesses find the lowest states? Needs an UNPATCHED PySCF; output in guess_strategies.txt (about 9 minutes).

11 molecules, 6-31G, HF and B3LYP, singlet and triplet, 1, 2, 3 and 5 states. "wrong" = an energy more than 1e-4 Hartree
from the full matrix. "now" = today's number of guesses, n; the other names say how many are used instead. Guesses are
put in order of the gap. The solver multiplies with the stored full matrices, to save time.
"""
import sys, itertools, numpy as np
from pyscf import gto, tdscf, lib
from pyscf.tdscf import rhf as R
G={
'formamide':'C -0.158 0.388 0; O -1.198 -0.247 0; N 1.076 -0.170 0; H -0.150 1.486 0; H 1.180 -1.170 0; H 1.900 0.400 0',
'water':'O 0 0 0; H 0 -0.757 0.587; H 0 0.757 0.587',
'formaldehyde':'C 0 0 0; O 0 0 1.21; H 0 0.94 -0.54; H 0 -0.94 -0.54',
'ethylene':'C 0 0 0.667; C 0 0 -0.667; H 0 0.923 1.238; H 0 -0.923 1.238; H 0 0.923 -1.238; H 0 -0.923 -1.238',
'n2':'N 0 0 0; N 0 0 1.10','co':'C 0 0 0; O 0 0 1.13','hf':'H 0 0 0; F 0 0 0.92',
'co2':'C 0 0 0; O 0 0 1.16; O 0 0 -1.16',
'hcn':'H 0 0 -1.06; C 0 0 0; N 0 0 1.15',
'formicacid':'C 0 0.42 0; O -1.03 -0.44 0; O 1.16 0.11 0; H -0.38 1.45 0; H -0.65 -1.33 0',
'h2o2':'O 0 0.73 -0.05; O 0 -0.73 -0.05; H 0.8 0.9 0.4; H -0.8 -0.9 0.4',
}
strat={'now':lambda n:n,'4n':lambda n:4*n,'2n':lambda n:2*n,'n+3':lambda n:n+3,'n+5':lambda n:n+5,'min(4n,n+5)':lambda n:min(4*n,n+5),'min(4n,n+8)':lambda n:min(4*n,n+8)}
orig=R.TDA.get_init_guess
cur=[None]; cnt=[0]
def gg(self,mf,nstates=None,wfnsym=None,return_symmetry=False):
    n=nstates or self.nstates
    x0,s=orig(self,mf,strat[cur[0]](n),wfnsym,True)
    # energy order, so that the solver's cut to space_inc keeps the lowest
    e=(mf.mo_energy[mf.mo_occ==0]-mf.mo_energy[mf.mo_occ==2][:,None]).ravel()
    o=np.argsort(e[x0.argmax(1)],kind='stable')
    x0=x0[o]; s=None if s is None else s[o]
    return (x0,s) if return_symmetry else x0
R.TDA.get_init_guess=gg

def dense(td,A,B,tdhf):
    h0=np.diag(0*A)
    e=(td._scf.mo_energy[td._scf.mo_occ==0]-td._scf.mo_energy[td._scf.mo_occ==2][:,None]).ravel()
    n=e.size
    def v(z):
        z=np.asarray(z).reshape(-1,n*(2 if tdhf else 1)); cnt[0]+=len(z)
        if not tdhf: return z@A
        x,y=z[:,:n],z[:,n:]
        return np.hstack([x@A+y@B,-(x@B+y@A)])
    h=np.hstack([e,-e]) if tdhf else e
    td.gen_vind=lambda mf=None:(v,h)
miss={}; cost={}; tot={}; worst={}
for name,xc,sym in itertools.product(G,('hf','b3lyp'),(False,True)):
    mol=gto.M(atom=G[name],basis='6-31g',verbose=0,symmetry=sym)
    mf=(mol.RHF() if xc=='hf' else mol.RKS(xc=xc)).run()
    mf.converged=True
    for singlet in (True,False):
        for meth in ('TDA','TDHF'):
            td=getattr(R,meth)(mf); td.singlet=singlet
            a,b=td.get_ab(); nov=a.shape[0]*a.shape[1]; a=a.reshape(nov,nov); b=b.reshape(nov,nov)
            if meth=='TDA': ref=np.linalg.eigvalsh(a)
            else:
                m=np.linalg.eigvals((a-b)@(a+b)); 
                if m.real.min()<0: continue
                ref=np.sort(np.sqrt(m.real))
            dense(td,a,b,meth=='TDHF')
            for n in (1,2,3,5):
              for s in strat:
                cur[0]=s; cnt[0]=0
                k=(meth,'sym' if sym else 'nosym',s)
                e=td.kernel(nstates=n)[0]
                bad=len(e)<n or np.any(abs(e-ref[:n])>1e-4)
                miss[k]=miss.get(k,0)+bad; tot[k]=tot.get(k,0)+1; cost[k]=cost.get(k,0)+cnt[0]
                if bad and s!='now': worst.setdefault(s,[]).append((name,xc,sym,singlet,meth,n))
    print('done',name,xc,sym,flush=True)
for k in sorted(tot): print(k,'wrong',miss[k],'of',tot[k],'A*x products',cost[k])
for s in worst: print(s,len(worst[s]),worst[s][:12])
