"""산업 지도: industry_map.json(산업·단계·종목)에 네이버 증권 종가(최근 5년: 최근 약 1년은 일별, 그 전은 주별)를 붙여 data/industry.json 으로 저장한다.

한 줄 = 한 산업의 한 종목
{ind, indName, indDesc, stages:[[단계 이름, 설명, (선택) 묶음 이름], ...], stage(1부터), code, name, product, px:[[날짜, 종가], ...]}
"""
import concurrent.futures as cf, datetime, json, re, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
DAYS = 1900  # 5년 + 여유
DAILY = 268  # 최근 이만큼은 일별 그대로, 그 전은 주마다 마지막 거래일만 남겨 파일을 줄인다

# 코넥스 시절 값이 지금과 가격 단위가 달라(2025-03-28 19,510 → 04-04 5,372) 코스닥 이전 상장 뒤만 쓴다
START = {"448900": "2025-03-29"}  # 한국피아이엠


def closes(code):
    end = datetime.date.today()
    start = end - datetime.timedelta(days=DAYS)
    u = (f"https://m.stock.naver.com/front-api/external/chart/domestic/info?symbol={code}&requestType=1"
         f"&startTime={start:%Y%m%d}&endTime={end:%Y%m%d}&timeframe=day")
    for k in range(3):
        try:
            t = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20).read().decode("utf-8")
            break
        except Exception:
            if k == 2:
                raise
            time.sleep(1.5)
    rows = [(f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:]}", float(r[1])) for r in re.findall(r'\["(\d{8})",\s*[\d.]+,\s*[\d.]+,\s*[\d.]+,\s*([\d.]+)', t)]
    kst = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=9)
    if rows and rows[-1][0] == kst.strftime("%Y-%m-%d") and kst.hour < 16:
        rows = rows[:-1]  # 장중 값 제외
    rows = [r for r in rows if r[0] >= START.get(code, "")]
    old, new = rows[:-DAILY], rows[-DAILY:]
    wk = {}
    for d, c in old:
        wk[datetime.date.fromisoformat(d).isocalendar()[:2]] = (d, c)
    return [[d, c] for d, c in list(wk.values()) + new]


m = json.load(open("industry_map.json", encoding="utf-8"))
codes = {s[0] for ind in m for s in ind["stocks"]}
px, fails = {}, []
with cf.ThreadPoolExecutor(6) as ex:
    fut = {ex.submit(closes, c): c for c in codes}
    for f in cf.as_completed(fut):
        try:
            px[fut[f]] = f.result()
        except Exception:
            fails.append(fut[f])
out = []
for ind in m:
    for code, name, stage, product in ind["stocks"]:
        out.append({"ind": ind["id"], "indName": ind["name"], "indDesc": ind["desc"], "stages": ind["stages"],
                    "stage": stage, "code": code, "name": name, "product": product, "px": px.get(code, [])})
if len(px) < len(codes) * 0.5:
    raise SystemExit(f"too many fails {len(fails)}")
json.dump(out, open("data/industry.json", "w"), ensure_ascii=False, separators=(",", ":"))
json.dump({"updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "fails": fails},
          open("data/industry_status.json", "w"), ensure_ascii=False)
print("rows", len(out), "codes", len(codes), "fails", fails)
