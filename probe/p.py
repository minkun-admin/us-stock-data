import json,re,sys,time,urllib.request as u
H={"User-Agent":"Mozilla/5.0","Referer":"https://stock.naver.com/"}
def g(url,t=8):
    s=time.time()
    try: r=u.urlopen(u.Request(url,headers=H),timeout=t).read().decode("utf-8","replace")
    except Exception as e: r="ERR "+str(e)
    return r,round(time.time()-s,1)
if sys.argv[1]=="a":
    for c in ("005930","066970","298040"):
        for p in (f"/api/securityService/stock/{c}/consensus",f"/api/stockSecurity/items/v2/domestic/{c}/consensus",f"/api/stockSecurity/finances/v1/domestic/{c}/menu-info",f"/domestic/stock/{c}/info/investment",f"/domestic/stock/{c}/info/consensus"):
            r,t=g("https://stock.naver.com"+p); print("=====",p,t,len(r),"EBITDA" in r,re.findall(r"wisereport[^\"\\ ]*",r)[:4]); print(r[:3500] if p.startswith("/api") else r[:80],flush=True)
else:
    W="https://navercomp.wisereport.co.kr/v2/company/"
    ok=0
    for c in ("005930","066970","298040","000660","035420","068270","042700","015760","105560","247540","005380","010120"):
        r,t=g(W+f"cF4002.aspx?cmp_cd={c}&frq=0&rpt=5&finGubun=MAIN&frqTyp=0&cn=&encparam=",12)
        try:
            d=json.loads(r); y=[x.split("<")[0] for x in d["YYMM"][:6]]
            for x in d["DATA"]:
                if x["ACC_NM"] in ("EPS","EV/EBITDA","PER"): print(c,t,x["ACC_NM"],y,[x.get(f"DATA{i}") for i in range(1,7)],[x.get(f"DATAQ{i}") for i in range(1,7)])
            if c=="005930": print([x["ACC_NM"] for x in d["DATA"]],{k:v for k,v in d.items() if k not in("DATA",)})
        except Exception as e: print(c,t,"X",r[:120])
        sys.stdout.flush(); time.sleep(1)
