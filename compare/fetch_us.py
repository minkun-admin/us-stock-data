"""종목 비교 차트(미국 탭)용 데이터 수집기.

S&P500 + 나스닥100 + NYSE·나스닥 대형주(시가총액 100억 달러 이상, 외국 기업 ADR 포함) + 인기 종목(kr_names.json) 의
시세·지표·애널리스트 목표가를 야후 파이낸스(yfinance)에서 받아 compare/us/ 아래에 저장한다.
비교 차트 페이지가 이 파일들을 그대로 읽는다.
외국 기업(재무제표 통화가 달러가 아닌 곳)의 매출·영업이익은 최근 환율로 달러로 바꿔 저장한다.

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
import re
import sys
import threading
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
        rows = [(str(r[tc]).strip().replace(".", "-"), str(r[nc]).strip(), "") for _, r in t.iterrows()]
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
    else:
        log("목록이 너무 짧아 저장된 목록 사용", len(uni))
        uni = json.load(open(cache, encoding="utf-8"))
    big = nyse_large(uni)
    added = 0
    for t, n in big.items():
        if t not in uni:
            uni[t] = n
            NYSE_ADDED.add(t)
            added += 1
    log("NYSE 대형주 추가", added, "(NYSE 대형주 전체", len(big), ")")
    # 나스닥 대형주(시총 100억 달러 이상): 위키백과 나스닥100 표를 못 읽는 날에도 빠지지 않게
    bign = nyse_large(uni, "nasdaq")
    added = 0
    for t, n in bign.items():
        if t not in uni:
            uni[t] = n
            NASDAQ_ADDED.add(t)
            added += 1
    log("나스닥 대형주 추가", added, "(나스닥 대형주 전체", len(bign), ")")
    # 한글 이름표(kr_names.json)에 있는 종목은 시가총액이 작아도 항상 넣는다(예: 듀오링고)
    try:
        names = json.load(open(os.path.join(HERE, "kr_names.json"), encoding="utf-8"))
    except Exception:
        names = {}
    for t in names:
        if t not in uni:
            uni[t] = names[t]
            POPULAR.add(t)
    log("인기 종목 추가", len(POPULAR), sorted(POPULAR))
    return uni


# ---------- NYSE 대형주 (시가총액 100억 달러 이상, 외국 기업 ADR 포함) ----------
NYSE_MIN = 10e9   # 새로 넣는 기준: 100억 달러
NYSE_KEEP = 9e9   # 이미 들어 있던 종목은 90억 달러 밑으로 내려가야 뺀다(경계에서 매일 들락날락하지 않게)
SKIP_NAME = re.compile(r"preferred|warrant|\bunits?\b|\brights?\b|\bnotes\b|debenture|\bzones\b|\d%|\betf\b|\bfund\b|\btrust etf\b", re.I)
NYSE_ADDED = set()  # S&P500·나스닥100에는 없고 NYSE 대형주로만 들어온 종목
POPULAR = set()  # 크기 기준에는 못 미치지만 한글 이름표에 있어서 넣은 종목
NASDAQ_ADDED = set()  # 같은 방식으로 나스닥 대형주로만 들어온 종목


def clean_symbol(sym):
    """스크리너 표기(BRK/B) → 야후 표기(BRK-B). 우선주·워런트처럼 보통주가 아닌 기호는 빈 문자열."""
    s = str(sym or "").strip().upper().replace("/", "-").replace(".", "-")
    if not s or not re.fullmatch(r"[A-Z]{1,5}(-[A-Z])?", s):
        return ""
    return s


def nyse_from_nasdaq(exchange="nyse"):
    """나스닥 공식 사이트의 종목 스크리너(거래소 상장 전체)에서 [(티커, 이름, 시가총액)]. exchange: nyse 또는 nasdaq."""
    url = f"https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&offset=0&exchange={exchange}&download=true"
    req = urllib.request.Request(url, headers={**UA, "Accept": "application/json, text/plain, */*",
                                               "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"})
    d = json.loads(urllib.request.urlopen(req, timeout=40).read().decode("utf-8"))
    data = d.get("data") or {}
    rows = data.get("rows") or (data.get("table") or {}).get("rows") or []
    out = []
    for r in rows:
        cap = f(str(r.get("marketCap") or "").replace(",", "").replace("$", ""))
        out.append((r.get("symbol"), str(r.get("name") or "").strip(), cap))
    if len(out) < 1000:  # NYSE 보통주는 2천 개가 넘는다. 적으면 답이 잘못 온 것
        raise RuntimeError("rows %d" % len(out))
    return out


def nyse_from_yahoo(exch="NYQ"):
    """나스닥 사이트가 막힐 때 대비: 야후 파이낸스 스크리너(거래소 NYQ 또는 NMS, 시총 90억 달러 이상)."""
    q = yf.EquityQuery("and", [yf.EquityQuery("eq", ["exchange", exch]),
                               yf.EquityQuery("gt", ["intradaymarketcap", NYSE_KEEP])])
    out, off = [], 0
    while off < 2000:
        res = retry(lambda: yf.screen(q, offset=off, size=250, sortField="intradaymarketcap", sortAsc=False))
        quotes = res.get("quotes") or []
        for x in quotes:
            if x.get("quoteType", "EQUITY") == "EQUITY":
                out.append((x.get("symbol"), x.get("longName") or x.get("shortName") or "", f(x.get("marketCap"))))
        off += len(quotes)
        if len(quotes) < 250 or off >= (res.get("total") or 0):
            break
        time.sleep(1)
    if len(out) < 100:
        raise RuntimeError("rows %d" % len(out))
    return out


def nyse_large(base, ex="nyse"):
    """NYSE(ex="nyse") 또는 나스닥(ex="nasdaq") 상장사 중 시가총액 100억 달러 이상 {티커: 영문 이름}.
    S&P500·나스닥100에 이미 있는 종목도 포함해 돌려준다. 두 곳 모두 실패하면 지난번에 저장한 목록을 쓴다."""
    cache = os.path.join(HERE, f"{ex}_large.json")
    try:
        prev = json.load(open(cache, encoding="utf-8"))
    except Exception:
        prev = {}
    rows = None
    for name, fn in (("나스닥 스크리너", lambda: nyse_from_nasdaq(ex)), ("야후 스크리너", lambda: nyse_from_yahoo("NYQ" if ex == "nyse" else "NMS"))):
        try:
            rows = fn()
            log(ex.upper(), "목록", name, len(rows))
            break
        except Exception as e:
            log(ex.upper(), "목록 받기 실패:", name, str(e)[:200])
    if rows is None:
        log(ex.upper(), "목록을 못 받아 저장된 목록 사용", len(prev))
        return prev
    rows.sort(key=lambda r: -(r[2] or 0))  # 같은 회사의 여러 주식(BRK-A·BRK-B)은 시총 큰 쪽만
    big, bases = {}, {t.split("-")[0] for t in base}
    for sym, name, cap in rows:
        t = clean_symbol(sym)
        if not t or not cap or SKIP_NAME.search(name):
            continue
        if cap < (NYSE_KEEP if t in prev else NYSE_MIN):
            continue
        b = t.split("-")[0]
        if t not in base and b in bases:  # 다른 종류의 주식이 이미 목록에 있음
            continue
        bases.add(b)
        big[t] = name
    if len(big) < 100:  # 시총 100억 달러 이상은 거래소마다 수백 개. 너무 적으면 답이 이상한 것
        log(ex.upper(), "대형주가 너무 적어 저장된 목록 사용", len(big))
        return prev or big
    json.dump(big, open(cache, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    return big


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


FX, FX_LOCK = {}, threading.Lock()


def usd_rate(cur):
    """통화 1단위가 몇 달러인지(최근 종가). 못 받으면 None. 같은 통화는 한 번만 받는다."""
    cur = str(cur or "USD")
    if cur.upper() == "USD":
        return 1.0
    unit = 1.0
    if cur in ("GBp", "GBX", "ILA", "ZAc"):  # 펜스·아고롯·센트 단위
        cur, unit = {"GBp": "GBP", "GBX": "GBP", "ILA": "ILS", "ZAc": "ZAR"}[cur], 0.01
    with FX_LOCK:
        if cur not in FX:
            try:
                h = retry(lambda: yf.Ticker(cur.upper() + "USD=X").history(period="1mo"))
                v = f(h["Close"].dropna().iloc[-1]) if h is not None and not h.empty else None
                FX[cur] = v if v and v > 0 else None
            except Exception as e:
                log("  환율 실패", cur, e)
                FX[cur] = None
            log("  환율", cur, "→ USD", FX[cur])
    return FX[cur] * unit if FX[cur] else None


def row(df, *names):
    for n in names:
        if df is not None and n in df.index:
            return df.loc[n]
    return None


def index_bars(sym):
    """지수 종가: 최근 1년 일별 d, 최근 5년 주별 w (주봉 날짜 = 그 주 마지막 거래일)."""
    h = retry(lambda: yf.Ticker(sym).history(period="5y", interval="1d", auto_adjust=False, actions=False)).dropna(subset=["Close"])
    rows = [[d.strftime("%Y%m%d"), r2(f(c))] for d, c in zip(h.index, h["Close"])]
    if len(rows) < 1000:
        raise RuntimeError(f"{sym} {len(rows)}일뿐")
    cut = (dt.date.today() - dt.timedelta(days=372)).strftime("%Y%m%d")
    wk = {}
    for r in rows:
        wk[dt.datetime.strptime(r[0], "%Y%m%d").isocalendar()[:2]] = r
    return {"d": [r for r in rows if r[0] >= cut], "w": list(wk.values())}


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

    # 재무제표 통화(외국 기업은 엔·대만달러·유로 등). 금액은 아래에서 달러로 바꾼다.
    fcur = info.get("financialCurrency") or "USD"
    fx = usd_rate(fcur)
    eq_local = None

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

    # 부채비율 = 부채총계 ÷ 자본총계
    try:
        b = retry(lambda: t.quarterly_balance_sheet)
        li, eq = row(b, "Total Liabilities Net Minority Interest", "Total Liabilities"), row(b, "Stockholders Equity", "Common Stock Equity")
        if eq is not None:
            ce = [c for c in b.columns if f(eq.get(c))]
            if ce:
                eq_local = f(eq[max(ce)])
        if li is not None and eq is not None:
            c0 = max(c for c in b.columns if f(li.get(c)) is not None and f(eq.get(c)))
            if f(eq[c0]) > 0:
                k["debt"] = r2(f(li[c0]) / f(eq[c0]) * 100)
    except Exception as e:
        pass

    # 외국 기업: 매출·영업이익(현지 통화)을 달러로. 시가총액은 이미 달러라서
    # 야후가 준 PSR·PBR은 통화가 섞여 틀린 값이 되므로 달러 기준으로 다시 계산한다.
    if fcur.upper() != "USD":
        if fx:
            for kk in ("rev", "op"):
                if k.get(kk) is not None:
                    k[kk] = k[kk] * fx
            if k.get("q"):
                k["q"] = [[d_, None if a is None else a * fx, None if o is None else o * fx] for d_, a, o in k["q"]]
            k["psr"] = r2(k["cap"] / k["rev"]) if k["cap"] and k.get("rev") and k["rev"] > 0 else None
            k["pbr"] = r2(k["cap"] / (eq_local * fx)) if k["cap"] and eq_local and eq_local > 0 else None
        else:  # 환율을 못 받으면 틀린 금액을 보여주느니 비워 둔다(비율인 영업이익률·성장률은 그대로)
            k["rev"] = k["op"] = k["psr"] = k["pbr"] = None
            k.pop("q", None)
    elif info.get("country") not in (None, "", "United States") and k["cap"] and eq_local and eq_local > 0:
        # 달러로 보고하는 외국 기업 ADR(HSBC 등)은 ADR 1주 = 원주 여러 주라 야후 PBR이 몇 배 틀릴 수 있다
        k["pbr"] = r2(k["cap"] / eq_local)
    if k["psr"] is None and k["cap"] and k.get("rev"):
        k["psr"] = r2(k["cap"] / k["rev"])

    # ROE, 기관 보유 비율
    roe, ih = f(info.get("returnOnEquity")), f(info.get("heldPercentInstitutions"))
    k["roe"] = r2(roe * 100) if roe is not None else None
    k["ih"] = r2(min(ih * 100, 100), 1) if ih else None  # 공매도로 빌린 주식 때문에 100%를 조금 넘게 나오기도 함

    # EV/EBITDA. 해외 기업은 야후 값에 통화가 섞여 있어 달러로 맞춰 직접 계산한다
    ev, eb = f(info.get("enterpriseToEbitda")), f(info.get("ebitda"))
    if fcur.upper() != "USD" or info.get("country") not in (None, "", "United States"):
        debt, cash = f(info.get("totalDebt")), f(info.get("totalCash"))
        ev = (k["cap"] + (debt - cash) * fx) / (eb * fx) if fx and k["cap"] and eb and eb > 0 and None not in (debt, cash) else None
    k["ev"] = r2(ev, 1) if ev and ev > 0 and eb and eb > 0 else None

    # 다음 회계연도 예상 이익(EPS): 증가율(eg) → PEG, 한 달·석 달 전 예상치와 비교(rv)
    try:
        ee = retry(lambda: t.earnings_estimate)
        avg, ago = f(ee.loc["+1y", "avg"]), f(ee.loc["+1y", "yearAgoEps"])
        if avg is not None and ago is not None:
            if ago > 0 and avg > 0:
                k["eg"] = r2((avg / ago - 1) * 100, 1)
                if k["fper"] and k["fper"] > 0 and k["eg"] > 0:
                    k["peg"] = r2(k["fper"] / k["eg"])
            else:
                k["egs"] = "적자 예상" if avg <= 0 else "흑자전환 예상"
        et = t.eps_trend.loc["+1y"]
        cur, m1, m3 = f(et.get("current")), f(et.get("30daysAgo")), f(et.get("90daysAgo"))
        ch = lambda b: r2((cur / b - 1) * 100, 1) if cur is not None and b and b > 0 else None
        if ch(m1) is not None:
            k["rv"] = [ch(m1), ch(m3), "다음 회계연도"]
    except Exception:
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
    return {"m": mkt, "p": p, "k": k, "eng": info.get("shortName") or info.get("longName"),
            "info": bool(info.get("marketCap") or info.get("shortName"))}, w


def main():
    uni = universe()
    kr = korean_names()
    old_s, old_w = {}, {}
    for sub, store in (("s", old_s), ("w", old_w)):
        d = os.path.join(OUT, sub)
        if os.path.isdir(d):
            for fn in os.listdir(d):
                store.update(json.load(open(os.path.join(d, fn), encoding="utf-8")))
    try:
        old_idx = json.load(open(os.path.join(OUT, "index.json"), encoding="utf-8")).get("idx") or {}
    except Exception:
        old_idx = {}
    tickers = sorted(uni)
    if "--limit" in sys.argv:
        tickers = tickers[: int(sys.argv[sys.argv.index("--limit") + 1])]
    log("받을 종목", len(tickers))

    def job(tk):
        time.sleep(0.8)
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
    no_info = lambda res: not res or not res[0].get("info")  # 시세는 받았어도 지표(info)를 못 받으면 다시
    retry_list = [tk for tk, (res, _) in results.items() if no_info(res)]
    if retry_list:  # 야후가 잠깐 막았을 수 있어서, 실패한 종목은 쉬었다가 하나씩 다시
        log("다시 시도", len(retry_list), "(지표만 실패", sum(1 for tk in retry_list if results[tk][0]), ") 예:",
            str(results[retry_list[0]][1])[:200])
        time.sleep(90)
        until = time.time() + 25 * 60  # 계속 막히면 25분에서 멈추고 나머지는 어제 지표 유지(전체 90분 제한)
        for tk in retry_list:
            if time.time() > until:
                log("다시 시도 시간 초과, 남은 종목", len(retry_list) - retry_list.index(tk))
                break
            time.sleep(3)
            _, res, err = job(tk)
            if res or not results[tk][0]:  # 다시 해서 시세까지 실패하면 처음 받은 시세는 살린다
                results[tk] = (res, err)
    # 그래도 지표를 못 받은 종목: 새 시세에 어제 지표를 붙인다(빈 값으로 덮어쓰지 않게)
    stale = []
    for tk in tickers:
        res = results[tk][0]
        if res and not res[0].get("info") and tk in old_s:
            rec, ok = res[0], old_s[tk]
            for kk, v in (ok.get("k") or {}).items():
                if rec["k"].get(kk) is None:
                    rec["k"][kk] = v
            rec["m"] = ok.get("m") or rec["m"]
            rec["eng"] = rec.get("eng") or ok.get("e")
            stale.append(tk)
    if stale:
        log("지표를 못 받아 어제 지표 유지", len(stale), stale[:30])
    # NYSE 대형주로만 들어온 종목은 야후 시가총액으로 한 번 더 확인한다.
    # 나스닥 스크리너 목록에는 인수돼 사라진 회사, 시총이 부풀려진 ADR이 가끔 섞여 있다.
    dropped = [tk for tk in tickers if (tk in NYSE_ADDED or tk in NASDAQ_ADDED) and results[tk][0]
               and results[tk][0][0]["k"].get("cap") is not None and results[tk][0][0]["k"]["cap"] < NYSE_KEEP]
    if dropped:
        log("야후 시가총액이 90억 달러 미만이라 뺌:", dropped)
        tickers = [tk for tk in tickers if tk not in dropped]
        for ex in ("nyse", "nasdaq"):
            try:
                cache = os.path.join(HERE, f"{ex}_large.json")
                big = json.load(open(cache, encoding="utf-8"))
                json.dump({t: n for t, n in big.items() if t not in dropped}, open(cache, "w", encoding="utf-8"),
                          ensure_ascii=False, indent=0, sort_keys=True)
            except Exception:
                pass
    # 인수·상장폐지로 거래가 끝난 종목은 옛날 시세만 온다: 마지막 거래일이 2주 넘게 지났으면 뺀다
    limit = (dt.date.today() - dt.timedelta(days=14)).strftime("%Y%m%d")
    ended = [tk for tk in tickers if tk in POPULAR and results[tk][0] and (not results[tk][0][0].get("p") or results[tk][0][0]["p"][-1][0] < limit)]
    if ended:
        log("거래가 끝난 종목이라 뺌:", ended)
        tickers = [tk for tk in tickers if tk not in ended]
    S, W, fails, done = {}, {}, [], 0
    for tk in tickers:
        res, err = results[tk]
        if True:
            done += 1
            if res:
                rec, w = res
                rec.pop("info", None)
                eng = rec.pop("eng") or uni[tk]
                rec["n"] = kr.get(tk) or eng
                rec["e"] = eng
                if tk in NYSE_ADDED and rec["m"] == "US":  # 야후가 거래소를 안 알려줘도 NYSE 목록에서 온 종목
                    rec["m"] = "NYSE"
                if tk in NASDAQ_ADDED and rec["m"] == "US":
                    rec["m"] = "NASDAQ"
                S[tk], W[tk] = rec, w
            else:
                fails.append(tk)
                if tk in old_s:
                    S[tk] = old_s[tk]
                    W[tk] = old_w.get(tk, [])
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
    # S&P500 지수(시장 대비 강도 계산용). 못 받으면 어제 값을 쓴다
    try:
        idx = {"SPX": index_bars("^GSPC")}
    except Exception as e:
        log("S&P500 지수 실패, 어제 값 유지:", e)
        idx = old_idx
    lst = [[tk, S[tk]["n"], S[tk]["m"], S[tk].get("e") or ""] for tk in sorted(S, key=lambda x: -(S[x]["k"].get("cap") or 0))]
    json.dump({"asOf": now.strftime("%Y-%m-%d %H:%M"), "list": lst, "idx": idx}, open(os.path.join(OUT, "index.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    log("완료", len(S), "실패", len(fails), fails[:30])


if __name__ == "__main__":
    main()
