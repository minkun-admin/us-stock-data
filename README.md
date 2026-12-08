# us-stock-data

섹터별 종목 비교 차트(Claude 대시보드)의 미국 종목 시세 저장소예요.
GitHub Actions가 매일 아침(한국시간 06:17, 화~토) 야후 파이낸스에서 일별 시세를 받아 `data/` 폴더에 저장해요.

- 종목 목록: `tickers.json`
- 받는 프로그램: `fetch.py`
- 결과: `data/<세트>_prices.json`, `data/<세트>_quotes.json`, `data/status.json`
