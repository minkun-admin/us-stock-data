"""산업 지도 단계별 사진 후보를 위키미디어 공용(Wikimedia Commons)에서 받는다.

자유 라이선스(퍼블릭 도메인, CC0, CC BY, CC BY-SA)만 받는다.
결과: images/cand/<산업>_<단계>_<n>.jpg, images/candidates.json (출처·라이선스·작성자)
"""
import json, os, re, time, urllib.parse, urllib.request

UA = {"User-Agent": "us-stock-data-bot/1.0 (https://github.com/minkun-admin/us-stock-data; personal dashboard)"}
API = "https://commons.wikimedia.org/w/api.php"
OK = re.compile(r"^(public domain|pd|cc0|cc[- ]by(-sa)?[- ]?\d|cc[- ]by(-sa)?$)", re.I)
PER_KEY = int(os.environ.get("PER_KEY", "6"))


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()


def strip(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def search(q, n=10):
    p = {"action": "query", "format": "json", "generator": "search", "gsrsearch": "filetype:bitmap " + q,
         "gsrnamespace": 6, "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 640}
    for k in range(4):  # 요청이 몰리면 위키미디어가 error 로 답한다 → 쉬었다가 다시
        j = json.loads(get(API + "?" + urllib.parse.urlencode(p)))
        if "error" not in j:
            break
        print("api error", q, j["error"].get("code"))
        time.sleep(8 * (k + 1))
    print("search", q, len((j.get("query") or {}).get("pages", {})))
    pages = sorted((j.get("query") or {}).get("pages", {}).values(), key=lambda x: x.get("index", 99))
    out = []
    for pg in pages:
        ii = (pg.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata") or {}
        lic = strip((md.get("LicenseShortName") or {}).get("value"))
        if not OK.match(lic) or ii.get("mime") not in ("image/jpeg", "image/png"):
            continue
        if (ii.get("width") or 0) < 500:
            continue
        out.append({"title": pg["title"], "thumb": ii.get("thumburl"), "page": ii.get("descriptionurl"), "license": lic,
                    "artist": strip((md.get("Artist") or {}).get("value"))[:80] or "알 수 없음",
                    "desc": strip((md.get("ImageDescription") or {}).get("value"))[:160]})
    return out


QF = os.environ.get("QFILE", "images/queries.json")
OUT = os.environ.get("OUT", "images/candidates.json")
SUF = os.environ.get("SUF", "")
Q = json.load(open(QF, encoding="utf-8"))
os.makedirs("images/cand", exist_ok=True)
cand = {}
for key, qs in Q.items():
    got, seen = [], set()
    for q in qs:
        try:
            for c in search(q):
                if c["title"] in seen:
                    continue
                seen.add(c["title"]); c["query"] = q; got.append(c)
                if len(got) >= PER_KEY:
                    break
        except Exception as e:
            print("search fail", key, q, e)
        if len(got) >= PER_KEY:
            break
        time.sleep(0.5)
    for n, c in enumerate(got):
        fn = f"images/cand/{key.replace(':', '_')}_{SUF}{n}.jpg"
        try:
            open(fn, "wb").write(get(c["thumb"]))
            c["file"] = fn
        except Exception as e:
            print("download fail", key, c["title"], e)
        time.sleep(0.3)
    cand[key] = [c for c in got if c.get("file")]
    print(key, len(cand[key]))
json.dump(cand, open(OUT, "w"), ensure_ascii=False, indent=1)
