# 진안 구인·지원 — apply.jin-an.kr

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

## 수집 대상 5곳

| 기관 | 목록 주소 | 비고 |
|---|---|---|
| 진안군청 채용공고 | `jinan.go.kr/board/list.jinan?boardId=BBS_0000054&…` | `[진행중]/[종료]`·`[기간제]/[공무직]`·담당부서·전화·등록일 파싱, 상세의 `게시기간` 끝 날짜 = 마감일. 최근 60일 등록 또는 진행중 글만(합격자 발표 글은 제외) |
| 진안군청 공지사항 | `jinan.go.kr/board/list.jinan?boardId=BBS_0000026&…` | 최근 5페이지(50건) 중 채용/모집/입주/공모/지원사업 키워드만. 채용공고 게시판과 제목 유사도로 중복 제거. 본문에서 접수·공고·모집·공모기간을 읽어 마감일로 |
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
- `deadline`: 게시기간/접수·모집기간/사업기간 끝 날짜(문자열 `YYYY-MM-DD`). 없는 항목은 `null` + `needs_check: true`
- `deadline_basis`: `게시기간` · `접수·모집기간` · `공고·접수기간` · `사업기간 종료` · `접수 마감일`
- 날짜 읽기는 줄/항목 단위로 합니다(`logical_lines`): 인라인 태그로 날짜가 쪼개진 줄은 붙이고,
  `1. 신청기간 :` 같은 항목이 바뀌는 줄에서만 끊습니다. `12. 8.(화)` 같은 날짜 줄은 번호 목록으로 보지 않습니다.
- 상태는 화면에서 **오늘(KST)** 기준으로 다시 계산합니다: `open`(D-day ≥ 0) · `closed`(지난 날짜) · `unknown`(마감일 미표기)

## 화면 (A안 화이트 미니멀 · 진안 달력 패밀리 룩)

진안 달력과 같은 화이트 미니멀 팔레트(`#F7F8FA` / `#FFFFFF` / `#E9ECF0` / `#191F28` / `#6B7684`, 다크 자동 `#101216` / `#191C22` / `#272B33` / `#F2F4F7`)와 둥근 세그먼트 탭을 쓰되, **신뢰감 있는 로열 블루 · 에메랄드 중심의 "마감 보드"** 로 차별화했습니다.

- 포인트: **구인 `#2563EB`**(연한 배경 `#EFF6FF`) · **지원·모집 `#16A34A`**(`#ECFDF3`) · **마감 임박(D-3 이하) `#EF4444`**
- 헤더: 라운드 아이콘(로열 블루) + **진안 구인·지원** + `구인공고·지원사업 마감` + 오른쪽 `12월 25일 기준` 칩
- **요약 배지 줄(시그니처)**: `● 진행 중 N건` · `● 마감 임박 M건`(0건이면 차분하게) — 선택한 탭 기준으로 갱신
- 상단 고정 탭: **`전체 | 구인(기본) | 지원·모집`** — 탭마다 현재 필터 기준 건수 표시
- 보조 필터: **`진행 중만`(기본) / `마감 포함`** + 오른쪽 `D-day 마감순 ↓`
  - `마감 포함`: 진행 중 카드 아래 `마감된 공고 N건` 구분선 뒤에 마감 카드를 흐리게(opacity .56) 정리
- 공고 카드: 왼쪽 위 `구인`/`지원·모집` 색 점 배지, **오른쪽 위 또렷한 D-day 알약**(`D-1`, `D-9`, `상시`, `원문 확인`, `마감`) →
  제목(굵게, 2줄) → 기관·부서 → 핵심 칩 1~2개(`기간제`, `공무직`, `고용24`, `주거` 등, 마감일 미표기면 `원문 확인 필요`) → 하단 `마감 12.29(화)` · `등록 12.24`
  - D-3 이하는 코랄 레드 알약 + 하단 마감일도 코랄. 4일 이상은 구인=블루, 지원·모집=에메랄드 알약
- 모바일 390×844에서 카드 3~4장이 한 화면에 여유 있게 들어갑니다(PC 1280px는 2열 보드).
- 카드 클릭 → **모바일은 아래에서 올라오는 바텀시트, PC는 가운데 모달**
  - 분류·제목·기관·**마감일(+기준·D-day)**·등록일·근무지·임금·문의 전화(`tel:`)·공고 내용·**`원문 보기 ↗`**·`링크 공유`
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

`.github/workflows/collect.yml` — 매일 **06:00 KST** (`cron: '0 21 * * *'`) + 수동 실행(`workflow_dispatch`)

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
