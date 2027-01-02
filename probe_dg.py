import json,os,re,urllib.parse,urllib.request,urllib.error
from concurrent.futures import ThreadPoolExecutor
raw=os.environ.get("K","").strip(); K=urllib.parse.unquote(raw); print("키 있음",bool(K),"길이",len(raw))
B="https://apis.data.go.kr/1160100/"
def call(u,**p):
    q=urllib.parse.urlencode({"serviceKey":K,**p})
    try: t=urllib.request.urlopen(urllib.request.Request(u+"?"+q,headers={"User-Agent":"stock-data-bot/1.0"}),timeout=50).read().decode("utf-8","replace")
    except urllib.error.HTTPError as e: t=f"HTTP {e.code} "+e.read().decode("utf-8","replace")
    except Exception as e: t=type(e).__name__+" "+str(e)
    return t.replace(K,"***").replace(raw,"***").replace(urllib.parse.quote(K,safe=""),"***")

import time,collections
O=B+"GetDerivativeProductInfoService_V3/getOptionsPriceInfo_V3"; X=B+"GetMarketIndexInfoService_V3/getDerivationProductMarketIndex_V3"
def items(u,**p):
    t0=time.time(); t=call(u,resultType="json",**p)
    try: b=json.loads(t)["response"]["body"]; it=(b.get("items") or {}).get("item") or []
    except Exception: print("ERR",t[:300]); return 0,[],time.time()-t0
    return b["totalCount"],it,time.time()-t0
def day(d):
    out=[];pg=1
    while True:
        n,it,s=items(O,basDt=d,numOfRows=10000,pageNo=pg); out+=it; print("##",d,"쪽",pg,"전체",n,"받음",len(it),round(s,1),"초")
        if not it or len(out)>=n: return d,out
        pg+=1
with ThreadPoolExecutor(3) as ex: R=dict(ex.map(day,["20261229","20261230","20241210"]))
for d,o in R.items():
    c=collections.defaultdict(lambda:[0,0,0,0,""])
    for x in o:
        m=re.search(r"\s([CP])\s",x["itmsNm"]); k="CP".find(m.group(1)) if m else 2
        q=c[x["prdCtg"]]; q[k]+=float(x["trqu"]); q[3]+=1; q[4]=q[4] or x["itmsNm"]+" "+x["isinCd"]
    print("##",d); [print("##  ",k,v) for k,v in sorted(c.items()) if "코스" in k or "옵션" in k and v[3]>800]
    n=collections.Counter(re.sub(r"\s[CP]\s.*","",x["itmsNm"]) for x in o if "코스" in x["prdCtg"]); print("## 이름",dict(n))
n,it,s=items(X,basDt="20261230",numOfRows=1000,pageNo=1); print("## 변동성",[(x["idxNm"],x["clpr"]) for x in it if "변동성" in x["idxNm"] or "VK" in x["idxNm"].upper()],s)
n,it,s=items(X,idxNm="코스피 200 변동성지수",numOfRows=1500,pageNo=1); print("## VKOSPI",n,len(it),round(s,1),it[:2],it[-1:])
for h in ["260101","20261231"]: pass
n,it,s=items(O,basDt="20261231",numOfRows=1,pageNo=1); print("## 12/31",n)
n,it,s=items(O,basDt="20261229",prdCtg="파생 옵션 코스피200",numOfRows=1,pageNo=1); print("## prdCtg 거르기",n)
n,it,s=items(O,basDt="20261229",likeItmsNm="코스닥150",numOfRows=1,pageNo=1); print("## 이름 거르기",n,it)
