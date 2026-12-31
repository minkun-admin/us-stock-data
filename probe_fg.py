import urllib.request,json,re,sys,datetime as dt
def g(name,url,h=None,data=None,n=500):
    try:
        r=urllib.request.Request(url,headers=h or {"User-Agent":"stock-data-bot/1.0"},data=data)
        with urllib.request.urlopen(r,timeout=20) as x: b=x.read(); print("== ",name,x.status,len(b),b[:n].decode("utf-8","replace").replace("\n"," "),flush=True); return b
    except Exception as e: print("== ",name,"ERR",repr(e)[:160],flush=True)
P={"User-Agent":"Mozilla/5.0"}
for d in ("2026-12-30","2026-12-29","2025-06-02"): g("cboe "+d,f"https://cdn.cboe.com/data/us/options/market_statistics/daily/{d}_daily_options",n=1500)
g("cnn","https://production.dataviz.cnn.io/index/fearandgreed/graphdata",n=700)
g("vix hist","https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv",n=100)
for s in ("KPI200","VKOSPI","KQ150","FUT"): g("naver idx "+s,f"https://m.stock.naver.com/api/index/{s}/basic",P,n=400)
for u in ("https://m.stock.naver.com/api/index/KOSPI/integration","https://m.stock.naver.com/api/index/KOSDAQ/integration","https://m.stock.naver.com/api/stocks/up/KOSPI?page=1&pageSize=1","https://finance.naver.com/sise/sise_option.naver","https://finance.naver.com/sise/sise_program.naver"): g(u,u,P,n=1500)
g("krx robots","https://data.krx.co.kr/robots.txt",P); g("krx openapi","https://openapi.krx.co.kr/",P,n=200)
g("krx vk","https://data.krx.co.kr/comm/bldAttendant/getJsonData.cmd",{"User-Agent":"Mozilla/5.0","Referer":"https://data.krx.co.kr/"},b"bld=dbms/MDC/STAT/standard/MDCSTAT13102&strtDd=20261201&endDd=20261230",n=500)
g("yahoo kospi vol","https://query1.finance.yahoo.com/v8/finance/chart/%5EVIX?range=5d&interval=1d",P,n=200)
