import json,re,sys,urllib.request as u
MODE=sys.argv[1]
H={"User-Agent":"Mozilla/5.0"}
def g(url,ref=None):
    h=dict(H); 
    if ref: h["Referer"]=ref; h["X-Requested-With"]="XMLHttpRequest"
    try: return u.urlopen(u.Request(url,headers=h),timeout=8).read().decode("utf-8","replace")
    except Exception as e: return "ERR "+str(e)
def show(t,s,n=1500): print("=====",t,"\n",s[:n],flush=True)
if MODE=="nav":
    for c in ("005930","066970","448900"):
        d=json.loads(g(f"https://m.stock.naver.com/api/stock/{c}/integration"))
        show(c+" keys",str(list(d))); show("totalInfos",str([(x["code"],x["key"],x["value"]) for x in d["totalInfos"]]),2500)
        dt=d.get("dealTrendInfos") or []; show("deal",str(len(dt))+str(dt[:1]))
        a=json.loads(g(f"https://m.stock.naver.com/api/stock/{c}/finance/annual"))["financeInfo"]
        show("annual",str(a["trTitleList"])); 
        for r in a["rowList"]: print(r["title"],{k:v.get("value") for k,v in r["columns"].items()})
        show("trend",g(f"https://m.stock.naver.com/api/stock/{c}/trend?pageSize=60"),500)
    for s in ("KOSPI","KOSDAQ"): show(s,g(f"https://m.stock.naver.com/front-api/external/chart/domestic/info?symbol={s}&requestType=1&startTime=20261201&endTime=20261231&timeframe=day"),600)
if MODE=="wis":
    for c in ("005930","066970","448900"):
        W="https://navercomp.wisereport.co.kr/v2/company/"
        h=g(W+f"c1010001.aspx?cmp_cd={c}"); show("c1010001 len",str(len(h)))
        for m in re.finditer("EBITDA",h): print("  ..",re.sub(r"\s+"," ",h[max(0,m.start()-100):m.start()+500])); 
        enc=re.search(r"encparam\s*:\s*'([^']+)'",h); idd=re.search(r"id\s*:\s*'([^']+)'",h); print("enc",enc and enc[1],idd and idd[1])
        h4=g(W+f"c1040001.aspx?cmp_cd={c}"); e4=re.search(r"encparam\s*:\s*'([^']+)'",h4)
        if e4:
            for rpt in (5,1,3): show(f"cF4002 rpt{rpt}",g(W+f"cF4002.aspx?cmp_cd={c}&frq=0&rpt={rpt}&finGubun=MAIN&frqTyp=0&cn=&encparam={e4[1]}",W+f"c1040001.aspx?cmp_cd={c}"),3500)
        h5=g(W+f"c1050001.aspx?cmp_cd={c}"); show("c1050001",str(len(h5))+str(sorted(set(re.findall(r"[\w/]+\.aspx\?[^\"' ]*",h5)))),2500)
        for fl in (1,2,3,4,5,6): show(f"c1050001_data flag{fl}",g(W+f"c1050001_data.aspx?flag={fl}&cmp_cd={c}&finGubun=MAIN&frq=0&sDT=20261230&chartType=svg",W+f"c1050001.aspx?cmp_cd={c}"),1500)
if MODE=="fg":
    for c in ("005930","066970"):
        for pg in ("SVD_Main.asp","SVD_Invest.asp","SVD_FinanceRatio.asp","SVD_Consensus.asp"):
            h=g(f"https://comp.fnguide.com/SVO2/ASP/{pg}?pGB=1&gicode=A{c}&cID=&MenuYn=Y&ReportGB=&NewMenuID=101&stkGb=701"); show(c+pg,str(len(h))+h[:200])
            for m in list(re.finditer("EBITDA",h))[:6]: print("  ..",re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",h[max(0,m.start()-100):m.start()+1500]))[:500])
    for url in ("https://finance.naver.com/item/coinfo.naver?code=005930","https://finance.naver.com/item/main.naver?code=005930","https://api.stock.naver.com/stock/005930/finance/annual","https://m.stock.naver.com/api/stock/005930/finance/summary","https://m.stock.naver.com/api/stock/005930/consensus"): show(url,g(url),700)
if MODE=="yf":
    import yfinance as yf
    for t in ("NVDA","TSM","JPM"):
        k=yf.Ticker(t); i=k.info
        print(t,{x:i.get(x) for x in ("trailingPegRatio","pegRatio","enterpriseToEbitda","enterpriseValue","ebitda","returnOnEquity","heldPercentInstitutions","heldPercentInsiders","earningsGrowth","financialCurrency","forwardEps","trailingEps","sharesPercentSharesOut")})
        for a in ("eps_trend","growth_estimates","eps_revisions","earnings_estimate"):
            try: print(a,"\n",getattr(k,a).to_string())
            except Exception as e: print(a,"ERR",e)
    print(yf.Ticker("^GSPC").history(period="5d").to_string())
