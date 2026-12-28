#!/usr/bin/env python3
"""진안 구인·지원사업(apply.jin-an.kr) 라이브 주소 검증 + 증거 스크린샷."""
import json
import os
import re
import ssl
import sys
import socket
import urllib.request
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

BASE = os.environ.get("APPLY_BASE", "https://apply.jin-an.kr")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "preview")
os.makedirs(PREVIEW, exist_ok=True)

_SYSROOT = "/workspace/.local/sysroot/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_SYSROOT):
    os.environ["LD_LIBRARY_PATH"] = _SYSROOT + ":" + os.environ.get("LD_LIBRARY_PATH", "")

t = {"passed": 0, "failed": 0, "fails": []}


def ok(cond, msg):
    if cond:
        t["passed"] += 1
        print("  PASS:", msg)
    else:
        t["failed"] += 1
        t["fails"].append(msg)
        print("  FAIL:", msg)


def http_get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "JinanApplyVerify/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, dict(r.headers), r.read()


def check_http():
    print("== 1. HTTP · TLS · 데이터")
    st, hd, body = http_get(BASE + "/")
    ok(st == 200, f"GET / → {st}")
    ok(len(body) > 5000 and "진안 구인·지원사업".encode() in body, "index.html 내용")
    ok("no-cache" in (hd.get("Cache-Control") or ""), f"Cache-Control: {hd.get('Cache-Control')}")
    ok(hd.get("Strict-Transport-Security") is not None, "HSTS 헤더")
    ok("frame-ancestors" in (hd.get("Content-Security-Policy") or ""), "CSP 헤더")
    ok(hd.get("X-Content-Type-Options") == "nosniff", "nosniff")
    host = re.sub(r"^https?://", "", BASE).split("/")[0]
    ctx = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=15) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as ss:
            cert = ss.getpeercert()
    ok(cert and cert.get("subject"), f"TLS 인증서 유효 ({host})")
    not_after = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
    ok(not_after > datetime.now(timezone.utc), f"인증서 만료 전: {not_after.date()}")

    st, hd, body = http_get(BASE + "/data/items.json")
    items = json.loads(body)
    ok(st == 200 and items["total"] == len(items["items"]) and items["total"] > 0, f"items.json 총 {items.get('total')}건")
    ok(all(x["url"].startswith("http") for x in items["items"]), "모든 항목 원문 링크")
    sc = items.get("schedule_counts", {})
    ok(sc.get("always", 0) >= 1 and sc.get("budget", 0) >= 1 and sc.get("unknown", 0) >= 1,
       f"라이브 분류: 날짜 {sc.get('open')}·마감 {sc.get('closed')}·상시 {sc.get('always')}·예산소진 {sc.get('budget')}·일정확인 {sc.get('unknown')}")
    youth = [x for x in items["items"] if x["source_id"] == "jinan_youth"]
    ok(youth and all(x.get("source_via_kind") == "curation" and x.get("org") != "진안군 청년센터 월랑" for x in youth),
       f"라이브 월랑 {len(youth)}건 주최 기관 분리·수집 경로 curation")
    ok(any(x.get("issuer_dept") for x in youth), "라이브 월랑 항목에 실제 부서(발행 기관) 분리")
    st, hd, body = http_get(BASE + "/sw.js")
    ok(b"jinan-apply-v4" in body, "sw.js 캐시 v4")
    st, hd, body = http_get(BASE + "/data/sources.json")
    src = json.loads(body)
    ok(st == 200 and len(src["sources"]) == 6, "sources.json 기관 6곳")
    gosi = [s for s in src["sources"] if s["id"] == "jinan_gov_gosi"]
    ok(bool(gosi) and gosi[0]["status"] == "ok" and gosi[0]["count"] > 0, "새올 고시공고 수집 성공")
    gosi_items = [x for x in items["items"] if x["source_id"] == "jinan_gov_gosi"]
    ok(len(gosi_items) > 0, f"고시공고 항목 {len(gosi_items)}건")
    ok(any("상생장터" in x["title"] for x in gosi_items) and any("협력모델" in x["title"] for x in gosi_items),
       "새올 34026(상생장터) · 34023(협력모델) 노출")
    ok(any(s["status"] == "ok" and s["count"] > 0 for s in src["sources"] if s["id"] == "work24"), "고용24 수집 성공")
    ok("no-store" in (hd.get("Cache-Control") or ""), f"sources.json no-store: {hd.get('Cache-Control')}")
    for p in ("manifest.json", "sw.js", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png", "favicon-32.png"):
        st, _, _ = http_get(f"{BASE}/{p}")
        ok(st == 200, f"GET /{p} → {st}")
    return items


def check_ui():
    print("== 2. 라이브 화면 (Playwright)")
    with sync_playwright() as p:
        b = p.chromium.launch()
        # 모바일 라이트
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme="light", locale="ko-KR")
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_selector(".card", timeout=15000)
        ok(page.locator(".hero h1").inner_text().strip() == "진안 구인·지원사업", "헤더 제목")
        ok(page.locator(".portal-link").get_attribute("href") == "https://jin-an.kr" and page.locator(".portal-link").is_visible(), "상단 진안 포털 링크")
        ok(page.locator(".tab").count() == 3, "탭 3개")
        ok(page.locator(".tab[data-tab=all]").get_attribute("aria-selected") == "true", "기본 탭 = 전체")
        ok(page.locator(".tab[data-tab=job]").get_attribute("aria-selected") == "false", "구인 탭은 기본 아님")
        ok(page.locator(".card").count() > 0, f"카드 {page.locator('.card').count()}장")
        ok(page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0, "모바일 가로 넘침 0px")
        ok(page.locator(".src").count() == 6 and page.locator(".src-status.ok").count() >= 5, "수집 현황 6기관 ✓")
        ok("region=52720" in page.locator("#work24-link").get_attribute("href"), "고용24 진안군 검색 버튼")
        page.screenshot(path=os.path.join(PREVIEW, "live_apply_mobile.png"))

        # 상세 시트 (고용24 공고 → 채용처 vs 수집 경로)
        first = page.locator(".card").first
        title = first.locator(".card-title").inner_text().strip()
        first.click()
        page.wait_for_selector("#sheet.is-open", timeout=5000)
        page.wait_for_timeout(400)
        ok(page.locator("#sheet-title").inner_text().strip() == title, "상세 시트 제목 일치")
        ok("원문 보기" in page.locator("#sheet").inner_text(), "원문 보기 버튼")
        ok(page.evaluate("() => location.hash").startswith("#item="), "#item=<id> 주소")
        sheet_txt = page.locator("#sheet").inner_text()
        if "고용24" in sheet_txt:
            ok("채용처" in sheet_txt and "수집 경로" in sheet_txt, "고용24 상세: 채용처 vs 수집 경로")
        page.screenshot(path=os.path.join(PREVIEW, "live_apply_sheet.png"))
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        ok(page.locator("#sheet").is_hidden(), "Escape로 시트 닫힘")

        # 지원·모집 탭: 상시·연중 요약 칩·배지·월랑 경유·정렬
        page.locator(".tab[data-tab=support]").click()
        page.wait_for_timeout(250)
        sum_txt = page.locator("#summary").inner_text()
        ok("상시·연중" in sum_txt, f"요약 칩 상시·연중: {sum_txt.replace(chr(10), ' ')}")
        sup_txt = page.locator("#list").inner_text()
        ok("상시 모집" in sup_txt and "예산 소진 시" in sup_txt and "일정 확인 필요" in sup_txt, "상시 모집·예산 소진 시·일정 확인 필요 배지")
        ok(page.locator(".card .via-tag").count() >= 1 and "월랑 경유" in page.locator(".card .via-tag").first.inner_text(), "카드 '월랑 경유' 태그")
        seq = page.eval_on_selector_all(".card", "els => els.map(e => e.dataset.schedule)")
        grp = {"date": 0, "budget": 1, "always": 2, "unknown": 3}
        ok([grp.get(s, 9) for s in seq] == sorted(grp.get(s, 9) for s in seq), "정렬: 날짜 → 예산 소진 시 → 상시 → 일정 확인")
        ok(page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0, "지원 탭 가로 넘침 0px")
        page.screenshot(path=os.path.join(PREVIEW, "live_apply_support_via.png"))

        # 상시·연중 필터
        page.locator(".fchip[data-filter=ongoing]").click()
        page.wait_for_timeout(250)
        og = page.eval_on_selector_all(".card", "els => els.map(e => e.dataset.schedule)")
        ok(len(og) >= 2 and all(s in ("budget", "always") for s in og), f"상시·연중 필터 {len(og)}건")
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(150)
        page.screenshot(path=os.path.join(PREVIEW, "live_apply_ongoing_fixed.png"))

        # 상시 모집 상세 시트: 마감일·주최·발행·수집 경로
        page.locator('.card[data-schedule="always"]').first.click()
        page.wait_for_selector("#sheet.is-open", timeout=5000)
        page.wait_for_timeout(450)
        ast = page.locator("#sheet").inner_text()
        ok("상시 모집" in ast and "연중" in ast, "상세: 상시 모집·연중 근거")
        ok("주최·발행" in ast and "수집 경로" in ast and "청년센터 월랑" in ast, "상세: 주최·발행 vs 수집 경로")
        ok("월랑 경유" in page.locator("#sheet .sh-org").inner_text(), "상세 기관줄 월랑 경유")
        page.screenshot(path=os.path.join(PREVIEW, "live_apply_sheet_via.png"))
        page.keyboard.press("Escape")
        page.wait_for_timeout(450)
        ok(len(errors) == 0, f"모바일 콘솔 오류 0: {errors[:2]}")
        ctx.close()

        # 헤더 이름 '진안 구인·지원사업' 폭별 한 줄·잘림·넘침 없음 (320/390/430/1280)
        for w, h in ((320, 700), (430, 932), (1280, 800)):
            ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, color_scheme="light", locale="ko-KR")
            page = ctx.new_page()
            page.goto(BASE + "/", wait_until="networkidle")
            page.wait_for_selector(".card", timeout=15000)
            info = page.evaluate("""() => {
              const h1 = document.querySelector('.hero h1');
              const chip = document.querySelector('.today-chip');
              const rng = document.createRange(); rng.selectNodeContents(h1);
              const rects = Array.from(rng.getClientRects()).filter(r => r.width > 0 && r.height > 0);
              const hb = h1.getBoundingClientRect(), cb = chip.getBoundingClientRect();
              return {text: h1.innerText.trim(), lines: rects.length, sw: h1.scrollWidth, cw: h1.clientWidth,
                      h1Right: hb.right, chipLeft: cb.left, chipRight: cb.right, vw: innerWidth,
                      over: document.documentElement.scrollWidth - innerWidth};
            }""")
            ok(info["text"] == "진안 구인·지원사업", f"[{w}] 헤더 이름")
            ok(info["lines"] == 1, f"[{w}] 헤더 이름 한 줄 ({info['lines']}줄)")
            ok(info["sw"] <= info["cw"] + 1, f"[{w}] 헤더 이름 잘림 없음 ({info['sw']}≤{info['cw']})")
            ok(info["h1Right"] <= info["chipLeft"] - 2, f"[{w}] 헤더 이름·기준일 칩 안 겹침")
            ok(info["chipRight"] <= info["vw"] + 0.5, f"[{w}] 기준일 칩 화면 안")
            ok(info["over"] <= 0, f"[{w}] 가로 넘침 0px")
            if w == 320:
                page.screenshot(path=os.path.join(PREVIEW, "live_apply_header_320.png"))
            if w == 430:
                page.screenshot(path=os.path.join(PREVIEW, "live_apply_mobile_430.png"))
            ctx.close()

        # 데스크톱 라이트
        ctx = b.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2, color_scheme="light", locale="ko-KR")
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_selector(".card", timeout=15000)
        ok(page.evaluate("() => getComputedStyle(document.getElementById('list')).gridTemplateColumns.split(' ').length") == 2, "데스크톱 2열")
        ok(page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0, "데스크톱 가로 넘침 0px")
        page.screenshot(path=os.path.join(PREVIEW, "live_apply_desktop.png"))
        page.locator(".card").first.click()
        page.wait_for_selector("#sheet.is-open", timeout=5000)
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(PREVIEW, "live_apply_desktop_sheet.png"))
        ok(len(errors) == 0, f"데스크톱 콘솔 오류 0: {errors[:2]}")
        ctx.close()

        # 모바일 다크
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme="dark", locale="ko-KR")
        page = ctx.new_page()
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_selector(".card", timeout=15000)
        ok(page.evaluate("() => getComputedStyle(document.body).backgroundColor") == "rgb(16, 18, 22)", "다크 배경")
        page.screenshot(path=os.path.join(PREVIEW, "live_apply_mobile_dark.png"))
        ctx.close()
        b.close()


def main():
    items = check_http()
    check_ui()
    print(f"\n결과: {t['passed']} PASS · {t['failed']} FAIL")
    if t["failed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
