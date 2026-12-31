import sys,time; sys.path.insert(0,"compare")
import fetch_kr_dart as F
from concurrent.futures import ThreadPoolExecutor
C=F.corp_codes(); S="005930 000660 066970 042700 298040 247540 005490 015760 035420 105560 005380 373220 207940 000270 086520 348210 006800 000810".split()
def j(c):
    s=time.time()
    try: nd=F.debt_of(C[c],2026,"11014")
    except Exception as e: nd=repr(e)
    t=time.time()-s
    try: da=None if nd=="fin" else F.da_of(C[c],"2025")
    except Exception as e: da=repr(e)
    f=lambda v: round(v/1e8,1) if isinstance(v,float) else v
    return c,f(nd),f(da),round(t,1),round(time.time()-s,1)
s=time.time()
with ThreadPoolExecutor(3) as ex:
    for r in ex.map(j,S): print("R",*r,flush=True)
print("R total",round(time.time()-s,1))
