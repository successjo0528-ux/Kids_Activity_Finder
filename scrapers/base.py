import logging
import re
import time
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, date
from typing import List, Optional, Tuple
from urllib.parse import urlparse
import requests
import urllib3
from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_today

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("Scraper")

# 제목에 명시적으로 마감/종료/보도성 완료가 포함된 경우 차단 ("마감임박", "마감 시" 제외)
_CLOSED_TITLE_RE = re.compile(
    r'(\[\s*마감\s*\]|\(\s*마감\s*\)|'
    r'(?:접수|모집|신청|선착순|예약)\s*(?:마감|종료|완료)|'
    r'마감되었습니다|행사\s*종료|모집\s*완료|'
    r'성료|대상\s*수상|수상자\s*발표|당선작\s*발표)'
)
_CLOSED_BODY_RE = re.compile(
    r'(?:접수|모집|신청|예약)\s*(?:이|가)?\s*(?:조기\s*)?(?:마감되었습니다|종료되었습니다|완료되었습니다)|'
    r'선착순\s*마감(?:되었습니다)?|'
    r'정원\s*마감(?:되었습니다)?'
)

_NOISE_LINK_DOMAINS = (
    "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com", "youtu.be",
    "pf.kakao.com", "story.kakao.com", "band.us", "linkedin.com", "pinterest.com",
    "play.google.com", "apps.apple.com", "view.officeapps.live.com",
    "share.naver.com", "blog.naver.com/share", "google.com/maps",
)

_APPLY_LABEL_KWS = (
    "온라인 접수", "수강신청", "신청하기", "접수처", "접수하기",
    "신청 바로가기", "예매하기", "사전등록", "참가신청", "지원하기",
)
_APPLY_URL_KWS = (
    "sugang.", "yeyak.", "forms.gle", "docs.google.com/forms",
    "naver.me", "/apply", "conguid.com",
)
_HOMEPAGE_LABEL_KWS = (
    "홈페이지", "공식 사이트", "공식사이트", "관련사이트", "홈페이지 바로가기", "바로가기",
)
_HOMEPAGE_EXCLUDE_KWS = (
    "진로지원센터", "링크드인", "타기관 추천도서", "view.officeapps",
)


class BaseScraper(ABC):
    """모든 채널 스크래퍼의 기본 추상 클래스"""

    def __init__(self, name: str, source_key: str):
        self.name = name
        self.source_key = source_key
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": "https://www.google.com/",
        }
        self.timeout = 8
        self.session = requests.Session()
        self.session.headers.update(self.headers)

    @abstractmethod
    def scrape(self) -> List[ActivityItem]:
        """웹사이트 또는 API에서 데이터를 수집하여 ActivityItem 목록으로 반환"""
        pass

    @staticmethod
    def decode_response(res: requests.Response) -> str:
        """HTTP 응답 바이트를 스마트하게 디코딩 (UTF-8 우선 -> EUC-KR/CP949)"""
        content = res.content
        if not content:
            return ""

        content_type = res.headers.get("content-type", "").lower()
        declared_enc = None
        if "charset=" in content_type:
            declared_enc = content_type.split("charset=")[-1].split(";")[0].strip().strip('"\'')
            if declared_enc in ["iso-8859-1", "latin1"]:
                declared_enc = None

        encodings_to_try = []
        if declared_enc:
            encodings_to_try.append(declared_enc)
        encodings_to_try.extend(["utf-8", "utf-8-sig", "euc-kr", "cp949"])
        if res.apparent_encoding and res.apparent_encoding.lower() not in ["windows-1254", "iso-8859-1", "latin1"]:
            encodings_to_try.append(res.apparent_encoding)

        for enc in encodings_to_try:
            try:
                text = content.decode(enc)
                if "\ufffd" not in text:
                    return text
            except (UnicodeDecodeError, LookupError):
                continue

        try:
            return content.decode("utf-8", errors="replace")
        except Exception:
            return res.text

    def fetch_url(self, url: str, params: dict = None, verify: bool = True, timeout: Optional[int] = None) -> str:
        """안전한 HTTP GET 요청 헬퍼 (Session 재사용 + SSL 검증 기본 활성 + SSLError 시 1회 폴백)"""
        req_timeout = timeout or self.timeout
        try:
            time.sleep(0.2)
            try:
                res = self.session.get(url, params=params, timeout=req_timeout, verify=verify)
            except requests.exceptions.SSLError as ssl_err:
                if not verify:
                    raise
                logger.warning(f"[{self.name}] SSL 검증 경고로 verify=False 폴백 재시도 ({url}): {ssl_err}")
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
                res = self.session.get(url, params=params, timeout=req_timeout, verify=False)

            if res.status_code == 200:
                return self.decode_response(res)
            elif res.status_code == 403:
                m_headers = {
                    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1",
                    "Accept-Language": "ko-KR,ko;q=0.9",
                }
                time.sleep(0.4)
                m_res = self.session.get(url, headers=m_headers, params=params, timeout=req_timeout, verify=False)
                if m_res.status_code == 200:
                    return self.decode_response(m_res)

            logger.warning(f"[{self.name}] 요청 상태코드 ({res.status_code}): {url}")
            return ""
        except Exception as e:
            logger.warning(f"[{self.name}] 연결 경고 ({url}): {e}")
            return ""

    @staticmethod
    def fix_mojibake(text: str) -> str:
        """깨진 한글(UTF-8 -> Latin1 모지바케) 감지 및 원본 한글로 복구"""
        if not text:
            return ""
        if any(c in text for c in ["ì", "ë", "í", "ê", "â", "ã", "å"]):
            try:
                recovered = text.encode("latin1").decode("utf-8")
                if re.search(r'[가-힣]', recovered):
                    return recovered.strip()
            except Exception:
                pass
        return text.replace("\ufffd", "").strip()

    @staticmethod
    def is_closed_announcement(title: str, body: str = "") -> bool:
        """공지 제목이나 본문에 명시적 마감/종료/수상 발표 문구가 있는지 검사"""
        if title and _CLOSED_TITLE_RE.search(title):
            return True
        if body and _CLOSED_BODY_RE.search(body):
            return True
        return False

    @staticmethod
    def parse_korean_date(raw: str, ref_date: Optional[date] = None) -> str:
        """한글·특수기호 혼합 날짜 문자열을 YYYY-MM-DD로 정규화 (연도 생략 시 연말/연초 자동 보정)"""
        if not raw:
            return ""
        base_dt = ref_date or kst_today()
        nums = re.findall(r'\d+', raw)
        if not nums:
            return ""

        if len(nums) >= 3 and len(nums[0]) == 4:
            year, month, day = int(nums[0]), int(nums[1]), int(nums[2])
        elif len(nums) >= 3 and len(nums[0]) == 2 and int(nums[0]) >= 20:
            # 예: 26.12.20 / 27.1.5
            year, month, day = 2000 + int(nums[0]), int(nums[1]), int(nums[2])
        elif len(nums) >= 2:
            month, day = int(nums[0]), int(nums[1])
            year = base_dt.year
            if base_dt.month >= 11 and month <= 2:
                year += 1
            elif base_dt.month <= 2 and month >= 11:
                year -= 1
        else:
            return ""

        try:
            return datetime(year, month, day).strftime("%Y-%m-%d")
        except ValueError:
            return ""

    @staticmethod
    def normalize_http_url(raw: str) -> str:
        """외부 공식 링크 URL을 정제하고 SNS/공유/노이즈 도메인을 제외"""
        s = (raw or "").strip().strip("'\"")
        s = re.sub(r"[),;\]>]+$", "", s).strip()
        if not re.match(r"^https?://", s, re.IGNORECASE):
            return ""
        low = s.lower()
        if any(nd in low for nd in _NOISE_LINK_DOMAINS):
            return ""
        return s

    @classmethod
    def extract_external_links_from_soup(cls, soup, source_url: str, scope=None) -> Tuple[str, str]:
        """상세 페이지 HTML에서 공식 홈페이지(homepage_url)와 신청 페이지(apply_url) 추출"""
        if soup is None:
            return "", ""

        source_host = urlparse(source_url).netloc.lower().lstrip("www.")
        root = scope or soup

        def _is_same_aggregator(url: str) -> bool:
            host = urlparse(url).netloc.lower().lstrip("www.")
            if not host or not source_host:
                return False
            return host == source_host

        def _iter_containers():
            if scope is not None:
                return [scope]
            body = soup.find("body") or soup
            filtered = []
            for el in body.find_all(["main", "article", "section", "div", "table"], recursive=False):
                if el.name in ("header", "nav", "footer"):
                    continue
                filtered.append(el)
            return filtered or [body]

        apply_url = ""
        homepage_url = ""

        # header/nav/footer 내부 링크는 제외하고 본문 영역 우선 탐색
        def _in_chrome(tag) -> bool:
            if scope is not None:
                return False
            return tag.find_parent(["header", "nav", "footer"]) is not None

        candidates = []
        for container in _iter_containers():
            for a in container.select("a[href]"):
                if _in_chrome(a):
                    continue
                href = cls.normalize_http_url(a.get("href", ""))
                if not href or _is_same_aggregator(href):
                    continue
                a_text = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
                parent = a.find_parent(["tr", "li", "dl", "p", "div"])
                ctx_text = ""
                if parent is not None:
                    p_txt = re.sub(r"\s+", " ", parent.get_text(" ", strip=True))
                    if len(p_txt) < 220:
                        ctx_text = p_txt
                candidates.append((href, a_text, ctx_text))

        # 1. apply_url 우선 탐색
        for href, a_text, ctx_text in candidates:
            combo_txt = f"{a_text} {ctx_text}"
            if any(ex in combo_txt or ex in href.lower() for ex in _HOMEPAGE_EXCLUDE_KWS):
                continue
            if any(kw in combo_txt for kw in _APPLY_LABEL_KWS) or any(kw in href.lower() for kw in _APPLY_URL_KWS):
                apply_url = href
                break

        # 2. homepage_url 탐색
        for href, a_text, ctx_text in candidates:
            combo_txt = f"{a_text} {ctx_text}"
            if any(ex in combo_txt or ex in href.lower() for ex in _HOMEPAGE_EXCLUDE_KWS):
                continue
            if any(kw in combo_txt for kw in _HOMEPAGE_LABEL_KWS) or a_text.startswith("http"):
                if href != apply_url:
                    homepage_url = href
                    break

        # 3. scope가 지정된 본문에서 앵커가 전혀 없으면 텍스트 내 URL 보조 추출
        if scope is not None and not apply_url and not homepage_url:
            raw_txt = scope.get_text(" ", strip=True)
            for m in re.findall(r"https?://[^\s<>\"'()]+", raw_txt):
                cand = cls.normalize_http_url(m)
                if cand and not _is_same_aggregator(cand):
                    if any(kw in cand.lower() for kw in _APPLY_URL_KWS):
                        apply_url = cand
                    else:
                        homepage_url = cand
                    break

        return homepage_url, apply_url

    def enrich_items_links(
        self,
        items: List[ActivityItem],
        max_workers: int = 8,
        timeout: int = 5,
        content_selector: Optional[str] = None,
        encoding: Optional[str] = None,
    ) -> None:
        """실시간 수집 항목들의 상세 페이지를 병렬 조회해 homepage_url / apply_url 보강"""
        targets = [
            it for it in items
            if (not it.is_ongoing) and (not it.homepage_url and not it.apply_url) and it.url.startswith("http")
        ]
        if not targets:
            return

        def _fetch_and_extract(it: ActivityItem) -> Tuple[ActivityItem, str, str]:
            try:
                try:
                    res = requests.get(it.url, headers=self.headers, timeout=timeout)
                except requests.exceptions.SSLError:
                    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
                    res = requests.get(it.url, headers=self.headers, timeout=timeout, verify=False)
                if res.status_code != 200:
                    return it, "", ""
                if encoding:
                    html_txt = res.content.decode(encoding, errors="replace")
                else:
                    html_txt = self.decode_response(res)
                soup = BeautifulSoup(html_txt, "html.parser")
                scope = soup.select_one(content_selector) if content_selector else None
                hp, ap = self.extract_external_links_from_soup(soup, it.url, scope=scope)
                return it, hp, ap
            except Exception:
                return it, "", ""

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(_fetch_and_extract, it) for it in targets]
            for fut in as_completed(futures):
                try:
                    it, hp, ap = fut.result()
                    if hp and not it.homepage_url:
                        it.homepage_url = hp
                    if ap and not it.apply_url:
                        it.apply_url = ap
                except Exception:
                    pass
