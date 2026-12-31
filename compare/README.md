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

## 미국 종목은 무엇이 들어가나

S&P500 + 나스닥100 + 시가총액 100억 달러 이상 + **`kr_names.json`(한글 이름표)에 있는 종목**. 작은 회사를 넣고 싶으면 `kr_names.json` 에 `"DUOL": "듀오링고"` 처럼 한 줄만 적으면 돼요.

## 지표 8개 추가 (2026-12-31) — 어디서 오나

| 지표 | 국내 | 미국 |
|---|---|---|
| RSI | 일봉·주봉으로 페이지가 계산 (14일 / 3년·5년은 14주) | 같음 |
| 시장 대비 강도 | 종목 등락률 − 코스피·코스닥 등락률 (`data/index.json` 의 `idx`) | S&P500 (`us/index.json` 의 `idx`) |
| ROE | 네이버 EPS ÷ BPS (`k.roe`) | 야후 `returnOnEquity` |
| PEG | 추정 PER ÷ 올해 예상 EPS 증가율 (`k.peg`, `k.eg`, `k.egs`) | 추정 PER ÷ 다음 회계연도 EPS 증가율 |
| EV/EBITDA | DART: (시총 + 순부채 `x.nd`) ÷ (4분기 영업이익 + 감가상각비 `x.da`). 금융회사는 없음 | 야후, 해외 기업은 달러로 다시 계산 |
| 외국인 지분율 | 네이버 (`k.fr`) | 대신 기관 보유 비율 (`k.ih`) |
| 외국인·기관 순매수 | 네이버 60거래일 `fl: [[날짜, 외국인억, 기관억], …]` | 없음 |
| 이익 전망 변화 | 증권사별 목표주가를 석 달 전과 비교 (`k.tc: [평균%, 올림, 내림, 그대로]`) | 예상 EPS를 한 달·석 달 전과 비교 (`k.rv`) |

- 에프앤가이드·와이즈리포트 페이지는 "허가 없이 데이터베이스화 금지"라고 적혀 있어 쓰지 않아요. 그래서 국내 EV/EBITDA는 DART로 계산해요.
- 감가상각비는 사업보고서 주석(XBRL)에서 1년에 한 번 받아요. 파일이 커서 시가총액 큰 회사부터 며칠에 나눠 받고 `dart_cache/x.json` 에 쌓아요.

## 아티팩트 안의 파일 배치

```
index.html            ← web/index.html
update.py.txt         ← update_kr.py
data/index.json, data/s/*.json, data/w/*.json   ← 국내 (매일 예약 작업이 새로 만듦, 저장소엔 안 넣음)
data/us/index.json, data/us/s/*.json, data/us/w/*.json  ← compare/us/
```
