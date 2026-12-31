#!/usr/bin/env python3
"""종목 비교 차트용 데이터 수집기 (네이버증권 모바일 API).

사용법:  python3 update.py OUTDIR [--limit N]
결과:
  OUTDIR/data/index.json      검색용 종목 목록 [[코드, 이름, 시장], ...] + 기준시각
  OUTDIR/data/s/NN.json       종목코드 4·5번째 자리별 묶음 {코드: {...}} (최근 1년 일봉 + 지표)
  OUTDIR/data/w/NN.json       같은 묶음 {코드: [[날짜,시,고,저,종], ...]} (최근 5년 주봉)
"""
import ast, json, os, re, sys, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
KST = dt.timezone(dt.timedelta(hours=9))


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8")
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def num(s):
    if s is None:
        return None
    s = str(s).replace(",", "").replace("배", "").replace("%", "").replace("원", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def listing(market):
    out, page = [], 1
    while True:
        d = json.loads(get(f"https://m.stock.naver.com/api/stocks/marketValue/{market}?page={page}&pageSize=100"))
        for s in d["stocks"]:
            if s.get("stockEndType") != "stock":
                continue
            out.append({"c": s["itemCode"], "n": s["stockName"], "m": market,
                        "cap": num(s.get("marketValue"))})  # 억원
        if page * 100 >= d["totalCount"]:
            break
        page += 1
    return out


def prices(code, start, end, tf="day"):
    t = get(f"https://m.stock.naver.com/front-api/external/chart/domestic/info?symbol={code}"
            f"&requestType=1&startTime={start}&endTime={end}&timeframe={tf}")
    rows = ast.literal_eval(re.sub(r"\s+", "", t))[1:]
    # [날짜, 시가, 고가, 저가, 종가, 거래량]
    return [[r[0], r[1], r[2], r[3], r[4], r[5] or 0] for r in rows if r[4]]


def tv20(p):
    """최근 20거래일 하루 평균 거래대금(억원, 종가×거래량 근사)."""
    last = p[-20:]
    return round(sum(r[4] * r[5] for r in last) / len(last) / 1e8, 1) if last else None


def quarter(code, cap):
    """분기 실적: 최근 4분기 합 매출·영업이익, 영업이익률, PSR, 최근 5분기 추이,
    전년 같은 분기 대비 매출 성장률, 최근 분기 부채비율·당좌비율."""
    k = {}
    q = json.loads(get(f"https://m.stock.naver.com/api/stock/{code}/finance/quarter"))["financeInfo"]
    titles = {t["key"]: t["title"] for t in q["trTitleList"]}
    act = [t["key"] for t in q["trTitleList"] if t["isConsensus"] == "N"]
    rows = {r["title"]: r["columns"] for r in q["rowList"]}
    val = lambda title, kk: num(rows.get(title, {}).get(kk, {}).get("value"))
    keys = act[-4:]
    def tsum(title):
        vals = [val(title, kk) for kk in keys]
        return sum(vals) if len(vals) == 4 and all(v is not None for v in vals) else None
    rev, op = tsum("매출액"), tsum("영업이익")
    k["rev"], k["op"] = rev, op  # 억원
    k["opm"] = round(op / rev * 100, 2) if rev and op is not None else None
    k["psr"] = round(cap / rev, 2) if cap and rev and rev > 0 else None
    k["finAt"] = titles.get(keys[-1]) if keys else None
    k["q"] = [[titles[kk], val("매출액", kk), val("영업이익", kk)] for kk in act[-5:]]
    if len(act) >= 5:
        r0, r1 = val("매출액", act[-5]), val("매출액", act[-1])
        k["g"] = round((r1 / r0 - 1) * 100, 1) if r0 and r0 > 0 and r1 is not None else None
    if act:
        k["debt"], k["quick"] = val("부채비율", act[-1]), val("당좌비율", act[-1])
    return k


def flows(code):
    """최근 60거래일 외국인·기관 순매수 금액(억원, 수량×종가 근사)과 외국인 지분율(%)."""
    rows = json.loads(get(f"https://m.stock.naver.com/api/stock/{code}/trend?pageSize=60"))
    now = dt.datetime.now(KST)
    out, hold = [], None
    for r in sorted(rows, key=lambda x: x["bizdate"]):
        if r["bizdate"] == now.strftime("%Y%m%d") and now.hour < 16:
            continue  # 장중 값은 아직 확정 전
        c, f_, i_ = num(r["closePrice"]), num(r["foreignerPureBuyQuant"]), num(r["organPureBuyQuant"])
        hold = num(r.get("foreignerHoldRatio"))
        if None in (c, f_, i_):
            continue
        out.append([r["bizdate"], round(f_ * c / 1e8, 1), round(i_ * c / 1e8, 1)])
    return out, hold


def annual(code):
    """올해 예상 순이익(EPS) 증가율. 증권사 예상치가 없으면 빈 값."""
    a = json.loads(get(f"https://m.stock.naver.com/api/stock/{code}/finance/annual"))["financeInfo"]
    row = next((r["columns"] for r in a["rowList"] if r["title"] == "EPS"), {})
    val = lambda t: num(row.get(t["key"], {}).get("value"))
    act = [t for t in a["trTitleList"] if t["isConsensus"] == "N"]
    est = [t for t in a["trTitleList"] if t["isConsensus"] == "Y"]
    k = {}
    if act and est and val(act[-1]) is not None and val(est[-1]) is not None:
        e0, e1 = val(act[-1]), val(est[-1])
        k["ee"] = [est[-1]["key"], e1]
        if e0 > 0 and e1 > 0:
            k["eg"] = round((e1 / e0 - 1) * 100, 1)
        else:
            k["egs"] = "적자 예상" if e1 <= 0 else "흑자전환 예상"
        k["egAt"] = est[-1]["title"][:4] + "년"
    return k


def metrics(code, cap):
    k = {}
    d = json.loads(get(f"https://m.stock.naver.com/api/stock/{code}/integration"))
    ti = {x["code"]: x for x in (d.get("totalInfos") or [])}
    k["per"] = num(ti.get("per", {}).get("value"))
    k["fper"] = num(ti.get("cnsPer", {}).get("value"))
    k["pbr"] = num(ti.get("pbr", {}).get("value"))
    k["dy"] = num(ti.get("dividendYieldRatio", {}).get("value"))
    k["perAt"] = ti.get("per", {}).get("valueDesc")
    eps, bps = num(ti.get("eps", {}).get("value")), num(ti.get("bps", {}).get("value"))
    k["roe"] = round(eps / bps * 100, 2) if eps is not None and bps and bps > 0 else None  # 최근 4분기 순이익 ÷ 자기자본
    ci = d.get("consensusInfo") or {}
    k["tp"] = num(ci.get("priceTargetMean"))
    k["rec"] = num(ci.get("recommMean"))
    k["tpAt"] = ci.get("createDate")
    k["ind"] = d.get("industryCode")
    try:
        k.update(quarter(code, cap))
    except Exception:
        pass
    try:
        k.update(annual(code))
        if k.get("fper") and k["fper"] > 0 and (k.get("eg") or 0) > 0:
            k["peg"] = round(k["fper"] / k["eg"], 3)
    except Exception:
        pass
    k["cap"] = cap
    return k


def report(rid):
    return json.loads(get(f"https://m.stock.naver.com/api/research/company/{rid}"))["researchContent"]


def targets(code, maxn=10):
    """증권사별 최근 리포트 목표주가 (증권사당 최신 1건, 최대 maxn곳)와,
    최근 석 달 안에 리포트를 낸 증권사가 석 달 전보다 목표주가를 얼마나 바꿨는지 [평균 %, 올림, 내림, 그대로]."""
    lst = json.loads(get(f"https://m.stock.naver.com/api/research/stock/{code}?page=1&pageSize=40"))
    seen, picks = set(), []
    for r in lst:
        b = r.get("brokerName")
        if not b or b in seen:
            continue
        seen.add(b)
        picks.append(r["researchId"])
    out = []
    for rid in picks:
        if len(out) >= maxn:
            break
        try:
            c = report(rid)
        except Exception:
            continue
        g = num(c.get("goalPrice"))
        if not g or g <= 0:
            continue
        out.append([c.get("brokerName"), c.get("writeDate"), g, c.get("opinion") or "", num(c.get("priceAtWriteDate"))])
    out.sort(key=lambda x: x[1] or "", reverse=True)
    ago = (dt.datetime.now(KST) - dt.timedelta(days=90)).strftime("%Y-%m-%d")
    ch = []
    for b, date, g, *_ in out:
        old = next((r["researchId"] for r in lst if r.get("brokerName") == b and (r.get("writeDate") or "9") <= ago), None)
        if (date or "") <= ago or old is None:
            continue
        try:
            g0 = num(report(old).get("goalPrice"))
        except Exception:
            continue
        if g0 and 0.34 < g / g0 < 3:  # 액면분할·병합으로 단위가 달라진 것은 뺀다
            ch.append((g / g0 - 1) * 100)
    tc = [round(sum(ch) / len(ch), 1), sum(v > 0 for v in ch), sum(v < 0 for v in ch), sum(v == 0 for v in ch)] if ch else None
    return out, tc


def one(s, start, end, wstart):
    try:
        p = prices(s["c"], start, end)
    except Exception:
        p = []
    try:
        w = prices(s["c"], wstart, end, "week")
    except Exception:
        w = []
    try:
        k = metrics(s["c"], s["cap"])
    except Exception:
        k = {"cap": s["cap"]}
    k["tv"] = tv20(p)
    p = [r[:5] for r in p]
    w = [r[:5] for r in w]
    if k.get("tp"):
        try:
            k["tpl"], k["tc"] = targets(s["c"])
        except Exception:
            pass
    try:
        fl, k["fr"] = flows(s["c"])
    except Exception:
        fl = []
    return s["c"], {"n": s["n"], "m": s["m"], "p": p, "k": k, "fl": fl}, w


def main():
    out = sys.argv[1]
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    now = dt.datetime.now(KST)
    end = now.strftime("%Y%m%d")
    start = (now - dt.timedelta(days=372)).strftime("%Y%m%d")
    wstart = (now - dt.timedelta(days=5 * 366 + 7)).strftime("%Y%m%d")
    stocks = listing("KOSPI") + listing("KOSDAQ")
    if limit:
        stocks = stocks[:limit]
    print("종목 수", len(stocks), flush=True)
    shards, wshards, done = {}, {}, 0
    with ThreadPoolExecutor(8) as ex:
        for code, rec, w in ex.map(lambda s: one(s, start, end, wstart), stocks):
            shards.setdefault(code[-3:-1], {})[code] = rec
            wshards.setdefault(code[-3:-1], {})[code] = w
            done += 1
            if done % 200 == 0:
                print(done, flush=True)
    # 분기 실적 흐름 10개 분기: 최근 5개 분기는 네이버(정정·재분류 반영된 값), 그 이전 5개 분기는 DART 공시.
    # 겹치는 분기에서 두 값이 크게 다르면(정정 공시, 특이한 공시 형식) DART 값을 믿지 않고 네이버 5개 분기만 쓴다.
    def agree(a, b):
        return a is not None and b is not None and abs(a - b) <= max(abs(b) * 0.03, 1.0)
    try:
        kq = json.loads(get("https://raw.githubusercontent.com/minkun-admin/us-stock-data/main/compare/kr_q.json"))
        n_ext = n_bad = 0
        for sh in shards.values():
            for code, rec in sh.items():
                nav, dq = rec["k"].get("q") or [], kq.get(code) or []
                if len(nav) < 3 or not dq:
                    continue
                dmap = {x[0]: x for x in dq}
                overlap = [x for x in nav if x[0] in dmap]
                ok = len(overlap) >= 3 and all(agree(dmap[x[0]][1], x[1]) and agree(dmap[x[0]][2], x[2]) for x in overlap)
                if not ok:
                    n_bad += 1
                    continue
                older = [x for x in dq if x[0] < nav[0][0]]
                rec["k"]["q"] = (older + nav)[-10:]
                rec["k"]["qsrc"] = "dart+naver"
                n_ext += 1
        print("10개 분기: DART로 늘림", n_ext, "/ 네이버와 달라서 5개 분기 유지", n_bad, flush=True)
    except Exception as e:
        print("DART 10개 분기 없음(네이버 5개 분기 사용):", e, flush=True)
    # 공시 지표(주식 수 늘린 공시, 최대주주 지분율, 영업현금흐름, 배당성향)
    try:
        kx = json.loads(get("https://raw.githubusercontent.com/minkun-admin/us-stock-data/main/compare/kr_x.json"))
        n = 0
        for sh in shards.values():
            for code, rec in sh.items():
                if code in kx:
                    x = dict(kx[code])
                    # 영업현금흐름과 비교하는 '올해 누적 영업이익'은 위에서 검증한 분기 값으로 다시 계산
                    if x.get("ocfAt"):
                        y, mm = x["ocfAt"][:4], x["ocfAt"][5:7]
                        ops = [q[2] for q in rec["k"].get("q") or [] if q[0].startswith(y + ".") and q[0][5:7] <= mm]
                        if len(ops) == int(mm) // 3 and all(v is not None for v in ops):
                            x["opy"] = round(sum(ops), 1)
                    # EV/EBITDA = (시가총액 + 순부채) ÷ (최근 4분기 영업이익 + 감가상각비)
                    k = rec["k"]
                    if x.get("da") and k.get("cap") and k.get("op") is not None and k["op"] + x["da"] > 0 and k["cap"] + x["nd"] > 0:
                        k["ev"] = round((k["cap"] + x["nd"]) / (k["op"] + x["da"]), 1)
                    rec["k"]["x"] = x
                    n += 1
        print("DART 공시 지표 적용", n, flush=True)
    except Exception as e:
        print("DART 공시 지표 없음:", e, flush=True)
    os.makedirs(f"{out}/data/s", exist_ok=True)
    os.makedirs(f"{out}/data/w", exist_ok=True)
    for sh, recs in wshards.items():
        with open(f"{out}/data/w/{sh}.json", "w", encoding="utf-8") as f:
            json.dump(recs, f, ensure_ascii=False, separators=(",", ":"))
    for sh, recs in shards.items():
        with open(f"{out}/data/s/{sh}.json", "w", encoding="utf-8") as f:
            json.dump(recs, f, ensure_ascii=False, separators=(",", ":"))
    # 코스피·코스닥 지수 종가: 최근 1년 일별 d, 최근 5년 주별 w (시장 대비 강도 계산용)
    mkt = {}
    for m in ("KOSPI", "KOSDAQ"):
        try:
            mkt[m] = {"d": [[r[0], r[4]] for r in prices(m, start, end)], "w": [[r[0], r[4]] for r in prices(m, wstart, end, "week")]}
        except Exception as e:
            print("지수 실패", m, e, flush=True)
    idx = {"asOf": now.strftime("%Y-%m-%d %H:%M"), "idx": mkt,
           "list": [[s["c"], s["n"], s["m"]] for s in stocks]}
    with open(f"{out}/data/index.json", "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, separators=(",", ":"))
    empty = sum(1 for sh in shards.values() for r in sh.values() if not r["p"])
    print("완료", now.isoformat(), "가격 없음:", empty)


if __name__ == "__main__":
    main()
