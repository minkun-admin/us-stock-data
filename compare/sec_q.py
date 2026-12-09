"""미국 종목 최근 10개 분기 매출·영업이익 (미국 공시 SEC EDGAR, 무료·키 없음).

야후는 최근 5개 분기만 주기 때문에, 분기 실적 흐름 그래프용 10개 분기는 SEC에서 받는다.
회사별 공시 원본(companyfacts)이 커서, 한 번 받은 회사는 compare/us_q.json 에 저장해 두고
6일이 지난 것만 다시 받는다. 해외 기업(20-F 제출)은 분기 자료가 없어 야후 값을 그대로 쓴다.
"""
import datetime as dt
import gzip
import json
import os
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "us_q.json")
UA = {"User-Agent": "minkun-admin us-stock-data minkun-admin@users.noreply.github.com", "Accept-Encoding": "gzip", "Accept": "application/json"}
REV = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
       "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense", "SalesRevenueGoodsNet"]
OP = ["OperatingIncomeLoss"]


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return json.loads(raw)


def d(s):
    return dt.date.fromisoformat(s)


def quarters_of(facts, concept):
    """concept 하나에서 분기(약 3개월) 값 {종료일: 값}. 4분기는 연간 − 1~3분기로 계산."""
    units = facts.get(concept, {}).get("units", {}).get("USD", [])
    q, a = {}, {}
    for e in sorted(units, key=lambda x: x.get("filed", "")):  # 늦게 낸 공시(정정)가 이김
        if "start" not in e or e.get("val") is None:
            continue
        days = (d(e["end"]) - d(e["start"])).days
        if 80 <= days <= 100:
            q[e["end"]] = (e["start"], e["val"])
        elif 350 <= days <= 380:
            a[e["end"]] = (e["start"], e["val"])
    out = {end: v for end, (s, v) in q.items()}
    for end, (start, val) in a.items():
        if end in out:
            continue
        inside = [(s, v) for e, (s, v) in q.items() if d(start) - dt.timedelta(days=7) <= d(s) and d(e) < d(end)]
        if len(inside) == 3:
            out[end] = val - sum(v for _, v in inside)
    return out


def ten_quarters(facts):
    gaap = facts.get("facts", {}).get("us-gaap", {})
    rev = {}
    for c in REV:  # 앞쪽 이름을 우선, 비어 있는 분기만 뒤쪽 이름으로 채움
        for end, v in quarters_of(gaap, c).items():
            rev.setdefault(end, v)
    op = {}
    for c in OP:
        op.update(quarters_of(gaap, c))
    ends = sorted(rev)[-10:]
    return [[end[:4] + "." + end[5:7] + ".", round(rev[end]), round(op[end]) if end in op else None] for end in ends]


def update(tickers, log=print, ciks=None):
    cache = {}
    if os.path.exists(CACHE):
        cache = json.load(open(CACHE, encoding="utf-8"))
    cik = {t.upper(): c for t, c in (ciks or {}).items()}  # 위키백과 S&P500 표의 CIK
    try:
        for v in get_json("https://www.sec.gov/files/company_tickers.json").values():
            cik.setdefault(v["ticker"].upper(), v["cik_str"])
    except Exception as e:
        log("SEC 종목 번호 목록 실패(위키백과 CIK 사용):", e, len(cik))
    today = dt.date.today()
    todo = [t for t in tickers if t.upper() in cik and (t not in cache or (today - d(cache[t]["upd"])).days >= 6)]
    log("SEC 분기 실적 받을 종목", len(todo), "/ 저장된 종목", len(cache))
    ok = 0
    for t in todo:
        time.sleep(0.15)  # SEC 요청 한도(초당 10회) 아래로
        try:
            facts = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik[t.upper()]):010d}.json")
            q = ten_quarters(facts)
            cache[t] = {"upd": today.isoformat(), "q": q}
            ok += 1
        except Exception as e:
            if ok == 0 and len([1 for x in todo[:todo.index(t) + 1]]) == 5:
                log("SEC 실패 예:", t, e)
                break  # 처음 5개가 모두 실패하면 막힌 것으로 보고 그만
            cache.setdefault(t, {"upd": today.isoformat(), "q": []})
            cache[t]["upd"] = today.isoformat()
    json.dump(cache, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    log("SEC 분기 실적 완료", ok)
    return {t: c["q"] for t, c in cache.items()}
