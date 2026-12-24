# us-stock-data

섹터별 종목 비교 차트(Claude 대시보드)의 미국 종목 시세 저장소예요.
GitHub Actions가 매일 아침(한국시간 06:17, 화~토) 야후 파이낸스에서 일별 시세를 받아 `data/` 폴더에 저장해요.

- 종목 목록: `tickers.json`
- 받는 프로그램: `fetch.py`
- 결과: `data/<세트>_prices.json`, `data/<세트>_quotes.json`, `data/status.json`

## docs/ — 북마크용 바로가기 페이지

크롬 북마크에 이모지 아이콘이 보이게 하는 작은 페이지예요(GitHub Pages, main 브랜치의 `/docs`).
1.2초 뒤 차트로 자동으로 넘어가요. 안에는 차트 링크만 있고, 차트는 주인만 열 수 있어요.

- `docs/compare/` 📊 종목 비교 차트
- `docs/theme/` 🧭 테마차트
