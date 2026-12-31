import json,re,sys,time,os,io,zipfile,urllib.request as u
from concurrent.futures import ThreadPoolExecutor
H={"User-Agent":"Mozilla/5.0"}
def g(url,t=25,b=False):
    try: r=u.urlopen(u.Request(url,headers=H),timeout=t).read(); return r if b else r.decode("utf-8","replace")
    except Exception as e: return b"" if b else "ERR "+type(e).__name__
if sys.argv[1]=="b":
    from collections import Counter
    for c in ("005930","000660","066970","298040"):
        for ps in (40,100):
            r=g(f"https://m.stock.naver.com/api/research/stock/{c}?page=1&pageSize={ps}")
            try: L=json.loads(r); print(c,ps,len(L),L[0],L[-1].get("writeDate"),Counter(x["brokerName"] for x in L).most_common(5))
            except Exception as e: print(c,ps,r[:200])
else:
    K=os.environ["DART_API_KEY"]; A="https://opendart.fss.or.kr/api/"
    x=zipfile.ZipFile(io.BytesIO(g(A+f"corpCode.xml?crtfc_key={K}",60,True))).read("CORPCODE.xml").decode()
    M={m[2]:m[1] for m in re.finditer(r"<corp_code>(\d+)</corp_code>.*?<stock_code>(\w{6})</stock_code>",x,re.S)}
    L=[s["itemCode"] for p in (1,6) for mk in ("KOSPI","KOSDAQ") for s in json.loads(g(f"https://m.stock.naver.com/api/stocks/marketValue/{mk}?page={p}&pageSize=15"))["stocks"] if s.get("stockEndType")=="stock"]
    def job(c):
        for fs in ("CFS","OFS"):
            d=json.loads(g(A+f"fnlttSinglAcntAll.json?crtfc_key={K}&corp_code={M.get(c)}&bsns_year=2025&reprt_code=11011&fs_div={fs}") or "{}")
            if d.get("list"): break
        r=d.get("list",[]); da=[(x["account_id"],x["account_nm"],x["thstrm_amount"]) for x in r if re.search("상각",x["account_nm"]) and x["sj_div"] in ("CF","IS","CIS") and "대손" not in x["account_nm"]]
        bs=[(x["account_nm"],x["account_id"],x["thstrm_amount"]) for x in r if x["sj_div"]=="BS" and re.search("차입|사채|리스부채|유동성장기|현금및현금성|단기금융상품|예수|보험계약부채|비지배",x["account_nm"])]
        return c,fs,r[0]["rcept_no"] if r else None,da,bs
    with ThreadPoolExecutor(6) as ex: O=list(ex.map(job,L))
    print("D&A 있음",sum(bool(o[3]) for o in O),"/",len(O))
    for o in O[:14]+O[-6:]: print(o[0],o[1],"DA",o[3][:5],"BS",[(a,i[:45],v) for a,i,v in o[4]][:14],flush=True)
    for o in [o for o in O if not o[3] and o[2]][:4]:
        s=time.time(); z=g(A+f"fnlttXbrl.xml?crtfc_key={K}&rcept_no={o[2]}&reprt_code=11011",60,True); print("XBRL",o[0],len(z),round(time.time()-s,1))
        try:
            Z=zipfile.ZipFile(io.BytesIO(z)); n=[i for i in Z.namelist() if i.endswith(".xbrl")][0]; t=Z.read(n).decode("utf-8","replace")
            for m in list(re.finditer(r"<([\w-]+:\w*(?:Depreciation|Amortisation)\w*) contextRef=\"([^\"]+)\"[^>]*>([^<]*)<",t))[:400]:
                if re.search("Expense|Adjust",m[1]) and re.match(r"CFY2025d[A-Z]*_?(ifrs-full_ConsolidatedAndSeparateFinancialStatementsAxis_ifrs-full_ConsolidatedMember)?$",m[2]): print("   ",m[1],m[2],m[3])
        except Exception as e: print("  X",e,z[:200])
