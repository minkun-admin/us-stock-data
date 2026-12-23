"""국내 섹터 카드(테마차트 2번 국내 주식 탭)용 시세: 섹터마다 대표 5종목 + 대표 ETF. 네이버 증권.

입력: kr_sector.json  [{id, sector, etf, code, top:[{name, code}]}]
결과:
- data/kr_sec_prices.json  [{code, y, px}]  종목·연도마다 한 줄, 최근 약 5년.
    px = "MMDD,종가,시가-종가,고가-종가,저가-종가,거래량;..." (용량을 줄이려고 차이만 적는다)
- data/kr_sec_quotes.json  [{group, market, code, name, groupOrder, order, date, close, change, changePct,
    prevClose, currency, volRatio, mcap(조 원), fper, target, upside, recomm}]
한 종목을 못 받으면 이전 파일의 값을 그대로 둔다. 16시(한국) 전에는 그날 값을 쓰지 않는다.
"""
import concurrent.futures as cf, datetime, json, os, re, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
CFG = json.load(open("kr_sector.json", encoding="utf-8"))
NOW = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
KST = NOW + datetime.timedelta(hours=9)
START = (KST - datetime.timedelta(days=1900)).strftime("%Y%m%d")
END = KST.strftime("%Y%m%d")


def get(url, tries=3):
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read().decode("utf-8")
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(2 * (k + 1))


def num(s):
    try:
        return float(str(s).replace(",", "").replace("배", "").replace("원", "").strip())
    except ValueError:
        return None


def won(s):  # "12조 3,456억" -> 억 원
    s = str(s).replace(",", "")
    jo, eok = re.search(r"([\d.]+)조", s), re.search(r"([\d.]+)억", s)
    return (float(jo.group(1)) * 10000 if jo else 0) + (float(eok.group(1)) if eok else 0) or None


def extra(code, close):  # 시가총액, 추정PER, 목표주가, 투자의견
    d = json.loads(get(f"https://m.stock.naver.com/api/stock/{code}/integration"))
    b = json.loads(get(f"https://m.stock.naver.com/api/stock/{code}/basic"))
    info = {t.get("code"): t.get("value") for t in d.get("totalInfos") or []}
    cur, eps = num(b.get("closePrice")), num(info.get("cnsEps"))
    mv = won(info.get("marketValue") or (d.get("etfKeyIndicator") or {}).get("marketValue"))
    c = d.get("consensusInfo") or {}
    tg, rm = num(c.get("priceTargetMean")), num(c.get("recommMean"))
    out = {}
    if mv and cur:
        j = mv * close / cur / 10000
        out["mcap"] = round(j) if j >= 100 else round(j, 1) if j >= 10 else round(j, 2)
    if eps:
        out["fper"] = round(close / eps, 1)
    if tg:
        out["target"], out["upside"] = round(tg), round((tg / close - 1) * 100, 1)
    if rm:
        out["recomm"] = round(rm, 2)
    return out


def one(code):
    t = get(f"https://m.stock.naver.com/front-api/external/chart/domestic/info?symbol={code}&requestType=1&startTime={START}&endTime={END}&timeframe=day")
    rows = [(r[0], *(int(round(float(x))) for x in r[1:])) for r in re.findall(r'\["(\d{8})",\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)', t)]
    if KST.hour < 16:
        rows = [r for r in rows if r[0] != END]
    if len(rows) < 30:
        raise ValueError(f"일별 시세 {len(rows)}행")
    day = "-".join((rows[-1][0][:4], rows[-1][0][4:6], rows[-1][0][6:]))
    pl = json.loads(get(f"https://m.stock.naver.com/api/stock/{code}/price?pageSize=10&page=1"))
    q = next(r for r in pl if r["localTradedAt"][:10] == day)
    close, chg = num(q["closePrice"]), num(q["compareToPreviousClosePrice"])
    vs = [r[5] for r in rows]
    quote = {"date": day, "close": close, "change": chg, "changePct": num(q["fluctuationsRatio"]), "prevClose": close - chg, "currency": "KRW"}
    if sum(vs[-21:-1]) > 0:
        quote["volRatio"] = round(vs[-1] / (sum(vs[-21:-1]) / 20), 1)
    note = None
    try:
        quote.update(extra(code, close))
    except Exception as e:
        note = f"시총/PER: {e!r}"
    years = {}
    for d, o, h, l, c, v in rows:
        if min(o, h, l) <= 0:  # 거래정지일
            o = h = l = c
        years.setdefault(d[:4], []).append(f"{d[4:]},{c},{o - c},{h - c},{l - c},{v}")
    return {y: ";".join(p) for y, p in years.items()}, quote, note


def old(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else []


P, Q = "data/kr_sec_prices.json", "data/kr_sec_quotes.json"
want = {**{t["code"]: t["name"] for s in CFG for t in s["top"]}, **{s["code"]: s["etf"] for s in CFG}}
prevP, prevQ = {}, {r["code"]: r for r in old(Q)}
for r in old(P):
    prevP.setdefault(r["code"], {})[r["y"]] = r["px"]


def safe(code):
    try:
        return one(code)
    except Exception as e:
        return e


with cf.ThreadPoolExecutor(5) as ex:
    got = dict(zip(want, ex.map(safe, want)))
fails, prices, quote = [], [], {}
for code, g in got.items():
    if isinstance(g, Exception):
        fails.append(f"{want[code]}({code}): {g!r}")
        if code not in prevP or code not in prevQ:
            continue
        px, quote[code] = prevP[code], {k: v for k, v in prevQ[code].items() if k not in ("group", "market", "code", "name", "groupOrder", "order")}
    else:
        px, quote[code], note = g
        if note:
            fails.append(f"{want[code]}({code}) {note}")
    prices += [{"code": code, "y": y, "px": px[y]} for y in sorted(px)]
quotes = []
for gi, s in enumerate(CFG):
    for si, t in enumerate(s["top"] + [{"name": s["etf"], "code": s["code"]}]):
        if t["code"] in quote:
            quotes.append({"group": s["id"], "market": "KR", "code": t["code"], "name": t["name"], "groupOrder": gi, "order": si, **quote[t["code"]]})
print("종목", len(want), "받음", sum(not isinstance(g, Exception) for g in got.values()), "시세 줄", len(prices), "카드 줄", len(quotes))
print("실패:", fails or "없음")
if sum(not isinstance(g, Exception) for g in got.values()) < len(want) / 2:
    raise SystemExit("절반도 못 받아 저장하지 않음")
json.dump(prices, open(P, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
json.dump(quotes, open(Q, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
json.dump({"updated": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "date": max(q["date"] for q in quotes), "errors": fails}, open("data/kr_sector_status.json", "w", encoding="utf-8"), ensure_ascii=False)
print("크기", os.path.getsize(P), os.path.getsize(Q), max(q["date"] for q in quotes))
