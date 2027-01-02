import json,os,re,urllib.parse,urllib.request,urllib.error
K=urllib.parse.unquote(os.environ["K"].strip())
def call(u,**p):
    q=urllib.parse.urlencode({"serviceKey":K,**p})
    for k in range(2):
        try: t=urllib.request.urlopen(urllib.request.Request(u+"?"+q,headers={"User-Agent":"stock-data-bot/1.0"}),timeout=25).read().decode("utf-8","replace"); break
        except urllib.error.HTTPError as e: t=f"HTTP {e.code} "+e.read().decode("utf-8","replace"); break
        except Exception as e: t=type(e).__name__+" "+str(e)
    return t.replace(K,"***").replace(urllib.parse.quote(K,safe=""),"***")
for n,h in [("디램","8542321010"),("반도체","8542"),("화장품","3304"),("변압기","8504"),("라면","190230"),("승용차","8703"),("2차전지","850760"),("선박","89")]:
    t=call("https://apis.data.go.kr/1220000/Itemtrade/getItemtradeList",strtYymm="202601",endYymm="202612",hsSgn=h)
    c={}
    for b in re.findall(r"<item>(.*?)</item>",t,re.S):
        g=lambda k:re.search(f"<{k}>(.*?)</{k}>",b,re.S).group(1)
        if g("hsCode") not in("-",""): c[g("year")]=c.get(g("year"),0)+float(g("expDlr"))
    print("##",n,h,{k:round(v/1e8,2) for k,v in sorted(c.items())} if c else t[:300])

import time
S="https://apis.data.go.kr/1160100/service/GetKofiaStatisticsInfoService/"
for o in ["getGrantingOfCreditBalanceInfo","getSecuritiesMarketTotalCapitalInfo"]:
    v=[]
    for pg in range(1,4):
        t0=time.time(); t=call(S+o,resultType="json",numOfRows=300,pageNo=pg)
        try: it=json.loads(t)["response"]["body"]["items"]["item"]
        except Exception: print("##",o,pg,"실패",t[:150],round(time.time()-t0)); continue
        k="crdTrFingWhl" if "Credit" in o else "invrDpsgAmt"; v+=[(x["basDt"],round(float(x[k])/1e12,1)) for x in it]; print("##",o,pg,len(it),round(time.time()-t0,1),"초")
    v.sort(); print("##",o,len(v),v[:1],v[-1:],"1년전",[a for a in v if a[0]<="20251230"][-1:],"최고",max(v,key=lambda a:a[1]) if v else None)
