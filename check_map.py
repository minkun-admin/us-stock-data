import json,urllib.request,urllib.parse,concurrent.futures as cf
U={"User-Agent":"Mozilla/5.0"}
g=lambda u:json.loads(urllib.request.urlopen(urllib.request.Request(u,headers=U),timeout=20).read())
L=sorted({(s[0],s[1]) for i in json.load(open('industry_map.json')) if i['id'] in('robot','beauty') for s in i['stocks']})
n=lambda s:s.replace(' ','').upper()
def f(x):
    c,w=x
    try: got=g(f"https://m.stock.naver.com/api/stock/{c}/basic")["stockName"]
    except Exception as e: got=repr(e)
    if n(got)==n(w): return None
    try: ac=[(i.get('code'),i.get('name')) for i in g("https://ac.stock.naver.com/ac?q="+urllib.parse.quote(w)+"&target=stock")["items"]][:4]
    except Exception as e: ac=repr(e)
    return f"다름 {c} {w} -> {got} | 검색 {ac}"
with cf.ThreadPoolExecutor(6) as ex: r=[x for x in ex.map(f,L) if x]
print("RESULT",len(L),"개 중 다름",len(r)); [print("RESULT",x) for x in r]
