import re
from datetime import datetime, date
from typing import List, Dict, Any, Optional, Tuple
from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_today
from .base import BaseScraper, logger

_SNLIB_PORTALS = [
    {"code": "uj", "name": "운중도서관", "region": "경기도 성남시 분당구 운중동", "address": "경기도 성남시 분당구 운중로 134"},
    {"code": "bd", "name": "분당도서관", "region": "경기도 성남시 분당구 야탑동", "address": "경기도 성남시 분당구 성남대로 808"},
    {"code": "pg", "name": "판교도서관", "region": "경기도 성남시 분당구 판교동", "address": "경기도 성남시 분당구 판교로 546"},
    {"code": "wr", "name": "위례도서관", "region": "경기도 성남시 수정구 창곡동", "address": "경기도 성남시 수정구 위례순환로 17"},
    {"code": "sh", "name": "서현도서관", "region": "경기도 성남시 분당구 서현동", "address": "경기도 성남시 분당구 안골로 11번길 4"},
    {"code": "ct", "name": "중앙도서관", "region": "경기도 성남시 분당구 야탑동", "address": "경기도 성남시 분당구 돌마로 172"},
]

_ADMIN_EXCLUDE_KWS = [
    "채용", "근로자", "합격자", "자료정리원", "무료배부", "연속간행물", "과월호",
    "개인정보", "파기", "일시 중단", "무선인터넷", "희망도서", "상호대차", "휴관",
    "성인독서", "젠지세대", "독서동아리 리더", "자원봉사", "강사 모집", "강사모집",
    "시 읽는 아침", "중장년", "어르신", "시니어", "인문학", "저자특강", "작가와의 만남",
    "오디오룸", "선곡표", "운영안내", "인증기준", "책두레", "도서택배", "책선물 사업",
    "미운영 안내", "올해의 책", "바로대출제", "전화 중단", "전화중단",
]

_KIDS_OVERRIDE_KWS = [
    "어린이", "유아", "초등", "키즈", "가족", "청소년", "우주체험", "겨울방학", "여름방학",
    "아이누리", "중원어린이", "판교어린이", "어린이영어", "독서교실",
]

_KIDS_INCLUDE_KWS = [
    "어린이", "키즈", "유아", "초등", "가족", "캠핑", "북크닉", "생태", "로봇", "천문",
    "우주체험", "방학", "인형극", "마술", "뮤지컬", "보드게임", "코딩", "메이커", "그림책",
    "동화", "그림대회", "독서교실", "체험", "청소년", "크리스마스", "주말강좌", "영어",
]

_DATE_CHUNK_RE = re.compile(
    r'(\d{4}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2}|\d{1,2}\s*[.\-/월]\s*\d{1,2})'
)
_APPLY_LINE_RE = re.compile(
    r'(?:접\s*수|신\s*청|모\s*집)\s*(?:일\s*시|기\s*간|일\s*자|방\s*법)?\s*[:：]\s*\n?\s*([^\n\r]+)'
)
_EVENT_LINE_RE = re.compile(
    r'(?:운\s*영|행\s*사|교\s*육|수\s*업|일\s*시|기\s*간)\s*(?:일\s*시|기\s*간|일\s*자)?\s*[:：]\s*\n?\s*([^\n\r]+)'
)


class SeongnamLibraryScraper(BaseScraper):
    """
    공공도서관 문화체험 실시간 크롤러 (성남시립 6개 포털 + 포항시립도서관 + 인천 연수구립도서관):
    - 공지 본문 다중줄/공백 포함 날짜 정밀 파싱 및 연도 넘김(12월->1월) 자동 처리
    - 조기 마감/완료/과거 월 공지 및 성인·행정 공지 배제
    - 날짜 미파싱 시 가짜 +20일 생성 완전 금지
    """

    def __init__(self):
        super().__init__(
            name="공공도서관 문화체험 (성남시립·포항시립·인천 연수구립)",
            source_key="seongnam_lib"
        )

    @staticmethod
    def _is_relevant_kids_notice(title: str) -> bool:
        if any(k in title for k in _ADMIN_EXCLUDE_KWS):
            if not any(ok in title for ok in _KIDS_OVERRIDE_KWS):
                return False
        if "전화 중단" in title or "전화중단" in title:
            return False
        return any(k in title for k in _KIDS_INCLUDE_KWS)

    @staticmethod
    def _has_past_month_in_title(title: str, today: date) -> bool:
        next_year = str(today.year + 1)
        if next_year in title:
            return False

        # 제목에 명시적 월·일(예: 12월 19일)이 모두 오늘보다 과거인지 검사 (12월 기준 1~2월은 내년으로 보정)
        day_matches = re.findall(r'(\d{1,2})\s*월\s*(\d{1,2})\s*일', title)
        if day_matches:
            parsed_days = []
            for m_str, d_str in day_matches:
                m_val, d_val = int(m_str), int(d_str)
                y_val = today.year + 1 if (today.month >= 11 and m_val <= 2) else today.year
                try:
                    parsed_days.append(date(y_val, m_val, d_val))
                except ValueError:
                    continue
            if parsed_days and all(dt < today for dt in parsed_days):
                return True

        months = [int(m) for m in re.findall(r'(\d{1,2})\s*월', title) if 1 <= int(m) <= 12]
        if not months:
            return False
        if today.month >= 11 and any(m <= 2 for m in months):
            return False
        return all(m < today.month for m in months)

    def _extract_dates_from_text(self, content_text: str, ref_date: date) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "apply_start": "",
            "apply_end": "",
            "event_start": "",
            "event_end": "",
            "target_age": "",
            "place_name": "",
        }
        norm_text = content_text.replace("\xa0", " ")

        for m in _APPLY_LINE_RE.finditer(norm_text):
            line = m.group(1)
            chunks = _DATE_CHUNK_RE.findall(line)
            if chunks:
                d1 = self.parse_korean_date(chunks[0], ref_date=ref_date)
                d2 = self.parse_korean_date(chunks[1], ref_date=ref_date) if len(chunks) >= 2 else ""
                if d1:
                    result["apply_start"] = d1
                    if d2:
                        result["apply_end"] = d2
                    break

        event_dates: List[str] = []
        for m in _EVENT_LINE_RE.finditer(norm_text):
            line = m.group(1)
            for c in _DATE_CHUNK_RE.findall(line):
                d = self.parse_korean_date(c, ref_date=ref_date)
                if d:
                    event_dates.append(d)

        if event_dates:
            event_dates_sorted = sorted(set(event_dates))
            result["event_start"] = event_dates_sorted[0]
            result["event_end"] = event_dates_sorted[-1]

        target_m = re.search(r'(?:대\s*상|참여대상|모집대상)\s*[:：]?\s*([^\n\r]+)', norm_text)
        if target_m:
            result["target_age"] = target_m.group(1).strip()[:45]

        place_m = re.search(r'(?:장\s*소|위\s*치|운영장소)\s*[:：]?\s*([^\n\r]+)', norm_text)
        if place_m:
            result["place_name"] = place_m.group(1).strip()[:45]

        return result

    def parse_detail_page(self, detail_url: str, base_origin: str, write_date: str = "") -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "apply_start": "",
            "apply_end": "",
            "event_start": "",
            "event_end": "",
            "target_age": "",
            "place_name": "",
            "homepage_url": "",
            "apply_url": "",
            "image_url": "",
            "description": "",
            "is_closed": False,
        }
        html = self.fetch_url(detail_url)
        if not html:
            return result

        soup = BeautifulSoup(html, "html.parser")
        content_elem = soup.select_one(
            "td.content, div.board-view-content, .bbs_content, div.view-content, div.bbs_view, div.board_view, div.view_con, div.board-view"
        )
        if not content_elem:
            return result

        content_text = content_elem.get_text(separator="\n", strip=True).replace("\xa0", " ")
        result["description"] = content_text[:400]
        result["is_closed"] = self.is_closed_announcement("", content_text)

        img_tag = content_elem.select_one("img")
        if img_tag and img_tag.get("src"):
            src = img_tag["src"].strip()
            if src.startswith("http"):
                result["image_url"] = src
            elif src.startswith("/"):
                result["image_url"] = f"{base_origin}{src}"
            elif not src.startswith("data:"):
                result["image_url"] = f"{base_origin}/{src}"

        ref_dt = kst_today()
        if write_date and re.match(r'^\d{4}-\d{2}-\d{2}$', write_date):
            try:
                ref_dt = datetime.strptime(write_date, "%Y-%m-%d").date()
            except ValueError:
                pass

        parsed = self._extract_dates_from_text(content_text, ref_date=ref_dt)
        result.update(parsed)
        hp_url, ap_url = self.extract_external_links_from_soup(soup, detail_url, scope=content_elem)
        result["homepage_url"] = hp_url
        result["apply_url"] = ap_url
        return result

    def _resolve_dates_and_filter(
        self, raw_title: str, write_date: str, detail_info: Dict[str, Any], today: date
    ) -> Optional[Tuple[str, str, str, str, bool]]:
        if detail_info.get("is_closed") or self.is_closed_announcement(raw_title):
            return None

        today_str = today.isoformat()
        ap_s = detail_info.get("apply_start", "")
        ap_e = detail_info.get("apply_end", "")
        ev_s = detail_info.get("event_start", "")
        ev_e = detail_info.get("event_end", "") or ev_s

        if ap_e and ap_e < today_str:
            return None
        if ev_e and ev_e < today_str:
            return None
        if ap_e or ev_s:
            return (ap_s or write_date), ap_e, ev_s, ev_e, True

        if self._has_past_month_in_title(raw_title, today):
            return None

        if write_date and re.match(r'^\d{4}-\d{2}-\d{2}$', write_date):
            try:
                w_dt = datetime.strptime(write_date, "%Y-%m-%d").date()
                if (today - w_dt).days > 14:
                    return None
            except ValueError:
                pass
        else:
            return None

        return write_date, "", "", "", False

    def scrape_snlib_portal(self, lib_code: str, lib_name: str, region_name: str, address: str, today: date) -> List[ActivityItem]:
        items: List[ActivityItem] = []
        list_url = f"https://www.snlib.go.kr/{lib_code}/menu/10667/bbs/20001/bbsPostList.do"

        try:
            html = self.fetch_url(list_url)
            if not html:
                return []

            soup = BeautifulSoup(html, "html.parser")
            for tr in soup.select("table.board-list tbody tr"):
                title_elem = tr.select_one("td.title a")
                if not title_elem:
                    continue

                raw_title = title_elem.get_text(strip=True)
                title_clean = re.sub(r'^(?:운중|판교|분당|위례|중원|중앙|서현|공지|중/어)\s*', '', raw_title).strip() or raw_title

                if not self._is_relevant_kids_notice(raw_title):
                    continue

                onclick_val = title_elem.get("onclick", "")
                post_idx_m = re.search(r"fnDetail\(['\"]?(\d+)['\"]?\)", onclick_val)
                if not post_idx_m:
                    continue
                detail_url = f"https://www.snlib.go.kr/{lib_code}/20001/bbsPostDetail.do?postIdx={post_idx_m.group(1)}"

                write_date = ""
                for td in tr.select("td"):
                    txt = td.get_text(strip=True)
                    if re.match(r'^\d{4}-\d{2}-\d{2}$', txt):
                        write_date = txt
                        break

                detail_info = self.parse_detail_page(detail_url, "https://www.snlib.go.kr", write_date)
                resolved = self._resolve_dates_and_filter(raw_title, write_date, detail_info, today)
                if not resolved:
                    continue
                apply_start, apply_end, event_start, event_end, date_verified = resolved
                apply_url = detail_info.get("apply_url", "")
                if not apply_url and "배움숲" in (detail_info.get("description") or ""):
                    apply_url = "https://sugang.seongnam.go.kr/"

                items.append(ActivityItem(
                    source_key=self.source_key,
                    source_name=f"성남시 {lib_name}",
                    title=f"[{lib_name}] {title_clean}",
                    category="도서관체험",
                    tags=["#도서관체험", "#어린이체험", "#성남시립", f"#{lib_name}", "#독서문화"],
                    target_age=detail_info["target_age"] or "유아 및 초등학생 가족",
                    region=region_name,
                    place_name=detail_info["place_name"] or f"성남시립 {lib_name}",
                    address=address,
                    cost_type="무료",
                    cost_info="성남시 도서관 / 배움숲 온라인 무료 접수",
                    apply_start=apply_start,
                    apply_end=apply_end,
                    event_start=event_start,
                    event_end=event_end,
                    url=detail_url,
                    homepage_url=detail_info.get("homepage_url", ""),
                    apply_url=apply_url,
                    image_url=detail_info["image_url"] or "https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                    description=detail_info["description"] or f"성남시립 {lib_name} 어린이·가족 문화 체험 안내입니다.",
                    date_verified=date_verified,
                ))
        except Exception as e:
            logger.warning(f"[{self.name}] {lib_name} 포털 크롤링 실패: {e}")

        return items

    def scrape_pohang_libraries(self, today: date) -> List[ActivityItem]:
        items: List[ActivityItem] = []
        board_url = "https://phlib.pohang.go.kr/phlib/board/index.do?menu_idx=33&manage_idx=312"

        try:
            html = self.fetch_url(board_url)
            if not html:
                return items

            soup = BeautifulSoup(html, "html.parser")
            for tr in soup.select("table tbody tr"):
                a = tr.select_one("a[keyvalue], a[keyvalue2]")
                if not a:
                    continue

                raw_title = a.get_text(" ", strip=True)
                if not self._is_relevant_kids_notice(raw_title):
                    continue

                board_idx = a.get("keyvalue", "").strip()
                if not board_idx:
                    continue
                detail_url = f"https://phlib.pohang.go.kr/phlib/board/view.do?menu_idx=33&manage_idx=312&board_idx={board_idx}"

                row_text = tr.get_text(" ", strip=True)
                date_m = re.search(r'(\d{4})[.\-](\d{2})[.\-](\d{2})', row_text)
                write_date = f"{date_m.group(1)}-{date_m.group(2)}-{date_m.group(3)}" if date_m else ""

                lib_branch = "포항시립도서관"
                if "흥해" in raw_title or "포은흥해" in row_text:
                    lib_branch = "포은흥해도서관"
                elif "어린이영어" in raw_title:
                    lib_branch = "어린이영어도서관"
                elif "포은중앙" in raw_title or "포은중앙" in row_text:
                    lib_branch = "포은중앙도서관"

                detail_info = self.parse_detail_page(detail_url, "https://phlib.pohang.go.kr", write_date)
                resolved = self._resolve_dates_and_filter(raw_title, write_date, detail_info, today)
                if not resolved:
                    continue
                apply_start, apply_end, event_start, event_end, date_verified = resolved
                apply_url = detail_info.get("apply_url", "")
                if not apply_url and any(k in (detail_info.get("description") or "") for k in ("홈페이지", "문화행사", "수강신청")):
                    apply_url = "https://phlib.pohang.go.kr/"

                items.append(ActivityItem(
                    source_key=self.source_key,
                    source_name=f"포항시 {lib_branch}",
                    title=f"[{lib_branch}] {raw_title}",
                    category="도서관체험",
                    tags=["#포항시립도서관", f"#{lib_branch}", "#어린이체험", "#독서문화"],
                    target_age=detail_info["target_age"] or "유아 및 초등학생 가족",
                    region="경북 포항시 북구 흥해읍" if "흥해" in lib_branch else "경북 포항시 북구",
                    place_name=detail_info["place_name"] or lib_branch,
                    address="경상북도 포항시 북구 흥해읍 한동로 51" if "흥해" in lib_branch else "경상북도 포항시 북구 삼호로 31",
                    cost_type="무료",
                    cost_info="포항시립도서관 홈페이지 무료 신청",
                    apply_start=apply_start,
                    apply_end=apply_end,
                    event_start=event_start,
                    event_end=event_end,
                    url=detail_url,
                    homepage_url=detail_info.get("homepage_url", ""),
                    apply_url=apply_url,
                    image_url=detail_info["image_url"] or "https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                    description=detail_info["description"] or f"{lib_branch}에서 운영하는 어린이·가족 문화 프로그램 안내입니다.",
                    date_verified=date_verified,
                ))
        except Exception as e:
            logger.warning(f"[{self.name}] 포항시립도서관 크롤링 오류: {e}")

        return items

    def scrape_yeonsu_libraries(self, today: date) -> List[ActivityItem]:
        """인천 연수구립도서관(송도국제어린이·연수청학·해돋이·연수꿈담) 실시간 크롤링"""
        items: List[ActivityItem] = []
        base_url = "https://www.yspubliclib.go.kr"
        html = self.fetch_url(base_url + "/")
        if not html:
            return items

        soup = BeautifulSoup(html, "html.parser")
        seen_urls = set()

        for a in soup.select('a[href*="/gnrl/view.do"][href*="nttId="]'):
            href = a.get("href", "").strip()
            if not href:
                continue
            full_url = f"{base_url}{href}" if href.startswith("/") else href
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            raw_text = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
            # 끝부분 게시일(YYYY-MM-DD 또는 YYYY.MM.DD) 분리
            write_date = ""
            m_tail_date = re.search(r"(\d{4})[.\-](\d{2})[.\-](\d{2})\s*$", raw_text)
            if m_tail_date:
                write_date = f"{m_tail_date.group(1)}-{m_tail_date.group(2)}-{m_tail_date.group(3)}"
                raw_title = raw_text[:m_tail_date.start()].strip()
            else:
                raw_title = raw_text

            raw_title = re.sub(r"^(?:통합|공지|송도|청학|꿈담|해돋이|어린이)\s*", "", raw_title).strip() or raw_title
            if not self._is_relevant_kids_notice(raw_title):
                continue

            detail_info = self.parse_detail_page(full_url, base_url, write_date)
            resolved = self._resolve_dates_and_filter(raw_title, write_date or today.isoformat(), detail_info, today)
            if not resolved:
                continue
            apply_start, apply_end, event_start, event_end, date_verified = resolved

            items.append(ActivityItem(
                source_key=self.source_key,
                source_name="인천 연수구립도서관",
                title=f"[연수구립도서관] {raw_title}",
                category="도서관체험",
                tags=["#연수구립도서관", "#송도어린이도서관", "#인천", "#어린이체험", "#독서교실"],
                target_age=detail_info["target_age"] or "유아 및 초등학생 가족",
                region="인천광역시 연수구 송도동",
                place_name=detail_info["place_name"] or "인천 연수구립도서관 (송도국제어린이/청학)",
                address="인천광역시 연수구 컨벤시아대로42번길 20",
                cost_type="무료",
                cost_info="연수구립공공도서관 홈페이지 무료 신청",
                apply_start=apply_start,
                apply_end=apply_end,
                event_start=event_start,
                event_end=event_end,
                url=full_url,
                homepage_url=detail_info.get("homepage_url", ""),
                apply_url=detail_info.get("apply_url", ""),
                image_url=detail_info["image_url"] or "https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                description=detail_info["description"] or f"인천 연수구립도서관에서 운영하는 {raw_title} 안내입니다.",
                date_verified=date_verified,
            ))

        return items

    def scrape_incheon_libraries(self) -> List[ActivityItem]:
        """인천 대표 공공도서관 상시 문화포털 안내 (정상 접속 URL 유지)"""
        incheon_libs = [
            {
                "title": "송도국제어린이도서관 글로벌 스토리텔링 & 체험 (공식 안내)",
                "tags": ["#송도어린이도서관", "#영어그림책", "#스토리텔링"],
                "target_age": "5세~초등 3학년",
                "region": "인천광역시 연수구 송도동",
                "place_name": "송도국제어린이도서관",
                "address": "인천광역시 연수구 컨벤시아대로42번길 20",
                "source_name": "연수구립도서관 공식",
                "url": "https://www.yspubliclib.go.kr/",
                "description": "연수구립 송도국제어린이도서관의 외국어 그림책 및 어린이 독서문화 프로그램 공식 예약 포털입니다.",
            },
            {
                "title": "인천광역시 공공도서관(청라·미추홀) 문화프로그램 안내 (공식 포털)",
                "tags": ["#인천도서관", "#청라국제도서관", "#미추홀도서관", "#어린이독서교실"],
                "target_age": "유아~초등학생 및 가족",
                "region": "인천광역시 남동구·서구",
                "place_name": "인천광역시 공공도서관 통합포털",
                "address": "인천광역시 남동구 정각로 29",
                "source_name": "인천광역시 공식",
                "url": "https://www.incheon.go.kr",
                "description": "인천광역시 공식 포털에서 청라국제·미추홀 등 관내 도서관 어린이·가족 문화 강좌를 확인할 수 있습니다.",
            },
        ]

        return [
            ActivityItem(
                source_key=self.source_key,
                source_name=lib["source_name"],
                title=lib["title"],
                category="도서관체험",
                tags=lib["tags"],
                target_age=lib["target_age"],
                region=lib["region"],
                place_name=lib["place_name"],
                address=lib["address"],
                cost_type="무료",
                cost_info="도서관 홈페이지 무료 신청",
                url=lib["url"],
                homepage_url=lib["url"],
                image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                description=lib["description"],
                is_ongoing=True,
            )
            for lib in incheon_libs
        ]

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 공공도서관 문화체험 실시간 크롤링 시작...")
        today = kst_today()
        collected: List[ActivityItem] = []

        for lib in _SNLIB_PORTALS:
            lib_items = self.scrape_snlib_portal(lib["code"], lib["name"], lib["region"], lib["address"], today)
            collected.extend(lib_items)
            logger.info(f"[*] 성남시 {lib['name']} 유효 수집: {len(lib_items)}건")

        pohang_items = self.scrape_pohang_libraries(today)
        collected.extend(pohang_items)
        logger.info(f"[*] 포항시립도서관 유효 수집: {len(pohang_items)}건")

        yeonsu_items = self.scrape_yeonsu_libraries(today)
        collected.extend(yeonsu_items)
        logger.info(f"[*] 인천 연수구립도서관 유효 수집: {len(yeonsu_items)}건")

        collected.extend(self.scrape_incheon_libraries())

        logger.info(f"[{self.name}] 공공도서관 총 {len(collected)}건 수집 완료")
        return collected
