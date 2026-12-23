"""한국 섹터별 흐름(당일): 섹터 대표 ETF의 장중 흐름과 대표 5종목 등락률을 네이버 증권에서 받는다.

입력: kr_sector.json  [{sector, etf, code, top:[{name, code}]}]  (첫 줄은 시장 전체)
결과: data/kr_sector.json
  [{no, sector, etf, code, date, prev, close, rate, px:[["0900", 가격], ...], top:[{name, code, rate}]}]
  prev=전 거래일 종가, rate=전일 대비 등락률(%). 장이 끝난 가장 최근 거래일만 쓴다(장중에 돌면 전 거래일).
"""
import concurrent.futures as cf, datetime, json, re, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
CFG = json.load(open("kr_sector.json", encoding="utf-8"))
NOW = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
KST = NOW + datetime.timedelta(hours=9)
STEP = 3  # 분


def get(url, tries=3):
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read().decode("utf-8", "replace")
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(1.5 * (k + 1))


def n(s):
    return float(str(s).replace(",", "").replace("+", "").strip())


def daily(code):  # {날짜: (종가, 등락률, 전일 종가)}
    rows = json.loads(get(f"https://m.stock.naver.com/api/stock/{code}/price?pageSize=10&page=1"))
    rows = sorted(rows, key=lambda r: r["localTradedAt"][:10], reverse=True)
    out = {}
    for a, b in zip(rows, rows[1:]):
        out[a["localTradedAt"][:10]] = (n(a["closePrice"]), n(a["fluctuationsRatio"]), n(b["closePrice"]))
    return out


def minutes(code, day):  # [(HHMM, 가격)]
    d = day.replace("-", "")
    err = ""
    try:
        r = json.loads(get(f"https://api.stock.naver.com/chart/domestic/item/{code}/minute?startDateTime={d}0900&endDateTime={d}1530"))
        pts = [(str(x["localDateTime"])[8:12], float(x["currentPrice"])) for x in r if str(x["localDateTime"])[:8] == d]
        if len(pts) > 1:
            return pts
        err = f"api {len(r)}행"
    except Exception as e:
        err = f"api {e!r}"
    t = get(f"https://fchart.stock.naver.com/siseJson.naver?symbol={code}&requestType=1&startTime={d}0900&endTime={d}1530&timeframe=minute")
    pts = []
    for m in re.finditer(r'\[\s*"(\d{12})"([^\]]*)\]', t):
        v = [x.strip() for x in m.group(2).split(",")]
        c = v[4] if len(v) > 4 else ""
        if m.group(1)[:8] == d and re.fullmatch(r"[\d.]+", c):
            pts.append((m.group(1)[8:12], float(c)))
    if len(pts) < 2:
        raise RuntimeError(f"{err} / fchart {len(pts)}행: {t[:120]!r}")
    return pts


def thin(pts):  # STEP분마다 마지막 값 + 최고·최저·끝 점은 꼭 남긴다
    pts = sorted(p for p in dict(pts).items() if "0900" <= p[0] <= "1530")
    hi, lo = max(pts, key=lambda p: p[1]), min(pts, key=lambda p: p[1])
    keep = {}
    for t, v in pts:
        keep[(int(t[:2]) * 60 + int(t[2:])) // STEP] = (t, v)
    return [list(p) for p in sorted(set(keep.values()) | {hi, lo, pts[0], pts[-1]})]


def name_of(code):
    return json.loads(get(f"https://m.stock.naver.com/api/stock/{code}/basic"))["stockName"]


codes = sorted({s["code"] for s in CFG} | {t["code"] for s in CFG for t in s["top"]})
want = {**{t["code"]: t["name"] for s in CFG for t in s["top"]}, **{s["code"]: s["etf"] for s in CFG}}
with cf.ThreadPoolExecutor(6) as ex:
    def safe(f, *a):
        try:
            return f(*a)
        except Exception as e:
            return e
    D = dict(zip(codes, ex.map(lambda c: safe(daily, c), codes)))
    N = dict(zip(codes, ex.map(lambda c: safe(name_of, c), codes)))
errors = [f"{want[c]}({c}): {D[c]!r}" for c in codes if isinstance(D[c], Exception)]
norm = lambda s: re.sub(r"[\s().]", "", str(s)).upper()
diff = [f"{c}: 설정 {want[c]} / 네이버 {N[c]}" for c in codes if norm(N[c]) != norm(want[c])]
print("이름이 다른 종목:", diff or "없음")

base = D[CFG[0]["code"]]
if isinstance(base, Exception):
    raise SystemExit(f"시장 대표 ETF를 못 받음: {base!r}")
done = KST.strftime("%H%M") >= "1545"
day = max(d for d in base if d < KST.strftime("%Y-%m-%d") or (done and d == KST.strftime("%Y-%m-%d")))
rows = []
for k, s in enumerate(CFG):
    d = D[s["code"]]
    if isinstance(d, Exception) or day not in d:
        errors.append(f"{s['etf']}: {day} 일별 시세 없음")
        continue
    close, rate, prev = d[day]
    try:
        px = thin(minutes(s["code"], day))
    except Exception as e:
        errors.append(f"{s['etf']} 장중: {e}")
        px = []
    top = []
    for t in s["top"]:
        q = D[t["code"]]
        top.append({"name": t["name"], "code": t["code"], "rate": None if isinstance(q, Exception) or day not in q else q[day][1]})
    rows.append({"no": k, "sector": s["sector"], "etf": s["etf"], "code": s["code"], "date": day, "prev": prev, "close": close, "rate": rate, "px": px, "top": top})
    print(s["sector"], s["etf"], day, close, rate, "점", len(px), px[:1], px[-1:])
print("오류:", errors or "없음")
if len([r for r in rows if len(r["px"]) > 1]) < len(CFG) * 0.7:
    raise SystemExit("장중 데이터를 못 받은 섹터가 너무 많아 저장하지 않음")
json.dump(rows, open("data/kr_sector.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
json.dump({"updated": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "date": day, "errors": errors}, open("data/kr_sector_status.json", "w", encoding="utf-8"), ensure_ascii=False)
