"""시장 상태(레짐) 판단: 윌리엄 오닐(IBD)식 분배일·FTD 규칙을 국내·미국에 적용한다.

입력
- 미국: data/index_prices.json(^GSPC, ^IXIC), data/etf_prices.json(섹터), data/stock_prices.json(테마 그룹)
- 국내: 네이버 증권에서 코스피·코스닥 지수, kr_regime.json 의 섹터 ETF·테마 종목 일봉을 직접 받는다
출력: data/regime.json  [{mkt, date, ...}]  하루 한 줄

규칙(요약)
- 분배일(DD): 지수가 0.2% 이상 내렸고 거래량이 전날보다 많은 날 = 1, 1.5% 이상 급락이면 1.5
  정체일: 0~0.4% 상승에 그쳤는데 거래량이 늘고 종가가 그날 범위 아래쪽 절반 = 0.5
  25거래일이 지나거나, 지수가 그날 종가보다 5% 넘게 오르면 사라진다. 두 지수 중 큰 값을 쓴다.
- 상승 확인(CU) → 압박(UP): 가중 DD 5 이상, 또는 두 지수가 모두 50일선 아래
- 압박/상승 → 조정(MC): 가중 DD 7 이상, 또는 지수가 최근 60일 고점보다 8% 넘게 빠지고 50일선 아래
- 압박(UP) → 재개(UR): 가중 DD 4 이하이고 두 지수가 모두 50일선 위
- 조정(MC) → 반등 시도(RA): 저점 뒤 처음 오른 날이 1일째. 저점을 깨면 다시 조정
- 반등 시도 → 상승 확인(CU): 4일째 이후 지수가 기준(미국 1.2%, 국내 1.5%) 이상 오르고 거래량이 전날보다 많은 날(FTD)
  FTD가 나오면 그 전의 분배일은 지운다.
"""
import datetime, json, re, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
BAND = {"CU": (80, 100), "UR": (60, 80), "UP": (40, 60), "RA": (20, 40), "MC": (0, 25)}
GREEN = ("CU", "UR")


def get(u):
    for k in range(3):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf-8")
        except Exception:
            if k == 2:
                raise
            time.sleep(2)


def naver_daily(code, days=900):
    end = datetime.date.today()
    start = end - datetime.timedelta(days=days)
    t = get(f"https://m.stock.naver.com/front-api/external/chart/domestic/info?symbol={code}&requestType=1"
            f"&startTime={start:%Y%m%d}&endTime={end:%Y%m%d}&timeframe=day")
    rows = []
    for r in re.findall(r'\["(\d{8})",\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)', t):
        d = f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:]}"
        o, h, l, c, v = map(float, r[1:6])
        rows.append({"date": d, "o": o or c, "h": h or c, "l": l or c, "c": c, "v": v})
    kst = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=9)
    if rows and rows[-1]["date"] == kst.strftime("%Y-%m-%d") and kst.hour < 16:
        rows = rows[:-1]  # 장중 값 제외
    return rows


def sma(xs, n):
    out, s = [], 0.0
    for i, x in enumerate(xs):
        s += x
        if i >= n:
            s -= xs[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def dd_series(rows):
    """날마다 그날까지 살아 있는 가중 분배일 합."""
    active, out = [], []
    for i, r in enumerate(rows):
        if i > 0:
            p = rows[i - 1]
            pct = r["c"] / p["c"] - 1
            w = 0
            if pct <= -0.002 and r["v"] > p["v"]:
                w = 1.5 if pct <= -0.015 else 1
            elif 0 <= pct <= 0.004 and r["v"] > p["v"] and r["h"] > r["l"] and (r["c"] - r["l"]) / (r["h"] - r["l"]) < 0.5:
                w = 0.5
            if w:
                active.append([i, r["c"], w])
        active = [a for a in active if i - a[0] < 25 and r["c"] < a[1] * 1.05]
        out.append(active)
    return out


def acc_series(rows):
    """날마다 그날까지 살아 있는 가중 매집일(큰손이 산 흔적) 합.
    지수가 0.2% 이상 올랐고 거래량이 전날보다 많은 날 = 1, 1.5% 이상 급등이면 1.5.
    25거래일이 지나거나 지수가 그날 종가보다 5% 넘게 빠지면 사라진다."""
    active, out = [], []
    for i, r in enumerate(rows):
        if i > 0:
            p = rows[i - 1]
            pct = r["c"] / p["c"] - 1
            if pct >= 0.002 and r["v"] > p["v"]:
                active.append([i, r["c"], 1.5 if pct >= 0.015 else 1])
        active = [a for a in active if i - a[0] < 25 and r["c"] > a[1] * 0.95]
        out.append(sum(a[2] for a in active))
    return out


def ma_state(closes):
    """종가 목록 → 날마다 '강세'(+1)/'침체'(-1)/그 외(0). 50일선 위·50일선 오름 = 강세, 아래·내림 = 침체."""
    m = sma(closes, 50)
    st = []
    for i, c in enumerate(closes):
        if m[i] is None or i < 5 or m[i - 5] is None:
            st.append(0)
        elif c > m[i] and m[i] > m[i - 5]:
            st.append(1)
        elif c < m[i] and m[i] < m[i - 5]:
            st.append(-1)
        else:
            st.append(0)
    return st


def breadth(series_by_name, dates):
    """{이름: {date: close}} → 날짜별 (침체 수, 강세 수, 전체 수)."""
    res = {d: [0, 0, 0] for d in dates}
    for closes in series_by_name.values():
        ds = sorted(closes)
        st = dict(zip(ds, ma_state([closes[d] for d in ds])))
        last = 0
        for d in dates:
            if d in st:
                last = st[d]
            elif d < ds[0]:
                continue
            res[d][2] += 1
            if last < 0:
                res[d][0] += 1
            elif last > 0:
                res[d][1] += 1
    return res


def theme_closes(groups):
    """그룹(테마)마다 구성 종목을 첫날=1로 맞춘 동일가중 지수."""
    out = {}
    for name, members in groups.items():
        norm = {}
        for closes in members:
            ds = sorted(closes)
            if not ds:
                continue
            b = closes[ds[0]]
            for d in ds:
                norm.setdefault(d, []).append(closes[d] / b)
        out[name] = {d: sum(v) / len(v) for d, v in norm.items() if len(v) >= max(1, len(members) // 2)}
    return out


def run(mkt, A, B, ftd_pct, sectors, themes, keep_days=520):
    da = {r["date"]: r for r in A}
    db = {r["date"]: r for r in B}
    dates = [d for d in sorted(da) if d in db]
    A = [da[d] for d in dates]
    B = [db[d] for d in dates]
    out = []
    ma = {k: (sma([r["c"] for r in X], 50), sma([r["c"] for r in X], 200), sma([r["v"] for r in X], 50)) for k, X in (("a", A), ("b", B))}
    dda, ddb = dd_series(A), dd_series(B)
    aca, acb = acc_series(A), acc_series(B)
    cleared = -1  # FTD 이후 그 전 분배일은 무시
    br_s, br_t = breadth(sectors, dates), breadth(theme_closes(themes), dates)
    state, since = "MC", dates[0]
    rally = {"a": None, "b": None}  # [저점 종가, 1일째 index]
    low = {"a": None, "b": None}
    last_ftd = None
    gs = None  # 상승 확인이 시작된 index
    peak = {"a": 0, "b": 0}
    flow = {"a": 0, "b": 0}  # FTD 때의 반등 저점
    for i, d in enumerate(dates):
        wa = sum(x[2] for x in dda[i] if x[0] > cleared)
        wb = sum(x[2] for x in ddb[i] if x[0] > cleared)
        dd = max(wa, wb)
        a50, b50 = ma["a"][0][i], ma["b"][0][i]
        below_a = a50 is not None and A[i]["c"] < a50
        below_b = b50 is not None and B[i]["c"] < b50
        ftd = False
        prev = state
        if state in ("CU", "UR", "UP"):
            peak["a"] = max(peak["a"], A[i]["c"]); peak["b"] = max(peak["b"], B[i]["c"])
            crash = (A[i]["c"] < peak["a"] * 0.92 and below_a) or (B[i]["c"] < peak["b"] * 0.92 and below_b)
            failed = A[i]["c"] < flow["a"] and B[i]["c"] < flow["b"]  # 두 지수 모두 반등 저점 아래 = FTD 실패
            if dd >= 7 or crash or failed:
                state = "MC"
                low = {"a": A[i]["c"], "b": B[i]["c"]}
                rally = {"a": None, "b": None}
            elif state in GREEN and (dd >= 5 or (below_a and below_b and i - gs >= 10)):
                state = "UP"
            elif state == "UP" and dd <= 4 and not below_a and not below_b:
                state = "UR"
        else:
            for k, X in (("a", A), ("b", B)):
                c = X[i]["c"]
                if low[k] is None or c < low[k]:
                    low[k] = c
                    rally[k] = None  # 저점 갱신 = 반등 실패
                    continue
                if rally[k] is None and i > 0 and c > X[i - 1]["c"]:
                    rally[k] = i
                if rally[k] is not None and i - rally[k] >= 3 and i > 0:
                    pct = c / X[i - 1]["c"] - 1
                    if pct >= ftd_pct and X[i]["v"] > X[i - 1]["v"]:
                        ftd = True
            newhigh = i >= 60 and A[i]["c"] >= max(r["c"] for r in A[i - 59: i + 1]) and not below_a and not below_b
            if not ftd and newhigh:
                # FTD 없이도 두 지수가 50일선 위 + 대표 지수 60일 신고가면 상승 재개로 본다
                state = "UR"
                cleared = i
                dd = 0
                gs = i
                peak = {"a": A[i]["c"], "b": B[i]["c"]}
                flow = {"a": low["a"] or 0, "b": low["b"] or 0}
            elif ftd:
                state = "CU"
                cleared = i
                last_ftd = d
                dd = 0
                gs = i
                peak = {"a": A[i]["c"], "b": B[i]["c"]}
                flow = {"a": low["a"], "b": low["b"]}
            else:
                state = "RA" if (rally["a"] is not None or rally["b"] is not None) else "MC"
        if state != prev:
            since = d
        if cleared == i:
            wa = wb = 0
        s_w, s_s, s_n = br_s[d]
        t_w, t_s, t_n = br_t[d]
        l1 = -10 if state in GREEN and (dd >= 4 or below_a) else 0
        l2 = -10 if state in GREEN and s_n and s_w / s_n >= 0.5 else 0
        l3 = -10 if state in GREEN and t_n and t_w / t_n >= 0.5 else 0
        lo, hi = BAND[state]
        ded = l1 + l2 + l3
        lo, hi = max(0, lo + ded), max(0, hi + ded)
        r2 = lambda x: None if x is None else round(x, 2)
        out.append({"mkt": mkt, "date": d, "st": state, "since": since, "ftd": 1 if ftd else 0, "lastFtd": last_ftd,
                    "lo": lo, "hi": hi, "l1": l1, "l2": l2, "l3": l3,
                    "ac": r2(A[i]["c"]), "av": A[i]["v"], "a50": r2(a50), "a200": r2(ma["a"][1][i]), "avm": r2(ma["a"][2][i]), "add": wa, "aac": aca[i],
                    "bc": r2(B[i]["c"]), "bv": B[i]["v"], "b50": r2(b50), "b200": r2(ma["b"][1][i]), "bvm": r2(ma["b"][2][i]), "bdd": wb, "bac": acb[i],
                    "sw": s_w, "ss": s_s, "sn": s_n, "tw": t_w, "ts": t_s, "tn": t_n})
    return out[-keep_days:]


def closes_from(path, key="code"):
    by = {}
    for r in json.load(open(path)):
        by.setdefault(r[key], {})[r["date"]] = r["close"]
    return by


def group_members(path):
    by, grp = {}, {}
    for r in json.load(open(path)):
        by.setdefault(r["code"], {})[r["date"]] = r["close"]
        grp.setdefault(r["group"], set()).add(r["code"])
    return {g: [by[c] for c in cs] for g, cs in grp.items()}


result, errs = [], []
# 미국
try:
    idx = {}
    for r in json.load(open("data/index_prices.json")):
        idx.setdefault(r["code"], []).append({"date": r["date"], "o": r["o"], "h": r["h"], "l": r["l"], "c": r["close"], "v": r["v"]})
    sec = {k: v for k, v in closes_from("data/etf_prices.json").items()}
    th = group_members("data/stock_prices.json")
    th = {g: m for g, m in th.items() if not g.endswith("_idx")}
    result += run("US", idx["^GSPC"], idx["^IXIC"], 0.012, sec, th)
except Exception as e:
    errs.append(f"US: {e}")
# 국내
try:
    cfg = json.load(open("kr_regime.json", encoding="utf-8"))
    A, B = naver_daily("KOSPI"), naver_daily("KOSDAQ")
    sec = {}
    for s in cfg["sectors"]:
        rows = naver_daily(s["code"])
        sec[s["code"]] = {r["date"]: r["c"] for r in rows}
        time.sleep(0.3)
    th = {}
    for g in cfg["themes"]:
        mem = []
        for s in g["stocks"]:
            rows = naver_daily(s["code"])
            mem.append({r["date"]: r["c"] for r in rows})
            time.sleep(0.3)
        th[g["id"]] = mem
    result += run("KR", A, B, 0.015, sec, th)
except Exception as e:
    errs.append(f"KR: {e}")
if not result:
    raise SystemExit("; ".join(errs))
json.dump(result, open("data/regime.json", "w"), ensure_ascii=False, separators=(",", ":"))
json.dump({"updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "errors": errs},
          open("data/regime_status.json", "w"), ensure_ascii=False)
for m in ("US", "KR"):
    rs = [r for r in result if r["mkt"] == m]
    if rs:
        L = rs[-1]
        print(m, L["date"], L["st"], "since", L["since"], "band", L["lo"], L["hi"], "dd", L["add"], L["bdd"], "lastFTD", L["lastFtd"],
              "sec", L["sw"], L["ss"], L["sn"], "theme", L["tw"], L["ts"], L["tn"])
print("errors", errs)
