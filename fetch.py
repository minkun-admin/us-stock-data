"""미국 종목 일별 시세를 받아 data/<세트>_prices.json, data/<세트>_quotes.json 으로 저장한다.

tickers.json 의 sets(예: etf, stock)마다 파일 두 개를 만든다.
- prices: [{group, code, date, close, o, h, l, v}, ...]  (날짜 오름차순)
- quotes: [{group, market, code, name, groupOrder, order, date, close, change,
            changePct, prevClose, currency, volRatio}, ...]
야후에서 실패하면 stooq 로 한 번 더 시도하고, 그래도 실패하면 이전 파일의 값을 그대로 둔다.
"""
import csv, datetime, io, json, os, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
CFG = json.load(open("tickers.json", encoding="utf-8"))
YEARS = CFG.get("years", 5)
START = (datetime.date.today() - datetime.timedelta(days=int(YEARS * 365.25) + 10)).isoformat()


def get(url):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8")


def yahoo_rows(t, rng):
    out = None
    for host in ("query1", "query2"):
        try:
            j = json.loads(get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{t}?range={rng}&interval=1d&includePrePost=false&events=div%2Csplit"))
            out = j["chart"]["result"][0]
            break
        except Exception as e:  # 다른 주소로 한 번 더
            err = e
            time.sleep(1)
    if out is None:
        raise err
    off = out["meta"].get("gmtoffset", 0)
    q = out["indicators"]["quote"][0]
    rows = []
    for i, ts in enumerate(out.get("timestamp") or []):
        c = q["close"][i]
        o, h, l, v = q["open"][i], q["high"][i], q["low"][i], q["volume"][i]
        if c is None and i == len(out["timestamp"]) - 1:
            # 장이 끝났는데 마지막 봉의 종가가 아직 비어 있으면 요약 정보(meta)의 종가로 채운다
            m = out["meta"]
            rend = ((m.get("currentTradingPeriod") or {}).get("regular") or {}).get("end") or 0
            same_day = datetime.datetime.utcfromtimestamp((m.get("regularMarketTime") or 0) + off).date() == datetime.datetime.utcfromtimestamp(ts + off).date()
            if m.get("regularMarketPrice") and same_day and (m.get("regularMarketTime") or 0) >= rend:
                c = m["regularMarketPrice"]
                h = h or m.get("regularMarketDayHigh")
                l = l or m.get("regularMarketDayLow")
                v = v or m.get("regularMarketVolume")
                o = o or (rows[-1][1] if rows else c)
        if c is None:
            continue
        local = datetime.datetime.utcfromtimestamp(ts + off)
        if local.hour >= 18:  # 선물은 긴 기간 응답에서 봉 시각이 '전날 저녁 18시(거래 시작)'로 찍혀 있어 실제 거래일은 다음 날이다
            local += datetime.timedelta(days=1)
        d = local.date().isoformat()
        rows.append((d, c, o or c, h or c, l or c, v or 0))
    return rows


def from_yahoo(t):
    # 긴 기간(5y) 응답에는 가장 최근 하루가 빠질 때가 있어서, 최근 1개월을 따로 받아 덮어쓴다
    rows = {r[0]: r for r in yahoo_rows(t, f"{YEARS}y")}
    try:
        time.sleep(0.3)
        rows.update({r[0]: r for r in yahoo_rows(t, "1mo")})
    except Exception:
        pass
    return list(rows.values())


def from_stooq(t):
    txt = get(f"https://stooq.com/q/d/l/?s={t.lower().replace('.', '-')}.us&i=d")
    rows = []
    for r in csv.DictReader(io.StringIO(txt)):
        try:
            rows.append((r["Date"], float(r["Close"]), float(r["Open"]), float(r["High"]), float(r["Low"]), float(r.get("Volume") or 0)))
        except (KeyError, ValueError):
            pass
    return rows


def fetch(t):
    for fn in (from_yahoo, from_stooq):
        try:
            rows = fn(t)
            rows = sorted({r[0]: r for r in rows if r[0] >= START}.values())
            if len(rows) >= 30:
                # 장중에 받은 '오늘' 줄은 아직 확정이 아니므로 뺀다 (미국 동부 기준 16시 전)
                et = datetime.datetime.utcnow() - datetime.timedelta(hours=5)
                if rows[-1][0] == et.date().isoformat() and et.hour < 16:
                    rows = rows[:-1]
                return rows, fn.__name__
        except Exception:
            pass
        time.sleep(1)
    return None, None


def r2(x):
    x = float(x)
    return round(x, 2) if abs(x) >= 1 else round(x, 4)


os.makedirs("data", exist_ok=True)
status = {"updated": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "fails": [], "sources": {}}
for set_id, groups in CFG["sets"].items():
    old_p, old_q = {}, {}
    try:
        for r in json.load(open(f"data/{set_id}_prices.json")):
            old_p.setdefault(r["code"], []).append(r)
        for r in json.load(open(f"data/{set_id}_quotes.json")):
            old_q[r["code"]] = r
    except Exception:
        pass
    prices, quotes = [], []
    for gi, g in enumerate(groups):
        for si, s in enumerate(g["stocks"]):
            t = s["code"]
            rows, src = fetch(t)
            time.sleep(0.4)
            if not rows:
                status["fails"].append(t)
                for r in old_p.get(t, []):
                    prices.append({**r, "group": g["id"]})
                if t in old_q:
                    quotes.append({**old_q[t], "group": g["id"], "name": s["name"], "groupOrder": gi, "order": si})
                continue
            status["sources"][t] = src
            for d, c, o, h, l, v in rows:
                prices.append({"group": g["id"], "code": t, "date": d, "close": r2(c), "o": r2(o), "h": r2(h), "l": r2(l), "v": int(v)})
            last, prev = rows[-1], rows[-2]
            q = {"group": g["id"], "market": "US", "code": t, "name": s["name"], "groupOrder": gi, "order": si,
                 "date": last[0], "close": round(last[1], 2), "change": round(last[1] - prev[1], 2),
                 "changePct": round((last[1] / prev[1] - 1) * 100, 2), "prevClose": round(prev[1], 2), "currency": "USD"}
            vs = [r[5] for r in rows]
            if len(vs) > 21 and sum(vs[-21:-1]) > 0:
                q["volRatio"] = round(vs[-1] / (sum(vs[-21:-1]) / 20), 1)
            quotes.append(q)
    json.dump(prices, open(f"data/{set_id}_prices.json", "w"), ensure_ascii=False, separators=(",", ":"))
    json.dump(quotes, open(f"data/{set_id}_quotes.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print(set_id, "prices", len(prices), "quotes", len(quotes))
# 단일 지표(다른 대시보드용): [{date, value}] 날짜 오름차순
for sid, sc in CFG.get("series", {}).items():
    rows, src = fetch(sc["symbol"])
    time.sleep(0.4)
    if not rows:
        status["fails"].append(sc["symbol"])
        continue
    status["sources"][sc["symbol"]] = src
    if sc["symbol"].endswith("-USD"):  # 코인은 UTC 날짜 기준, 아직 안 끝난 오늘 줄은 뺀다
        today = datetime.datetime.utcnow().date().isoformat()
        rows = [r for r in rows if r[0] < today]
    if sc["symbol"].endswith("=F"):  # 선물은 미국 동부 17시에 하루 거래가 끝나니, 그 전의 '오늘' 줄과 미래 날짜 줄은 뺀다
        et = datetime.datetime.utcnow() - datetime.timedelta(hours=5)
        rows = [r for r in rows if r[0] < et.date().isoformat() or (r[0] == et.date().isoformat() and et.hour >= 17)]
    if sc.get("freq") == "weekly":  # 주마다 마지막 거래일 하나만 남긴다
        wk = {}
        for r in rows:
            y, w, _ = datetime.date.fromisoformat(r[0]).isocalendar()
            wk[(y, w)] = r
        rows = sorted(wk.values())
    start = (datetime.date.today() - datetime.timedelta(days=sc.get("days", 1195))).isoformat()
    dp = sc.get("dp", 2)
    out = [{"date": r[0], "value": (round(r[1]) if dp == 0 else round(r[1], dp))} for r in rows if r[0] >= start]
    json.dump(out, open(f"data/series_{sid}.json", "w"), separators=(",", ":"))
    print(sid, len(out), out[-1])
json.dump(status, open("data/status.json", "w"), ensure_ascii=False, indent=1)
print("fails", status["fails"])
