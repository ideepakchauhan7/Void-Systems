import numpy as np
from scipy.stats import nct
rng=np.random.default_rng(7)
for ir in (0.7,1.1):
    s=ir/np.sqrt(12)
    row=[]
    for n in (30,36,60):
        row.append(f"n{n}: {nct.sf(2.0, n-1, s*np.sqrt(n)):.1%}")
    print(f"IR {ir}: t>=2 power", ", ".join(row))
# relative stop: daily excess sd from a2mom (monthly sd ~204 bps -> annual ~7.1%)
sig_a=0.0204*np.sqrt(12)
for ir in (0.7,1.1):
    mu_d=ir*sig_a/252; sd_d=sig_a/np.sqrt(252)
    for months in (30,60):
        T=int(months*21); sims=20000
        x=rng.normal(mu_d,sd_d,(sims,T)).cumsum(1)
        trail=x-np.concatenate([np.zeros((sims,252)),x[:,:-252]],1)[:, :T]
        hit=(trail<=-0.125).any(1).mean()
        print(f"IR {ir} {months}m gaussian P(relative stop hit) {hit:.1%}")
