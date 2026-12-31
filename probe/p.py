import json,re,sys,time,urllib.request as u
from concurrent.futures import ThreadPoolExecutor
H={"User-Agent":"Mozilla/5.0"}
W="https://navercomp.wisereport.co.kr/v2/company/"
def g(url,t=10):
    s=time.time()
    try: r=u.urlopen(u.Request(url,headers=H),timeout=t).read().decode("utf-8","replace")
    except Exception as e: r="ERR "+str(e)
    return r,round(time.time()-s,1)
txt=lambda h:re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",re.sub(r"(?s)<(script|style).*?</\1>"," ",h)))
if sys.argv[1]=="a":
    for c in ("005930","000660"):
        for i in range(4):
            r,t=g(W+f"c1050001.aspx?cmp_cd={c}")
            if len(r)>5000: break
            time.sleep(2)
        T=txt(r); print("=====",c,len(r),t,T[:7000]); print(re.findall(r"url\s*:\s*[^\n]{0,200}|\.aspx[^\n]{0,120}",r)[:40])
else:
    L=[s["itemCode"] for p in (1,8) for s in json.loads(g(f"https://m.stock.naver.com/api/stocks/marketValue/KOSPI?page={p}&pageSize=30")[0])["stocks"]]
    def job(c):
        for i in range(3):
            r,t=g(W+f"c1010001.aspx?cmp_cd={c}")
            m=re.search(r'주요지표, (\d{4}/\d\d)\(실적\), (\d{4}/\d\d)?',r)
            row=lambda n:[x.strip() for x in re.findall(r"<td[^>]*>(.*?)</td>",(re.search(r'scope="row">'+re.escape(n)+r"</th>(.*?)</tr>",r,re.S) or [0,""])[1],re.S)]
            if len(r)>5000: return c,i,t,m and m.groups(),row("EV/EBITDA"),row("EBITDA")
            time.sleep(1.5)
        return c,i,t,"FAIL",r[:60],""
    s=time.time()
    with ThreadPoolExecutor(4) as ex:
        for x in ex.map(job,L): print(*x,flush=True)
    print("sec",time.time()-s)
