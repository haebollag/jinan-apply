# 진안 구인·지원사업 — apply.jin-an.kr

진안 곳곳에 흩어진 **구인공고(채용)** 와 **지원사업·모집 공고** 를 한 화면에 모아
**D-day 마감순**으로 보여 주는 웹앱(PWA)입니다.
비용 0원(무료 GitHub 저장소 · GitHub Actions · Azure Static Web Apps Free)으로 돌아갑니다.

- 주소: <https://apply.jin-an.kr>
- 저장소: <https://github.com/haebollag/jinan-apply>
- 만든 곳: 지역청년문화 사회적협동조합 해볼락

## 신뢰도 원칙

1. **가짜·예시 데이터 없음** — 실제로 지금 긁힌 공고만 담습니다.
2. **마감일을 읽지 못하면 정직하게** — `deadline: null` · `needs_check: true`로 두고 화면에 `원문 확인 필요` 배지 + 등록일을 표시합니다.
3. **수집 기관별 상태 공개** — 화면 아래 `수집 현황`에 기관별 `✓ 성공 N건` / `⚠ 오류` / `⚠ API 키 대기`와 마지막 확인 시각을 그대로 보여 줍니다.
4. **고용24 진안군 전체 검색 바로가기** — 고용24 공개 목록이 막히면 지어내지 않고 `api_key_needed`로 기록하며, 화면 버튼으로 진안군 전체 공고를 바로 열 수 있게 합니다.

## 구조

```
index.html               단일 페이지 앱 (인라인 CSS/JS, 외부 의존성 0)
manifest.json · sw.js    PWA (네트워크 우선, data/*.json 은 no-store)
staticwebapp.config.json CSP · HSTS · nosniff · X-Frame-Options DENY · 캐시 규칙
icons (5종)              scripts/make_icons.py 로 Pillow 직접 렌더링
data/items.json          수집된 구인·지원 공고 (수집기가 생성·매일 갱신)
data/sources.json        기관별 성공/실패 · 건수 · 마지막 확인 시각
scripts/collect_apply.py 자동 수집기 (requests + beautifulsoup4)
scripts/make_icons.py    아이콘 렌더링
test/test_verify.py      로컬 HTTP + Playwright 검증
test/verify_live.py      라이브 주소 검증 + 스크린샷
preview/                 검증 스크린샷
```

## 수집 대상 6곳

| 기관 | 목록 주소 | 비고 |
|---|---|---|
| 진안군청 채용공고 | `jinan.go.kr/board/list.jinan?boardId=BBS_0000054&…` | `[진행중]/[종료]`·`[기간제]/[공무직]`·담당부서·전화·등록일 파싱, 상세의 `게시기간` 끝 날짜 = 마감일. 최근 60일 등록 또는 진행중 글만(합격자 발표 글은 제외) |
| 진안군청 공지사항 | `jinan.go.kr/board/list.jinan?boardId=BBS_0000026&…` | 최근 5페이지(50건) 중 채용/모집/입주/공모/지원사업 키워드만. 채용공고 게시판과 제목 유사도로 중복 제거. 본문에서 접수·공고·모집·공모기간을 읽어 마감일로 |
| 진안군청 고시공고(새올) | `eminwon.jinan.go.kr/emwp/gov/mogaha/ntis/web/ofr/action/OfrAction.do` (`method=selectListOfrNotAncmt`) | 공개 목록을 50건×최대 12페이지(등록일 최근 60일까지) 읽어 제목에 채용·구인·모집·공모·지원·보조·장학·협동조합·사회적경제·청년·교육·강사·기간제·근로자 등이 있는 글만 남긴다. 입찰·개찰·용역·도로점용·분묘·공시송달·행정처분·과태료·고시(도시계획·개간·지적재조사·기초생활거점)·입법예고·행정예고·예산서·합격자 발표 등은 제외. 상세에서 본문의 `접수기간` 끝 날짜를 마감일로(없으면 목록의 `게재기간` 종료일, 기준 `게재기간 종료`). **GitHub Actions(해외 IP)에서는 eminwon이 TCP 연결부터 타임아웃**(2026-12-28 확인)되면 자동으로 **공공친구(`koreanews.kr`) 공개 색인**으로 전환: robots.txt가 허용하는 `sitemap.xml`과 `/post/saeol_52720:{관리번호}` 페이지만 읽어 제목·신청기간(`validThrough`)·요약을 얻고, `수집 경로`에 `공공친구(koreanews.kr) 색인 경유`·`summary_source`에 `공공친구 요약 — 원문과 다를 수 있음`을 명시한다. 원문 링크는 새올 고시공고 상세로 연결 |
| 진안군자원봉사센터 | `jinancenter.co.kr/bbs/rwdboard` | 채용·모집 글. 본문의 `공고기간/접수기간` 끝 날짜 = 마감일 |
| 진안군 청년센터 월랑 | `jinanyouth.kr/program/policy` | 청년정책 5분류(일자리·주거·농업·출산·기타) 전체. `사업기간`이 있으면 종료일을 마감일로(기준: 사업기간 종료) |
| 고용24 (진안군) | `work24.go.kr` 지역코드 `52720` | 아래 참고 |

### 고용24 수집 방식

- 환경변수 `WORK24_API_KEY`(GitHub Secret)가 있으면 **고용24 공식 오픈 API**(채용정보 목록)
  `https://www.work24.go.kr/cm/openApi/call/wk/callOpenApiSvcInfo210L01.do?callTp=L&returnType=XML&region=52720` 을 먼저 시도합니다.
- 키가 없거나 API가 응답하지 않으면 **로그인 없이 열리는 공개 목록 페이지**
  (`https://www.work24.go.kr/wk/a/b/1200/retriveDtlEmpSrchList.do?region=52720&webIsOut=region`)를 파싱합니다(2026-12-25 확인: 7페이지 65건, 상세 페이지에서 전화번호·접수방법·직무내용 보강).
- 둘 다 막히면 지어내지 않고 `sources.json`에 `"status": "api_key_needed"`,
  사유 *"고용24 무료 오픈 API 키 연결 대기 — 아래 바로가기에서 진안군 전체 공고 확인 가능"* 을 남깁니다.

**고용24 API 키 신청(사용자 안내용)**
- 고용24 OPEN-API 서비스 소개·신청: <https://www.work24.go.kr/cm/e/a/0110/selectOpenApiSvcInfo.do?fullApiSvcId=000000000000000000000000000000>
- 공공데이터포털(한국고용정보원_워크넷 채용정보): <https://www.data.go.kr/data/3038225/openapi.do>
- GitHub Secret 이름: **`WORK24_API_KEY`** (저장소 Settings → Secrets and variables → Actions → New repository secret)

## 분류 · 마감 규칙

- `type`: **`job`(구인)** — 채용·구인·기간제·공무직·근로자·고용24 공고 / **`support`(지원·모집)** — 지원사업·입주·공모·모집·청년정책
- **`schedule`(마감 유형)** — 카드 오른쪽 위 배지와 정렬 기준
  - `date` — 실제 날짜 마감(게시기간/접수·모집기간/사업기간 끝 날짜). `deadline`·`dday`로 `D-N`·`D-DAY`·`마감` 표시
  - `always` — 원문에 `신청기간 : 연중`·`상시 모집`·`수시 접수` 등이 **명시된** 건 → **`상시 모집`** (틸 배지). `schedule_evidence`에 근거 문구, `period_note`에 사업기간(`2026-01-01 ~ 2026-12-31` 등). 이 때 사업기간 종료일은 마감일로 쓰지 않는다
  - `budget` — 원문에 `예산 소진`·`소진 시`가 명시된 건 → **`예산 소진 시`** (앰버 배지)
  - `unknown` — 마감일을 원문에서 못 찾은 건 → **`일정 확인 필요`** (그레이 배지)
  - `'상시 근로자 5인 이상'` 같은 무관한 '상시'는 상시 모집으로 오분류하지 않도록 먼저 지운다
- `deadline_basis`: `게시기간` · `게재기간 종료` · `접수·모집기간` · `공고·접수기간` · `사업기간 종료` · `접수 마감일`
- 날짜 읽기는 줄/항목 단위로 합니다(`logical_lines`): 인라인 태그로 날짜가 쪼개진 줄은 붙이고,
  `1. 신청기간 :` 같은 항목이 바뀌는 줄에서만 끊습니다. `12. 8.(화)` 같은 날짜 줄은 번호 목록으로 보지 않습니다.
- **정렬**: ① 날짜 마감 진행 중(D-day 오름차순) → ② 예산 소진 시 → ③ 상시 모집 → ④ 일정 확인 필요 → ⑤ 마감(최근 마감순, `마감 포함` 필터에서 구분선 아래)
- 상태는 화면에서 **오늘(KST)** 기준으로 다시 계산합니다: `open`(D-day ≥ 0) · `closed`(지난 날짜) · `always` · `budget` · `unknown`

## 주최·발행 기관 vs 수집 경로

청년센터 월랑 `청년정책` 게시판은 다른 기관(진안군청 부서·보건소·센터 등)의 정책·모집을 모아 소개하는 **큐레이션 게시판**이라, 수집처(월랑)와 실제 발행·주최 기관을 구분합니다.

- `issuer` / `issuer_dept` — 실제 주최·발행 기관과 부서 (예: `진안군청` · `농촌활력과 청장년지원팀`, `보건소 건강증진팀`)
- `issuer_status` — `confirmed`(원문에서 확인) / `unknown`(판별 불가 → 화면에 `기관 원문 확인`)
- `issuer_basis` — 판별 근거 (예: `원문 문의처·신청방법: 보건소 건강증진팀`, `원문 링크안내: 진안군청 홈페이지(jinan.go.kr)`)
- `source_via` / `source_via_kind` — 수집 경로. `curation`(청년센터 월랑) · `platform`(고용24, 실제 주체는 채용 기업) · `direct`(진안군청·자원봉사센터 자기 게시판)
- 화면: 카드 기관줄은 **실제 발행 기관** + 수집처가 다르면 작은 `월랑 경유` 태그. 상세 시트는 `주최·발행`(고용24는 `채용처`)과 `수집 경로`를 따로 보여 준다. 판별 불가 건은 절대 월랑을 발행 기관으로 단정하지 않고 `기관 원문 확인`으로 표시
- 진안군청 게시판에 다른 기관 공고(가족센터·재단·경찰청·선관위 등)가 올라온 경우도 본문·제목에 기관명이 명시된 때만 `issuer`를 분리한다

## 화면 (A안 화이트 미니멀 · 진안 달력 패밀리 룩)

진안 달력과 같은 화이트 미니멀 팔레트(`#F7F8FA` / `#FFFFFF` / `#E9ECF0` / `#191F28` / `#6B7684`, 다크 자동 `#101216` / `#191C22` / `#272B33` / `#F2F4F7`)와 둥근 세그먼트 탭을 쓰되, **신뢰감 있는 로열 블루 · 에메랄드 중심의 "마감 보드"** 로 차별화했습니다.

- 포인트: **구인 `#2563EB`**(연한 배경 `#EFF6FF`) · **지원·모집 `#16A34A`**(`#ECFDF3`) · **마감 임박(D-3 이하) `#EF4444`** · **상시 모집(틸)** · **예산 소진 시(앰버)** · **일정 확인 필요(그레이)**
- 맨 위 왼쪽에 `‹ 진안 포털` 슬림 링크(높이 26px, `https://jin-an.kr`로 현재 창 이동)
- 헤더: 라운드 아이콘(로열 블루) + **진안 구인·지원사업** + `구인공고·지원사업 마감` + 오른쪽 `12월 26일 기준` 칩
- **요약 배지 줄(시그니처)**: `● 진행 중 N건` · `● 마감 임박 M건`(0건이면 차분하게) · `● 상시·연중 K건`(0보다 클 때만) — 선택한 탭 기준으로 갱신
- 상단 고정 탭: **`전체(기본) | 구인 | 지원·모집`** — 첫 접속 시 `전체` 탭이 선택되고, 탭마다 현재 필터 기준 건수 표시
- 보조 필터: **`진행 중만`(기본) / `상시·연중` / `마감 포함`** + 오른쪽 `D-day 마감순 ↓`
  - `상시·연중`: 예산 소진 시 + 상시 모집만 모아 보기
  - `마감 포함`: 진행 중 카드 아래 `마감된 공고 N건` 구분선 뒤에 마감 카드를 흐리게(opacity .56) 정리
- 공고 카드: 왼쪽 위 `구인`/`지원·모집` 색 점 배지, **오른쪽 위 마감 배지**(`D-1`, `D-9`, `D-DAY`, `상시 모집`, `예산 소진 시`, `일정 확인 필요`, `마감`) →
  제목(굵게, 2줄) → **실제 발행·주최 기관 · 부서** (+ 수집처가 다르면 `월랑 경유` 태그) → 핵심 칩(`기간제`, `공무직`, `고용24`, `주거` 등) → 하단 `마감 12.29(화)` · `등록 12.24` (상시는 `상시 모집 · 마감일 없음`, 예산 소진 시는 `예산 소진 시 마감`, 일정 확인 필요는 `마감일 미표기`)
  - D-3 이하는 코랄 레드 알약 + 하단 마감일도 코랄. 4일 이상은 구인=블루, 지원·모집=에메랄드 알약
- 모바일 390×844에서 카드 3~4장이 한 화면에 여유 있게 들어갑니다(PC 1280px는 2열 보드).
- 카드 클릭 → **모바일은 아래에서 올라오는 바텀시트, PC는 가운데 모달**
  - 분류·제목·기관·**마감일(유형별 근거)·주최·발행**·**수집 경로**·등록일·근무지·임금·문의 전화(`tel:`)·공고 내용·**`원문 보기 ↗`**·`링크 공유`
  - 주소는 `#item=<id>`로 공유·딥링크 가능. `Escape`·딤 클릭·✕로 닫힘
- 하단 **수집 현황**: 기관별 `✓ 성공 N건` / `⚠ 오류` / `⚠ API 키 대기` + 마지막 확인 시각 + **`고용24 진안군 전체 검색 ↗`** 버튼
- **홈 화면에 추가**(앱 설치) 슬림 배너 — `standalone`으로 이미 열었으면 자동 숨김, ✕로 닫으면 기억
  - Android/Chrome/Edge: `beforeinstallprompt`가 잡히면 클릭 한 번으로 설치 프롬프트
  - iPhone/iPad Safari: 클릭 시 `공유(□↑) → 홈 화면에 추가` 2단계 안내 시트

## 로컬에서 돌려 보기

```bash
python3 -m http.server 8000          # 저장소 루트에서 → http://localhost:8000

pip install -r scripts/requirements.txt
python3 scripts/collect_apply.py     # data/items.json · data/sources.json 갱신
python3 scripts/make_icons.py        # 아이콘 5종 재생성

python3 test/test_verify.py          # Playwright 로컬 검증 (로컬 HTTP 서버 자동 기동)
python3 test/verify_live.py          # https://apply.jin-an.kr 라이브 검증
```

> 이 개발 환경의 Playwright 크로미움은 `LD_LIBRARY_PATH=/workspace/.local/sysroot/usr/lib/x86_64-linux-gnu` 가 필요합니다. `test/test_verify.py`와 `test/verify_live.py`가 자동으로 설정합니다.

## 매일 자동 수집 (GitHub Actions)

`.github/workflows/collect.yml` — 매일 **09:00 · 13:00 · 17:00 KST** (`cron: '0 0,4,8 * * *'`, 00/04/08 UTC) + 수동 실행(`workflow_dispatch`)

1. `pip install -r scripts/requirements.txt`
2. `python3 scripts/collect_apply.py` (환경변수 `WORK24_API_KEY: ${{ secrets.WORK24_API_KEY }}`) → `data/items.json` · `data/sources.json` 갱신
3. 바뀐 데이터를 커밋·푸시(`git pull --rebase` 후)
4. 바뀐 것이 있으면 **Azure Static Web Apps에 바로 배포** (`Azure/static-web-apps-deploy@v1`)
5. 0건이거나 기관 4곳 이상 오류면 워크플로 실패(exit 1) → GitHub 알림

별도로 Azure가 추가한 `.github/workflows/azure-static-web-apps-*.yml` 이 `main` 푸시마다 배포합니다.

## 배포

- GitHub `haebollag/jinan-apply` (public, `main`) → Azure Static Web Apps **`jinan-apply`** (리소스 그룹 `jinan-apply-rg`, Free, centralus)
- Azure가 추가한 워크플로가 `main` 푸시마다 배포
- 가비아 DNS(`jin-an.kr`): `CNAME apply → <azure-default-host>` 1건만 추가 (기존 `bus`·`pay`·`calendar`·apex 불변)
- Azure 사용자 지정 도메인 `apply.jin-an.kr` + SSL 인증서 자동 발급

## 변경 기록

- 수집처 추가·3회 수집·기본 탭 전체(2026-12-28 10:04·10:10 지시): `진안군청 고시공고(새올 · eminwon.jinan.go.kr)` 수집기 `collect_eminwon` 추가(출처 id `jinan_gov_gosi`) — 채용·구인·모집·공모·지원·보조·장학·협동조합·사회적경제·청년·교육 등만 남기고 입찰·공시송달·행정처분·고시·입법예고·예산서 등 노이즈 제외. GitHub Actions 실행에서 `eminwon.jinan.go.kr` 연결 타임아웃 확인 → `koreanews.kr`(공공친구) 공개 색인(sitemap + `/post/saeol_52720:*`)을 대안으로 붙였고 `sources.json`의 `jinan_gov_gosi.method`에 `eminwon`/`koreanews` 기록. 고시공고 안에서는 재게시(`수정`)처럼 제목 유사도 0.95 이상만 합치고 다른 직종은 유지. 기존 5곳과 제목 유사도로 중복 제거(우선순위 군청 채용공고 → 공지사항 → 고시공고 → 고용24 → 자원봉사센터 → 월랑). 수집 스케줄을 매일 06:00 1회에서 **09:00·13:00·17:00 KST 3회**(`cron: '0 0,4,8 * * *'`)로 변경 — GitHub App에 workflows 권한이 없어 GitHub 웹 UI에서 `cb0f156`으로 직접 커밋. 첫 접속 기본 탭을 `구인` → **`전체`**로 변경(`state.tab='all'`, HTML `aria-selected` 초기값), sw 캐시 **v3→v4**. 검증: 로컬 `test_verify.py` **2383 PASS · 0 FAIL** · 라이브 `verify_live.py` **72 PASS · 0 FAIL** · Actions `workflow_dispatch` `52201395735` 성공(3m6s, `method=koreanews`) · 데이터 커밋 `0683eae`(총 158건·고시공고 16건, 34023 협력모델·34026 상생장터 포함, 중복 id 0) · 스크린샷 `preview/live_apply_mobile.png`(기본 탭 전체) · `preview/live_apply_gosi_sheet.png`(상생장터 상세).
- 이름 변경(2026-12-28 07:18): **`진안 구인·지원` → `진안 구인·지원사업`** — `<title>`·og:title·JSON-LD `name`·apple-mobile-web-app-title·헤더 `h1`·홈 화면 안내 문구·`manifest.json`(name·short_name·description)·스크립트 docstring. 320px 좁은 화면에서 이름이 한 줄에 들어가도록 `@media (max-width:359px)`에서만 `h1` 17px·hero gap 8px 보정(360px 이상은 기존 20px 그대로). sw 캐시 **v2→v3** · feat `7bee843` · Actions `52178869421` 성공 · 로컬 **2180 PASS / 0 FAIL** · 라이브 **68 PASS / 0 FAIL** · 헤더 이름 320/390/430/1280 한 줄·잘림·기준일 칩 겹침·가로 넘침 검사 추가 · 스크린샷 `preview/live_apply_mobile.png`, `preview/live_apply_header_320.png`, `preview/live_apply_mobile_430.png`
- 남은 수동 작업: `.github/workflows/collect.yml`의 워크플로 표시 이름(`진안 구인·지원 — 자동 수집`)과 매일 데이터 커밋 메시지(`chore(data): 진안 구인·지원 자동 수집 …`)는 GitHub App에 `workflows` 권한이 없어 푸시가 거절되어 바꾸지 못했다. 이 파일 2곳의 이름을 `진안 구인·지원사업`으로 바꾸면 이후 자동 수집 커밋 메시지에도 새 이름이 쓰인다. 수집 동작·데이터에는 영향 없음.
