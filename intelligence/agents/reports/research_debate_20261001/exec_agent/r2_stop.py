import numpy as np, pandas as pd
ex=pd.read_pickle('/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/exec_agent/excess_daily.pkl').to_numpy()
rng=np.random.default_rng(11); W=252; H=630; N=4000
sa_d=ex.std()*np.sqrt(252); 
m=pd.Series(ex).rolling(21).sum()[20::21]; sa_m=m.std()*np.sqrt(12)
print('annual sd from daily %.2f%%, from 21-day blocks %.2f%%; kurtosis daily %.1f'%(sa_d*100,sa_m*100,pd.Series(ex).kurt()))
def fires(p):
    lc=np.cumsum(np.log1p(p)); tr=lc-np.concatenate([np.zeros(W),lc[:-W]])[:len(lc)]; return np.expm1(tr).min()<=-0.125
for ir in (0.7,1.1):
    mu=ir*sa_m/252; x=ex-ex.mean()+mu
    for B in (21,126,252):
        nb=-(-H//B); f=np.mean([fires(np.concatenate([x[s:s+B] for s in rng.integers(0,len(x)-B,nb)])[:H]) for _ in range(N)])
        print(f'IR {ir} block {B}: 30m P(fire) {f:.3f}')
    g=np.mean([fires(rng.normal(mu,sa_m/np.sqrt(252),H)) for _ in range(N)]); print(f'IR {ir} gaussian (monthly-implied sd): {g:.3f}')
