import sys; sys.path.insert(0,'.')
import fear,re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
fear.kr_get.__defaults__
def f(a):
    d,n=a
    try: return d,n,fear.kr_get("GetDerivativeProductInfoService_V3/getOptionsPriceInfo_V3",basDt=d.replace('-',''),likeItmsNm=n)
    except Exception as e: return d,n,str(e)
J=[("2026-04-15","코스피"),("2026-06-16","코스피"),("2026-04-10","코스피"),("2026-10-16","코스닥"),("2026-10-14","코스닥")]
with ThreadPoolExecutor(5) as ex:
    for d,n,it in ex.map(f,J):
        if isinstance(it,str): print("##",d,n,it); continue
        v=defaultdict(lambda:[0,0]); top=[]
        for x in it:
            m=re.search(r"^(.*?)\s([CP])\s",x["itmsNm"]); 
            if not m: print("##?",x["itmsNm"]); continue
            q=float(x["trqu"]); v[m[1]][m[2]=="P"]+=q; top.append((q,x["itmsNm"],x.get("clpr")))
        print("##",d,n,len(it),{k:(int(a),int(b),round(b/a,2) if a else None) for k,(a,b) in v.items()},"상위",sorted(top,reverse=True)[:6])
