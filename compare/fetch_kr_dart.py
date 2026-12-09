"""국내 상장사 공시(OpenDART) 데이터 — 종목 비교 차트용. GitHub Secret 'DART_API_KEY' 필요(없으면 건너뜀).

만드는 것
  compare/kr_q.json  {종목코드: [["2026.09.", 매출, 영업이익], ...최근 10개 분기]}   (억원)
  compare/kr_x.json  {종목코드: {
        "dil": {"cb": 횟수, "bw": 횟수, "ri": 횟수, "last": "2026-08-14"},   최근 2년 전환사채·신주인수권부사채·유상증자 결정
        "hold": 최대주주(특수관계인 포함) 보통주 지분율 %, "holdAt": "2026.09.",
        "ocf": 영업활동 현금흐름(올해 누적, 억원), "opy": 같은 기간 영업이익(억원), "ocfAt": "2026.09.",
        "pay": 현금배당성향 %, "payAt": "2025"}}

DART 서버가 미국에 있는 GitHub에서 느려서, 한 번 받은 보고서는 compare/dart_cache/ 에 저장해 두고
새 보고서만 받는다. 처음엔 양이 많아 하루에 다 못 받으면(시간 제한) 다음 날 이어서 받는다.
"""
import datetime as dt
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "dart_cache")
KEY = os.environ.get("DART_API_KEY", "").strip()
API = "https://opendart.fss.or.kr/api/"
REPORTS = [("11013", "03"), ("11012", "06"), ("11014", "09"), ("11011", "12")]  # 1분기, 반기, 3분기, 사업보고서
START = time.time()
BUDGET = float(os.environ.get("DART_MINUTES", "95")) * 60  # 이 시간이 지나면 남은 건 다음 실행으로
TODAY = dt.date.today()


def log(*a):
    print(f"[{(time.time() - START) / 60:5.1f}분]", *a, flush=True)


def time_left():
    return time.time() - START < BUDGET


def jload(name, default):
    p = os.path.join(CACHE, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def jsave(name, obj, where=CACHE):
    os.makedirs(where, exist_ok=True)
    json.dump(obj, open(os.path.join(where, name), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def get(path, **params):
    url = API + path + "?" + urllib.parse.urlencode(dict(crtfc_key=KEY, **params))
    for i in range(3):
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                return r.read()
        except Exception:
            if i == 2:
                raise
            time.sleep(2 * (i + 1))


def api(path, **params):
    d = json.loads(get(path, **params))
    st = d.get("status")
    if st == "020":
        raise SystemExit("DART 하루 호출 한도 초과: " + str(d.get("message")))
    if st in ("010", "011", "012", "901"):
        raise SystemExit("DART 인증키 문제: " + str(d.get("message")))
    return d


def amount(s):
    s = (s or "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


# ---------- 회사 목록 ----------
def listed():
    out = set()
    for m in ("KOSPI", "KOSDAQ"):
        page = 1
        while True:
            d = json.loads(urllib.request.urlopen(f"https://m.stock.naver.com/api/stocks/marketValue/{m}?page={page}&pageSize=100", timeout=30).read())
            out.update(s["itemCode"] for s in d["stocks"] if s.get("stockEndType") == "stock")
            if page * 100 >= d["totalCount"]:
                break
            page += 1
    return out


def corp_codes():
    c = jload("corps.json", {})
    if c and (TODAY - dt.date.fromisoformat(c["upd"])).days < 7:
        return c["map"]
    z = zipfile.ZipFile(io.BytesIO(get("corpCode.xml")))
    root = ET.fromstring(z.read(z.namelist()[0]))
    m = {}
    for e in root.iter("list"):
        sc = (e.findtext("stock_code") or "").strip()
        if sc:
            m[sc] = e.findtext("corp_code").strip()
    jsave("corps.json", {"upd": TODAY.isoformat(), "map": m})
    return m


# ---------- ① 분기 매출·영업이익 ----------
def is_rev(n):
    n = n.replace(" ", "")
    return n.startswith("매출액") or n in ("수익(매출액)", "영업수익", "매출", "수익")


def is_op(n):
    n = n.replace(" ", "")
    return n.startswith("영업이익") or n == "영업손익"


def fetch_report(corps, year, rcode):
    """다중회사 주요계정: {corp_code: [매출, 영업이익]} (원). 연결 우선."""
    res = {}

    def call(chunk):
        try:
            return api("fnlttMultiAcnt.json", corp_code=",".join(chunk), bsns_year=year, reprt_code=rcode)
        except SystemExit:
            raise
        except Exception as e:
            log("  호출 실패", year, rcode, e)
            return {}

    chunks = [corps[i:i + 10] for i in range(0, len(corps), 10)]
    with ThreadPoolExecutor(10) as ex:
        answers = list(ex.map(call, chunks))
    for d in answers:
        tmp = {}
        for it in d.get("list", []) if d else []:
            if it.get("sj_div") not in ("IS", "CIS"):
                continue
            cur = tmp.setdefault((it["corp_code"], it.get("fs_div")), [None, None])
            v = amount(it.get("thstrm_amount"))
            if is_rev(it.get("account_nm", "")) and cur[0] is None:
                cur[0] = v
            elif is_op(it.get("account_nm", "")) and cur[1] is None:
                cur[1] = v
        for (cc, fs), v in tmp.items():
            if fs == "CFS" or cc not in res:
                res[cc] = v
    return res


def quarters(corps):
    """보고서별 결과를 캐시해 두고, 끝난 지 200일이 안 된 기간(공시·정정이 아직 나오는 기간)만 다시 받는다."""
    raw = {}
    for year in range(TODAY.year - 2, TODAY.year + 1):
        for rcode, mm in REPORTS:
            end = dt.date(year, int(mm), 28)
            if end + dt.timedelta(days=30) > TODAY:
                continue
            name = f"q_{year}_{rcode}.json"
            cached = jload(name, None)
            if cached is None or (TODAY - end).days < 120:
                if not time_left():
                    log("시간 제한: 분기 보고서 일부는 다음에", name)
                    raw[(year, mm)] = cached or {}
                    continue
                cached = fetch_report(corps, year, rcode)
                jsave(name, cached)
                log("분기 보고서", year, mm, len(cached))
            raw[(year, mm)] = cached
    data = {}  # corp -> {"YYYY.MM.": (rev, op)}
    for year in range(TODAY.year - 2, TODAY.year + 1):
        r = {mm: raw.get((year, mm), {}) for _, mm in REPORTS}
        for cc in set().union(*[set(x) for x in r.values()]):
            q = {mm: r[mm].get(cc) for mm in r}
            for mm in ("03", "06", "09"):
                if q[mm] and q[mm][0] is not None:
                    data.setdefault(cc, {})[f"{year}.{mm}."] = tuple(q[mm])
            a = q["12"]
            if a and a[0] is not None and all(q[m] and q[m][0] is not None for m in ("03", "06", "09")):
                r4 = a[0] - sum(q[m][0] for m in ("03", "06", "09"))
                o4 = a[1] - sum(q[m][1] for m in ("03", "06", "09")) if a[1] is not None and all(q[m][1] is not None for m in ("03", "06", "09")) else None
                data.setdefault(cc, {})[f"{year}.12."] = (r4, o4)
    return data, raw


# ---------- ⭐1 주식 수를 늘린 공시 (최근 2년) ----------
def dilution():
    cache = jload("dil.json", {"done": [], "items": []})
    done = set(cache["done"])  # 다 받은 3개월 구간
    items = {i[0]: i for i in cache["items"]}  # 접수번호 -> [접수번호, 종목코드, 날짜, 종류]
    start = TODAY - dt.timedelta(days=730)
    s = start
    while s <= TODAY and time_left():
        e = min(s + dt.timedelta(days=89), TODAY)
        key = f"{s:%Y%m%d}-{e:%Y%m%d}"
        recent = (TODAY - e).days < 10  # 최근 구간은 매일 다시
        if key not in done or recent:
            for cls in ("Y", "K"):
                page = 1
                while True:
                    try:
                        d = api("list.json", bgn_de=f"{s:%Y%m%d}", end_de=f"{e:%Y%m%d}", pblntf_detail_ty="B001",
                                corp_cls=cls, page_no=page, page_count=100)
                    except SystemExit:
                        raise
                    except Exception as ex:
                        log("  공시 목록 실패", key, ex)
                        break
                    for it in d.get("list", []):
                        nm = it.get("report_nm", "").replace(" ", "")
                        if "정정" in nm or not it.get("stock_code"):
                            continue
                        kind = "cb" if "전환사채권발행결정" in nm else "bw" if "신주인수권부사채권발행결정" in nm else "ri" if "유상증자결정" in nm else None
                        if kind:
                            items[it["rcept_no"]] = [it["rcept_no"], it["stock_code"], it["rcept_dt"], kind]
                    if page >= int(d.get("total_page") or 1):
                        break
                    page += 1
            if not recent:
                done.add(key)
        s = e + dt.timedelta(days=1)
    cut = f"{start:%Y%m%d}"
    keep = [i for i in items.values() if i[2] >= cut]
    jsave("dil.json", {"done": sorted(done), "items": sorted(keep)})
    out = {}
    for _, sc, d, kind in keep:
        o = out.setdefault(sc, {"cb": 0, "bw": 0, "ri": 0, "last": ""})
        o[kind] += 1
        dd = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        o["last"] = max(o["last"], dd)
    complete = s > TODAY  # 2년 구간을 끝까지 다 봤는지
    log("주식 수 늘린 공시", len(keep), "건,", len(out), "종목", "(전체 확인)" if complete else "(일부만, 다음에 이어서)")
    return out, complete


# ---------- ⭐2 최대주주 지분율 · ⭐3 영업현금흐름 · 5 배당성향 (회사마다 1번씩, 결과 저장) ----------
def latest_report(raw, cc):
    """그 회사가 낸 가장 최근 정기보고서 (year, rcode, mm)."""
    best = None
    for (y, mm), r in raw.items():
        if cc in r and r[cc][0] is not None and (best is None or (y, mm) > (best[0], best[2])):
            best = (y, dict((m, c) for c, m in REPORTS)[mm], mm)
    return best


def hold_of(cc, y, rc):
    """최대주주+특수관계인 보통주 지분율. 보고서마다 '주식 종류'·'합계' 표기가 달라서 여러 경우를 본다."""
    d = api("hyslrSttus.json", corp_code=cc, bsns_year=y, reprt_code=rc)
    rows = d.get("list", [])
    common = lambda r: "우선" not in (r.get("stock_knd") or "") and "종류" not in (r.get("stock_knd") or "")
    is_sum = lambda r: (r.get("nm") or "").replace(" ", "") in ("계", "합계", "소계") or (r.get("relate") or "").replace(" ", "") in ("계", "합계")
    sums = [amount(r.get("trmend_posesn_stock_qota_rt")) for r in rows if common(r) and is_sum(r)]
    sums = [v for v in sums if v is not None and v > 0]
    if sums:
        return max(sums)
    vals = [amount(r.get("trmend_posesn_stock_qota_rt")) for r in rows if common(r) and not is_sum(r)]
    vals = [v for v in vals if v is not None]
    return round(sum(vals), 2) if vals else None


def ocf_of(cc, y, rc):
    for fs in ("CFS", "OFS"):
        d = api("fnlttSinglAcntAll.json", corp_code=cc, bsns_year=y, reprt_code=rc, fs_div=fs)
        for r in d.get("list", []):
            if r.get("sj_div") != "CF":
                continue
            nm = (r.get("account_nm") or "").replace(" ", "")
            if r.get("account_id") == "ifrs-full_CashFlowsFromUsedInOperatingActivities" or (nm.startswith("영업활동") and "현금흐름" in nm):
                v = amount(r.get("thstrm_amount"))
                if v is not None:
                    return v
    return None


def pay_of(cc, y):
    d = api("alotMatter.json", corp_code=cc, bsns_year=y, reprt_code="11011")
    best = None
    for r in d.get("list", []):
        se = (r.get("se") or "").replace(" ", "")
        if "현금배당성향" in se:
            v = amount(r.get("thstrm"))
            if v is not None and (best is None or "연결" in se):
                best = v
    return best


def extras(corps, raw, qdata):
    cache = jload("x.json", {})  # corp -> {"hold":[기간,값], "ocf":[기간,값], "pay":[연도,값]}
    jobs = []
    pay_year = TODAY.year - 1 if TODAY.month >= 4 else TODAY.year - 2
    for cc in corps:
        lr = latest_report(raw, cc)
        c = cache.get(cc, {})
        if lr:
            per = f"{lr[0]}.{lr[2]}."
            if (c.get("hold") or [None])[0] != per or (c.get("hold") or [0, None])[1] in (None, 0):  # 비었던 것은 다시
                jobs.append(("hold", cc, lr, per))
            if (c.get("ocf") or [None])[0] != per:
                jobs.append(("ocf", cc, lr, per))
        if (c.get("pay") or [None])[0] != str(pay_year):
            jobs.append(("pay", cc, None, str(pay_year)))
    log("공시 상세 받을 일", len(jobs))

    def run(job):
        kind, cc, lr, per = job
        if not time_left():
            return job, "skip"
        try:
            if kind == "hold":
                return job, hold_of(cc, lr[0], lr[1])
            if kind == "ocf":
                return job, ocf_of(cc, lr[0], lr[1])
            return job, pay_of(cc, per)
        except SystemExit:
            raise
        except Exception:
            return job, "skip"

    n = 0
    with ThreadPoolExecutor(10) as ex:
        for (kind, cc, lr, per), v in ex.map(run, jobs):
            if v == "skip":
                continue
            cache.setdefault(cc, {})[kind] = [per, v]
            n += 1
            if n % 500 == 0:
                log("  공시 상세", n)
                jsave("x.json", cache)
    jsave("x.json", cache)
    log("공시 상세 완료", n, "/", len(jobs))
    return cache


def main():
    if not KEY:
        log("DART_API_KEY 가 없어 건너뜀")
        return
    codes = corp_codes()
    try:
        live = listed()
        if len(live) > 1500:
            codes = {k: v for k, v in codes.items() if k in live}
    except Exception as e:
        log("상장 목록 실패(DART 목록 전체 사용):", e)
    to_stock = {v: k for k, v in codes.items()}
    corps = sorted(to_stock)
    log("대상 회사", len(corps))

    qdata, raw = quarters(corps)
    kq = {}
    for cc, qd in qdata.items():
        lst = [[k, round(v[0] / 1e8, 1), None if v[1] is None else round(v[1] / 1e8, 1)] for k, v in sorted(qd.items())][-10:]
        if len(lst) >= 2 and cc in to_stock:
            kq[to_stock[cc]] = lst
    jsave("kr_q.json", kq, HERE)
    log("10개 분기 완료", len(kq), "종목")

    dil, dil_done = dilution() if time_left() else ({}, False)
    x = extras(corps, raw, qdata) if time_left() else jload("x.json", {})
    out = {}
    for cc, c in x.items():
        sc = to_stock.get(cc)
        if not sc:
            continue
        o = {}
        if c.get("hold") and c["hold"][1] is not None:
            o["hold"], o["holdAt"] = c["hold"][1], c["hold"][0]
        if c.get("ocf") and c["ocf"][1] is not None:
            per = c["ocf"][0]
            o["ocf"], o["ocfAt"] = round(c["ocf"][1] / 1e8, 1), per
            y, mm = per[:4], per[5:7]
            ops = [v[1] for k, v in qdata.get(cc, {}).items() if k.startswith(y + ".") and k[5:7] <= mm]
            if ops and all(v is not None for v in ops) and len(ops) == int(mm) // 3:
                o["opy"] = round(sum(ops) / 1e8, 1)
        if c.get("pay") and c["pay"][1] is not None:
            o["pay"], o["payAt"] = c["pay"][1], c["pay"][0]
        if o:
            out[sc] = o
    for sc, d in dil.items():
        out.setdefault(sc, {})["dil"] = d
    for sc in to_stock.values():  # 2년 구간을 다 봤는데 한 번도 없으면 0으로
        if sc not in dil and dil_done:
            out.setdefault(sc, {})["dil"] = {"cb": 0, "bw": 0, "ri": 0, "last": ""}
    jsave("kr_x.json", out, HERE)
    log("완료: 지표", len(out), "종목")


if __name__ == "__main__":
    main()
