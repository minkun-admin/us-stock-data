"""공포·탐욕 지수와 풋콜레이쇼 (테마차트 6번 탭 '시장상태'용)

CNN 공포·탐욕 지수는 자동 접속을 막아 두어서 쓰지 않는다. 대신 CNN과 비슷한 재료로 코스피·코스닥·미국을 같은 방법으로 직접 계산한다.

재료(각각 0~100점, 최근 1년(252거래일) 중 몇 번째로 높은지) → 평균 = 지수
  mom  지수가 125일 평균보다 얼마나 위인지
  hl   52주 신고가 종목 비율 − 신저가 종목 비율 (5일 평균)
  brd  오른 종목 거래대금 − 내린 종목 거래대금 비율 (10일 합)
  vol  변동성이 50일 평균보다 얼마나 큰지 (미국 VIX, 코스피 VKOSPI, 코스닥은 20일 실제 변동성) → 클수록 공포
  safe 20일 수익률: 주식 − 국채 ETF
  pc   풋콜레이쇼 5일 평균 → 클수록 공포
  junk 20일 수익률: 위험한 회사채(HYG) − 튼튼한 회사채(LQD), 미국만

풋콜레이쇼: 미국 = CBOE 공식 일별 통계, 국내 = 공공데이터포털 금융위원회_파생상품시세정보(GitHub Secret 'DATA_GO_KR_KEY' 있을 때만)
출력: data/fear.json [{mkt, date, s, 재료별 점수, pcr 그날 풋콜, pc5 5일 평균, pce 미국 개별주식, vx 변동성 값}], data/fear_status.json, 캐시 data/fear_pc.json
"""
import datetime as dt, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
P = lambda n: os.path.join(ROOT, "data", n)
LOOK, SHOW = 252, 504
errors = []
UA = {"User-Agent": "Mozilla/5.0"}


def log(*a):
    print(*a, flush=True)


def jload(n, d):
    return json.load(open(P(n), encoding="utf-8")) if os.path.exists(P(n)) else d


def jsave(n, o):
    json.dump(o, open(P(n), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))


def get(u):
    for k in range(3):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf-8")
        except Exception:
            if k == 2:
                raise
            time.sleep(2)


def naver_daily(code, days=900):
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    t = get(f"https://m.stock.naver.com/front-api/external/chart/domestic/info?symbol={code}&requestType=1"
            f"&startTime={start:%Y%m%d}&endTime={end:%Y%m%d}&timeframe=day")
    rows = []
    for r in re.findall(r'\["(\d{8})",\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)', t):
        d = f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:]}"
        o, h, l, c, v = map(float, r[1:6])
        rows.append({"date": d, "o": o or c, "h": h or c, "l": l or c, "c": c, "v": v})
    kst = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)
    if rows and rows[-1]["date"] == kst.strftime("%Y-%m-%d") and kst.hour < 16:
        rows = rows[:-1]  # 장중 값 제외
    return rows


def rank(s):
    """그날 값이 최근 1년 중 몇 % 위치인지(0~100)."""
    return s.rolling(LOOK, min_periods=120).rank(pct=True) * 100


def build(idx, close, value, vol, bond, pc=None, junk=None):
    """지수 종가, 종목별 종가·거래대금, 변동성, 국채 ETF → 날마다 점수표"""
    days = idx.index
    close, value = close.reindex(days), value.reindex(days)
    d = pd.DataFrame(index=days)
    d["px"] = idx
    d["r_mom"] = (idx / idx.rolling(125).mean() - 1) * 100
    hi, lo = close.rolling(LOOK, min_periods=200).max(), close.rolling(LOOK, min_periods=200).min()
    n = hi.notna().sum(axis=1).replace(0, np.nan)
    d["r_hl"] = (((close >= hi) & hi.notna()).sum(axis=1) - ((close <= lo) & lo.notna()).sum(axis=1)).div(n).mul(100).rolling(5).mean()
    ch = close.diff()
    up, dn = value.where(ch > 0).sum(axis=1), value.where(ch < 0).sum(axis=1)
    d["r_brd"] = (up.rolling(10).sum() - dn.rolling(10).sum()) / (up.rolling(10).sum() + dn.rolling(10).sum()) * 100
    vol = vol.reindex(days).ffill(limit=5)
    d["r_vol"] = vol
    b = bond.reindex(days).ffill()
    d["r_safe"] = (idx.pct_change(20) - b.pct_change(20)) * 100
    d["mom"], d["hl"], d["brd"], d["safe"] = rank(d.r_mom), rank(d.r_hl), rank(d.r_brd), rank(d.r_safe)
    d["vol"] = 100 - rank(vol / vol.rolling(50).mean())
    parts = ["mom", "hl", "brd", "vol", "safe"]
    if pc is not None and len(pc) >= 130:
        d["pcr"] = pc.reindex(days)
        d["pc5"] = d.pcr.rolling(5, min_periods=3).mean()
        d["pc"] = 100 - rank(d.pc5)
        parts.append("pc")
    elif pc is not None and len(pc):
        d["pcr"] = pc.reindex(days)
        d["pc5"] = d.pcr.rolling(5, min_periods=3).mean()
    if junk is not None:
        d["r_junk"] = junk.reindex(days).ffill()
        d["junk"] = rank(d.r_junk)
        parts.append("junk")
    ok = d[parts].notna().sum(axis=1) >= 4
    d["s"] = d[parts].mean(axis=1).where(ok)
    return d[d.s.notna()].tail(SHOW)


# ---------- 국내 ----------
def top_codes(market, n):
    out, page = [], 1
    while len(out) < n:
        st = json.loads(get(f"https://m.stock.naver.com/api/stocks/marketValue/{market}?page={page}&pageSize=100"))["stocks"]
        if not st:
            break
        out += [s["itemCode"] for s in st if s.get("stockEndType") == "stock"]
        page += 1
    return out[:n]


def frame(codes):
    with ThreadPoolExecutor(6) as ex:
        def one(c):
            try:
                return c, naver_daily(c, 1500)
            except Exception:
                return c, []
        got = {c: r for c, r in ex.map(one, codes) if len(r) > 60}
    if len(got) < len(codes) * 0.8:
        raise RuntimeError(f"종목 시세가 너무 적어요 {len(got)}/{len(codes)}")
    ix = lambda r, k: pd.Series([x[k] for x in r], index=[x["date"] for x in r])
    close = pd.DataFrame({c: ix(r, "c") for c, r in got.items()}).sort_index()
    value = pd.DataFrame({c: ix(r, "c") * ix(r, "v") for c, r in got.items()}).sort_index()
    return close, value


def series(code):
    r = naver_daily(code, 1500)
    return pd.Series([x["c"] for x in r], index=[x["date"] for x in r])


def korea(pcs):
    bond, out = series("148070"), {}  # KIWOOM 국고채10년
    for mkt, n in (("KOSPI", 200), ("KOSDAQ", 150)):
        try:
            idx = series(mkt)
            close, value = frame(top_codes(mkt, n))
            vol = idx.pct_change().rolling(20).std() * np.sqrt(252) * 100
            if mkt == "KOSPI":
                try:
                    v = vkospi()
                    vol = vol if v is None else v
                except Exception as e:
                    errors.append(f"VKOSPI: {e}")
            out[mkt] = build(idx, close, value, vol, bond, pcs.get(mkt))
        except Exception as e:
            errors.append(f"{mkt}: {e}")
    return out


# ---------- 미국 ----------
def us_last_day():
    """장이 끝난 마지막 날(뉴욕 시간). 장중에 돌면 오늘 값은 뺀다."""
    now = dt.datetime.now(ZoneInfo("America/New_York"))
    return (now.date() if now.hour * 60 + now.minute >= 16 * 60 + 30 else now.date() - dt.timedelta(days=1)).isoformat()


def usa(pc):
    import yfinance as yf
    uni = [t for t in json.load(open(os.path.join(ROOT, "compare", "universe.json"), encoding="utf-8"))]
    start = (dt.date.today() - dt.timedelta(days=1500)).isoformat()
    m = yf.download(["^GSPC", "^VIX", "IEF", "HYG", "LQD"], start=start, auto_adjust=True, progress=False)["Close"]
    m.index = [str(x)[:10] for x in m.index]
    cs, vs = [], []
    for i in range(0, len(uni), 100):
        q = yf.download(uni[i:i + 100], start=start, auto_adjust=True, progress=False, threads=4)
        cs.append(q["Close"]); vs.append(q["Close"] * q["Volume"])
        time.sleep(2)
    close, value = pd.concat(cs, axis=1).dropna(axis=1, how="all"), pd.concat(vs, axis=1)
    if close.shape[1] < len(uni) * 0.7:
        raise RuntimeError(f"미국 종목 시세가 너무 적어요 {close.shape[1]}/{len(uni)}")
    close.index = [str(x)[:10] for x in close.index]; value.index = [str(x)[:10] for x in value.index]
    idx = m["^GSPC"].dropna()
    idx = idx[idx.index <= us_last_day()]
    junk = (m["HYG"].pct_change(20) - m["LQD"].pct_change(20)) * 100
    return build(idx, close, value, m["^VIX"], m["IEF"], pc, junk)


def cboe(cache):
    """CBOE 공식 일별 풋콜레이쇼(전체·개별주식). 받은 날은 캐시에 두고 새 날만 받는다."""
    have = cache.setdefault("US", {})
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(end=dt.date.today(), periods=LOOK + SHOW + 20)]
    todo = [d for d in days if d not in have and d <= us_last_day()]

    def one(d):
        try:
            r = urllib.request.Request(f"https://cdn.cboe.com/data/us/options/market_statistics/daily/{d}_daily_options", headers={"User-Agent": "stock-data-bot/1.0"})
            q = {x["name"]: float(x["value"]) for x in json.load(urllib.request.urlopen(r, timeout=20))["ratios"]}
            time.sleep(0.2)
            return d, [q["TOTAL PUT/CALL RATIO"], q["EQUITY PUT/CALL RATIO"]]
        except urllib.error.HTTPError as e:
            return d, "none" if e.code in (403, 404) else None
        except Exception:
            return d, None

    with ThreadPoolExecutor(3) as ex:
        for d, v in ex.map(one, todo):
            if v == "none":
                if (dt.date.today() - dt.date.fromisoformat(d)).days > 5:
                    have[d] = None  # 휴장일
            elif v and v[0] > 0:
                have[d] = v
    return pd.Series({d: v[0] for d, v in sorted(have.items()) if v}, dtype=float), pd.Series({d: v[1] for d, v in sorted(have.items()) if v}, dtype=float)


def main():
    cache, res = jload("fear_pc.json", {}), {}
    tot = eq = None
    try:
        tot, eq = cboe(cache)
        log("CBOE 풋콜", len(tot), tot.tail(2).to_dict())
        if len(tot) < 130:
            errors.append(f"미국 풋콜레이쇼가 {len(tot)}일치뿐이에요")
    except Exception as e:
        errors.append(f"미국 풋콜: {e}")
    pcs = {}
    try:
        pcs = kr_putcall(cache)
    except Exception as e:
        errors.append(f"국내 풋콜: {e}")
    jsave("fear_pc.json", cache)
    res.update(korea(pcs))
    try:
        res["US"] = usa(tot)
        if eq is not None and len(eq):
            res["US"]["pce"] = eq.reindex(res["US"].index)
    except Exception as e:
        errors.append(f"미국: {e}")
    old, rows = jload("fear.json", []), []
    for mkt in ("KOSPI", "KOSDAQ", "US"):
        d = res.get(mkt)
        if d is None or not len(d):
            rows += [r for r in old if r["mkt"] == mkt]  # 못 받으면 이전 값 유지
            continue
        cols = ["s", "mom", "hl", "brd", "vol", "safe", "pc", "junk", "r_vol", "pcr", "pc5", "pce"]
        for date, r in d.iterrows():
            o = {"mkt": mkt, "date": date}
            for c in cols:
                v = r.get(c)
                o["vx" if c == "r_vol" else c] = None if v is None or pd.isna(v) else round(float(v), 2 if c in ("pcr", "pc5", "pce") else 1)
            rows.append(o)
        log(mkt, len(d), rows[-1])
    if not rows:
        sys.exit("데이터를 하나도 만들지 못했어요: " + "; ".join(errors))
    jsave("fear.json", rows)
    jsave("fear_status.json", {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "errors": errors,
                               "krPutCall": {k: len(v) for k, v in pcs.items()}})
    log("오류", errors)


# ---------- 국내 풋콜레이쇼 (공공데이터포털) ----------
KR_API = "https://apis.data.go.kr/1160100/"
KR_FILL = 260  # 한 번 실행에 새로 채우는 최대 날 수
KR_SEC = 720  # 옛날 값 채우기에 쓰는 최대 시간(초). 서버가 느리면 여기서 멈추고 다음 실행이 이어서 받는다
KR_MIN = 500   # 하루 거래량(계약)이 이보다 적으면 비율이 튀어서 쓰지 않는다


def kr_key():
    return urllib.parse.unquote(os.environ.get("DATA_GO_KR_KEY", "").strip())


def kr_get(path, rows=10000, **p):
    """공공데이터포털에서 전체 줄을 받는다. 덜 받았으면 오류(반쪽 자료로 계산하지 않는다)."""
    key, err = kr_key(), None
    q = urllib.parse.urlencode({"serviceKey": key, "resultType": "json", "numOfRows": rows, "pageNo": 1, **p})
    for k in range(4):
        try:
            t = urllib.request.urlopen(urllib.request.Request(f"{KR_API}{path}?{q}", headers={"User-Agent": "stock-data-bot/1.0"}), timeout=60).read().decode("utf-8")
            r = json.loads(t)["response"]
            if r["header"]["resultCode"] != "00":
                raise RuntimeError(str(r["header"].get("resultMsg")))
            it = (r["body"].get("items") or {}).get("item") or []
            it = it if isinstance(it, list) else [it]
            n = int(r["body"].get("totalCount") or 0)
            if len(it) < n:
                raise RuntimeError(f"{n}줄 중 {len(it)}줄만 받음")
            return it
        except urllib.error.HTTPError as e:
            m = re.search(r'returnAuthMsg"?\s*[:>]\s*"?([^"<]+)', e.read().decode("utf-8", "replace"))
            err = f"HTTP {e.code} {m.group(1) if m else ''}"
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
        time.sleep(2 * (k + 1))
    raise RuntimeError(err.replace(key, "***"))


def kr_day(items):
    """거래량을 더해 풋 ÷ 콜. 미니코스피200은 크기가 5분의 1이라 그만큼만 센다."""
    v = {"C": 0.0, "P": 0.0}
    for x in items:
        n = str(x.get("itmsNm") or "")
        m = re.search(r"\s([CP])\s", n)
        side = m.group(1) if m else {"KR42": "C", "KR43": "P", "KR4B": "C", "KR4C": "P"}.get(str(x.get("isinCd") or "")[:4])
        if side:
            v[side] += float(x["trqu"]) * (0.2 if n.startswith("미니") else 1)
    return round(v["P"] / v["C"], 4) if v["C"] and v["C"] + v["P"] >= KR_MIN else None


def kr_putcall(cache):
    have = cache.setdefault("KR", {})
    if kr_key():
        days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(end=dt.date.today(), periods=LOOK + SHOW)]
        todo, bad = [d for d in reversed(days) if d not in have][:KR_FILL], []

        end = time.time() + KR_SEC

        def one(d):
            if time.time() > end:
                return d, None, None
            try:
                r = [kr_get("GetDerivativeProductInfoService_V3/getOptionsPriceInfo_V3", basDt=d.replace("-", ""), likeItmsNm=n) for n in ("코스피", "코스닥")]
                return d, r, None
            except Exception as e:
                return d, None, str(e)

        with ThreadPoolExecutor(4) as ex:
            for d, r, err in ex.map(one, todo):
                if err:
                    bad.append(f"{d} {err}")
                elif r is None:
                    continue  # 시간이 다 됨
                elif r[0]:
                    have[d] = [kr_day(r[0]), kr_day(r[1])]
                elif (dt.date.today() - dt.date.fromisoformat(d)).days > 7:
                    have[d] = None  # 휴장일(최근 날은 아직 안 올라온 것일 수 있어 다시 물어본다)
        if len(bad) > 5 or (bad and len(bad) == len(todo)):
            errors.append(f"국내 풋콜 {len(bad)}일 못 받음, 예: {bad[0]}")
        log("국내 풋콜", sum(1 for v in have.values() if v), "일, 못 받음", len(bad), bad[:2], [(d, have[d]) for d in sorted(have)[-3:]])
    return {m: pd.Series({d: v[i] for d, v in sorted(have.items()) if v and v[i] is not None}, dtype=float) for i, m in enumerate(("KOSPI", "KOSDAQ"))}


def vkospi():
    """VKOSPI(코스피200 변동성지수). 열쇠가 없으면 None → 실제 변동성으로 대신한다."""
    if not kr_key():
        return None
    it = kr_get("GetMarketIndexInfoService_V3/getDerivationProductMarketIndex_V3", rows=5000, idxNm="코스피 200 변동성지수")
    s = pd.Series({f"{x['basDt'][:4]}-{x['basDt'][4:6]}-{x['basDt'][6:]}": float(x["clpr"]) for x in it}).sort_index()
    log("VKOSPI", len(s), s.tail(2).to_dict())
    return s if len(s) > 400 else None


if __name__ == "__main__":
    main()
