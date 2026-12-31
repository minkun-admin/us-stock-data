import re,sys,urllib.request as u,urllib.parse as up
from concurrent.futures import ThreadPoolExecutor
H={"User-Agent":"Mozilla/5.0"}
def g(url):
    try: return u.urlopen(u.Request(url,headers=H),timeout=8).read().decode("utf-8","replace")
    except Exception as e: return "ERR "+str(e)
base="https://finance.naver.com/item/coinfo.naver?code=005930" if sys.argv[1]=="a" else "https://m.stock.naver.com/domestic/stock/005930/finance/annual"
h=g(base); print(len(h),"EBITDA" in h, re.findall(r'wisereport[^"\\ ]*',h)[:5])
for m in list(re.finditer("EBITDA",h))[:5]: print("..",h[max(0,m.start()-300):m.start()+400])
js=[up.urljoin(base,x) for x in dict.fromkeys(re.findall(r'(?:src|href)="([^"]+\.js[^"]*)"',h)+re.findall(r'"([^"\\]+/_next/static/chunks/[^"\\]+\.js)',h))]
print("js",len(js))
with ThreadPoolExecutor(8) as ex: T=list(ex.map(g,js))
P=set()
for t in T:
    for m in re.finditer(r'["`]([^"`\s]{3,160})["`]',t):
        v=m[1]
        if "/" in v and re.search(r"finance|consensus|estimate|wisereport|indicator|invest|foreign|short|trend",v,re.I) and not re.search(r"\.(css|png|svg|js)$",v): P.add(v)
    for m in list(re.finditer("EBITDA",t))[:3]: print("JS..",t[max(0,m.start()-200):m.start()+200])
for x in sorted(P)[:220]: print(x)
