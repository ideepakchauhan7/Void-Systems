import numpy as np, pandas as pd
ex=pd.read_pickle('/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/exec_agent/excess_daily.pkl').to_numpy()
rng=np.random.default_rng(7); N=4000; W=252; STOP=-0.125
def fires(path):
    lc=np.cumsum(np.log1p(path))
    trail=lc-np.concatenate([np.zeros(W),lc[:-W]])[:len(lc)]  # window = everything so far until 252, then trailing 252
    return np.expm1(trail).min()<=STOP
# historical: did it fire in each non-overlapping 252/504 window of the real path?
for H in (252,504):
    starts=range(0,len(ex)-H+1,21); f=[fires(ex[s:s+H]) for s in starts]
    print(f'historical rolling-start pilots H={H}: fire rate {np.mean(f):.2f} over {len(f)} monthly starts')
for label,mu in (('as-measured 8.2%/yr',None),('half edge 4.1%/yr',ex.mean()/2),('zero edge',0.0)):
    x=ex if mu is None else ex-ex.mean()+mu
    for B in (21,63,126):
        for H in (252,504):
            nb=-(-H//B); out=0
            for _ in range(N):
                st=rng.integers(0,len(x)-B,nb); path=np.concatenate([x[s:s+B] for s in st])[:H]
                out+=fires(path)
            print(f'{label:20s} block {B:3d}  pilot {H}: P(fire) {out/N:.3f}')
