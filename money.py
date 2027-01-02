"""증시 자금(신용잔고·예탁금)과 품목별 수출액 (테마차트 5번 수급 · 8번 매크로 탭용)

- 신용융자 잔고, 투자자예탁금: 공공데이터포털 금융위원회_금융투자협회종합통계정보 (날마다, 하루 이틀 늦게)
- 품목별 수출액: 공공데이터포털 관세청_품목별 수출입실적 (달마다, 다음 달 중순쯤)
열쇠: 환경변수 DATA_GO_KR_KEY (GitHub Secret). 열쇠는 기록에 남기지 않는다.
출력: data/credit.json  [{date, kospi, kosdaq, dep}]  조 원
      data/exports.json [{id, name, hs, date(YYYY-MM-01), value}]  억 달러
      data/money_status.json
"""
import datetime as dt, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
P = lambda n: os.path.join(ROOT, "data", n)
KEY = urllib.parse.unquote(os.environ.get("DATA_GO_KR_KEY", "").strip())
KOFIA = "https://apis.data.go.kr/1160100/service/GetKofiaStatisticsInfoService/"
CUSTOMS = "https://apis.data.go.kr/1220000/Itemtrade/getItemtradeList"
YEARS = 5
# 품목 이름, 관세청 품목번호(HS)
ITEMS = [("semi", "반도체", "8542"), ("dram", "디램", "8542321010"), ("car", "승용차", "8703"), ("ship", "선박", "89"),
         ("cosm", "화장품", "3304"), ("trans", "변압기·전원장치", "8504"), ("batt", "2차전지", "850760"), ("ramen", "라면", "190230")]
errors = []


def call(u, **p):
    q, err = urllib.parse.urlencode({"serviceKey": KEY, **p}), None
    for k in range(4):
        try:
            r = urllib.request.Request(f"{u}?{q}", headers={"User-Agent": "stock-data-bot/1.0"})
            return urllib.request.urlopen(r, timeout=40).read().decode("utf-8")
        except urllib.error.HTTPError as e:
            m = re.search(r'returnAuthMsg"?\s*[:>]\s*"?([^"<]+)', e.read().decode("utf-8", "replace"))
            err = f"HTTP {e.code} {m.group(1) if m else ''}"
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
        time.sleep(3 * (k + 1))
    raise RuntimeError(err.replace(KEY, "***"))


def kofia(op):
    """최근 YEARS년 전체. 한 번에 많이 달라고 하면 서버가 끊어서 300줄씩."""
    out, page, cut = [], 1, (dt.date.today() - dt.timedelta(days=366 * YEARS)).strftime("%Y%m%d")
    while True:
        b = json.loads(call(KOFIA + op, resultType="json", numOfRows=300, pageNo=page))["response"]
        if b["header"]["resultCode"] != "00":
            raise RuntimeError(b["header"].get("resultMsg"))
        it = (b["body"].get("items") or {}).get("item") or []
        out += it
        if not it or len(out) >= int(b["body"]["totalCount"]) or it[-1]["basDt"] < cut:
            return [x for x in out if x["basDt"] >= cut]
        page += 1


def credit():
    jo = lambda v: round(float(v) / 1e12, 3)
    c = {x["basDt"]: (jo(x["crdTrFingScrs"]), jo(x["crdTrFingKosdaq"])) for x in kofia("getGrantingOfCreditBalanceInfo")}
    d = {x["basDt"]: jo(x["invrDpsgAmt"]) for x in kofia("getSecuritiesMarketTotalCapitalInfo")}
    rows = [{"date": f"{k[:4]}-{k[4:6]}-{k[6:]}", "kospi": c[k][0], "kosdaq": c[k][1], "dep": d[k]} for k in sorted(c.keys() & d.keys()) if c[k][0] and d[k]]
    if len(rows) < 250:
        raise RuntimeError(f"{len(rows)}일치뿐")
    return rows


def parse(xml):
    """달마다 수출액(억 달러) 합. 합계 줄(품목번호 없음)은 뺀다."""
    g = lambda b, k: (re.search(f"<{k}>(.*?)</{k}>", b, re.S) or [None, ""])[1].strip()
    if g(xml, "resultCode") not in ("00", "0"):
        raise RuntimeError(g(xml, "resultMsg") or g(xml, "returnAuthMsg") or "알 수 없는 응답")
    m = {}
    for b in re.findall(r"<item>(.*?)</item>", xml, re.S):
        y = re.fullmatch(r"(\d{4})\.(\d{2})", g(b, "year"))
        if y and g(b, "hsCode").isdigit():
            k = f"{y[1]}-{y[2]}-01"
            m[k] = m.get(k, 0) + float(g(b, "expDlr") or 0) / 1e8
    return m


def exports(old):
    """한 번에 1년까지만 물을 수 있어 해마다 나눠 받는다. 지난 해들은 전에 받은 값을 쓰고 최근 2년만 새로 받는다(값이 고쳐질 수 있어서)."""
    now, out = dt.date.today(), []
    for id_, name, hs in ITEMS:
        have = {r["date"]: r["value"] for r in old if r["id"] == id_ and r.get("hs") == hs}
        try:
            for y in range(now.year - YEARS, now.year + 1):
                if y < now.year - 1 and sum(k.startswith(str(y)) for k in have) == 12:
                    continue
                new = parse(call(CUSTOMS, strtYymm=f"{y}01", endYymm=f"{y}12", hsSgn=hs))
                have.update({k: round(v, 3) for k, v in new.items() if v > 0})
                time.sleep(0.5)
        except Exception as e:
            errors.append(f"수출 {name}: {e}")
        out += [{"id": id_, "name": name, "hs": hs, "date": k, "value": have[k]} for k in sorted(have)]
    return out


def main():
    if not KEY:
        sys.exit("DATA_GO_KR_KEY 가 없어요")
    load = lambda n: json.load(open(P(n), encoding="utf-8")) if os.path.exists(P(n)) else []
    save = lambda n, o: json.dump(o, open(P(n), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    try:
        r = credit()
        save("credit.json", r)
        print("신용·예탁금", len(r), r[0], r[-1], flush=True)
    except Exception as e:
        errors.append(f"신용·예탁금: {e}")
    e = exports(load("exports.json"))
    if e:
        save("exports.json", e)
        for id_, name, _ in ITEMS:
            q = [x for x in e if x["id"] == id_]
            print("수출", name, len(q), *( [q[0]["date"], q[-1]["date"], q[-1]["value"]] if q else []), flush=True)
    save("money_status.json", {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "errors": errors})
    print("오류", errors)


if __name__ == "__main__":
    main()
