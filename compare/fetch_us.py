"""종목 비교 차트(미국 탭)용 데이터 수집기.

S&P500 + 나스닥100 종목의 시세·지표·애널리스트 목표가를 야후 파이낸스(yfinance)에서 받아
compare/us/ 아래에 저장한다. 비교 차트 페이지가 이 파일들을 그대로 읽는다.

결과
  compare/us/index.json   {"asOf": "...", "list": [[티커, 이름(한글 있으면 한글), 시장, 영문 이름], ...]}
  compare/us/s/X.json     티커 첫 글자별 묶음 {티커: {"n","m","p":[[날짜,시,고,저,종],...1년 일봉], "k":{지표}}}
  compare/us/w/X.json     같은 묶음 {티커: [[날짜,시,고,저,종], ...5년 주봉]}
받기에 실패한 종목은 이전 파일의 값을 그대로 둔다.
"""
import datetime as dt
import io
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
OUT = os.path.join(HERE, "us")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
EXCH = {"NMS": "NASDAQ", "NGM": "NASDAQ", "NCM": "NASDAQ", "NASDAQ": "NASDAQ", "NYQ": "NYSE", "NYSE": "NYSE",
        "ASE": "NYSE American", "PCX": "NYSE Arca", "BTS": "Cboe"}


def log(*a):
    print(*a, flush=True)


def retry(fn, tries=3, wait=4):
    for i in range(tries):
        try:
            return fn()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(wait * (i + 1))


# ---------- 종목 목록 ----------
def wiki_table(url):
    """위키백과 표에서 (티커, 회사명) 목록을 찾는다. 열 이름이 바뀌어도 되도록 후보를 여러 개 본다."""
    req = urllib.request.Request(url, headers=UA)
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
    best = []
    for t in pd.read_html(io.StringIO(html)):
        cols = {str(c[-1] if isinstance(c, tuple) else c).strip(): c for c in t.columns}
        tc = next((cols[c] for c in ("Symbol", "Ticker", "Ticker symbol") if c in cols), None)
        nc = next((cols[c] for c in ("Security", "Company", "Name") if c in cols), None)
        if tc is None or nc is None:
            continue
        kc = cols.get("CIK")
        rows = [(str(r[tc]).strip().replace(".", "-"), str(r[nc]).strip(), str(r[kc]).strip() if kc is not None else "") for _, r in t.iterrows()]
        rows = [x for x in rows if x[0] and x[0] != "nan" and len(x[0]) <= 6]
        if len(rows) > len(best):
            best = rows
    if not best:
        heads = [[str(c) for c in t.columns][:6] for t in pd.read_html(io.StringIO(html))[:8]]
        raise RuntimeError("table not found: " + url + " " + str(heads))
    return best


CIKS = {}


def universe():
    cache = os.path.join(HERE, "universe.json")
    uni = {}
    for url in ("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", "https://en.wikipedia.org/wiki/Nasdaq-100"):
        try:
            rows = wiki_table(url)
            log("종목 목록", url.rsplit("/", 1)[-1], len(rows))
            for t, n, cik in rows:
                uni.setdefault(t, n)
                if cik.isdigit():
                    CIKS[t] = int(cik)
        except Exception as e:
            log("종목 목록 받기 실패:", url, e)
    # 나스닥100 중 S&P500에 없는 종목(위키백과 표를 못 읽을 때 대비)
    for t in ("ASML", "ARM", "AZN", "PDD", "MELI", "SHOP", "CCEP", "TRI", "MSTR", "GFS", "ZS", "TEAM", "MDB", "CDW", "BIIB", "ON", "DASH", "TTD"):
        uni.setdefault(t, t)
    if len(uni) >= 450:
        json.dump(uni, open(cache, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
        return uni
    log("목록이 너무 짧아 저장된 목록 사용", len(uni))
    return json.load(open(cache, encoding="utf-8"))


def korean_names():
    names = {}
    try:  # 섹터 차트용 tickers.json 의 한글 이름
        cfg = json.load(open(os.path.join(HERE, "..", "tickers.json"), encoding="utf-8"))
        for grp in cfg["sets"].get("stock", []):
            for s in grp.get("stocks", []):
                names[s["code"].replace(".", "-")] = s["name"]
    except Exception:
        pass
    try:
        names.update(json.load(open(os.path.join(HERE, "kr_names.json"), encoding="utf-8")))
    except Exception:
        pass
    return names


# ---------- 숫자 도우미 ----------
def f(v):
    try:
        v = float(v)
        return None if v != v or v in (float("inf"), float("-inf")) else v
    except (TypeError, ValueError):
        return None


def r2(v, n=2):
    return None if v is None else round(v, n)


def row(df, *names):
    for n in names:
        if df is not None and n in df.index:
            return df.loc[n]
    return None


# ---------- 종목 하나 ----------
def one(tk):
    t = yf.Ticker(tk)
    h = retry(lambda: t.history(period="5y", interval="1d", auto_adjust=False, actions=False))
    if h is None or h.empty:
        raise RuntimeError("no price")
    h = h.dropna(subset=["Close"])
    h.index = h.index.tz_localize(None) if h.index.tz is not None else h.index
    daily = [[d.strftime("%Y%m%d"), r2(f(o) or f(c), 4), r2(f(hh) or f(c), 4), r2(f(l) or f(c), 4), r2(f(c), 4), int(f(v) or 0)]
             for d, o, hh, l, c, v in zip(h.index, h["Open"], h["High"], h["Low"], h["Close"], h["Volume"])]
    cut = (dt.date.today() - dt.timedelta(days=372)).strftime("%Y%m%d")
    p = [r[:5] for r in daily if r[0] >= cut]
    w, wkey = [], None  # 주봉: 같은 주(월~금)의 일봉을 묶고, 날짜는 그 주 마지막 거래일
    for r_ in daily:
        key = dt.datetime.strptime(r_[0], "%Y%m%d").isocalendar()[:2]
        if key != wkey:
            w.append(list(r_[:5]))
            wkey = key
        else:
            b_ = w[-1]
            b_[0], b_[2], b_[3], b_[4] = r_[0], max(b_[2], r_[2]), min(b_[3], r_[3]), r_[4]
    last20 = daily[-20:]
    tv = sum(x[4] * x[5] for x in last20) / len(last20) if last20 else None

    info = {}
    try:
        info = retry(lambda: t.info) or {}
    except Exception as e:
        log("  info 실패", tk, e)
    price = p[-1][4] if p else None
    k = {
        "cap": f(info.get("marketCap")),
        "per": f(info.get("trailingPE")),
        "fper": f(info.get("forwardPE")),
        "pbr": f(info.get("priceToBook")),
        "psr": f(info.get("priceToSalesTrailing12Months")),
        "tp": f(info.get("targetMeanPrice")),
        "na": f(info.get("numberOfAnalystOpinions")),
        "tv": r2(tv, 0),
    }
    rm = f(info.get("recommendationMean"))
    k["rec"] = r2(6 - rm) if rm else None  # 야후 1=강력매수 → 페이지 기준 5=강력매수
    div = f(info.get("dividendRate")) or f(info.get("trailingAnnualDividendRate"))
    k["dy"] = r2(div / price * 100) if div and price else None
    qr = f(info.get("quickRatio"))
    k["quick"] = r2(qr * 100) if qr is not None else None
    for kk in ("per", "fper", "pbr", "psr"):
        k[kk] = r2(k[kk])
    if k["pbr"] is not None and k["pbr"] > 300:  # 해외 기업(ADR)은 통화가 섞여 PBR이 비정상으로 나올 때가 있음
        k["pbr"] = None

    # 분기 손익: 최근 4분기 합, 최근 5분기 추이, 전년 같은 분기 대비 성장률
    try:
        q = retry(lambda: t.quarterly_income_stmt)
        rev, op = row(q, "Total Revenue", "Operating Revenue"), row(q, "Operating Income", "Total Operating Income As Reported")
        if rev is not None:
            cols = sorted([c for c in q.columns if f(rev.get(c)) is not None], reverse=True)
            if len(cols) >= 4:
                k["rev"] = sum(f(rev[c]) for c in cols[:4])
                ops = [f(op[c]) if op is not None else None for c in cols[:4]]
                k["op"] = sum(ops) if all(v is not None for v in ops) else None
                if k["rev"] and k["op"] is not None:
                    k["opm"] = r2(k["op"] / k["rev"] * 100)
            k["q"] = [[pd.Timestamp(c).strftime("%Y.%m."), f(rev[c]), f(op[c]) if op is not None else None] for c in sorted(cols[:5])]
            k["finAt"] = pd.Timestamp(cols[0]).strftime("%Y.%m.") if cols else None
            yoy = [c for c in cols if 330 <= (pd.Timestamp(cols[0]) - pd.Timestamp(c)).days <= 400]
            if yoy and f(rev[yoy[0]]) and f(rev[yoy[0]]) > 0:
                k["g"] = r2((f(rev[cols[0]]) / f(rev[yoy[0]]) - 1) * 100, 1)
    except Exception as e:
        log("  손익 실패", tk, e)
    if k.get("g") is None and f(info.get("revenueGrowth")) is not None:
        k["g"] = r2(f(info.get("revenueGrowth")) * 100, 1)
    if k.get("rev") is None and f(info.get("totalRevenue")):
        k["rev"] = f(info.get("totalRevenue"))
        om = f(info.get("operatingMargins"))
        k["opm"] = r2(om * 100) if om is not None else None
    if k["psr"] is None and k["cap"] and k.get("rev"):
        k["psr"] = r2(k["cap"] / k["rev"])

    # 부채비율 = 부채총계 ÷ 자본총계
    try:
        b = retry(lambda: t.quarterly_balance_sheet)
        li, eq = row(b, "Total Liabilities Net Minority Interest", "Total Liabilities"), row(b, "Stockholders Equity", "Common Stock Equity")
        if li is not None and eq is not None:
            c0 = max(c for c in b.columns if f(li.get(c)) is not None and f(eq.get(c)))
            if f(eq[c0]) > 0:
                k["debt"] = r2(f(li[c0]) / f(eq[c0]) * 100)
    except Exception as e:
        pass

    # 애널리스트별 최근 목표가 (회사당 최신 1건, 최근 1년, 최대 10곳)
    try:
        ud = retry(lambda: t.upgrades_downgrades)
        if ud is not None and not ud.empty and "currentPriceTarget" in ud.columns:
            ud = ud.sort_index(ascending=False)
            since = pd.Timestamp.today() - pd.Timedelta(days=365)
            seen, lst = set(), []
            for d, r_ in ud.iterrows():
                firm = str(r_.get("Firm") or "").strip()
                tgt = f(r_.get("currentPriceTarget"))
                if not firm or firm in seen or not tgt or tgt <= 0 or d < since:
                    continue
                seen.add(firm)
                lst.append([firm, d.strftime("%Y-%m-%d"), r2(tgt), str(r_.get("ToGrade") or ""), f(r_.get("priorPriceTarget"))])
                if len(lst) >= 10:
                    break
            if lst:
                k["tpl"] = lst
    except Exception:
        pass

    mkt = EXCH.get(info.get("exchange"), info.get("exchange") or "US")
    return {"m": mkt, "p": p, "k": k, "eng": info.get("shortName") or info.get("longName")}, w


def main():
    uni = universe()
    kr = korean_names()
    old_s, old_w = {}, {}
    for sub, store in (("s", old_s), ("w", old_w)):
        d = os.path.join(OUT, sub)
        if os.path.isdir(d):
            for fn in os.listdir(d):
                store.update(json.load(open(os.path.join(d, fn), encoding="utf-8")))
    tickers = sorted(uni)
    if "--limit" in sys.argv:
        tickers = tickers[: int(sys.argv[sys.argv.index("--limit") + 1])]
    log("받을 종목", len(tickers))

    def job(tk):
        time.sleep(0.5)
        try:
            return tk, one(tk), None
        except Exception as e:
            return tk, None, e

    results = {}

    with ThreadPoolExecutor(3) as ex:
        for i, (tk, res, err) in enumerate(ex.map(job, tickers), 1):
            results[tk] = (res, err)
            if i % 50 == 0:
                log(i, "실패", sum(1 for v in results.values() if not v[0]))
    retry_list = [tk for tk, (res, _) in results.items() if not res]
    if retry_list:  # 야후가 잠깐 막았을 수 있어서, 실패한 종목은 쉬었다가 하나씩 다시
        log("다시 시도", len(retry_list), "예:", str(results[retry_list[0]][1])[:200])
        time.sleep(60)
        for tk in retry_list:
            time.sleep(2)
            _, res, err = job(tk)
            results[tk] = (res, err)
    S, W, fails, done = {}, {}, [], 0
    for tk in tickers:
        res, err = results[tk]
        if True:
            done += 1
            if res:
                rec, w = res
                eng = rec.pop("eng") or uni[tk]
                rec["n"] = kr.get(tk) or eng
                rec["e"] = eng
                S[tk], W[tk] = rec, w
            else:
                fails.append(tk)
                if tk in old_s:
                    S[tk] = old_s[tk]
                    W[tk] = old_w.get(tk, [])
    # 분기 실적 흐름: SEC에서 최근 10개 분기를 받을 수 있으면 야후 5개 분기 대신 사용
    try:
        import sec_q
        cut = (dt.date.today() - dt.timedelta(days=200)).strftime("%Y.%m.")
        for tk, q in sec_q.update(sorted(S), log, CIKS).items():
            if tk in S and len(q) >= 6 and q[-1][0] >= cut and q[-1][1]:
                S[tk]["k"]["q"] = q
    except Exception as e:
        log("SEC 분기 실적 실패(야후 5개 분기 사용):", e)
    if len(S) < len(tickers) * 0.6:
        log("성공한 종목이 너무 적어 저장하지 않음:", len(S))
        sys.exit(1)
    for sub, data in (("s", S), ("w", W)):
        d = os.path.join(OUT, sub)
        os.makedirs(d, exist_ok=True)
        for fn in os.listdir(d):
            os.remove(os.path.join(d, fn))
        shards = {}
        for tk, v in data.items():
            shards.setdefault(tk[0].upper(), {})[tk] = v
        for sh, v in shards.items():
            json.dump(v, open(os.path.join(d, sh + ".json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    lst = [[tk, S[tk]["n"], S[tk]["m"], S[tk].get("e") or ""] for tk in sorted(S, key=lambda x: -(S[x]["k"].get("cap") or 0))]
    json.dump({"asOf": now.strftime("%Y-%m-%d %H:%M"), "list": lst}, open(os.path.join(OUT, "index.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    log("완료", len(S), "실패", len(fails), fails[:30])


if __name__ == "__main__":
    main()
