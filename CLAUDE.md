# 이 저장소에서 일할 때

- 사용자는 코딩 초보예요. 설명은 쉬운 한국어로, 사용자가 할 일은 복사·붙여넣기할 수 있게 순서대로.
- 이 저장소는 Claude 아티팩트(대시보드·웹앱)에 들어갈 데이터와 코드를 모아 두는 곳이에요. GitHub Actions 봇이 매일 `data/`, `compare/` 에 커밋하니, 푸시 전에 `git pull --rebase` 하세요.

## 종목 비교 차트 웹앱 (`compare/`)

자세한 구조는 `compare/README.md`.
- 아티팩트 slug: `1c683956-512a-4376-8527-506ccd9b0f4d` (https://claude.ai/artifact/4WTMHrCFgXBnPDrSNNPK1e)
- 원본은 이 저장소예요. 페이지를 고치면 `compare/web/index.html` 을 고친 뒤, 아티팩트에 게시합니다:
  1. `list_files` 로 현재 version 확인
  2. `publish_files` (slug 위 값, mode "patch", base_version = 현재 version) 로
     `index.html` ← `compare/web/index.html` 만 보냅니다. 수집기를 고쳤으면 `update.py.txt` ← `compare/update_kr.py` 도.
  3. `data/` 파일은 절대 보내거나 지우지 마세요 (매일 예약 작업이 관리).
- 국내 데이터(`data/s`, `data/w`, `data/index.json`)는 매일 만들어지는 결과물이라 저장소에 넣지 않아요.
- 미국 데이터는 `compare/us/` (Actions 봇이 만듦). 손으로 고치지 마세요.
