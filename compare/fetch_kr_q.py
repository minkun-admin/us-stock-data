"""국내 상장사 최근 10개 분기 매출·영업이익 (금융감독원 OpenDART, 무료 인증키 필요).

네이버는 최근 5개 분기만 주기 때문에, 비교 차트의 '분기 실적 흐름' 10개 분기는 DART에서 받는다.
GitHub 저장소 Secret 'DART_API_KEY' 에 인증키가 있어야 실행되고, 없으면 아무것도 하지 않는다.

- 다중회사 주요계정 API(한 번에 100개 회사)를 써서 하루 약 300번만 호출한다.
- 분기보고서·반기보고서의 손익 '당기금액'은 3개월 값이고, 4분기는 사업보고서(1년) − 1~3분기로 계산한다.
- 단위는 네이버와 같은 억원.
결과: compare/kr_q.json  {종목코드: [["2026.09.", 매출, 영업이익], ...최대 10개]}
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
OUT = os.path.join(HERE, "kr_q.json")
KEY = os.environ.get("DART_API_KEY", "").strip()
API = "https://opendart.fss.or.kr/api/"
REPORTS = [("11013", "03"), ("11012", "06"), ("11014", "09"), ("11011", "12")]  # 1분기, 반기, 3분기, 사업보고서


def log(*a):
    print(*a, flush=True)


def get(path, **params):
    url = API + path + "?" + urllib.parse.urlencode(dict(crtfc_key=KEY, **params))
    for i in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return r.read()
        except Exception:
            if i == 2:
                raise
            time.sleep(2 * (i + 1))


def listed():
    """지금 상장된 코스피·코스닥 주식 코드 (네이버). 실패하면 None(= DART 목록 전체 사용)."""
    out = set()
    try:
        for m in ("KOSPI", "KOSDAQ"):
            page = 1
            while True:
                url = f"https://m.stock.naver.com/api/stocks/marketValue/{m}?page={page}&pageSize=100"
                d = json.loads(urllib.request.urlopen(url, timeout=30).read())
                out.update(s["itemCode"] for s in d["stocks"] if s.get("stockEndType") == "stock")
                if page * 100 >= d["totalCount"]:
                    break
                page += 1
        return out if len(out) > 1500 else None
    except Exception as e:
        log("상장 목록 실패:", e)
        return None


def corp_codes():
    z = zipfile.ZipFile(io.BytesIO(get("corpCode.xml")))
    root = ET.fromstring(z.read(z.namelist()[0]))
    out = {}
    for c in root.iter("list"):
        sc = (c.findtext("stock_code") or "").strip()
        if sc:
            out[sc] = c.findtext("corp_code").strip()
    return out


def amount(s):
    s = (s or "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def is_rev(name):
    n = name.replace(" ", "")
    return n.startswith("매출액") or n in ("수익(매출액)", "영업수익", "매출", "수익")


def is_op(name):
    n = name.replace(" ", "")
    return n.startswith("영업이익") or n == "영업손익"


def report(corps, year, rcode):
    """{corp_code: (매출, 영업이익)} — 연결(CFS) 우선, 없으면 별도(OFS). 원 단위."""
    res = {}

    def call(chunk):
        try:
            return json.loads(get("fnlttMultiAcnt.json", corp_code=",".join(chunk), bsns_year=year, reprt_code=rcode))
        except Exception as e:
            log("  호출 실패", year, rcode, e)
            return {}

    chunks = [corps[i:i + 20] for i in range(0, len(corps), 20)]  # 한 번에 너무 많이 물으면 DART가 응답을 못 함
    with ThreadPoolExecutor(4) as ex:
        answers = list(ex.map(call, chunks))
    for d in answers:
        if not d:
            continue
        if d.get("status") == "020":
            log("하루 호출 한도 초과:", d.get("message"))
            sys.exit(1)
        if d.get("status") not in ("000", "013"):
            if d.get("status") in ("010", "011", "012", "901"):
                log("인증키 문제:", d.get("status"), d.get("message"))
                sys.exit(1)
            continue
        tmp = {}
        for it in d.get("list", []):
            if it.get("sj_div") not in ("IS", "CIS"):
                continue
            key = (it["corp_code"], it.get("fs_div"))
            cur = tmp.setdefault(key, [None, None])
            v = amount(it.get("thstrm_amount"))
            if is_rev(it.get("account_nm", "")) and cur[0] is None:
                cur[0] = v
            elif is_op(it.get("account_nm", "")) and cur[1] is None:
                cur[1] = v
        for (cc, fs), v in tmp.items():
            if fs == "CFS" or cc not in res:
                res[cc] = tuple(v)
    return res


def main():
    if not KEY:
        log("DART_API_KEY 가 없어 국내 10분기 수집은 건너뜀")
        return
    codes = corp_codes()
    live = listed()
    if live:
        codes = {k: v for k, v in codes.items() if k in live}
    corps = sorted(set(codes.values()))
    rev_of = {v: k for k, v in codes.items()}
    log("상장사", len(codes))
    today = dt.date.today()
    data = {}  # stock_code -> {"YYYY.MM.": (rev, op)}
    for year in range(today.year - 2, today.year + 1):
        raw = {}
        for rcode, mm in REPORTS:
            if dt.date(year, int(mm), 28) > today:
                break
            raw[mm] = report(corps, year, rcode)
            log(year, mm, len(raw[mm]))
        for cc in set().union(*[set(x) for x in raw.values()]) if raw else []:
            sc = rev_of.get(cc)
            if not sc:
                continue
            qs = {mm: raw.get(mm, {}).get(cc) for mm in ("03", "06", "09", "12")}
            for mm in ("03", "06", "09"):
                if qs[mm] and qs[mm][0] is not None:
                    data.setdefault(sc, {})[f"{year}.{mm}."] = qs[mm]
            a = qs["12"]
            if a and a[0] is not None and all(qs[m] and qs[m][0] is not None for m in ("03", "06", "09")):
                r4 = a[0] - sum(qs[m][0] for m in ("03", "06", "09"))
                o4 = None
                if a[1] is not None and all(qs[m][1] is not None for m in ("03", "06", "09")):
                    o4 = a[1] - sum(qs[m][1] for m in ("03", "06", "09"))
                data.setdefault(sc, {})[f"{year}.12."] = (r4, o4)
    out = {}
    for sc, qd in data.items():
        lst = [[k, round(v[0] / 1e8, 1), None if v[1] is None else round(v[1] / 1e8, 1)] for k, v in sorted(qd.items())][-10:]
        if len(lst) >= 2:
            out[sc] = lst
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    log("완료", len(out), "종목")


if __name__ == "__main__":
    main()
