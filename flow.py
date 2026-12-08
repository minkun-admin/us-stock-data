"""국내 투자자별 수급(외국인·기관·개인 순매수)을 네이버 증권에서 받아 저장한다.

결과
- data/kr_flow_stocks.json: [{code, name, market, set, rank, mcap, date, close, f, i, p}]
    set: big(시총 상위) / mine(내 관심 종목), f·i·p: 외국인·기관·개인 순매수 금액(억원, 수량×종가 근사)
- data/kr_flow_sectors.json: [{no, sector, n, date, f, i, p}]
    네이버 업종(79개)마다 시총 상위 TOP_PER_SECTOR 종목의 순매수 금액 합(억원)
네이버는 종목마다 최근 60거래일만 준다.
"""
import concurrent.futures as cf, datetime, json, os, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
CFG = json.load(open("kr_flow.json", encoding="utf-8"))
TOP_PER_SECTOR = CFG.get("top_per_sector", 5)


def get(url, tries=3):
    for k in range(tries):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read())
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(1.5 * (k + 1))


def n(s):
    s = str(s).replace(",", "").replace("+", "").strip()
    try:
        return float(s)
    except ValueError:
        return 0.0


def trend(code):
    rows = get(f"https://m.stock.naver.com/api/stock/{code}/trend?pageSize=60")
    kst = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(hours=9)
    today = kst.strftime("%Y%m%d")
    out = []
    for r in rows:
        d = r["bizdate"]
        if d == today and kst.hour < 16:
            continue  # 장중 값은 아직 확정 전
        c = n(r["closePrice"])
        amt = lambda q: round(n(q) * c / 1e8, 1)
        out.append({"date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "close": c,
                    "f": amt(r["foreignerPureBuyQuant"]), "i": amt(r["organPureBuyQuant"]), "p": amt(r["individualPureBuyQuant"])})
    return sorted(out, key=lambda x: x["date"])


def jo(mv_eok):  # 억원 → 조원
    j = mv_eok / 10000
    return round(j, 1) if j < 100 else round(j)


# 1) 대상 종목 모으기
targets = {}
for mk, cnt in (("KOSPI", CFG.get("kospi_top", 20)), ("KOSDAQ", CFG.get("kosdaq_top", 10))):
    lst = get(f"https://m.stock.naver.com/api/stocks/marketValue/{mk}?page=1&pageSize={cnt}")["stocks"]
    for k, s in enumerate(lst):
        targets[s["itemCode"]] = {"code": s["itemCode"], "name": s["stockName"], "market": mk, "set": "big",
                                  "rank": k + 1, "mcap": jo(n(s["marketValue"]))}
for k, s in enumerate(CFG.get("mine", [])):
    targets.setdefault(s["code"], {"code": s["code"], "name": s["name"], "market": "", "set": "mine", "rank": 100 + k, "mcap": None})
    targets[s["code"]]["mine"] = True

sectors = get("https://m.stock.naver.com/api/stocks/industry?page=1&pageSize=100")["groups"]
members = {}
for g in sectors:
    st = []
    for pg in range(1, 5):
        r = get(f"https://m.stock.naver.com/api/stocks/industry/{g['no']}?page={pg}&pageSize=100")["stocks"]
        st += r
        if len(r) < 100:
            break
    st = [s for s in st if s.get("stockEndType") == "stock"]
    st.sort(key=lambda s: -n(s.get("marketValue")))
    members[g["no"]] = [s["itemCode"] for s in st[:TOP_PER_SECTOR]]
    for s in st[:TOP_PER_SECTOR]:
        if s["itemCode"] in targets and targets[s["itemCode"]]["mcap"] is None:
            targets[s["itemCode"]]["mcap"] = jo(n(s["marketValue"]))
    time.sleep(0.1)

# 2) 종목별 수급 받기 (동시에 여러 개)
codes = set(targets) | {c for v in members.values() for c in v}
data, fails = {}, []
with cf.ThreadPoolExecutor(6) as ex:
    fut = {ex.submit(trend, c): c for c in codes}
    for f in cf.as_completed(fut):
        c = fut[f]
        try:
            data[c] = f.result()
        except Exception:
            fails.append(c)

# 3) 저장
stocks = []
for t in sorted(targets.values(), key=lambda t: t["rank"]):
    for r in data.get(t["code"], []):
        stocks.append({**t, **r})
sec = []
for g in sectors:
    by = {}
    for c in members[g["no"]]:
        for r in data.get(c, []):
            a = by.setdefault(r["date"], [0.0, 0.0, 0.0])
            a[0] += r["f"]; a[1] += r["i"]; a[2] += r["p"]
    for d, (f, i, p) in sorted(by.items()):
        sec.append({"no": g["no"], "sector": g["name"], "n": len(members[g["no"]]), "date": d,
                    "f": round(f, 1), "i": round(i, 1), "p": round(p, 1)})
os.makedirs("data", exist_ok=True)
if len(data) < len(codes) * 0.5:
    raise SystemExit(f"too many fails: {len(fails)}/{len(codes)}")
json.dump(stocks, open("data/kr_flow_stocks.json", "w"), ensure_ascii=False, separators=(",", ":"))
json.dump(sec, open("data/kr_flow_sectors.json", "w"), ensure_ascii=False, separators=(",", ":"))
json.dump({"updated": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%SZ"), "codes": len(codes), "fails": fails},
          open("data/kr_flow_status.json", "w"), ensure_ascii=False)
print("stocks", len(stocks), "sectors", len(sec), "codes", len(codes), "fails", len(fails))
