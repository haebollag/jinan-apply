#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
진안 구인·지원사업(apply.jin-an.kr) 자동 수집기 — 비용 0원 순수 Python.

진안의 채용공고·지원사업 모집 공고를 하루 1회 읽어
  - data/items.json    : 실제로 지금 긁힌 구인·지원 공고 목록
  - data/sources.json  : 기관별 성공/실패·건수·마지막 확인 시각
을 만든다.

수집 대상 (6곳)
  1. 진안군청 채용공고        jinan.go.kr  BBS_0000054  ([진행중]/[종료], 게시기간=마감일)
  2. 진안군청 공지사항        jinan.go.kr  BBS_0000026  (채용/모집/입주/공모 키워드 필터)
  3. 진안군청 고시공고(새올)   eminwon.jinan.go.kr  (채용·모집·공모·지원사업만, 입찰·공시송달·고시 등 노이즈 제외)
  4. 진안군자원봉사센터        jinancenter.co.kr  (채용/모집 글)
  5. 진안군 청년센터 월랑 청년정책  jinanyouth.kr/program/policy
  6. 고용24 진안군             work24.go.kr  (지역코드 52720)
       - WORK24_API_KEY 가 있으면 공식 오픈 API(채용정보 목록)를 먼저 시도,
       - 없거나 실패하면 로그인 없이 열리는 공개 목록 페이지를 파싱,
       - 둘 다 막히면 지어내지 않고 sources.json 에 status="api_key_needed".

원칙
  * 가짜·예시 데이터 금지: 실제로 지금 긁힌 공고만 담는다.
  * 마감일을 본문에서 읽지 못하면 deadline=null · needs_check=true (화면에 '원문 확인 필요').
  * 한 기관이 실패해도 전체가 죽지 않는다(try/except). 실패는 sources.json 에 그대로 남긴다.
  * 0건이거나 모든 기관이 실패하면 exit 1 (GitHub Actions 실패 → 관리자 알림).

라이브러리: requests, beautifulsoup4
"""
from __future__ import annotations

import concurrent.futures as cf
import difflib
import json
import os
import re
import sys
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# --------------------------------------------------------------------------- #
# 기준 시각 · 경로
# --------------------------------------------------------------------------- #
KST = timezone(timedelta(hours=9))
NOW = datetime.now(KST)
TODAY = NOW.date()

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ITEMS_PATH = DATA_DIR / "items.json"
SOURCES_PATH = DATA_DIR / "sources.json"

USER_AGENT = "JinanApplyBot/1.0 (+https://apply.jin-an.kr; Jinan jobs & support collector)"
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
}
TIMEOUT = 25
WORK24_REGION = "52720"  # 전북 진안군
WORK24_SEARCH_URL = (
    "https://www.work24.go.kr/wk/a/b/1200/retriveDtlEmpSrchList.do?region=52720&webIsOut=region"
)

GOV_BASE = "https://www.jinan.go.kr"
GOV_JOBS_BOARD = "BBS_0000054"
GOV_JOBS_MENU = "DOM_000000107001003000"
GOV_NOTICE_BOARD = "BBS_0000026"
GOV_NOTICE_MENU = "DOM_000000107001001000"

CENTER_BASE = "http://www.jinancenter.co.kr"
YOUTH_BASE = "https://www.jinanyouth.kr"
WORK24_BASE = "https://www.work24.go.kr"

EMINWON_BASE = "https://eminwon.jinan.go.kr"
EMINWON_ACTION = f"{EMINWON_BASE}/emwp/gov/mogaha/ntis/web/ofr/action/OfrAction.do"
EMINWON_LIST_URL = (
    f"{EMINWON_ACTION}?context=NTIS&homepage_pbs_yn=Y&jndinm=OfrNotAncmtEJB&list_gubun=A"
    "&method=selectListOfrNotAncmt&methodnm=selectListOfrNotAncmtHomepage&subCheck=Y"
)
EMINWON_DETAIL_URL = (
    f"{EMINWON_ACTION}?context=NTIS&homepage_pbs_yn=Y&jndinm=OfrNotAncmtEJB&list_gubun=A"
    "&method=selectOfrNotAncmt&methodnm=selectOfrNotAncmtRegst&not_ancmt_mgt_no={mgt}&subCheck=Y"
)
EMINWON_LIST_PAGE_URL = EMINWON_LIST_URL + "&ofr_pageSize={size}&pageIndex={page}"

# 기관 메타 (화면 하단 신뢰도 섹션 순서)
SOURCE_META = [
    {"id": "jinan_gov_jobs", "name": "진안군청 채용공고", "short": "진안군청 채용공고",
     "url": f"{GOV_BASE}/board/list.jinan?boardId={GOV_JOBS_BOARD}&menuCd={GOV_JOBS_MENU}"},
    {"id": "jinan_gov_notice", "name": "진안군청 공지사항", "short": "진안군청 공지사항",
     "url": f"{GOV_BASE}/board/list.jinan?boardId={GOV_NOTICE_BOARD}&menuCd={GOV_NOTICE_MENU}"},
    {"id": "jinan_gov_gosi", "name": "진안군청 고시공고(새올)", "short": "진안군청 고시공고",
     "url": EMINWON_LIST_URL},
    {"id": "jinan_center", "name": "진안군자원봉사센터", "short": "진안군자원봉사센터",
     "url": f"{CENTER_BASE}/bbs/rwdboard"},
    {"id": "jinan_youth", "name": "진안군 청년센터 월랑", "short": "청년센터 월랑",
     "url": f"{YOUTH_BASE}/program/policy"},
    {"id": "work24", "name": "고용24 (진안군)", "short": "고용24",
     "url": WORK24_SEARCH_URL},
]

# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def http_get(url: str, timeout: int = TIMEOUT) -> requests.Response:
    last = None
    for attempt in range(2):
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            last = e
            if attempt == 0:
                continue
    raise last  # type: ignore[misc]


def collapse(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


# --------------------------------------------------------------------------- #
# 날짜 읽기
# --------------------------------------------------------------------------- #
DATE_RE = re.compile(r"(?:(\d{4})\s*[.\-/]\s*)?(\d{1,2})\s*[.\-/]\s*(\d{1,2})\s*\.?")
KOR_DATE_RE = re.compile(r"(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일")

# 신청·접수·공고 기간을 가리키는 라벨 (사업/근무/교육 기간은 제외)
PERIOD_LABEL_RE = re.compile(
    r"(?:접수|공고|모집|신청|공모|응모|원서\s*접수|제출)\s*기간|원서\s*접수|접수일|신청기간|마감일"
)
# '신청: 2026. 12. 1. ~ 12. 14.' 처럼 콜론으로 바로 날짜가 오는 표기
LABEL_COLON_RE = re.compile(r"(?:신청|접수|공모|모집|공고|응모|원서\s*접수)\s*[:：]")


def _mk_date(y, m, d, ref: date) -> date | None:
    try:
        if y is None:
            y = ref.year
            cand = date(y, m, d)
            # 연도가 빠졌고 ref보다 6개월 넘게 이전이면 내년으로 본다
            if cand < ref - timedelta(days=180):
                cand = date(y + 1, m, d)
            return cand
        return date(y, m, d)
    except ValueError:
        return None


def _dates_in(seg: str, ref: date):
    """문자열 안의 날짜 후보 [(위치, date)] 를 순서대로."""
    out = []
    # '12월 5일~11일' 처럼 월을 한 번만 쓴 범위
    for m in re.finditer(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일?\s*[~∼\-–]\s*(?:(\d{1,2})\s*월\s*)?(\d{1,2})\s*일", seg):
        m1, d1 = int(m.group(1)), int(m.group(2))
        m2 = int(m.group(3)) if m.group(3) else m1
        d2 = int(m.group(4))
        if 1 <= m1 <= 12 and 1 <= m2 <= 12:
            dt1 = _mk_date(None, m1, d1, ref)
            dt2 = _mk_date(None, m2, d2, ref)
            if dt1:
                out.append((m.start(), dt1))
            if dt2:
                out.append((m.start(), dt2))
    for m in DATE_RE.finditer(seg):
        y = int(m.group(1)) if m.group(1) else None
        mth, d = int(m.group(2)), int(m.group(3))
        if not (1 <= mth <= 12 and 1 <= d <= 31):
            continue
        dt = _mk_date(y, mth, d, ref)
        if dt:
            out.append((m.start(), dt))
    for m in KOR_DATE_RE.finditer(seg):
        y = int(m.group(1)) if m.group(1) else None
        mth, d = int(m.group(2)), int(m.group(3))
        if not (1 <= mth <= 12 and 1 <= d <= 31):
            continue
        dt = _mk_date(y, mth, d, ref)
        if dt:
            out.append((m.start(), dt))
    out.sort(key=lambda x: x[0])
    return out


BULLET_START = re.compile(r"^(?:[■□●○◦ㅇ※▪▫·•\-–—*]|\d{1,2}\s?[.)]\s|[가-힣][.)]\s)")
# '12. 8.(화)' 처럼 날짜로 시작하는 줄은 번호 목록이 아니다
DATE_LIKE_START = re.compile(r"^\d{1,2}\s?[.)]\s?\d{1,2}\s?[.)]\s?\d{0,4}")


def logical_lines(text: str):
    """HTML 안 인라인 태그 때문에 날짜가 줄로 쪼개진 경우를 다시 한 줄로 붙인다.

    새 항목(■ ○ ㅇ ※ - • 1. 가.)이 시작되는 줄만 새 줄로 끊는다.
    """
    out, cur = [], []
    for ln in re.split(r"[\n\r]+", text or ""):
        s = collapse(ln)
        if not s:
            continue
        is_bullet = bool(BULLET_START.match(s)) and not DATE_LIKE_START.match(s)
        if is_bullet and cur:
            out.append(" ".join(cur))
            cur = [s]
        else:
            cur.append(s)
    if cur:
        out.append(" ".join(cur))
    return out


def extract_deadline(text: str, posted: date | None) -> date | None:
    """본문을 항목 단위로 읽어 '접수기간/공고기간/모집기간/신청: … ~ 날짜' 의 끝 날짜를 마감일로 읽는다.

    한 항목 안에서만 읽는다(같은 항목에 수행기간·교육기간이 뒤따로 붙은 경우를 막기 위해).
    """
    if not text:
        return None
    ref = posted or TODAY
    lines = logical_lines(text)
    candidates = []
    for i, line in enumerate(lines):
        m = PERIOD_LABEL_RE.search(line) or LABEL_COLON_RE.search(line)
        if not m:
            continue
        seg = line[m.start(): m.start() + 120]
        ds = _dates_in(seg, ref)
        if not ds and i + 1 < len(lines) and len(seg) < 25:
            seg = seg + " " + lines[i + 1][:120]
            ds = _dates_in(seg, ref)
        if not ds:
            continue
        deadline = ds[1][1] if len(ds) >= 2 else (ds[0][1] if re.search(r"까지", seg) else None)
        if deadline is None:
            continue
        if deadline < ref - timedelta(days=60) or deadline > ref + timedelta(days=400):
            continue
        candidates.append(deadline)
    if not candidates:
        return None
    return max(candidates)


def parse_ymd(s: str) -> date | None:
    s = (s or "").strip()
    if not s:
        return None
    m = re.match(r"(\d{4})[.\-/]?(\d{2})[.\-/]?(\d{2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.match(r"(\d{4})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{1,2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


PHONE_RE = re.compile(r"(?:\(?0\d{1,2}\)?[-.\s]?)\d{3,4}[-.\s]\d{4}")


def extract_phone(text: str) -> str | None:
    if not text:
        return None
    # tel: 링크를 먼저
    m = PHONE_RE.search(text)
    if not m:
        return None
    raw = m.group(0)
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 10:      # 063-430-2343 (10자리)
        return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
    if len(digits) == 11:      # 010-1234-5678
        return f"{digits[:3]}-{digits[3:7]}-{digits[7:]}"
    if len(digits) == 9:       # 02-123-4567 등
        return f"{digits[:2]}-{digits[2:5]}-{digits[5:]}"
    return raw.strip()


def norm_title(s: str) -> str:
    s = re.sub(r"\[\s*(진행중|종료)\s*\]|\[\s*(기간제|공무직|임기제)\s*\]", " ", s or "")
    s = re.sub(r"[<>〈〉\[\](){}「」『』'\"“”‘’·•,.:;!?~\-–—/\\|]", " ", s)
    s = re.sub(r"\s+", "", s)
    return s.lower()


def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm_title(a), norm_title(b)).ratio()


def snippet(text: str, n: int = 150) -> str:
    t = collapse(text)
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def summarize_lines(text: str, keys, max_lines: int = 4, max_len: int = 260) -> str:
    """본문에서 채용분야·인원·근무지 같은 핵심 줄만 골라 짧게."""
    lines = [collapse(x) for x in re.split(r"[\n\r]+|<br\s*/?>|(?<=[.다])\s{2,}", text or "")]
    picked = []
    prev_key = False
    for ln in lines:
        if not ln or len(ln) < 2:
            continue
        if any(k in ln for k in keys):
            if ln not in picked:
                picked.append(ln)
            prev_key = True
        elif prev_key and re.match(r"^[-·•▪◦○ㅇ]\s*", ln) and len(ln) > 3:
            if ln not in picked:
                picked.append(ln)
        else:
            prev_key = False
        if len(picked) >= max_lines:
            break
    if picked:
        out = " · ".join(picked)
        return snippet(out, max_len)
    return snippet(text, 140)


# --------------------------------------------------------------------------- #
# 1. 진안군청 채용공고 (BBS_0000054)
# --------------------------------------------------------------------------- #
GOV_JOBS_NEGATIVE = re.compile(
    r"합격자|임용\s*후보자|면접\s*시험\s*시행|서류\s*전형\s*합격|필기\s*시험\s*합격|체력\s*시험\s*합격|최종\s*합격|등록\s*요령"
)


def collect_gov_jobs():
    items = []
    seen_pages = 0
    for sp in range(1, 4):
        url = (f"{GOV_BASE}/board/list.jinan?boardId={GOV_JOBS_BOARD}&menuCd={GOV_JOBS_MENU}"
               f"&orderBy=REGISTER_DATE+DESC&paging=ok&startPage={sp}")
        r = http_get(url)
        soup = BeautifulSoup(r.text, "html.parser")
        lis = soup.select(".bbsList ul li")
        if not lis:
            break
        seen_pages += 1
        for li in lis:
            a = li.find("a", href=True)
            if not a:
                continue
            txt = collapse(a.get_text(" ", strip=True))
            st = re.search(r"\[\s*(진행중|종료)\s*\]", txt)
            status_raw = st.group(1) if st else ""
            title = collapse(a.find("strong").get_text(" ", strip=True)) if a.find("strong") else txt
            title = re.sub(r"^\[\s*(진행중|종료)\s*\]\s*", "", title).strip()
            sid_m = re.search(r"dataSid=(\d+)", a["href"])
            if not sid_m:
                continue
            sid = sid_m.group(1)
            em = li.find("em")
            em_txt = collapse(em.get_text(" ", strip=True)) if em else ""
            kind_m = re.search(r"\[\s*(기간제|공무직|임기제|청원경찰|공무원|기타)\s*\]", em_txt)
            kind = kind_m.group(1) if kind_m else ""
            dept_m = re.search(r"담당부서\s*:\s*(.+?)\s*\|\s*전화번호", em_txt)
            dept = collapse(dept_m.group(1)) if dept_m else ""
            phone = extract_phone(em_txt)
            posted = parse_ymd((re.search(r"등록일자\s*:\s*([0-9.\-]+)", em_txt) or [None, None])[1]
                               if re.search(r"등록일자\s*:\s*([0-9.\-]+)", em_txt) else "")
            # 최근 60일 이내 등록이거나 진행중인 글만
            if not (status_raw == "진행중" or (posted and posted >= TODAY - timedelta(days=60))):
                continue
            title = title.strip().strip("<>").strip()
            if GOV_JOBS_NEGATIVE.search(title):
                continue
            view_url = (f"{GOV_BASE}/board/view.jinan?boardId={GOV_JOBS_BOARD}"
                        f"&menuCd={GOV_JOBS_MENU}&dataSid={sid}")
            detail_text = ""
            detail_raw = ""
            deadline = None
            try:
                rv = http_get(view_url)
                sv = BeautifulSoup(rv.text, "html.parser")
                ct = sv.select_one(".conText")
                detail_raw = ct.get_text("\n", strip=True) if ct else ""
                detail_text = collapse(detail_raw)
                pf = sv.select_one(".conField")
                period_txt = collapse(pf.get_text(" ", strip=True)) if pf else ""
                ds = _dates_in(period_txt, posted or TODAY)
                if ds:
                    deadline = ds[-1][1]
                if not phone and sv.select_one(".titleField"):
                    phone = extract_phone(sv.select_one(".titleField").get_text(" ", strip=True))
            except Exception:
                pass
            if deadline is None and detail_raw:
                deadline = extract_deadline(detail_raw, posted)
            items.append({
                "id": f"gov-job-{sid}",
                "type": "job",
                "title": title,
                "deadline_basis": "게시기간" if deadline else None,
                "org": "진안군청",
                "dept": dept,
                "category": kind or "채용",
                "summary": summarize_lines(detail_raw, ["채용분야", "담당", "근무", "인원", "업무", "직무"], 4, 220)
                           or snippet(detail_text, 140),
                "detail": snippet(detail_text, 900),
                "location": "",
                "salary": "",
                "deadline": deadline.isoformat() if deadline else None,
                "posted": posted.isoformat() if posted else None,
                "phone": phone,
                "url": view_url,
                "source_id": "jinan_gov_jobs",
                "source_name": "진안군청 채용공고",
                "raw_status": status_raw,
            })
        if len(lis) < 10:
            break
    return items, f"최근 {seen_pages}페이지에서 {len(items)}건 수집"


# --------------------------------------------------------------------------- #
# 2. 진안군청 공지사항 (BBS_0000026) — 키워드 필터
# --------------------------------------------------------------------------- #
NOTICE_POSITIVE = re.compile(
    r"채용|구인|모집|공모|입주|지원\s*사업|참여\s*팀|참여\s*사업장|신입생|교육생|수강생|위원\s*모집|강사\s*모집|"
    r"일자리|창업\s*지원|장학생|보조사업자|공정선거지원단|참여자\s*모집"
)
NOTICE_NEGATIVE = re.compile(
    r"수요\s*조사|상품권|기부|통제|휴관|휴장|플리마켓|공연\s*참가자|축제|축하\s*공연|지역환류|선발요건\s*사전\s*안내|"
    r"로컬\s*창업|합격자|시험\s*시행|면접\s*시험|서류\s*전형|임용\s*후보자|채용\s*최종|최종\s*합격|"
    r"크리스마스|송년|신년|설\s*명절|안전\s*점검|벌채|산불|폭염|한파|예방|점검\s*계획|단속"
)
NOTICE_JOB = re.compile(r"채용|구인|기간제|공무직|임기제|청원경찰|근로자|공정선거지원단|일자리\s*지원")


def collect_gov_notice(existing_jobs):
    items = []
    job_titles = [it["title"] for it in existing_jobs]
    for sp in range(1, 6):
        url = (f"{GOV_BASE}/board/list.jinan?boardId={GOV_NOTICE_BOARD}&menuCd={GOV_NOTICE_MENU}"
               f"&paging=ok&startPage={sp}")
        r = http_get(url)
        soup = BeautifulSoup(r.text, "html.parser")
        lis = soup.select(".bbsList ul li")
        if not lis:
            break
        for li in lis:
            a = li.find("a", href=True)
            if not a:
                continue
            txt = collapse(a.get_text(" ", strip=True))
            # 목록 링크 텍스트 = 제목 + 요약. 제목은 첫 문장(요약 앞)이 아니라 링크 안 strong이 없으므로
            # 요약이 '...' 로 잘려 있으면 앞부분이 제목. 상세 페이지에서 제목을 다시 읽는다.
            if not NOTICE_POSITIVE.search(txt) or NOTICE_NEGATIVE.search(txt[:180]):
                continue
            sid_m = re.search(r"dataSid=(\d+)", a["href"])
            if not sid_m:
                continue
            sid = sid_m.group(1)
            em = li.find("em")
            em_txt = collapse(em.get_text(" ", strip=True)) if em else ""
            dept_m = re.search(r"담당부서\s*:\s*(.+?)\s*\|\s*전화번호", em_txt)
            dept = collapse(dept_m.group(1)) if dept_m else ""
            phone = extract_phone(em_txt)
            posted_m = re.search(r"등록일자\s*:\s*([0-9.\-]+)", em_txt)
            posted = parse_ymd(posted_m.group(1)) if posted_m else None
            if posted and posted < TODAY - timedelta(days=60):
                continue
            view_url = (f"{GOV_BASE}/board/view.jinan?boardId={GOV_NOTICE_BOARD}"
                        f"&menuCd={GOV_NOTICE_MENU}&dataSid={sid}")
            try:
                rv = http_get(view_url)
                sv = BeautifulSoup(rv.text, "html.parser")
                h4 = sv.select_one(".titleField h4")
                title = collapse(h4.get_text(" ", strip=True)) if h4 else collapse(txt[:60])
                ct = sv.select_one(".conText")
                body_raw = ct.get_text("\n", strip=True) if ct else ""
                body = collapse(body_raw)
                if not phone and sv.select_one(".titleField"):
                    phone = extract_phone(sv.select_one(".titleField").get_text(" ", strip=True))
            except Exception:
                title, body, body_raw = collapse(txt[:60]), "", ""
            # 제외 규칙 재확인 (상세 제목 기준)
            if NOTICE_NEGATIVE.search(title) or not NOTICE_POSITIVE.search(title + " " + collapse(txt)[:120]):
                continue
            # 채용공고 게시판과 중복 제거
            if any(similar(title, jt) >= 0.72 for jt in job_titles):
                continue
            deadline = extract_deadline(body_raw, posted)
            itype = "job" if NOTICE_JOB.search(title) else "support"
            title = title.strip().strip("<>").strip()
            # 군청 게시판에 다른 기관（예: 가족센터·재단·경찰청） 공고가 올라온 경우 발행 기관을 분리
            ext = extract_external_issuer(title, body_raw)
            if ext:
                issuer, issuer_dept, issuer_basis = ext["issuer"], ext["issuer_dept"], ext["issuer_basis"]
                org_disp, dept_disp = issuer, ""
            elif dept.startswith("농업기술센터"):
                issuer, org_disp = "진안군 농업기술센터", "진안군 농업기술센터"
                issuer_dept = dept[len("농업기술센터"):].strip() or ""
                dept_disp = issuer_dept
                issuer_basis = "진안군청 공지사항 게시 부서: 농업기술센터"
            else:
                issuer = org_disp = "진안군청"
                issuer_dept = dept_disp = dept
                issuer_basis = "진안군청 공지사항 게시 부서"
            items.append({
                "id": f"gov-notice-{sid}",
                "type": itype,
                "title": title,
                "deadline_basis": "접수·모집기간" if deadline else None,
                "org": org_disp,
                "dept": dept_disp,
                "issuer": issuer,
                "issuer_dept": issuer_dept,
                "issuer_status": "confirmed",
                "issuer_basis": issuer_basis,
                "category": ("채용 공지" if itype == "job" else "모집 공지"),
                "summary": summarize_lines(body, ["모집", "접수", "지원", "대상", "기간", "인원", "문의", "공모", "사업"], 4, 220)
                           or snippet(body, 140),
                "detail": snippet(body, 900),
                "location": "",
                "salary": "",
                "deadline": deadline.isoformat() if deadline else None,
                "posted": posted.isoformat() if posted else None,
                "phone": phone,
                "url": view_url,
                "source_id": "jinan_gov_notice",
                "source_name": "진안군청 공지사항",
                "raw_status": "",
            })
        if len(lis) < 10:
            break
    return items, f"최근 5페이지(50건) 중 관련 공고 {len(items)}건"


# --------------------------------------------------------------------------- #
# 3. 진안군자원봉사센터 공지사항
# --------------------------------------------------------------------------- #
CENTER_POSITIVE = re.compile(r"채용|구인|모집|공모|자원봉사자|참가자|지원사업")
CENTER_NEGATIVE = re.compile(r"합격자|결과\s*발표")


def collect_center():
    items = []
    url = f"{CENTER_BASE}/bbs/rwdboard"
    r = http_get(url)
    soup = BeautifulSoup(r.text, "html.parser")
    seen = set()
    rows = soup.select("table tr")
    for tr in rows:
        a = tr.find("a", href=True)
        if not a:
            continue
        href = a["href"]
        if "read.htm" not in href and "/bbs/rwdboard/" not in href:
            continue
        idx_m = re.search(r"[?&]idx=(\d+)", href) or re.search(r"/bbs/rwdboard/(\d+)", href)
        if not idx_m:
            continue
        idx = idx_m.group(1)
        if idx in seen:
            continue
        seen.add(idx)
        tds = tr.find_all("td")
        if len(tds) < 4:
            continue
        title = collapse(a.get_text(" ", strip=True))
        title = re.sub(r"\s*file\s*$", "", title)
        posted = parse_ymd(collapse(tds[-2].get_text(" ", strip=True))) or parse_ymd(
            collapse(tds[-1].get_text(" ", strip=True)))
        if not posted:
            for td in tds:
                posted = parse_ymd(collapse(td.get_text(" ", strip=True)))
                if posted:
                    break
        if not CENTER_POSITIVE.search(title):
            continue
        if CENTER_NEGATIVE.search(title):
            continue
        if posted and posted < TODAY - timedelta(days=240):
            continue
        view_url = f"{CENTER_BASE}/bbs_shop/read.htm?list_mode=board&board_code=rwdboard&idx={idx}"
        body, phone, deadline = "", None, None
        try:
            rv = http_get(view_url)
            sv = BeautifulSoup(rv.text, "html.parser")
            h1 = sv.select_one(".scbd .detail .hgroup h1")
            if h1:
                title = collapse(h1.get_text(" ", strip=True))
            cb = sv.select_one(".scbd .detail .conbody")
            body_raw = cb.get_text("\n", strip=True) if cb else ""
            body = collapse(body_raw)
            phone = extract_phone(body)
            if not phone:
                for a2 in sv.find_all("a", href=True):
                    if a2["href"].startswith("tel:"):
                        phone = extract_phone(a2["href"][4:])
                        if phone:
                            break
            deadline = extract_deadline(body_raw, posted)
        except Exception:
            pass
        itype = "job" if re.search(r"채용|구인|기간제|직원|센터장|코디네이터", title) else "support"
        items.append({
            "id": f"center-{idx}",
            "type": itype,
            "title": title,
            "deadline_basis": "공고·접수기간" if deadline else None,
            "org": "(사)진안군자원봉사센터",
            "dept": "",
            "category": "채용" if itype == "job" else "모집·지원",
            "summary": summarize_lines(body, ["채용", "모집", "기간", "접수", "인원", "급여", "문의"], 4, 220)
                       or snippet(body, 140),
            "detail": snippet(body, 900),
            "location": "",
            "salary": "",
            "deadline": deadline.isoformat() if deadline else None,
            "posted": posted.isoformat() if posted else None,
            "phone": phone,
            "url": f"{CENTER_BASE}/bbs/rwdboard/{idx}",
            "source_id": "jinan_center",
            "source_name": "진안군자원봉사센터",
            "raw_status": "",
        })
        if len(items) >= 15:
            break
    return items, f"공지사항에서 채용·모집 글 {len(items)}건"


# --------------------------------------------------------------------------- #
# 주최·발행 기관 vs 수집 경로, 마감 유형(날짜/상시/예산 소진/일정 확인)
# --------------------------------------------------------------------------- #
# 수집 경로(수집처) — 카드·상세에서 실제 주최·발행 기관과 구분해 보여 준다.
#   direct   : 기관이 자기 게시판에 직접 올린 글
#   curation : 다른 기관의 정책·모집을 모아 소개하는 큐레이션 게시판(청년센터 월랑)
#   platform : 채용 플랫폼(고용24) — 실제 주체는 채용 기업
SOURCE_VIA = {
    "jinan_gov_jobs": ("진안군청 채용공고 게시판", "direct"),
    "jinan_gov_notice": ("진안군청 공지사항 게시판", "direct"),
    "jinan_gov_gosi": ("진안군청 고시공고(새올)", "direct"),
    "jinan_center": ("진안군자원봉사센터 게시판", "direct"),
    "jinan_youth": ("청년센터 월랑", "curation"),
    "work24": ("고용24 (진안군)", "platform"),
}
ISSUER_BASIS_BY_SOURCE = {
    "jinan_gov_jobs": "진안군청 채용공고 게시 부서",
    "jinan_gov_notice": "진안군청 공지사항 게시 부서",
    "jinan_gov_gosi": "진안군 고시공고 게시 담당부서",
    "jinan_center": "게시판 기관",
    "work24": "고용24 채용공고 기업명",
}

# '신청기간 : 연중', '상시 모집', '수시 접수' 같은 명시 표현만 상시로 본다.
# ('상시 근로자 5인 이상' 같은 무관한 '상시'는 먼저 지워 버린다)
ALWAYS_PATTERNS = [
    re.compile(r"(?:신청|접수|모집|공모)\s*기간?\s*[:：]?\s*(?:연중|상시|수시|계속)"),
    re.compile(r"(?:연중|상시|수시)\s*모집"),
    re.compile(r"(?:연중|상시|수시)\s*(?:접수|신청|운영)"),
]
BUDGET_PATTERN = re.compile(r"예산\s*소진|소진\s*시")


def _schedule_text(it: dict) -> str:
    return " ".join([it.get("title") or "", it.get("summary") or "", it.get("detail") or ""])


def detect_always_evidence(it: dict) -> str | None:
    text = re.sub(r"상시\s*(?:근로자|근무)", " ", _schedule_text(it))
    for rx in ALWAYS_PATTERNS:
        m = rx.search(text)
        if m:
            return collapse(m.group(0))
    return None


def detect_budget_evidence(it: dict) -> str | None:
    text = collapse(_schedule_text(it))
    m = BUDGET_PATTERN.search(text)
    if not m:
        return None
    marker = r"(?:사업규모|지원내용|지원대상|신청방법|문의처|문의|대상|기간)\s*[:：]?"
    before = list(re.finditer(marker, text[:m.start()]))
    start = before[-1].start() if before else max(0, m.start() - 20)
    nxt = re.search(marker, text[m.end():])
    end = m.end() + nxt.start() if nxt else min(len(text), m.end() + 20)
    seg = text[start:end].strip(" ·")
    if len(seg) > 80:
        seg = text[max(0, m.start() - 20): min(len(text), m.end() + 20)].strip(" ·")
    return seg


# 진안군청 부서·소속 기관 이름 (원문 '문의처·신청방법'에 적힌 그대로)
YOUTH_DEPT_RE = re.compile(
    r"(?:(?:농산촌미래국|농업기술센터|행정복지국|안전환경국|경제관광국|기획재정국)\s+)?"
    r"[가-힣]{2,10}(?:과|소)\s+[가-힣]{2,12}(?:팀|계|과)"
    r"|보건소\s*[가-힣]{2,12}팀"
    r"|귀농귀촌\s*종합(?:지원)?센터|진안군일자리센터|진안\s*일자리센터"
)


def extract_youth_issuer(body: str, link_href: str) -> dict:
    """청년센터 월랑 청년정책(큐레이션 게시판) 글에서 실제 주최·담당 기관을 원문 본문으로 읽는다.

    월랑은 다른 기관(진안군청 부서·보건소·센터 등)의 정책·모집을 모아 소개하는 게시판이라
    '문의처·신청방법'에 적힌 부서를 근거로 발행 기관을 정한다. 판별이 안 되면 unknown.
    """
    text = collapse(body or "")
    dept = ""
    basis = ""
    for m in re.finditer(r"(?:문의처|신청방법|접수처|문의)\s*[:：]?\s*", text):
        tail = text[m.end(): m.end() + 90]
        dm = YOUTH_DEPT_RE.search(tail)
        if dm:
            dept = collapse(dm.group(0))
            basis = f"원문 문의처·신청방법: {dept}"
            break
    if not dept:
        dm = YOUTH_DEPT_RE.search(text)
        if dm:
            dept = collapse(dm.group(0))
            basis = f"원문 본문: {dept}"
    if dept:
        dept = re.sub(r"^진안\s*일자리센터$", "진안군일자리센터", dept)
        dept = re.sub(r"^(?:농산촌미래국|행정복지국|안전환경국|경제관광국|기획재정국|농업기술센터)\s+", "", dept)
        return {"issuer": "진안군청", "issuer_dept": dept, "issuer_status": "confirmed",
                "issuer_basis": basis}
    if link_href and "jinan.go.kr" in link_href:
        return {"issuer": "진안군청", "issuer_dept": "", "issuer_status": "confirmed",
                "issuer_basis": "원문 링크안내: 진안군청 홈페이지(jinan.go.kr)"}
    return {"issuer": "", "issuer_dept": "", "issuer_status": "unknown", "issuer_basis": ""}


# 진안군청 게시판에 다른 기관 공고가 올라온 경우(예: 가족센터·재단·경찰청·선관위)
EXTERNAL_ORG_RE = re.compile(
    r"((?:[가-힣A-Za-z]{1,10}\s?){0,4}(?:재단|진흥원|경찰청|선거관리위원회|가족센터|사회적경제지원센터|대학교|공사|공단|협회|체육회|협의회|의료원))"
)


def _clean_org_name(s: str) -> str:
    s = collapse(s)
    s = re.sub(r"^(?:\d{2,4}\s*년(?:도)?|제\s*\d+\s*회)\s*", "", s)
    s = re.sub(r"^(?:년|도|및)\s+", "", s)
    return s.strip(" ·-–—:[]()")


def extract_external_issuer(title: str, body: str) -> dict | None:
    """진안군청 게시판 글 중 다른 기관이 주최·주관·모집 주체로 명시된 경우만 찾는다."""
    t = collapse(title or "")
    b = collapse(body or "")
    # 1) 본문에 '○○에서 … 모집/개최' 또는 '주최·주관: ○○' 로 명시
    for m in EXTERNAL_ORG_RE.finditer(b):
        name = _clean_org_name(m.group(1))
        if len(name) < 3:
            continue
        before = b[max(0, m.start() - 16): m.start()]
        after = b[m.end(): m.end() + 14]
        if re.search(r"(?:주최|주관|모집|접수처|문의)\s*[:：]?\s*$", before) or re.match(r"\s*(?:에서|에서는|주최|주관)", after):
            return {"issuer": name, "issuer_dept": "", "issuer_status": "confirmed",
                    "issuer_basis": f"원문 본문: {name}"}
    # 2) 제목에 기관명이 그대로 (예: '진안군가족센터 … 모집')
    m = EXTERNAL_ORG_RE.search(t)
    if m:
        name = _clean_org_name(m.group(1))
        if len(name) >= 3:
            if re.search(r"진안군\s*[-–~]", t) and "진안군" not in name:
                name = "진안군·" + name
            return {"issuer": name, "issuer_dept": "", "issuer_status": "confirmed",
                    "issuer_basis": f"원문 제목: {name}"}
    return None


# --------------------------------------------------------------------------- #
# 4. 진안군 청년센터 월랑 — 청년정책
# --------------------------------------------------------------------------- #
def _youth_policy_item(cat, title, sub_text, detail_url):
    posted = None
    m = re.search(r"등록일\s*:\s*(\d{4}-\d{2}-\d{2})", sub_text)
    if m:
        posted = parse_ymd(m.group(1))
    phone = None
    m = re.search(r"문의\s*:\s*((?:\(?0\d{1,2}\)?[-.\s]?)\d{3,4}[-.\s]\d{4})", sub_text)
    if m:
        phone = extract_phone(m.group(1))
    deadline = None
    period_text = None
    m = re.search(r"사업기간\s*:\s*(.+?)\s*(?:문의|$)", sub_text)
    if m:
        period_text = collapse(m.group(1))
        ds = _dates_in(m.group(1), posted or TODAY)
        if ds:
            deadline = ds[-1][1]
    pid_m = re.search(r"/policy/(\d+)", detail_url)
    pid = pid_m.group(1) if pid_m else ""
    body = ""
    body_raw = ""
    link_href = ""
    try:
        rv = http_get(detail_url)
        sv = BeautifulSoup(rv.text, "html.parser")
        pc = sv.select_one(".policy-content")
        if pc:
            body_raw = pc.get_text("\n", strip=True)
            body_raw = re.sub(r"^사업개요\s*", "", body_raw)
            body = collapse(body_raw)
        # 상세 페이지의 정형 항목(사업기간·링크안내 등)
        for row in sv.select(".info-row"):
            lab = row.select_one(".info-label")
            con = row.select_one(".info-content")
            if not (lab and con):
                continue
            label = collapse(lab.get_text(" ", strip=True))
            if label == "사업기간" and not period_text:
                period_text = collapse(con.get_text(" ", strip=True)) or None
            if label == "링크안내":
                a = con.select_one("a[href]")
                link_href = (a.get("href") if a else "") or collapse(con.get_text(" ", strip=True))
        if not phone and sv.select_one("main"):
            phone = extract_phone(sv.select_one("main").get_text(" ", strip=True))
    except Exception:
        pass
    # 실제 주최·발행 기관 — 월랑(수집 경로)과 구분. 원문 문의처·신청방법의 부서명으로 판별
    issuer_info = extract_youth_issuer(body, link_href)
    return {
        "id": f"youth-{pid}",
        "type": "support",
        "title": title,
        "deadline_basis": "사업기간 종료" if deadline else None,
        "org": issuer_info["issuer"],
        "dept": issuer_info["issuer_dept"],
        "issuer": issuer_info["issuer"],
        "issuer_dept": issuer_info["issuer_dept"],
        "issuer_status": issuer_info["issuer_status"],
        "issuer_basis": issuer_info["issuer_basis"],
        "link_href": link_href,
        "period_text": period_text,
        "category": cat or "청년정책",
        "summary": summarize_lines(body_raw, ["지원대상", "지원내용", "신청방법", "사업규모", "문의처", "대상", "지원"], 4, 220)
                   or snippet(body, 140),
        "detail": snippet(body, 900),
        "location": "",
        "salary": "",
        "deadline": deadline.isoformat() if deadline else None,
        "posted": posted.isoformat() if posted else None,
        "phone": phone,
        "url": detail_url,
        "source_id": "jinan_youth",
        "source_name": "진안군 청년센터 월랑",
        "raw_status": "",
    }


def collect_youth():
    seen = {}
    for page in range(0, 12):
        url = f"{YOUTH_BASE}/program/policy?page={page}&keyword=&category="
        r = http_get(url)
        soup = BeautifulSoup(r.text, "html.parser")
        cards = soup.select(".policy-item")
        if not cards:
            break
        new = 0
        for it in cards:
            a = it.find("a", href=True)
            if not a:
                continue
            href = urljoin(YOUTH_BASE, a["href"])
            if href in seen:
                continue
            new += 1
            cat_el = it.select_one(".policy-category")
            title_el = it.select_one(".policy-title")
            sub_el = it.select_one(".policy-sub-info")
            seen[href] = (
                collapse(cat_el.get_text(" ", strip=True)) if cat_el else "",
                collapse(title_el.get_text(" ", strip=True)) if title_el else "",
                collapse(sub_el.get_text(" ", strip=True)) if sub_el else "",
            )
        if new == 0:
            break
    items = []
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(_youth_policy_item, cat, title, sub, href) for href, (cat, title, sub) in seen.items()]
        for f in cf.as_completed(futs):
            try:
                items.append(f.result())
            except Exception:
                traceback.print_exc()
    items.sort(key=lambda x: x["id"])
    return items, f"청년정책 {len(items)}건"


# --------------------------------------------------------------------------- #
# 5. 고용24 진안군 (region=52720)
# --------------------------------------------------------------------------- #
def _work24_from_api(api_key: str):
    """공식 오픈 API(채용정보 목록). 실패하면 예외를 던져 HTML 경로로 넘어간다."""
    import xml.etree.ElementTree as ET
    items = []
    start = 1
    display = 100
    total = None
    while True:
        u = ("https://www.work24.go.kr/cm/openApi/call/wk/callOpenApiSvcInfo210L01.do"
             f"?authKey={api_key}&callTp=L&returnType=XML&startPage={start}&display={display}&region={WORK24_REGION}")
        r = requests.get(u, headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        if total is None:
            t = root.findtext(".//total") or root.findtext("total")
            total = int(re.sub(r"\D", "", t or "0") or 0)
        wanted = root.findall(".//wanted") or root.findall("wantedList/wanted")
        if not wanted:
            break
        for w in wanted:
            def g(tag):
                return collapse(w.findtext(tag) or "")
            auth_no = g("wantedAuthNo")
            if not auth_no:
                continue
            close_raw = g("closeDt")
            deadline = parse_ymd(close_raw)
            reg = parse_ymd(g("regDt"))
            sal = " ".join(x for x in [g("salTpNm"), g("sal")] if x).strip()
            items.append({
                "id": f"work24-{auth_no}",
                "type": "job",
                "title": g("title"),
                "deadline_basis": "접수 마감일",
                "org": g("company"),
                "dept": g("indTpNm"),
                "category": "고용24",
                "summary": " · ".join(x for x in [sal, g("region"), g("holidayTpNm")] if x),
                "detail": "",
                "location": g("region") or g("basicAddr"),
                "salary": sal,
                "deadline": deadline.isoformat() if deadline else None,
                "posted": reg.isoformat() if reg else None,
                "phone": None,
                "url": g("wantedInfoUrl") or g("wantedMobileInfoUrl") or WORK24_SEARCH_URL,
                "source_id": "work24",
                "source_name": "고용24 (진안군)",
                "raw_status": "",
            })
        start += display
        if total and start > total:
            break
        if len(wanted) < display:
            break
    return items


def _work24_detail(auth_no: str) -> dict:
    u = (f"{WORK24_BASE}/wk/a/b/1500/empDetailAuthView.do?wantedAuthNo={auth_no}"
         "&infoTypeCd=VALIDATION&infoTypeGroup=tb_workinfoworknet")
    out = {"phone": None, "deadline": None, "apply": "", "body": "", "salary": "", "location": "", "title": ""}
    try:
        r = http_get(u)
        s = BeautifulSoup(r.text, "html.parser")
        el = s.select_one("strong.title")
        if el:
            out["title"] = collapse(el.get_text(" ", strip=True))
        t = s.get_text("\n", strip=True)
        t = re.sub(r"[ \t]+", " ", t)
        # 접수 마감일
        m = re.search(r"접수\s*마감일\s*\n?\s*([0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2})", t)
        if m:
            out["deadline"] = parse_ymd(m.group(1))
        # 채용 담당자 전화번호
        m = re.search(r"전화번호\s*\n\s*((?:0\d{1,2}[-.\s]?)\d{3,4}[-.\s]\d{4})", t)
        if m:
            out["phone"] = extract_phone(m.group(1))
        if not out["phone"]:
            m = re.search(r"인증기관\s*연락처\s*\n\s*((?:0\d{1,2}[-.\s]?)\d{3,4}[-.\s]\d{4})", t)
            if m:
                out["phone"] = extract_phone(m.group(1))
        # 접수 방법
        m = re.search(r"접수\s*방법\s*\n\s*([^\n]+)", t)
        if m:
            out["apply"] = collapse(m.group(1))
        # 직무내용 (모집요강)
        m = re.search(r"모집요강\s*\n\s*직무내용\s*\n(.*?)\n(?:더보기|접기|모집\s*인원)", t, re.S)
        if m:
            out["body"] = collapse(m.group(1))
        # 임금 조건
        m = re.search(r"임금\s*조건\s*\n\s*([^\n]+)", t)
        if m:
            out["salary"] = collapse(m.group(1))
        # 근무 예정지
        m = re.search(r"근무\s*예정지\s*\n\s*([^\n]+)", t)
        if m:
            out["location"] = collapse(m.group(1))
    except Exception:
        pass
    return out


def _work24_from_html():
    items = []
    for page in range(1, 9):
        u = f"{WORK24_BASE}/wk/a/b/1200/retriveDtlEmpSrchList.do?region={WORK24_REGION}&webIsOut=region&pageIndex={page}"
        r = http_get(u)
        soup = BeautifulSoup(r.text, "html.parser")
        table = soup.select_one("table.type_pd24")
        if not table:
            break
        rows = table.select("tbody tr")
        found = 0
        for tr in rows:
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 3:
                continue
            link = tds[0].find("a", href=True, attrs={"data-emp-detail": True}) or tds[0].find(
                "a", href=lambda h: h and "empDetailAuthView" in h)
            if not link:
                continue
            found += 1
            title = collapse(link.get_text(" ", strip=True))
            href = urljoin(WORK24_BASE, link["href"])
            auth_m = re.search(r"wantedAuthNo=([^&]+)", href)
            auth_no = auth_m.group(1) if auth_m else f"p{page}-{found}"
            cp = tds[0].select_one("a.cp_name")
            company = collapse(cp.get_text(" ", strip=True)) if cp else ""
            if not company:
                chk = tds[0].find("input", attrs={"type": "checkbox"})
                if chk and chk.get("value") and chk["value"].count("|") >= 3:
                    company = chk["value"].split("|")[2]
            info = collapse(tds[1].get_text(" ", strip=True))
            dt = collapse(tds[2].get_text(" ", strip=True))
            dm = re.search(r"마감일\s*:\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", dt)
            deadline = parse_ymd(dm.group(1)) if dm else None
            rm = re.search(r"등록일\s*:\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", dt)
            reg = parse_ymd(rm.group(1)) if rm else None
            # info: "월급 250 만원 ~ 350 만원 상여별도 120% 경력무관 학력무관 주5일 주 40시간 근로 09:00 ~ 18:00 전북... 진안군 백운면"
            loc_m = re.search(r"(전북특별자치도\s*진안군.*|전라북도\s*진안군.*|전북\s*진안군.*)$", info)
            location = collapse(loc_m.group(1)) if loc_m else ""
            sal_m = re.search(r"^(연봉|월급|일급|시급)\s*[0-9,.]+\s*[^\s]*(\s*~\s*[0-9,.]+\s*[^\s]*)?", info)
            salary = collapse(sal_m.group(0)) if sal_m else ""
            rest = info
            if loc_m:
                rest = rest.replace(loc_m.group(0), "").strip()
            if sal_m:
                rest = rest.replace(sal_m.group(0), "").strip()
            items.append({
                "id": f"work24-{auth_no}",
                "type": "job",
                "title": title,
                "deadline_basis": "접수 마감일",
                "org": company or "고용24",
                "dept": "",
                "category": "고용24",
                "summary": snippet(rest, 160),
                "detail": "",
                "location": location,
                "salary": salary,
                "deadline": deadline.isoformat() if deadline else None,
                "posted": reg.isoformat() if reg else None,
                "phone": None,
                "url": href,
                "source_id": "work24",
                "source_name": "고용24 (진안군)",
                "raw_status": "",
                "_auth": auth_no,
                "_info_rest": rest,
            })
        if found == 0:
            break
        if len(rows) < 10:
            break
    # 상세 페이지에서 전화번호·접수방법·직무내용 보강 (동시 4개)
    def enrich(it):
        d = _work24_detail(it["_auth"])
        if d["title"]:
            it["title"] = d["title"]
        if d["phone"]:
            it["phone"] = d["phone"]
        if d["deadline"] and not it["deadline"]:
            it["deadline"] = d["deadline"].isoformat()
        if d["salary"]:
            it["salary"] = d["salary"]
        if d["location"]:
            it["location"] = d["location"]
        body = d["body"]
        if body:
            it["detail"] = snippet(body, 900)
            summary = summarize_lines(body, ["기간", "접수", "근무", "업무", "직무", "자격", "인원", "문의"], 4, 220)
            if not summary and it["_info_rest"]:
                summary = snippet(it["_info_rest"], 160)
            it["summary"] = summary
        else:
            parts = [x for x in [it["salary"], it["location"], it["_info_rest"]] if x]
            if parts:
                it["summary"] = snippet(" · ".join(parts), 170)
        if d["apply"]:
            it["detail"] = snippet((it["detail"] + " · 접수방법: " + d["apply"]).strip(" ·"), 900)
        return it

    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        items = list(ex.map(enrich, items))
    for it in items:
        it.pop("_auth", None)
        it.pop("_info_rest", None)
    return items


def collect_work24():
    api_key = (os.environ.get("WORK24_API_KEY") or "").strip()
    if api_key:
        try:
            items = _work24_from_api(api_key)
            if items:
                return items, f"고용24 공식 오픈 API로 진안군 {len(items)}건 수집", "api"
            # 키는 있으나 0건이면 아래 공개 목록으로
        except Exception as e:
            print("[work24] open API 실패 → 공개 목록으로 전환:", e, file=sys.stderr)
    try:
        items = _work24_from_html()
        if items:
            note = "공개 목록 페이지에서 진안군 공고 수집"
            if api_key:
                note += " (오픈 API 응답이 없어 공개 목록 사용)"
            return items, f"{note} · {len(items)}건", "html"
    except Exception as e:
        print("[work24] 공개 목록 파싱 실패:", e, file=sys.stderr)
    return None, "", None


# --------------------------------------------------------------------------- #
# 6. 진안군청 고시공고 — 새올 이민원(eminwon.jinan.go.kr)
# --------------------------------------------------------------------------- #
# 공개 목록(OfrAction.do?method=selectListOfrNotAncmt)과 상세(selectOfrNotAncmt)를
# 브라우저와 같은 헤더로 읽는다. 공공기관 방화벽이 비브라우저 요청을 막는 경우가 있어
# 차단 문구가 오면 '0건'으로 속이지 않고 오류로 올린다.
EMINWON_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
    "Referer": EMINWON_BASE + "/",
}
EMINWON_PAGE_SIZE = 50
EMINWON_MAX_PAGES = 12          # 50건×12 = 600건 (최근 두 달 남짓)
EMINWON_WINDOW_DAYS = 60        # 등록일 기준 최근 60일만

# 구인·지원사업에 해당하는 제목만 (지원·공모·모집·채용·선정·장학·보조·협동조합·사회적경제·청년·교육 등)
GOSI_POSITIVE = re.compile(
    r"채용|구인|모집|공모|지원|보조|장학|협동조합|사회적\s*경제|사회연대경제|청년|"
    r"교육|강사|위촉|참여자|일자리|창업|인턴|실습|훈련|연수|"
    r"기간제|근로자|공무직|임기제|청원경찰|대체\s*인력|요원|코디네이터|관리인력|"
    r"사업시행\s*계획\s*공고|선발|선정\s*공고|선정\s*모집"
)
# 입찰·개찰·도로점용·분묘개장·공시송달·행정처분·고시(도시계획·개간 등)·입법예고·예산서 같은 노이즈
GOSI_NEGATIVE = re.compile(
    r"합격자|최종\s*합격|합격\s*발표|선발\s*결과|선정\s*결과|결과\s*(?:발표|공고)|심사\s*결과|심의\s*결과|채점\s*결과|발표|당첨|"
    r"입찰|개찰|용역|구매|견적|계약|적격업체|공급\s*업체|납품|시공|매각|"
    r"공시송달|행정처분|과태료|직권|등록말소|말소|폐업|영업신고|영업등록|처분|반송|무단전출|거주불명|최고\s*공고|"
    r"출국금지|체납|독촉|고지서|납부|압류|"
    r"도시계획|개간|지적재조사|지형도면|실시계획|관리계획|주택건설|사업계획\s*승인|지구단위|재건축|정비계획|개발행위|공람|"
    r"기초생활거점|농촌중심지|취약지역|"
    r"입법예고|행정예고|조례|규칙|규정|예고|의견\s*수렴|의견청취|"
    r"예산서|결산|추경|예산\s*편성|"
    r"이동\s*중지|방역|가축|조류인플루엔자|아프리카돼지열병|산불|벌채|폭염|한파|대설|태풍|점검|단속|"
    r"도로점용|분묘|점용|"
    r"문화유산|금연구역|CCTV|"
    r"수요\s*조사|상품권|기부|휴관|휴장|축제|송년|신년|크리스마스|"
    r"지역보건의료계획|정원배정|전결처리|부의안건|사실조사|건축위원회|심의|심사위원회"
)
GOSI_JOB = re.compile(r"채용|구인|기간제|공무직|임기제|청원경찰|근로자|대체\s*인력|요원|코디네이터|관리인력")


def _eminwon_get(url: str, timeout: int = TIMEOUT, attempts: int = 2) -> str:
    """새올 고시공고 페이지 — 브라우저에 가까운 헤더로 읽는다. 방화벽 차단은 오류로 올린다."""
    last = None
    for attempt in range(attempts):
        try:
            r = requests.get(url, headers=EMINWON_HEADERS, timeout=timeout)
            r.raise_for_status()
            txt = r.text
            if ("Web firewall security policies" in txt or "공공SCP 보안 솔루션" in txt
                    or "비정상적인 접근" in txt):
                raise RuntimeError("새올(eminwon) 접근 차단(WAF) — 이 실행 환경 IP가 방화벽에 막힘")
            return txt
        except requests.RequestException as e:
            last = e
            if attempt < attempts - 1:
                continue
    raise last  # type: ignore[misc]


def _eminwon_parse_list(html: str):
    """목록 표의 각 행: 번호·고시공고번호·제목·담당부서·등록일·게재기간 (+행 onclick의 관리번호)."""
    soup = BeautifulSoup(html, "html.parser")
    rows, seen = [], set()
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 7:
            continue
        mgt = ""
        for td in tds:
            m = re.search(r"searchDetail\('(\d+)'\)", td.get("onclick") or "")
            if m:
                mgt = m.group(1)
                break
        if not mgt or mgt in seen:
            continue
        seen.add(mgt)
        rows.append({
            "mgt": mgt,
            "gno": collapse(tds[1].get_text(" ", strip=True)),
            "title": collapse(tds[2].get_text(" ", strip=True)),
            "dept": collapse(tds[3].get_text(" ", strip=True)),
            "posted": collapse(tds[4].get_text(" ", strip=True)),
            "period": collapse(tds[5].get_text(" ", strip=True)),
        })
    return rows


def _eminwon_parse_detail(html: str):
    """상세 페이지: 머리표(고시공고구분·번호·등록일·제목·담당부서) + 본문."""
    sv = BeautifulSoup(html, "html.parser")
    info = {}
    for td in sv.find_all("td"):
        t = collapse(td.get_text(" ", strip=True))
        if t in ("고시공고구분", "고시공고번호", "등록일", "제목", "담당부서") and t not in info:
            nxt = td.find_next_sibling("td")
            if nxt:
                info[t] = collapse(nxt.get_text(" ", strip=True))
    body_raw = ""
    body_td = sv.find("td", attrs={"style": re.compile(r"word-break\s*:\s*break-all", re.I)})
    if body_td:
        body_raw = body_td.get_text("\n", strip=True)
    if not body_raw:
        cand = max(sv.find_all("td"), key=lambda x: len(x.get_text(" ", strip=True)), default=None)
        if cand:
            body_raw = cand.get_text("\n", strip=True)
    return info, body_raw


def _eminwon_issuer(gno: str, dept: str):
    """고시공고번호 앞머리(진안군 보건소·진안군 의회·진안군 ○○읍/면·진안군 농업기술센터)로 발행 기관을 가른다."""
    g = collapse(gno)
    m = re.match(r"^진안군\s+(보건소|의회|농업기술센터|[가-힣]{1,4}(?:읍|면))\s+(?:.*?\s+)?(?:고시|공고|입법예고|행정예고)", g)
    org = f"진안군 {m.group(1)}" if m else "진안군청"
    basis = f"진안군 고시공고 게시 담당부서: {dept}" if dept else "진안군 고시공고 게시 부서"
    return org, basis


def _collect_eminwon_direct():
    items = []
    cutoff = TODAY - timedelta(days=EMINWON_WINDOW_DAYS)
    candidates, seen_mgt = [], set()
    pages_read, scanned = 0, 0
    for page in range(1, EMINWON_MAX_PAGES + 1):
        # 첫 페이지는 짧은 타임아웃·1회로 시도: GitHub Actions 등 해외 IP에서 방화벽에 막히면 빨리 포기하고 색인 경로로
        if page == 1:
            html = _eminwon_get(EMINWON_LIST_PAGE_URL.format(size=EMINWON_PAGE_SIZE, page=page),
                                timeout=12, attempts=1)
        else:
            html = _eminwon_get(EMINWON_LIST_PAGE_URL.format(size=EMINWON_PAGE_SIZE, page=page))
        rows = _eminwon_parse_list(html)
        if not rows:
            break
        pages_read += 1
        oldest = None
        for r in rows:
            scanned += 1
            pd = parse_ymd(r["posted"])
            if pd and (oldest is None or pd < oldest):
                oldest = pd
            if pd and pd < cutoff:
                continue
            if r["mgt"] in seen_mgt:
                continue
            seen_mgt.add(r["mgt"])
            t = r["title"]
            if not GOSI_POSITIVE.search(t) or GOSI_NEGATIVE.search(t):
                continue
            candidates.append(r)
        if (oldest and oldest < cutoff) or len(rows) < EMINWON_PAGE_SIZE:
            break

    def build(r):
        url = EMINWON_DETAIL_URL.format(mgt=r["mgt"])
        info, body_raw = {}, ""
        try:
            info, body_raw = _eminwon_parse_detail(_eminwon_get(url))
        except Exception as e:
            print(f"[eminwon] 상세 실패 {r['mgt']}: {e}", file=sys.stderr)
        title = info.get("제목") or re.sub(r"\.\.\.$", "", r["title"]).strip()
        title = collapse(title)
        if not GOSI_POSITIVE.search(title) or GOSI_NEGATIVE.search(title):
            return None
        dept = info.get("담당부서") or r["dept"]
        gno = info.get("고시공고번호") or r["gno"]
        posted = parse_ymd(info.get("등록일") or "") or parse_ymd(r["posted"])
        pm = re.search(r"(\d{4}-\d{2}-\d{2})\s*~\s*(\d{4}-\d{2}-\d{2})", r["period"] or "")
        period_end = parse_ymd(pm.group(2)) if pm else None
        body = collapse(body_raw)
        deadline = extract_deadline(body_raw, posted)
        basis = "접수·모집기간" if deadline else None
        if deadline is None and period_end:
            deadline = period_end
            basis = "게재기간 종료"
        itype = "job" if GOSI_JOB.search(title) else "support"
        org, issuer_basis = _eminwon_issuer(gno, dept)
        return {
            "id": f"gov-gosi-{r['mgt']}",
            "type": itype,
            "title": title,
            "deadline_basis": basis,
            "org": org,
            "dept": dept,
            "issuer": org,
            "issuer_dept": dept,
            "issuer_status": "confirmed",
            "issuer_basis": issuer_basis,
            "category": "채용 공고" if itype == "job" else "공모·모집",
            "summary": summarize_lines(body_raw, ["사업명", "사업기간", "사업규모", "지원내용", "접수", "모집", "채용",
                                                   "인원", "근무", "문의", "대상", "기간"], 5, 260)
                       or snippet(body, 140),
            "detail": snippet(body, 900),
            "location": "",
            "salary": "",
            "deadline": deadline.isoformat() if deadline else None,
            "posted": posted.isoformat() if posted else None,
            "phone": extract_phone(body),
            "url": url,
            "source_id": "jinan_gov_gosi",
            "source_name": "진안군청 고시공고(새올)",
            "raw_status": "",
        }

    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        for it in ex.map(build, candidates):
            if it:
                items.append(it)
    items.sort(key=lambda x: int(x["id"].rsplit("-", 1)[1]))
    note = f"최근 {EMINWON_WINDOW_DAYS}일 {pages_read}페이지({scanned}건) 중 채용·공모·모집 {len(items)}건"
    return items, note


# --- 대안 경로: 공공친구(koreanews.kr) 공개 색인 ---------------------------------
# GitHub Actions(해외 IP)에서 eminwon.jinan.go.kr 은 TCP 연결부터 타임아웃된다(2026-12-28 확인).
# 공공친구는 지자체 고시공고(새올)를 공개 색인(sitemap.xml · /post/saeol_52720:{관리번호})으로
# 보여 주며, robots.txt 는 /list? · /news? 만 막고 sitemap 과 /post/ 는 허용한다.
# 여기서는 sitemap 과 게시물 페이지만 읽어 제목·신청기간·요약을 얻고, 원문 링크(eminwon)는 그대로 붙인다.
KOREANEWS_BASE = "https://koreanews.kr"
KOREANEWS_SITEMAP = f"{KOREANEWS_BASE}/sitemap.xml"
KOREANEWS_POST = f"{KOREANEWS_BASE}/post/saeol_52720:{{mgt}}"   # 52720 = 진안군 지역코드
KOREANEWS_HEADERS = {
    "User-Agent": EMINWON_HEADERS["User-Agent"],
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
}


def _koreanews_get(url: str) -> str:
    r = requests.get(url, headers=KOREANEWS_HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.text


def _koreanews_parse_post(html: str, mgt: str):
    soup = BeautifulSoup(html, "html.parser")
    ld = {}
    for sc in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            d = json.loads(sc.string or sc.get_text())
        except Exception:
            continue
        if isinstance(d, dict) and d.get("@type") == "GovernmentService":
            ld = d
            break
    if not ld:
        return None
    title = collapse(ld.get("name") or "")
    posted = parse_ymd((ld.get("datePublished") or "")[:10])
    valid_through = parse_ymd((ld.get("validThrough") or "")[:10])
    lead_el = soup.select_one("p.lead")
    lead = collapse(lead_el.get_text(" ", strip=True)) if lead_el else collapse(ld.get("description") or "")
    facts = {}
    dl = soup.select_one("dl.facts")
    if dl:
        for dt in dl.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            if dd is None:
                continue
            clone = BeautifulSoup(str(dd), "html.parser")
            for t in clone.select(".muted, a.maplink, .dbar, b"):
                t.decompose()
            lab = collapse(dt.get_text(" ", strip=True))
            val = collapse(clone.get_text(" ", strip=True))
            if lab and val and lab not in facts:
                facts[lab] = val
    same = (ld.get("sameAs") or "").strip()
    return {"mgt": mgt, "title": title, "posted": posted, "valid_through": valid_through,
            "lead": lead, "facts": facts, "same": same or EMINWON_DETAIL_URL.format(mgt=mgt)}


def _collect_eminwon_koreanews():
    sm = _koreanews_get(KOREANEWS_SITEMAP)
    mgts = sorted({int(x) for x in re.findall(r"/post/saeol_52720:(\d+)", sm)})
    if not mgts:
        raise RuntimeError("공공친구 sitemap에서 진안군(saeol_52720) 고시공고를 찾지 못함")
    cutoff = TODAY - timedelta(days=EMINWON_WINDOW_DAYS)

    def build(mgt):
        html = _koreanews_get(KOREANEWS_POST.format(mgt=mgt))
        p = _koreanews_parse_post(html, str(mgt))
        if not p:
            return None
        title = p["title"]
        if not title or not GOSI_POSITIVE.search(title) or GOSI_NEGATIVE.search(title):
            return None
        posted = p["posted"]
        if posted and posted < cutoff:
            return None
        facts = p["facts"]
        deadline, basis = None, None
        if p["valid_through"]:
            deadline, basis = p["valid_through"], "신청·접수기간"
        elif facts.get("신청"):
            ds = _dates_in(facts["신청"], posted or TODAY)
            if len(ds) >= 2:
                deadline, basis = ds[-1][1], "신청·접수기간"
        itype = "job" if GOSI_JOB.search(title) else "support"
        lead = p["lead"]
        parts = [lead] if lead else []
        for lab in ("대상", "지원", "사업 기간", "장소", "신청", "문의", "비용"):
            v = facts.get(lab)
            if v:
                parts.append(f"{lab}: {v}")
        detail = snippet(" · ".join(x for x in parts if x), 900)
        sparts = [lead] if lead else []
        for lab in ("대상", "지원", "신청"):
            if facts.get(lab):
                sparts.append(f"{lab}: {facts[lab]}")
        summary = snippet(" · ".join(x for x in sparts if x), 260) or snippet(detail, 140)
        sms = facts.get("문의") or ""
        phone = extract_phone(sms)
        if not phone:
            m = re.search(r"(?<!\d)(\d{3})-(\d{4})(?!\d)", sms)
            if m:
                phone = f"063-{m.group(1)}-{m.group(2)}"
        return {
            "id": f"gov-gosi-{mgt}",
            "type": itype,
            "title": title,
            "deadline_basis": basis,
            "org": "진안군청",
            "dept": "",
            "issuer": "진안군청",
            "issuer_dept": "",
            "issuer_status": "confirmed",
            "issuer_basis": "공공친구(koreanews.kr) 진안군 고시공고(새올) 공개 색인 · 원문 링크: eminwon.jinan.go.kr",
            "category": "채용 공고" if itype == "job" else "공모·모집",
            "summary": summary,
            "detail": detail,
            "location": (facts.get("장소") or "") if itype == "job" else "",
            "salary": "",
            "deadline": deadline.isoformat() if deadline else None,
            "posted": posted.isoformat() if posted else None,
            "phone": phone,
            "url": p["same"],
            "source_id": "jinan_gov_gosi",
            "source_name": "진안군청 고시공고(새올)",
            "source_via": "진안군청 고시공고(새올) · 공공친구(koreanews.kr) 색인 경유",
            "summary_source": "공공친구(koreanews.kr) 요약 — 원문과 다를 수 있음",
            "index_url": KOREANEWS_POST.format(mgt=mgt),
            "raw_status": "",
        }

    items = []
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(build, m) for m in mgts]
        for f in cf.as_completed(futs):
            try:
                it = f.result()
            except Exception:
                traceback.print_exc()
                it = None
            if it:
                items.append(it)
    items.sort(key=lambda x: int(x["id"].rsplit("-", 1)[1]))
    if not items:
        raise RuntimeError("공공친구 색인에서도 채용·공모·모집 공고를 찾지 못함")
    note = f"새올 직접 접속 불가 → 공공친구(koreanews.kr) 색인 {len(mgts)}건 중 {len(items)}건"
    return items, note, "koreanews"


def collect_eminwon():
    """새올 고시공고: 직접 접속을 먼저 시도하고, 막히면(해외 IP 타임아웃·WAF) 공공친구 공개 색인으로."""
    try:
        items, note = _collect_eminwon_direct()
        if items:
            return items, note, "eminwon"
        raise RuntimeError("새올 목록에서 관련 공고 0건")
    except Exception as e:
        print(f"[eminwon] 새올 직접 접속 실패 → 공공친구(koreanews.kr) 색인으로 전환: {e}", file=sys.stderr)
    return _collect_eminwon_koreanews()


# --------------------------------------------------------------------------- #
# 합치기 · 중복 제거 · 저장
# --------------------------------------------------------------------------- #
def dedupe(items):
    """같은 공고가 여러 기관에 올라온 경우 우선순위 기관만 남긴다."""
    prio = {"jinan_gov_jobs": 0, "jinan_gov_notice": 1, "jinan_gov_gosi": 2, "work24": 3,
            "jinan_center": 4, "jinan_youth": 5}
    ordered = sorted(items, key=lambda x: prio.get(x["source_id"], 9))
    kept = []
    for it in ordered:
        dup = False
        for k in kept:
            if k["type"] != it["type"]:
                continue
            same_src = k["source_id"] == it["source_id"]
            if same_src and it["source_id"] != "jinan_gov_gosi":
                continue
            nt, nk = norm_title(it["title"]), norm_title(k["title"])
            if not nt or not nk:
                continue
            r = difflib.SequenceMatcher(None, nt, nk).ratio()
            if same_src:
                # 고시공고 안에서는 재게시(수정)처럼 거의 같은 제목만 합친다 (다른 직종·다른 공고는 유지)
                if r >= 0.95:
                    dup = True
                    break
                continue
            # 완전히 같은 제목이거나, 길이 차이가 크지 않으면서 닮았으면 같은 공고
            if r >= 0.82 or (r >= 0.7 and (nt in nk or nk in nt)) or (
                    r >= 0.72 and it.get("deadline") and it.get("deadline") == k.get("deadline")):
                # 같은 기관이거나 같은 마감일/제목일 때만 (다른 회사 동일 제목 방지)
                dup = True
                break
        if not dup:
            kept.append(it)
    return kept


def finalize(items):
    out = []
    for it in items:
        # 수집 경로(수집처)와 실제 주최·발행 기관을 구분해 둔다
        via, via_kind = SOURCE_VIA.get(it.get("source_id"), ("", "direct"))
        it["source_via"] = it.get("source_via") or via
        it["source_via_kind"] = it.get("source_via_kind") or via_kind
        it["issuer"] = it.get("issuer", it.get("org") or "")
        it["issuer_dept"] = it.get("issuer_dept", it.get("dept") or "")
        if "issuer_status" not in it:
            it["issuer_status"] = "confirmed" if it["issuer"] else "unknown"
        if not it.get("issuer_basis"):
            it["issuer_basis"] = ISSUER_BASIS_BY_SOURCE.get(it.get("source_id"), "")

        d = it.get("deadline")
        dt = parse_ymd(d) if d else None
        posted = parse_ymd(it.get("posted")) if it.get("posted") else None
        always_ev = detect_always_evidence(it)
        budget_ev = detect_budget_evidence(it)
        period_note = it.get("period_note") or (f"사업기간 {it['period_text']}" if it.get("period_text") else None)

        if always_ev:
            # 원문에 신청기간 '연중·상시·수시'가 명시 — 사업기간 종료일은 마감일이 아니다
            schedule, state = "always", "always"
            it["dday"] = None
            it["needs_check"] = True
            it["schedule_evidence"] = always_ev
            it["period_note"] = period_note
            it["deadline"] = None
            it["deadline_basis"] = None
        elif dt:
            schedule = "date"
            state = "open" if dt >= TODAY else "closed"
            it["dday"] = (dt - TODAY).days
            it["needs_check"] = False
            it.setdefault("deadline_basis", "마감일")
            it["deadline"] = dt.isoformat()
        elif budget_ev:
            # 원문에 '예산 소진 시 마감'만 명시 — 날짜 마감 없음
            schedule, state = "budget", "budget"
            it["dday"] = None
            it["needs_check"] = True
            it["schedule_evidence"] = budget_ev
            it["deadline"] = None
            it["deadline_basis"] = None
        else:
            schedule, state = "unknown", "unknown"
            it["dday"] = None
            it["needs_check"] = True
            it["deadline"] = None
            it.setdefault("deadline_basis", None)
        it["state"] = state
        it["schedule"] = schedule
        it["always"] = schedule == "always"
        it["posted"] = posted.isoformat() if posted else None
        out.append(it)
    # 정렬: 1) 날짜 마감 진행 중(D-day 오름차순) 2) 예산 소진 시 3) 상시 모집 4) 일정 확인 필요 5) 마감(최근 마감순)
    def key(it):
        posted_ord = parse_ymd(it["posted"]).toordinal() if it.get("posted") else 0
        st = it["state"]
        if st == "open":
            return (0, it["dday"], 0, it["title"])
        if st == "budget":
            return (1, 0, -posted_ord, it["title"])
        if st == "always":
            return (2, 0, -posted_ord, it["title"])
        if st == "unknown":
            return (3, 0, -posted_ord, it["title"])
        return (4, -(it["dday"] or 0), 0, it["title"])
    out.sort(key=key)
    return out


def main():
    items = []
    sources = []
    total_failed = 0

    def src_meta(sid):
        return next(s for s in SOURCE_META if s["id"] == sid)

    # 1. 군청 채용공고
    try:
        its, note = collect_gov_jobs()
        items.extend(its)
        sources.append({**src_meta("jinan_gov_jobs"), "status": "ok", "count": len(its),
                        "message": note, "error": None})
    except Exception as e:
        total_failed += 1
        sources.append({**src_meta("jinan_gov_jobs"), "status": "error", "count": 0,
                        "message": "접속/파싱 오류", "error": str(e)[:200]})
        traceback.print_exc()

    # 2. 군청 공지사항
    try:
        its, note = collect_gov_notice([it for it in items if it["source_id"] == "jinan_gov_jobs"])
        items.extend(its)
        sources.append({**src_meta("jinan_gov_notice"), "status": "ok", "count": len(its),
                        "message": note, "error": None})
    except Exception as e:
        total_failed += 1
        sources.append({**src_meta("jinan_gov_notice"), "status": "error", "count": 0,
                        "message": "접속/파싱 오류", "error": str(e)[:200]})
        traceback.print_exc()

    # 2-2. 군청 고시공고(새올)
    try:
        its, note, method = collect_eminwon()
        items.extend(its)
        sources.append({**src_meta("jinan_gov_gosi"), "status": "ok", "count": len(its),
                        "message": note, "error": None, "method": method})
    except Exception as e:
        total_failed += 1
        sources.append({**src_meta("jinan_gov_gosi"), "status": "error", "count": 0,
                        "message": "접속/파싱 오류", "error": str(e)[:200]})
        traceback.print_exc()

    # 3. 자원봉사센터
    try:
        its, note = collect_center()
        items.extend(its)
        sources.append({**src_meta("jinan_center"), "status": "ok", "count": len(its),
                        "message": note, "error": None})
    except Exception as e:
        total_failed += 1
        sources.append({**src_meta("jinan_center"), "status": "error", "count": 0,
                        "message": "접속/파싱 오류", "error": str(e)[:200]})
        traceback.print_exc()

    # 4. 청년센터 월랑
    try:
        its, note = collect_youth()
        items.extend(its)
        sources.append({**src_meta("jinan_youth"), "status": "ok", "count": len(its),
                        "message": note, "error": None})
    except Exception as e:
        total_failed += 1
        sources.append({**src_meta("jinan_youth"), "status": "error", "count": 0,
                        "message": "접속/파싱 오류", "error": str(e)[:200]})
        traceback.print_exc()

    # 5. 고용24
    try:
        its, note, method = collect_work24()
        if its:
            items.extend(its)
            s = {**src_meta("work24"), "status": "ok", "count": len(its), "message": note,
                 "error": None, "method": method}
            sources.append(s)
        else:
            sources.append({
                **src_meta("work24"),
                "status": "api_key_needed",
                "count": 0,
                "message": "고용24 무료 오픈 API 키 연결 대기 — 아래 바로가기에서 진안군 전체 공고 확인 가능",
                "error": None,
            })
    except Exception as e:
        sources.append({**src_meta("work24"), "status": "api_key_needed", "count": 0,
                        "message": "고용24 무료 오픈 API 키 연결 대기 — 아래 바로가기에서 진안군 전체 공고 확인 가능",
                        "error": str(e)[:200]})
        traceback.print_exc()

    items = dedupe(items)
    items = finalize(items)

    # 기관별 실제 반영 건수로 갱신
    for s in sources:
        if s["status"] == "ok":
            mine = [it for it in items if it["source_id"] == s["id"]]
            s["count"] = len(mine)
            s["active"] = sum(1 for it in mine if it["state"] != "closed")
            s["closed"] = sum(1 for it in mine if it["state"] == "closed")
            s["always"] = sum(1 for it in mine if it["state"] == "always")
            s["budget"] = sum(1 for it in mine if it["state"] == "budget")
            s["unknown"] = sum(1 for it in mine if it["state"] == "unknown")
            if s["active"]:
                extra = []
                if s.get("always"):
                    extra.append(f"상시·연중 {s['always']}건")
                if s.get("budget"):
                    extra.append(f"예산 소진 시 {s['budget']}건")
                if s.get("unknown"):
                    extra.append(f"일정 확인 {s['unknown']}건")
                if s["closed"]:
                    extra.append(f"마감 {s['closed']}건")
                s["message"] = f"진행 중 {s['active']}건" + (" · " + " · ".join(extra) if extra else "")
            else:
                s["message"] = f"수집 {s['count']}건 (지금 진행 중인 공고 없음)" + (
                    f" · 마감 {s['closed']}건" if s["closed"] else "")
        s["checked_at"] = NOW.strftime("%Y-%m-%d %H:%M")

    stamp = NOW.strftime("%Y-%m-%d %H:%M")
    sched_counts = {
        "open": sum(1 for it in items if it["state"] == "open"),
        "closed": sum(1 for it in items if it["state"] == "closed"),
        "always": sum(1 for it in items if it["state"] == "always"),
        "budget": sum(1 for it in items if it["state"] == "budget"),
        "unknown": sum(1 for it in items if it["state"] == "unknown"),
    }
    payload = {
        "generated_at": NOW.isoformat(timespec="seconds"),
        "generated_label": stamp + " KST",
        "today": TODAY.isoformat(),
        "total": len(items),
        "active": sum(1 for it in items if it["state"] != "closed"),
        "jobs_active": sum(1 for it in items if it["state"] != "closed" and it["type"] == "job"),
        "support_active": sum(1 for it in items if it["state"] != "closed" and it["type"] == "support"),
        "schedule_counts": sched_counts,
        "work24_search_url": WORK24_SEARCH_URL,
        "items": items,
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ITEMS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    src_payload = {
        "generated_at": NOW.isoformat(timespec="seconds"),
        "generated_label": stamp + " KST",
        "work24_search_url": WORK24_SEARCH_URL,
        "sources": sources,
        "total": len(items),
        "ok_count": sum(1 for s in sources if s["status"] == "ok"),
        "error_count": sum(1 for s in sources if s["status"] == "error"),
    }
    SOURCES_PATH.write_text(json.dumps(src_payload, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"[jinan-apply] {stamp} KST · 총 {len(items)}건 (진행 중 {payload['active']})")
    for s in sources:
        mark = {"ok": "OK ", "error": "ERR", "api_key_needed": "KEY"}.get(s["status"], "?")
        print(f"  {mark} {s['name']}: {s['count']}건 — {s['message']}")

    if len(items) == 0 or total_failed >= 4:
        print("[jinan-apply] 수집 실패: 0건이거나 대부분 기관 오류 → exit 1", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
