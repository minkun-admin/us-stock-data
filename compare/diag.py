import os, time, urllib.request, urllib.parse, json
def t(url, ua, n=300):
    s=time.time()
    try:
        r=urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"}), timeout=30)
        b=r.read(); print(f"{r.status} {time.time()-s:.1f}s {len(b)}B", b[:n])
    except Exception as e:
        print("ERR", f"{time.time()-s:.1f}s", e, getattr(e, 'read', lambda: b'')()[:200])
for ua in ["minkun-admin us-stock-data minkun-admin@users.noreply.github.com", "Mozilla/5.0 (compatible; research; contact@example.com)", "Python-urllib/3.12"]:
    print("UA:", ua); t("https://data.sec.gov/api/xbrl/companyconcept/CIK0000320193/us-gaap/OperatingIncomeLoss.json", ua, 80)
K=os.environ.get("DART_API_KEY","")
print("key len", len(K))
base="https://opendart.fss.or.kr/api/"
t(base+"fnlttSinglAcnt.json?"+urllib.parse.urlencode(dict(crtfc_key=K,corp_code="00126380",bsns_year="2026",reprt_code="11014")), "Mozilla/5.0", 600)
t(base+"fnlttMultiAcnt.json?"+urllib.parse.urlencode(dict(crtfc_key=K,corp_code="00126380,00164779,00258801",bsns_year="2026",reprt_code="11014")), "Mozilla/5.0", 600)
t(base+"fnlttMultiAcnt.json?"+urllib.parse.urlencode(dict(crtfc_key=K,corp_code="00126380",bsns_year="2023",reprt_code="11013")), "Mozilla/5.0", 300)
