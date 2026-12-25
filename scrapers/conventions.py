import re
from datetime import timedelta
from typing import List
from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_today
from .base import BaseScraper, logger

# 성인/B2B/학술/유학/재테크 전시 제외 키워드
_COEX_EXCLUDE_KWS = [
    "웨딩", "프랜차이즈", "제약", "바이오", "골프", "주류", "인쇄", "패키징", "화장품", "금형",
    "반려동물용품", "유학", "이민", "입학정보", "수시", "정시", "재테크", "투자", "집코노미",
    "부동산", "치과", "학술대회", "첨단소재", "세라믹", "라이프사이언스", "방송영상",
    "창업", "결혼", "장례", "의료기기", "병원", "산업대전", "기계전", "공작기계",
    "반도체대전", "소부장", "인테리어", "가구전", "건축박람회", "커피", "카페쇼",
    "와인", "주류박람회", "비즈니스", "b2b", "포럼", "컨퍼런스",
]

# 어린이/청소년/가족 체험 전시 핵심 포함 키워드
_COEX_INCLUDE_KWS = [
    "베이비", "키즈", "유아", "어린이", "아동", "초등", "청소년", "육아", "완구", "장난감",
    "교구", "에듀", "에듀테크", "교육전", "도서전", "그림책", "만화", "웹툰", "캐릭터",
    "애니메이션", "일러스트", "보드게임", "게임", "ai", "인공지능", "로봇", "코딩",
    "드론", "모빌리티", "과학", "우주", "스마트라이프", "전자전",
]


class ConventionsScraper(BaseScraper):
    """
    코엑스(COEX) & 킨텍스(KINTEX) & 세택(SETEC) 실시간 웹 크롤러 엔진:
    - 코엑스 공식 스케줄(1~6페이지) 실시간 HTTP 수집 + 성인/B2B 전시 엄격 필터링
    - 다일간 전시는 apply_end 가짜 마감일을 생성하지 않고 실제 event_start~event_end로 처리
    - 킨텍스/세택은 상시운영(is_ongoing=True) 공식 전시일정 안내로 연결
    """

    def __init__(self):
        super().__init__(
            name="코엑스 & 킨텍스 전시 (공식박람회)",
            source_key="conventions"
        )

    def _is_family_kid_exhibition(self, title: str, category: str = "") -> bool:
        """어린이·청소년·온가족 관람에 적합한 전시회인지 정밀 판별"""
        text = f"{title} {category}".lower()

        if any(ex in text for ex in _COEX_EXCLUDE_KWS):
            if not any(k in text for k in ("유아", "어린이", "키즈", "초등")):
                return False

        return any(k in text for k in _COEX_INCLUDE_KWS)

    def scrape_coex(self) -> List[ActivityItem]:
        """코엑스 공식 웹사이트 1~6페이지 실시간 전수 크롤링"""
        items: List[ActivityItem] = []
        today = kst_today()
        today_str = today.strftime("%Y-%m-%d")
        start_date_str = today.strftime("%Y.%m.%d")
        end_date_str = (today + timedelta(days=365)).strftime("%Y.%m.%d")

        logger.info(f"[{self.name}] 코엑스(COEX) 실시간 웹 크롤링 시작...")

        for page in range(1, 7):
            url = (
                f"https://www.coex.co.kr/event/full-schedules/"
                f"?var_page={page}&search_start_date={start_date_str}&search_end_date={end_date_str}&list_type=LIST"
            )
            try:
                html = self.fetch_url(url)
                if not html:
                    continue

                soup = BeautifulSoup(html, "html.parser")
                cards = soup.select("li.BlogPost-item")
                if not cards:
                    break

                for card in cards:
                    link_tag = card.select_one("a.BlogEventItem-link")
                    if not link_tag:
                        continue

                    detail_url = link_tag.get("href", "").strip()
                    if detail_url.startswith("/"):
                        detail_url = f"https://www.coex.co.kr{detail_url}"

                    title_tag = card.select_one(".BlogEventItemCont-tit")
                    title = title_tag.get_text(strip=True) if title_tag else ""
                    if not title or self.is_closed_announcement(title):
                        continue

                    cate_tag = card.select_one(".BlogEventItemCont-cate")
                    cate_text = cate_tag.get_text(strip=True) if cate_tag else "Exhibition"

                    if not self._is_family_kid_exhibition(title, cate_text):
                        continue

                    date_tag = card.select_one(".BlogEventItemCont-date")
                    date_str = date_tag.get_text(strip=True) if date_tag else ""
                    dates = re.findall(r"\d{4}\.\d{2}\.\d{2}", date_str)
                    if not dates:
                        continue

                    event_start = dates[0].replace(".", "-")
                    event_end = dates[1].replace(".", "-") if len(dates) >= 2 else event_start
                    if event_end < today_str:
                        continue

                    hall_tag = card.select_one(".BlogEventItemCont-hall")
                    hall_text = hall_tag.get_text(strip=True) if hall_tag else "전시장"

                    img_tag = card.select_one("img.BlogEventItemHover-img")
                    img_url = img_tag.get("src", "").strip() if img_tag else ""
                    if img_url and img_url.startswith("/"):
                        img_url = f"https://www.coex.co.kr{img_url}"

                    if any(k in title for k in ["AI", "인공지능", "로봇", "전자", "모빌리티", "IT", "과학", "드론"]):
                        tags = ["#코엑스", "#미래기술", "#AI전시", "#IT박람회"]
                    elif any(k in title for k in ["베이비", "유아", "키즈", "교육", "도서", "어린이"]):
                        tags = ["#코엑스", "#베이비키즈페어", "#유아교육전", "#체험박람회"]
                    else:
                        tags = ["#코엑스", "#전시체험", "#가족박람회"]

                    items.append(ActivityItem(
                        source_key=self.source_key,
                        source_name="코엑스(COEX) 공식",
                        title=f"{title} (코엑스 {hall_text})",
                        category="전시체험",
                        tags=tags,
                        target_age="영유아, 초등학생, 청소년 및 온가족",
                        region="서울시 강남구 삼성동",
                        place_name=f"코엑스(COEX) 전시장 {hall_text}",
                        address="서울특별시 강남구 영동대로 513",
                        cost_type="무료",
                        cost_info="사전등록 시 무료입장 / 현장 티켓 (공식 상세 참조)",
                        apply_start="",
                        apply_end="",
                        event_start=event_start,
                        event_end=event_end,
                        url=detail_url,
                        image_url=img_url or "https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                        description=f"코엑스 {hall_text}에서 개최되는 {title} 공식 전시회입니다. 전시 일정: {event_start} ~ {event_end}",
                        date_verified=True,
                    ))
            except Exception as e:
                logger.warning(f"[{self.name}] 코엑스 {page}페이지 크롤링 실패: {e}")

        self.enrich_items_links(items, max_workers=6, timeout=5)
        logger.info(f"[{self.name}] 코엑스 실시간 웹 크롤링 완료: 유효 행사 {len(items)}건 추출")
        return items

    def scrape_kintex_and_setec(self) -> List[ActivityItem]:
        """킨텍스 & 세택 공식 전시 일정 포털 안내 (상시운영)"""
        portals = [
            {
                "title": "킨텍스(KINTEX) 베이비페어·유아교육·키즈 박람회 공식 일정",
                "tags": ["#킨텍스", "#베이비페어", "#유아교육전", "#가족박람회"],
                "target_age": "영유아, 초등학생 및 가족",
                "region": "경기도 고양시 일산서구",
                "place_name": "킨텍스(KINTEX) 제1·2전시장",
                "address": "경기도 고양시 일산서구 킨텍스로 217-60",
                "cost_type": "무료",
                "cost_info": "전시별 사전등록 시 무료입장 (공식 일정 확인)",
                "source_name": "킨텍스(KINTEX) 공식",
                "url": "https://www.kintex.com/",
                "description": "킨텍스 공식 홈페이지 전시일정에서 유아교육전, 베이비페어, 에듀테크 및 체험 박람회 최신 일정을 확인하고 사전등록할 수 있습니다.",
            },
            {
                "title": "세택(SETEC) 서울국제유아교육전 & 키즈페어 공식 일정",
                "tags": ["#세택", "#유교전", "#유아교육전", "#키즈페어"],
                "target_age": "영유아 및 학부모",
                "region": "서울시 강남구 대치동",
                "place_name": "세택(SETEC) 1~3전시장",
                "address": "서울특별시 강남구 남부순환로 3104",
                "cost_type": "무료",
                "cost_info": "전시별 사전등록 시 무료초청 (공식 일정 확인)",
                "source_name": "SETEC 전시컨벤션",
                "url": "https://www.setec.or.kr",
                "description": "학여울역 세택(SETEC) 공식 전시일정에서 유아교육전, 어린이 도서·교구 체험전 일정을 실시간 확인할 수 있습니다.",
            },
        ]
        return [
            ActivityItem(
                source_key=self.source_key,
                source_name=ev["source_name"],
                title=ev["title"],
                category="전시체험",
                tags=ev["tags"],
                target_age=ev["target_age"],
                region=ev["region"],
                place_name=ev["place_name"],
                address=ev["address"],
                cost_type=ev["cost_type"],
                cost_info=ev["cost_info"],
                url=ev["url"],
                homepage_url=ev["url"],
                image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                description=ev["description"],
                is_ongoing=True,
            )
            for ev in portals
        ]

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 대형 전시회 통합 크롤링 시작...")
        coex_items = self.scrape_coex()
        portal_items = self.scrape_kintex_and_setec()

        all_items: List[ActivityItem] = []
        seen_titles = set()
        for item in coex_items + portal_items:
            clean_title = re.sub(r"\s+", "", item.title)
            if clean_title not in seen_titles:
                seen_titles.add(clean_title)
                all_items.append(item)

        logger.info(f"[{self.name}] 대형 전시회 최종 수집 완료: 총 {len(all_items)}건")
        return all_items
