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
J=dict(resultType="json",numOfRows=3,pageNo=1)
T=[]
for s in ["GetDerivativeProductInfoService_V3","service/GetDerivativeProductInfoService"]:
    for o in ["getOptionsPriceInfo_V3","getOptionsPriceInfo"]: T.append((s,o,dict(J,basDt="20261229")))
for s in ["GetMarketIndexInfoService_V3","service/GetMarketIndexInfoService"]:
    for o in ["getDerivationProductMarketIndex_V3","getDerivationProductMarketIndex"]: T.append((s,o,dict(J,basDt="20261229",numOfRows=40)))
for s in ["GetKofiaStatisticsInfoService_V3","service/GetKofiaStatisticsInfoService","GetKofiaStatisticsInfoService"]:
    for o in ["getGrantingOfCreditBalanceInfo","getSecuritiesMarketTotalCapitalInfo"]:
        T.append((s,o,J)); T.append((s,o+"_V3",J))
def one(t):
    return t,call(B+t[0]+"/"+t[1],**t[2])
with ThreadPoolExecutor(5) as ex:
    for t,r in ex.map(one,T): print("##",t[0],t[1],len(r),re.sub(r"\s+"," ",r)[:1500])
print("## 관세청",call("https://apis.data.go.kr/1220000/Itemtrade/getItemtradeList",strtYymm="202609",endYymm="202611",hsSgn="854232")[:1200])
