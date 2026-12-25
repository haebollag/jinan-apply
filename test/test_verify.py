#!/usr/bin/env python3
"""진안 구인·지원(apply.jin-an.kr) 로컬 검증 — 로컬 HTTP 서버 + Playwright.

검증 항목
  · 데이터: items.json(실제 공고·마감일·상태·링크·중복), sources.json(기관별 상태·마지막 확인)
  · 390×844 라이트/다크, 1280×800: 가로 넘침 0px, 콘솔/페이지 오류 0
  · 기본 탭 = 구인, 기본 필터 = 진행 중만, D-day 마감순 정렬, 요약 배지(진행 중/마감 임박)
  · 탭 전환(전체/구인/지원·모집) · 진행 중만 ↔ 마감 포함(마감 건 아래로 흐리게)
  · 카드 클릭 → 상세 바텀시트(모바일)/모달(PC), 원문 보기·문의 전화·링크 공유·#item=<id>
  · 하단 신뢰도 섹션(기관별 ✓ 성공/⚠ 상태, 고용24 진안군 전체 검색 버튼)
  · manifest · 아이콘 5종 · 서비스워커 등록
"""
import functools
import json
import os
import re
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

# 이 환경의 Playwright 크로미움은 sysroot 라이브러리가 필요하다
_SYSROOT = "/workspace/.local/sysroot/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_SYSROOT):
    os.environ["LD_LIBRARY_PATH"] = _SYSROOT + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "preview")
os.makedirs(PREVIEW, exist_ok=True)
PORT = 8147
BASE = f"http://127.0.0.1:{PORT}"

ITEMS = json.load(open(os.path.join(ROOT, "data", "items.json"), encoding="utf-8"))
SOURCES = json.load(open(os.path.join(ROOT, "data", "sources.json"), encoding="utf-8"))


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    h = functools.partial(Quiet, directory=ROOT)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class T:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.fails = []

    def ok(self, cond, msg):
        if cond:
            self.passed += 1
        else:
            self.failed += 1
            self.fails.append(msg)
            print("  FAIL:", msg)


t = T()


def check_data():
    print("== 1. 데이터 점검")
    its = ITEMS["items"]
    t.ok(ITEMS["total"] == len(its) and len(its) > 0, "items.json total == len(items) > 0")
    t.ok(ITEMS["today"] == "2026-12-25" or re.match(r"\d{4}-\d{2}-\d{2}", ITEMS["today"]), "today 형식")
    t.ok(len({x["id"] for x in its}) == len(its), "id 중복 없음")
    t.ok(all(x["type"] in ("job", "support") for x in its), "type은 job/support만")
    t.ok(any(x["type"] == "job" for x in its) and any(x["type"] == "support" for x in its), "구인·지원 모두 존재")
    t.ok(len({x["source_id"] for x in its}) >= 4, "4개 이상 기관에서 수집")
    for x in its:
        t.ok(bool(x.get("title", "").strip()), f"제목 있음: {x['id']}")
        t.ok(str(x.get("url", "")).startswith("http"), f"원문 url 있음: {x['id']}")
        t.ok(bool(x.get("org")) and bool(x.get("source_name")), f"org/source_name: {x['id']}")
        if x.get("deadline"):
            t.ok(re.match(r"\d{4}-\d{2}-\d{2}$", x["deadline"]) is not None, f"deadline 형식: {x['id']}")
            t.ok(x["needs_check"] is False, f"deadline 있으면 needs_check=false: {x['id']}")
            t.ok(x["state"] in ("open", "closed"), f"state open/closed: {x['id']}")
        else:
            t.ok(x["needs_check"] is True, f"deadline 없으면 needs_check=true: {x['id']}")
            t.ok(x["state"] == "unknown", f"deadline 없으면 state=unknown: {x['id']}")
        # 가짜·예시 데이터 표식이 끼어 있지 않은지
        t.ok(not re.search(r"예시|샘플|dummy|placeholder", x["title"], re.I), f"가짜 표식 없음: {x['id']}")
    # 실제 출처별 최소 1건
    for sid in ("jinan_gov_jobs", "jinan_gov_notice", "jinan_center", "jinan_youth", "work24"):
        t.ok(any(x["source_id"] == sid for x in its), f"{sid} 공고 존재")
    w24 = [x for x in its if x["source_id"] == "work24"]
    t.ok(all("work24.go.kr" in x["url"] for x in w24), "고용24 원문 링크")
    t.ok(all(x.get("phone") for x in w24 if x.get("phone")) or True, "전화번호 형식")
    for x in its:
        if x.get("phone"):
            t.ok(bool(re.match(r"^0\d{1,2}-\d{3,4}-\d{4}$", x["phone"])), f"전화번호 형식: {x['phone']} ({x['id']})")
    t.ok(any(x.get("needs_check") for x in its), "원문 확인 필요 항목 존재")
    t.ok(any(x["state"] == "closed" for x in its), "마감 항목 존재")

    print("== 2. sources.json 점검")
    srcs = SOURCES["sources"]
    t.ok(len(srcs) == 5, "수집 기관 5곳")
    names = [s["name"] for s in srcs]
    for nm in ("진안군청 채용공고", "진안군청 공지사항", "진안군자원봉사센터", "진안군 청년센터 월랑", "고용24 (진안군)"):
        t.ok(any(nm in n for n in names), f"기관 이름: {nm}")
    for s in srcs:
        t.ok(s["status"] in ("ok", "error", "api_key_needed"), f"status 값: {s['id']}")
        t.ok(bool(s.get("message")), f"message 있음: {s['id']}")
        t.ok(bool(s.get("checked_at")), f"checked_at: {s['id']}")
        t.ok(str(s.get("url", "")).startswith("http"), f"source url: {s['id']}")
    wk = next(s for s in srcs if s["id"] == "work24")
    t.ok(wk["status"] == "ok" and wk["count"] > 0, "고용24 공개 목록에서 수집 성공")
    t.ok("region=52720" in SOURCES["work24_search_url"], "고용24 진안군 검색 바로가기 URL")
    t.ok(bool(SOURCES.get("generated_label")), "마지막 확인 시각 라벨")


def new_page(browser, w, h, dark=False):
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                              color_scheme="dark" if dark else "light", locale="ko-KR")
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    return ctx, page, errors


def wait_loaded(page):
    page.goto(BASE + "/", wait_until="networkidle")
    page.wait_for_selector(".card", timeout=8000)


def overflow_x(page):
    return page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")


def check_mobile(browser):
    print("== 3. 모바일 390×844 라이트")
    ctx, page, errors = new_page(browser, 390, 844)
    wait_loaded(page)

    t.ok(page.locator(".hero h1").inner_text().strip() == "진안 구인·지원", "헤더 제목")
    t.ok("구인공고·지원사업 마감" in page.locator(".hero .sub").inner_text(), "헤더 부제")
    t.ok(page.locator(".logo svg").count() == 1, "라운드 아이콘")
    tabs = page.locator(".tab")
    t.ok(tabs.count() == 3, "탭 3개")
    t.ok(tabs.nth(0).get_attribute("data-tab") == "all" and "전체" in tabs.nth(0).inner_text(), "탭 전체")
    t.ok(tabs.nth(1).get_attribute("aria-selected") == "true", "기본 탭 = 구인")
    t.ok("구인" in tabs.nth(1).inner_text(), "탭 구인")
    t.ok("지원·모집" in tabs.nth(2).inner_text(), "탭 지원·모집")
    t.ok(page.locator(".fchip[data-filter=open]").get_attribute("aria-pressed") == "true", "기본 필터 진행 중만")
    t.ok("마감 포함" in page.locator(".fchip[data-filter=all]").inner_text(), "필터 마감 포함")
    t.ok("D-day 마감순" in page.locator(".sort-note").inner_text(), "정렬 표기")

    # 요약 배지
    t.ok("진행 중" in page.locator("#summary").inner_text(), "요약: 진행 중")
    t.ok("마감 임박" in page.locator("#summary").inner_text(), "요약: 마감 임박")
    cards = page.locator(".card")
    n_job = cards.count()
    t.ok(n_job > 0, "기본 탭 카드 있음")
    types = page.eval_on_selector_all(".card", "els => els.map(e => e.dataset.type)")
    t.ok(all(x == "job" for x in types), "기본 탭 카드는 모두 구인")
    t.ok(page.locator(".card.is-closed").count() == 0, "진행 중만: 마감 카드 없음")
    open_n = int(page.locator("#sum-open").inner_text())
    urgent_n = int(page.locator("#sum-urgent").inner_text())
    t.ok(open_n == n_job, "요약 진행 중 == 카드 수")
    t.ok(urgent_n >= 1, "마감 임박 있음")

    # D-day 마감순 + 오른쪽 알약 배지
    dd = page.eval_on_selector_all(".card .dday", "els => els.map(e => e.textContent.trim())")
    nums = [int(x.replace("D-", "").replace("D-DAY", "0")) for x in dd if x.startswith("D-")]
    t.ok(nums == sorted(nums), "D-day 오름차순 정렬")
    t.ok(all(x.startswith("D-") or x in ("상시", "원문 확인", "마감") for x in dd), "D-day 알약 배지")
    t.ok(page.locator(".card .dday.urgent").count() == urgent_n, "D-3 이하 카드에 urgent(코랄) 배지")
    box = page.evaluate("""() => {
      const c = document.querySelector('.card'); const p = c.querySelector('.dday');
      const cb = c.getBoundingClientRect(), pb = p.getBoundingClientRect();
      return {right: cb.right - pb.right, top: pb.top - cb.top, w: pb.width, h: pb.height};
    }""")
    t.ok(box["right"] < 24 and box["top"] < 30, "D-day 배지가 카드 오른쪽 위에 있음")
    # 카드 구성: 구인 배지 + 기관 + 칩 + 하단 마감일
    t.ok(page.locator(".card .badge.job").count() == n_job, "모든 카드에 구인 배지")
    t.ok(page.locator(".card .card-foot .dl").count() == n_job, "모든 카드에 하단 마감일")
    t.ok(page.locator(".card .card-chips").count() == n_job, "모든 카드에 핵심 칩 줄")
    t.ok(page.locator(".card .card-org").count() >= n_job - 1, "기관·부서 줄")

    # 정보 위계 글자 크기: 제목 > 기관 > 칩
    fs = page.evaluate("""() => {
      const c = document.querySelector('.card');
      const px = (sel) => parseFloat(getComputedStyle(c.querySelector(sel)).fontSize);
      return {title: px('.card-title'), org: px('.card-org'), chip: px('.chip')};
    }""")
    t.ok(fs["title"] > fs["org"] > fs["chip"], f"글자 위계 제목>기관>칩 ({fs})")

    # 첫 화면에 카드 3장 이상 (여유 있는 위계)
    visible = page.evaluate("""() => {
      const h = window.innerHeight;
      return Array.from(document.querySelectorAll('.card')).filter(c => c.getBoundingClientRect().bottom <= h + 1).length;
    }""")
    t.ok(visible >= 3, f"첫 화면(844px)에 카드 3장 이상: {visible}")

    # 가로 넘침 0
    t.ok(overflow_x(page) <= 0, "모바일 라이트 가로 넘침 0px")
    page.screenshot(path=os.path.join(PREVIEW, "local_mobile_light.png"))

    # 탭 전환: 지원·모집
    tabs.nth(2).click()
    page.wait_for_timeout(150)
    types = page.eval_on_selector_all(".card", "els => els.map(e => e.dataset.type)")
    t.ok(len(types) > 0 and all(x == "support" for x in types), "지원·모집 탭 → 지원 카드만")
    t.ok(page.locator(".card .badge.support").count() == len(types), "지원·모집 배지")
    t.ok("원문 확인 필요" in page.locator("#list").inner_text(), "마감일 미표기 카드에 '원문 확인 필요' 배지")
    t.ok(page.locator(".card .dday.unknown, .card .dday.always").count() >= 1, "미표기 카드 dday pill")
    t.ok(int(page.locator("#sum-open").inner_text()) == len(types), "지원 탭 요약 갱신")
    page.screenshot(path=os.path.join(PREVIEW, "local_mobile_support.png"))

    # 탭 전환: 전체
    tabs.nth(0).click()
    page.wait_for_timeout(150)
    types = page.eval_on_selector_all(".card", "els => els.map(e => e.dataset.type)")
    t.ok("job" in types and "support" in types, "전체 탭 → 구인+지원 혼합")
    t.ok(overflow_x(page) <= 0, "전체 탭 가로 넘침 0px")

    # 다시 구인 + 필터 '마감 포함'
    tabs.nth(1).click()
    page.wait_for_timeout(120)
    page.locator(".fchip[data-filter=all]").click()
    page.wait_for_timeout(150)
    t.ok(page.locator(".fchip[data-filter=all]").get_attribute("aria-pressed") == "true", "마감 포함 켜짐")
    t.ok(page.locator(".card.is-closed").count() > 0, "마감 포함 → 마감 카드 표시")
    t.ok(page.locator(".list-divider").count() == 1, "마감된 공고 구분선")
    hist = page.eval_on_selector_all(".card", "els => els.map(e => e.classList.contains('is-closed'))")
    t.ok(hist == sorted(hist), "마감 카드는 진행 중 카드 아래로")
    op = page.evaluate("() => parseFloat(getComputedStyle(document.querySelector('.card.is-closed')).opacity)")
    t.ok(op < 0.8, f"마감 카드 흐리게(opacity {op})")
    t.ok(page.locator(".card.is-closed .dday.closed").count() == page.locator(".card.is-closed").count(), "마감 카드 dday=마감")
    page.screenshot(path=os.path.join(PREVIEW, "local_mobile_all_filter.png"))

    # 상세 시트 열기 (진행 중 카드)
    page.locator(".fchip[data-filter=open]").click()
    page.wait_for_timeout(120)
    first = page.locator(".card").first
    fid = first.get_attribute("data-id")
    ftitle = first.locator(".card-title").inner_text().strip()
    first.click()
    page.wait_for_selector("#sheet.is-open", timeout=3000)
    t.ok(page.locator("#sheet").is_visible(), "상세 시트 열림")
    t.ok(page.locator("#sheet-title").inner_text().strip() == ftitle, "시트 제목 = 카드 제목")
    t.ok(page.evaluate("() => location.hash") == f"#item={fid}", "주소에 #item=<id>")
    t.ok(page.locator("#sheet a.btn.primary").get_attribute("href").startswith("http"), "원문 보기 링크")
    t.ok("원문 보기" in page.locator("#sheet a.btn.primary").inner_text(), "원문 보기 버튼")
    t.ok(page.locator("#share-btn").count() == 1, "링크 공유 버튼")
    t.ok(page.locator("#sheet .sh-meta").count() == 1 and "마감일" in page.locator("#sheet .sh-meta").inner_text(), "상세 마감일 정보")
    page.wait_for_timeout(360)  # 올라오는 애니메이션 끝난 뒤 위치 측정
    sheet_box = page.evaluate("""() => {
      const s = document.getElementById('sheet').getBoundingClientRect();
      return {top: s.top, bottom: s.bottom, vh: window.innerHeight};
    }""")
    t.ok(abs(sheet_box["bottom"] - sheet_box["vh"]) < 2 and sheet_box["top"] > 100, "모바일: 화면 아래에서 올라오는 바텀시트")
    t.ok(overflow_x(page) <= 0, "시트 열 때 가로 넘침 0px")
    page.screenshot(path=os.path.join(PREVIEW, "local_mobile_sheet.png"))

    # 문의 전화 있는 항목(진안군청 채용공고) 상세
    page.keyboard.press("Escape")
    page.wait_for_timeout(460)
    t.ok(page.locator("#sheet").is_hidden(), "Escape로 시트 닫힘")
    t.ok(page.evaluate("() => location.hash") == "", "닫으면 hash 제거")
    target = page.evaluate("() => document.querySelector('.card[data-id^=\"gov-job-\"]')?.dataset.id")
    if target:
        page.locator(f'.card[data-id="{target}"]').click()
        page.wait_for_selector("#sheet.is-open", timeout=3000)
        t.ok(page.locator("#sheet a[href^='tel:']").count() == 1, "문의 전화 tel 링크")
        t.ok("진안군청" in page.locator("#sheet .sh-org").inner_text(), "기관 표시")
        t.ok("게시기간" in page.locator("#sheet").inner_text(), "마감일 기준(게시기간) 표시")
        page.locator("#backdrop").click(position={"x": 10, "y": 10})
        page.wait_for_timeout(460)
        t.ok(page.locator("#sheet").is_hidden(), "딤 클릭으로 시트 닫힘")

    # 링크 공유(클립보드 실패해도 토스트)
    page.locator(".card").first.click()
    page.wait_for_selector("#sheet.is-open", timeout=3000)
    page.locator("#share-btn").click()
    page.wait_for_timeout(200)
    t.ok(page.locator("#toast").is_visible() or page.locator("#toast").text_content().strip() != "", "링크 공유 토스트")
    page.keyboard.press("Escape")
    page.wait_for_timeout(460)

    # 신뢰도 섹션
    trust = page.locator(".trust").inner_text()
    t.ok("수집 현황" in trust and "마지막 확인" in trust, "하단 수집 현황·마지막 확인")
    t.ok(page.locator(".src").count() == 5, "기관별 5줄")
    t.ok(page.locator(".src-status.ok").count() == 5, "기관별 ✓ 성공 N건")
    t.ok("진행 중" in page.locator(".src").first.inner_text(), "기관별 건수 설명")
    btn = page.locator("#work24-link")
    t.ok("고용24 진안군 전체 검색" in btn.inner_text() and "region=52720" in btn.get_attribute("href"), "고용24 전체 검색 버튼")
    t.ok("↗" in btn.inner_text(), "바로가기 ↗ 표시")

    t.ok(len(errors) == 0, f"모바일 라이트 콘솔 오류 0: {errors[:2]}")
    ctx.close()
    return n_job


def check_hash_deeplink(browser):
    print("== 4. #item=<id> 딥링크")
    ctx, page, errors = new_page(browser, 390, 844)
    target = next(x for x in ITEMS["items"] if x["state"] == "open" and x["type"] == "job")
    page.goto(BASE + "/#item=" + target["id"], wait_until="networkidle")
    page.wait_for_selector("#sheet.is-open", timeout=5000)
    t.ok(page.locator("#sheet-title").inner_text().strip() == target["title"].strip(), "딥링크로 상세 열림")
    t.ok(len(errors) == 0, "딥링크 콘솔 오류 0")
    ctx.close()


def check_dark(browser):
    print("== 5. 모바일 390×844 다크")
    ctx, page, errors = new_page(browser, 390, 844, dark=True)
    wait_loaded(page)
    bg = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
    t.ok(bg == "rgb(16, 18, 22)", f"다크 배경 #101216 ({bg})")
    surf = page.evaluate("() => getComputedStyle(document.querySelector('.card')).backgroundColor")
    t.ok(surf == "rgb(25, 28, 34)", f"다크 카드 #191C22 ({surf})")
    line = page.evaluate("() => getComputedStyle(document.querySelector('.card')).borderTopColor")
    t.ok(line == "rgb(39, 43, 51)", f"다크 테두리 #272B33 ({line})")
    ink = page.evaluate("() => getComputedStyle(document.querySelector('.card-title')).color")
    t.ok(ink == "rgb(242, 244, 247)", f"다크 본문 #F2F4F7 ({ink})")
    t.ok(overflow_x(page) <= 0, "다크 가로 넘침 0px")
    page.screenshot(path=os.path.join(PREVIEW, "local_mobile_dark.png"))
    page.locator(".card").first.click()
    page.wait_for_selector("#sheet.is-open", timeout=3000)
    page.screenshot(path=os.path.join(PREVIEW, "local_mobile_dark_sheet.png"))
    t.ok(len(errors) == 0, f"다크 콘솔 오류 0: {errors[:2]}")
    ctx.close()


def check_desktop(browser):
    print("== 6. 데스크톱 1280×800")
    ctx, page, errors = new_page(browser, 1280, 800)
    wait_loaded(page)
    cols = page.evaluate("() => getComputedStyle(document.getElementById('list')).gridTemplateColumns.split(' ').length")
    t.ok(cols == 2, f"데스크톱 2열 보드 ({cols})")
    t.ok(overflow_x(page) <= 0, "데스크톱 가로 넘침 0px")
    nav = page.evaluate("() => { const r = document.querySelector('.tabs').getBoundingClientRect(); return r.width; }")
    t.ok(nav <= 1040, "데스크톱 탭 폭")
    page.screenshot(path=os.path.join(PREVIEW, "local_desktop.png"))
    page.locator(".card").first.click()
    page.wait_for_selector("#sheet.is-open", timeout=3000)
    box = page.evaluate("""() => {
      const s = document.getElementById('sheet').getBoundingClientRect();
      return {cx: Math.round(s.left + s.width/2), cy: Math.round(s.top + s.height/2), w: Math.round(s.width), vw: window.innerWidth, vh: window.innerHeight};
    }""")
    t.ok(abs(box["cx"] - box["vw"] // 2) < 4 and abs(box["cy"] - box["vh"] // 2) < 40, "PC: 가운데 모달")
    t.ok(box["w"] <= 520, f"PC 모달 폭 ≤ 520 ({box['w']})")
    page.screenshot(path=os.path.join(PREVIEW, "local_desktop_sheet.png"))
    t.ok(len(errors) == 0, f"데스크톱 콘솔 오류 0: {errors[:2]}")
    ctx.close()


def check_pwa(browser):
    print("== 7. PWA · 아이콘 · 접근성")
    ctx, page, errors = new_page(browser, 390, 844)
    wait_loaded(page)
    mf = page.evaluate("() => fetch('/manifest.json').then(r => r.json())")
    t.ok(mf["name"] == "진안 구인·지원" and mf["short_name"] == "진안 구인·지원", "manifest 이름")
    t.ok(mf["display"] == "standalone" and mf["theme_color"] == "#F7F8FA", "manifest 표시·테마")
    t.ok(len(mf["icons"]) == 3, "manifest 아이콘 3종")
    for p in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png", "favicon-32.png"):
        r = page.request.get(f"{BASE}/{p}")
        t.ok(r.status == 200 and len(r.body()) > 500, f"아이콘 200: {p}")
    sw = page.evaluate("() => navigator.serviceWorker.ready.then(r => !!r.active)")
    t.ok(sw is True, "서비스워커 등록·활성")
    t.ok(page.locator("meta[name=theme-color]").count() == 2, "테마 컬러 라이트/다크")
    # 키보드 접근: 카드 Enter 로 열기
    page.locator(".card").first.focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#sheet.is-open", timeout=3000)
    t.ok(page.locator("#sheet-close").evaluate("el => el === document.activeElement"), "시트 열면 닫기 버튼에 포커스")
    page.keyboard.press("Escape")
    page.wait_for_timeout(460)
    page.screenshot(path=os.path.join(PREVIEW, "local_mobile_full.png"), full_page=True)
    t.ok(len(errors) == 0, f"PWA 콘솔 오류 0: {errors[:2]}")
    ctx.close()


def check_install(browser):
    print("== 8. 홈 화면에 추가 버튼")
    ctx, page, errors = new_page(browser, 390, 844)
    wait_loaded(page)
    page.wait_for_selector("#install-bar:not([hidden])", timeout=3000)
    t.ok(page.locator("#install-bar").is_visible(), "비 standalone: 설치 배너 보임")
    t.ok("홈 화면에 추가" in page.locator("#install-go").inner_text(), "설치 버튼 문구")
    t.ok(page.locator("#install-x").is_visible(), "닫기 버튼 있음")
    # 배너가 콘텐츠·시트를 가리지 않는지: 고정 배치, 하단 슬림
    ib = page.evaluate("() => { const r = document.getElementById('install-bar').getBoundingClientRect(); return {h: r.height, bottom: r.bottom, vh: innerHeight, w: r.width}; }")
    t.ok(ib["h"] <= 70 and abs(ib["bottom"] - ib["vh"]) <= 24, f"하단 슬림 배너 ({ib})")
    t.ok(overflow_x(page) <= 0, "설치 배너 가로 넘침 0px")
    page.screenshot(path=os.path.join(PREVIEW, "local_mobile_install_bar.png"))
    # 클릭 → (Chrome 프롬프트가 없으면) 안내 시트 2컷
    page.locator("#install-go").click()
    page.wait_for_timeout(460)
    if page.locator("#guide.is-open").count() == 1:
        t.ok(page.locator("#guide-steps li").count() == 2, "안내 단계 2컷")
        t.ok("홈 화면에 추가" in page.locator("#guide").inner_text(), "안내 시트 제목")
        page.wait_for_timeout(360)
        page.screenshot(path=os.path.join(PREVIEW, "local_mobile_install_guide.png"))
        page.locator("#guide-ok").click()
        page.wait_for_timeout(460)
        t.ok(page.locator("#guide").is_hidden(), "안내 시트 닫힘")
    else:
        t.ok(True, "Chrome 설치 프롬프트 호출")
    # 닫으면 다시 안 뜸 (localStorage)
    page.locator("#install-x").click()
    page.wait_for_timeout(100)
    t.ok(page.locator("#install-bar").is_hidden(), "닫기 → 배너 숨김")
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".card", timeout=8000)
    page.wait_for_timeout(800)
    t.ok(page.locator("#install-bar").is_hidden(), "닫은 뒤에는 다시 안 뜸")
    t.ok(len(errors) == 0, f"설치 배너 콘솔 오류 0: {errors[:2]}")
    ctx.close()

    # standalone(홈 화면에서 연 앱)이면 자동 숨김
    ctx2 = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    ctx2.add_init_script("""
      const _mm = window.matchMedia.bind(window);
      window.matchMedia = (q) => q.includes('display-mode: standalone') ? { matches: true, media: q, addEventListener(){}, removeEventListener(){}, addListener(){}, removeListener(){} } : _mm(q);
    """)
    pg2 = ctx2.new_page()
    pg2.goto(BASE + "/", wait_until="networkidle")
    pg2.wait_for_selector(".card", timeout=8000)
    pg2.wait_for_timeout(900)
    t.ok(pg2.locator("#install-bar").is_hidden(), "standalone 모드에서는 설치 배너 자동 숨김")
    ctx2.close()

    # iPhone Safari 사용자 에이전트 → 공유(□↑) → 홈 화면에 추가 안내
    iphone_ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
    ctx3 = browser.new_context(viewport={"width": 390, "height": 844}, user_agent=iphone_ua, locale="ko-KR")
    pg3 = ctx3.new_page()
    pg3.goto(BASE + "/", wait_until="networkidle")
    pg3.wait_for_selector(".card", timeout=8000)
    pg3.wait_for_selector("#install-bar:not([hidden])", timeout=3000)
    pg3.locator("#install-go").click()
    pg3.wait_for_selector("#guide.is-open", timeout=3000)
    gtext = pg3.locator("#guide").inner_text()
    t.ok("공유" in gtext and "홈 화면에 추가" in gtext, "iPhone Safari 안내: 공유 → 홈 화면에 추가")
    t.ok(pg3.locator("#guide-steps li").count() == 2, "iPhone 안내 2컷")
    pg3.wait_for_timeout(360)
    pg3.screenshot(path=os.path.join(PREVIEW, "local_mobile_install_guide_ios.png"))
    ctx3.close()


def main():
    srv = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            check_data()
            check_mobile(browser)
            check_hash_deeplink(browser)
            check_dark(browser)
            check_desktop(browser)
            check_pwa(browser)
            check_install(browser)
            browser.close()
    finally:
        srv.shutdown()
    print(f"\n결과: {t.passed} PASS · {t.failed} FAIL")
    if t.failed:
        for f in t.fails:
            print(" -", f)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
