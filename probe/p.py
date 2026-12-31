import json,re,sys,time,os,io,zipfile,urllib.request as u,xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
K=os.environ["DART_API_KEY"]; A="https://opendart.fss.or.kr/api/"
def get(p,t=60):
    for i in range(4):
        try: return u.urlopen(A+p+("&" if "?" in p else "?")+"crtfc_key="+K,timeout=t).read()
        except Exception as e: time.sleep(2*(i+1))
    return b""
x=zipfile.ZipFile(io.BytesIO(get("corpCode.xml"))).read("CORPCODE.xml").decode()
M={m[2]:m[1] for m in re.finditer(r"<corp_code>(\d+)</corp_code>(?:(?!</list>).)*?<stock_code>(\w{6})</stock_code>",x,re.S)}
S={"a":["005930","000660","207940","000270","005380","373220","068270","009150","035420"],"b":["066970","042700","298040","247540","005490","015760","017670","086520","196170","112040","950210","348210"]}[sys.argv[1]]
def job(c):
    d=json.loads(get(f"fnlttSinglAcnt.json?corp_code={M.get(c)}&bsns_year=2025&reprt_code=11011") or "{}"); r=d.get("list") or []
    if not r: return c,d.get("status"),M.get(c),[]
    s=time.time(); z=get(f"fnlttXbrl.xml?rcept_no={r[0]['rcept_no']}&reprt_code=11011"); o=[]
    try:
        Z=zipfile.ZipFile(io.BytesIO(z)); n=[i for i in Z.namelist() if i.endswith(".xbrl")][0]; root=ET.fromstring(Z.read(n))
        ctx={}
        for e in root.iter("{http://www.xbrl.org/2003/instance}context"):
            p=e.find("{http://www.xbrl.org/2003/instance}period"); ds=[q.text for q in p]
            mem=[(q.get("dimension").split(":")[-1],(q.text or "").split(":")[-1]) for q in e.iter() if q.get("dimension")]
            ctx[e.get("id")]=(ds,mem)
        for e in root:
            t=e.tag.split("}")[-1]
            if re.search("Depreciation|Amorti[sz]ation",t) and e.get("contextRef") in ctx and re.match(r"-?\d+$",(e.text or "").strip()):
                ds,mem=ctx[e.get("contextRef")]
                if ds==["2025-01-01","2025-12-31"] and len(mem)<=1: o.append((e.tag.split("}")[0].split("/")[-1][-12:]+":"+t,[a[1][:30] for a in mem],e.text))
    except Exception as e: o=[("ERR",repr(e),z[:150])]
    return c,len(z),round(time.time()-s,1),sorted(set(map(str,o)))
with ThreadPoolExecutor(5) as ex:
    for r in ex.map(job,S):
        print("=====",*r[:3]); [print("   ",v) for v in r[3][:40]]; sys.stdout.flush()
