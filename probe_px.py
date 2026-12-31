import sys,json,time,re,gzip,base64,ast; sys.path.insert(0,"compare")
import update_kr as U
from concurrent.futures import ThreadPoolExecutor
k,n=int(sys.argv[1]),int(sys.argv[2])
L=sorted(U.listing("KOSPI")+U.listing("KOSDAQ"),key=lambda s:s["c"])[k::n]
def j(s):
    o={"n":s["n"],"m":s["m"],"cap":s["cap"]}
    try:
        o["p"]=U.prices(s["c"],"20260301","20261231")
    except Exception as e: o["e"]=repr(e)[:80]
    try: o["fl"]=[x for x in U.flows(s["c"])[0]] if hasattr(U,"flows") else None
    except Exception as e: o["fe"]=repr(e)[:80]
    return s["c"],o
t=time.time()
with ThreadPoolExecutor(8) as ex: R=dict(ex.map(j,L))
b=base64.b64encode(gzip.compress(json.dumps(R,ensure_ascii=False,separators=(",",":")).encode(),9)).decode()
print("N",len(R),sum("p" in v for v in R.values()),sum(bool(v.get("fl")) for v in R.values()),round(time.time()-t),len(b),[v.get("e") or v.get("fe") for v in R.values() if v.get("e") or v.get("fe")][:3])
for i in range(0,len(b),8000): print("Z"+b[i:i+8000])
