import numpy as np
rng=np.random.default_rng(11); S=200000; looks=[12,24,36,60]
def sim(ir, fut, eff):
    x=rng.standard_normal((S,60))+ir/np.sqrt(12)
    alive=np.ones(S,bool); win=np.zeros(S,bool); stopf=np.zeros(S,bool); when=np.full(S,60)
    for n in looks:
        v=x[:,:n]; t=v.mean(1)/v.std(1,ddof=1)*np.sqrt(n)
        e=alive&(t>=eff.get(n,np.inf)); win|=e; alive&=~e; when[e]=np.minimum(when[e],n)
        f=alive&(t<fut.get(n,-np.inf)); stopf|=f; alive&=~f; when[f]=np.minimum(when[f],n)
    return win.mean(), stopf.mean(), when.mean()
# efficacy only at 36 and 60 (MFT-181 needs >=30 decisions); calibrate to one-sided alpha 0.025
for eff in ({36:2.7,60:2.0},{36:2.6,60:2.05},{36:2.5,60:2.1}):
  for fut in ({},{12:-1.0,24:0.0,36:0.5},{24:0.0,36:0.5}):
    r=[sim(ir,fut,eff) for ir in (0.0,0.7,1.1)]
    print(eff,fut," | ".join(f"IR{ir}: pass {a:.3f} futile {b:.3f} E[n] {c:.0f}" for ir,(a,b,c) in zip((0,0.7,1.1),r)))
