"""Donchian as the room would run it: channel moved into the stop (intrabar, tighten only), optional BE at +1R."""
import sys, numpy as np
sys.argv=[sys.argv[0]]
import cand as C
from numba import njit

@njit(cache=True)
def sim2(hi, lo, cl, i, s, e, r, expb, trl, trs, be):
    sl = e - s*r; moved=False
    for j in range(i+1, len(cl)):
        ch = trl[j] if s>0 else trs[j]
        if not np.isnan(ch):
            if s>0 and ch>sl: sl=ch
            if s<0 and ch<sl: sl=ch
        if (s>0 and lo[j]<=sl) or (s<0 and hi[j]>=sl):
            return j, (sl if ((s>0 and cl[j-1]>sl) or (s<0 and cl[j-1]<sl)) else cl[j])
        if j-i>=expb: return j, cl[j]
        if be and not moved and ((hi[j]-e) if s>0 else (e-lo[j]))>=r:
            moved=True
            if (s>0 and e>sl) or (s<0 and e<sl): sl=e
    return len(cl)-1, cl[-1]

for be in (0,1):
    by,ser,_,_=C.donchian(True); tr=[]
    for c in C.COINS:
        s_=ser[c]; df=s_.df
        hh=df.high.rolling(20).max().shift().values; ll=df.low.rolling(20).min().shift().values
        busy=-1
        for i in range(s_.i0,len(df)-1):
            sd=1 if s_.cl[i]>hh[i] else (-1 if s_.cl[i]<ll[i] else 0)
            if not sd or sd!=s_.ds[i] or i<=busy: continue
            r=max(2*s_.atr[i],0.004*s_.cl[i]); xi,xp=sim2(s_.hi,s_.lo,s_.cl,i,sd,s_.cl[i],r,60,s_.trl,s_.trs,be)
            busy=xi; tr.append(s_.trade(i,xi,sd,s_.cl[i],xp,r,99.0))
    s=C.stats(tr); print("BE",be,s,"y1",round(sum(t['net'] for t in tr if t['t']<C.MID),1),"y2",round(sum(t['net'] for t in tr if t['t']>=C.MID),1),C.monte_carlo(tr))
