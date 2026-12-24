# 종목 비교 차트 (웹앱)

국내 주식·미국 주식을 최대 5개까지 한 차트에 겹쳐 보고, PER·PBR·매출 같은 지표를 나란히 비교하는 웹 페이지예요.
보는 곳: Claude 아티팩트 "종목 비교 차트" — https://claude.ai/artifact/4WTMHrCFgXBnPDrSNNPK1e

## 파일 구조

| 파일 | 하는 일 |
|---|---|
| `web/index.html` | 웹 페이지 본체 (화면·차트·표 전부 이 파일 하나) |
| `update_kr.py` | 국내 데이터 수집기 (네이버증권). 아티팩트에는 `update.py.txt` 로 들어 있음 |
| `fetch_us.py` | 미국 데이터 수집기 (야후 파이낸스). GitHub Actions `compare.yml` 이 매일 실행 → `us/` |
| `fetch_kr_dart.py` | 국내 공시(DART) 수집기. GitHub Actions `compare-kr.yml` 이 매일 실행 → `kr_q.json`, `kr_x.json` |

## 데이터가 매일 바뀌는 흐름

```
06:47  GitHub Actions  → compare/us/            (미국 시세·지표)
14:23  GitHub Actions  → compare/kr_q.json, kr_x.json  (국내 공시)
16:37  Claude 예약 작업 "📊 종목 비교 · 전체 갱신"
        ① update_kr.py 실행 (네이버증권, 25~50분) → 국내 data/
        ② compare/us/ 를 가져옴
        ③ 아티팩트에 data/ 파일만 교체 게시
```

## 아티팩트 안의 파일 배치

```
index.html            ← web/index.html
update.py.txt         ← update_kr.py
data/index.json, data/s/*.json, data/w/*.json   ← 국내 (매일 예약 작업이 새로 만듦, 저장소엔 안 넣음)
data/us/index.json, data/us/s/*.json, data/us/w/*.json  ← compare/us/
```
