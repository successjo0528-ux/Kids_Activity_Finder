import re
from typing import List, Optional
from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_today
from .base import BaseScraper, logger

_EXCLUDE_KWS = [
    "심폐소생술", "법정의무", "예비부부", "신혼부부", "임산부 교실", "시니어", "어르신",
    "노인", "경로", "치매", "구직", "취업", "창업", "소상공인", "직장인", "대학생",
    "성인전용", "성인 전용", "테니스장", "축구장", "풋살", "야구장", "배드민턴장",
    "대관", "회의실", "강당", "보건소", "직무교육", "자격증",
]

_INCLUDE_KWS = [
    "어린이", "유아", "초등", "청소년", "가족", "키즈", "박물관", "과학관",
    "체험", "전시", "해설", "숲", "생태", "공예", "만들기", "천문", "역사",
    "도서관", "공연", "미술",
]


class SeoulYeyakScraper(BaseScraper):
    """
    서울특별시 공공서비스예약 실시간 HTML 크롤러:
    - 문화체험(T200) 및 교육강좌(T000) 목록에서 '접수중'/'접수예정' 어린이·가족 프로그램만 수집
    - 성인 전용/대관/보건/법정교육 자동 배제
    """

    def __init__(self):
        super().__init__(
            name="서울시 공공서비스예약 (어린이·가족)",
            source_key="seoul_yeyak",
        )

    @staticmethod
    def _categorize(title: str, raw_text: str) -> str:
        combined = f"{title} {raw_text}"
        if any(k in combined for k in ("박물관", "미술관", "역사", "가옥", "전시해설")):
            return "박물관체험"
        if any(k in combined for k in ("과학", "천문", "숲", "생태", "자연", "별자리")):
            return "과학관체험"
        if "전시" in combined:
            return "전시체험"
        return "지자체체험"

    @classmethod
    def parse_card_element(cls, li, today_str: str) -> Optional[ActivityItem]:
        """단일 ul.img_board > li 요소를 파싱해 유효한 어린이·가족 ActivityItem 반환"""
        raw_text = re.sub(r"\s+", " ", li.get_text(" ", strip=True)).strip()
        if not raw_text:
            return None

        # 1. 접수 상태 엄격 확인
        is_open = "접수중" in raw_text
        is_upcoming = "접수예정" in raw_text
        if not (is_open or is_upcoming):
            return None
        if any(b in raw_text for b in ("예약마감", "접수종료", "예약일시중지")):
            return None

        # 2. 서비스 ID 추출
        svc_id = ""
        for a in li.select("a"):
            onclick = a.get("onclick", "")
            m = re.search(r"fnDetailPage\(['\"]([^'\"]+)['\"]", onclick)
            if m:
                svc_id = m.group(1).strip()
                break
        if not svc_id:
            return None
        detail_url = f"https://yeyak.seoul.go.kr/web/reservation/selectReservView.do?rsv_svc_id={svc_id}"

        # 3. 제목 추출
        title = ""
        tit_el = li.select_one(".tit, .title, h4, h3, strong")
        if tit_el:
            title = re.sub(r"\s+", " ", tit_el.get_text(" ", strip=True)).strip()
        if not title:
            m_title = re.search(
                r"(?:전시/관람|교육강좌|문화체험|공예/취미|기타|체험|자연/과학|문화행사|견학/탐방)\s+(.+?)\s+장소명",
                raw_text,
            )
            if m_title:
                title = m_title.group(1).strip()
            else:
                title = raw_text.split("장소명")[0].strip()
                title = re.sub(r"^(?:접수중|접수예정|무료|유료|선착순|추첨|문화체험|교육강좌)\s*", "", title).strip()

        if len(title) < 4 or cls.is_closed_announcement(title):
            return None

        # 4. 메타 필드 추출
        place_m = re.search(r"장소명\s+(.+?)(?:\s+이용대상|\s+접수기간|$)", raw_text)
        place_name = place_m.group(1).strip()[:50] if place_m else "서울시 공공시설"

        target_m = re.search(r"이용대상\s+(.+?)(?:\s+접수기간|\s+이용기간|$)", raw_text)
        target_age = target_m.group(1).strip()[:45] if target_m else "가족 및 어린이"

        apply_m = re.search(r"접수기간\s+(\d{4}\.\d{2}\.\d{2})\s*~\s*(\d{4}\.\d{2}\.\d{2})", raw_text)
        apply_start = apply_m.group(1).replace(".", "-") if apply_m else ""
        apply_end = apply_m.group(2).replace(".", "-") if apply_m else ""

        event_m = re.search(r"이용기간\s+(\d{4}\.\d{2}\.\d{2})\s*~\s*(\d{4}\.\d{2}\.\d{2})", raw_text)
        event_start = event_m.group(1).replace(".", "-") if event_m else ""
        event_end = event_m.group(2).replace(".", "-") if event_m else ""

        if apply_end and apply_end < today_str:
            return None
        if not apply_end and event_end and event_end < today_str:
            return None

        # 5. 어린이·가족 필터링
        check_text = f"{title} {place_name} {target_age}".lower()
        if any(ex in check_text for ex in _EXCLUDE_KWS):
            return None

        # 이용대상에 '성인'만 있고 어린이/유아/초등/청소년/가족/제한없음/누구나가 없으면 배제
        if "성인" in target_age and not any(
            ok in target_age for ok in ("어린이", "유아", "초등", "청소년", "가족", "제한없음", "누구나")
        ):
            return None

        if not any(inc in f"{title} {target_age}".lower() for inc in _INCLUDE_KWS):
            return None

        img_tag = li.select_one("img")
        img_url = img_tag.get("src", "").strip() if img_tag else ""
        if img_url.startswith("/"):
            img_url = f"https://yeyak.seoul.go.kr{img_url}"

        cost_type = "유료" if "유료" in raw_text.split("장소명")[0] else "무료"
        category = cls._categorize(title, raw_text)

        return ActivityItem(
            source_key="seoul_yeyak",
            source_name="서울시 공공서비스예약",
            title=title,
            category=category,
            tags=["#서울공공예약", f"#{category}", "#수도권체험"],
            target_age=target_age,
            region="서울특별시",
            place_name=place_name,
            address=f"서울특별시 ({place_name})",
            cost_type=cost_type,
            cost_info="서울시 공공서비스예약 온라인 신청",
            apply_start=apply_start,
            apply_end=apply_end,
            event_start=event_start,
            event_end=event_end,
            url=detail_url,
            apply_url=detail_url,
            image_url=img_url or "https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
            description=f"{title}\n- 장소: {place_name}\n- 이용대상: {target_age}\n- 접수기간: {apply_start} ~ {apply_end}",
            date_verified=bool(apply_end or event_start),
        )

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 서울시 공공서비스예약 실시간 크롤링 시작...")
        today_str = kst_today().isoformat()
        items: List[ActivityItem] = []
        seen_urls = set()

        for code in ("T200", "T000"):
            for page in range(1, 5):
                url = (
                    "https://yeyak.seoul.go.kr/web/search/selectPageListDetailSearchImg.do"
                    f"?code={code}&currentPage={page}"
                )
                html = self.fetch_url(url)
                if not html:
                    continue
                soup = BeautifulSoup(html, "html.parser")
                cards = soup.select("ul.img_board > li")
                if not cards:
                    break

                for li in cards:
                    item = self.parse_card_element(li, today_str)
                    if item and item.url not in seen_urls:
                        seen_urls.add(item.url)
                        items.append(item)

        logger.info(f"[{self.name}] 서울시 공공서비스예약 수집 완료: 총 {len(items)}건")
        return items
