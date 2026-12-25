import re
from typing import List, Optional
from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_today
from .base import BaseScraper, logger

_SCIENCEALL_NON_TARGET_REGIONS = (
    "부산", "광주", "전남", "전북", "대전", "충남", "충북", "강원", "제주", "울산", "창원",
)


class GwacheonScienceScraper(BaseScraper):
    """
    국립과천과학관 상시 포털 + 사이언스올 전국 과학행사·대회 실시간 크롤러:
    - 사이언스올 (scienceall.com) 과학행사·캠프·전시·대회 실시간 HTML 파싱
    - 국립과천과학관 천문대·유아체험관·창의과학교실 공식 예약 포털 (is_ongoing=True)
    """

    def __init__(self):
        super().__init__(
            name="국립과천과학관 & 사이언스올 과학행사 (실시간·공식예약)",
            source_key="gwacheon_sci"
        )

    @staticmethod
    def _map_scienceall_region(raw_text: str, title: str, place_name: str) -> Optional[str]:
        combo = f"{raw_text} {title} {place_name}"
        if "과천" in combo:
            return "경기도 과천시"
        if "성남" in combo:
            return "경기도 성남시"
        if any(k in combo for k in ("경기", "수원", "용인", "안산")):
            return "경기도"
        if "인천" in combo:
            return "인천광역시"
        if "포항" in combo or "대구•울산•경북" in raw_text or "경북" in combo:
            return "경북 포항시 / 대구경북"
        if "서울" in combo:
            return "서울특별시"
        if any(r in combo for r in _SCIENCEALL_NON_TARGET_REGIONS):
            if any(k in title for k in ("전국", "공모", "대회", "온라인")):
                return "전국"
            return None
        return "전국"

    @classmethod
    def parse_scienceall_item(cls, card, href: str, today_str: str) -> Optional[ActivityItem]:
        """사이언스올 과학행사 게시판(/brd/board/407) 단일 카드 파싱"""
        clean_href = re.sub(r"\s+", "", href or "").strip()
        if not clean_href or "bbsSn=" not in clean_href:
            return None

        raw_text = re.sub(r"\s+", " ", card.get_text(" ", strip=True)).strip()
        if len(raw_text) < 10 or cls.is_closed_announcement(raw_text):
            return None
        if "마감" in raw_text and "마감임박" not in raw_text:
            return None

        dates = re.findall(r"(\d{4}-\d{2}-\d{2})", raw_text)
        if not dates:
            return None
        ev_start = dates[0]
        ev_end = dates[1] if len(dates) >= 2 else ev_start
        if ev_end < today_str:
            return None

        date_m = re.search(r"\d{4}-\d{2}-\d{2}", raw_text)
        head = raw_text[:date_m.start()].strip() if date_m else raw_text
        tail = raw_text[date_m.end():].strip() if date_m else ""
        tail = re.sub(r"^(?:~\s*\d{4}-\d{2}-\d{2}\s*)?", "", tail).strip()

        title = re.sub(
            r"^(?:교육·캠프|공연·전시|축제·행사|강연·세미나|대회·공모)\s*"
            r"(?:전체|서울|경기|인천|대구•울산•경북|강원•부산•경남|대전•충청|광주•전라|제주)?\s*",
            "",
            head,
        ).strip()
        title = re.sub(r"\s+~\s*$", "", title).strip()
        if len(title) < 4 or cls.is_closed_announcement(title):
            return None

        place_name = tail[:45] if tail else "사이언스올 지정 과학관"
        region = cls._map_scienceall_region(head, title, place_name)
        if not region:
            return None

        full_url = f"https://www.scienceall.com{clean_href}" if clean_href.startswith("/") else clean_href
        is_contest = any(k in title.upper() for k in ("대회", "공모", "경진", "해커톤", "AI", "코딩", "로봇"))
        category = "AI코딩대회" if is_contest else "과학관체험"
        tags = ["#사이언스올", "#과학행사", "#과학교육"]
        if is_contest:
            tags.append("#과학대회")

        return ActivityItem(
            source_key="gwacheon_sci",
            source_name="사이언스올 (과학관·행사)",
            title=title,
            category=category,
            tags=tags,
            target_age="어린이·청소년 및 온가족",
            region=region,
            place_name=place_name,
            address=place_name,
            cost_type="무료" if "무료" in raw_text else "유료",
            cost_info="사이언스올 상세 안내 확인",
            apply_start="",
            apply_end="",
            event_start=ev_start,
            event_end=ev_end,
            url=full_url,
            image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
            description=f"{title}\n- 기간: {ev_start} ~ {ev_end}\n- 장소: {place_name}\n- 출처: 한국과학창의재단 사이언스올",
            is_ongoing=False,
            date_verified=True,
        )

    def scrape_scienceall(self) -> List[ActivityItem]:
        """사이언스올 과학행사/교육/대회 실시간 수집 (1~2페이지)"""
        items: List[ActivityItem] = []
        today_str = kst_today().strftime("%Y-%m-%d")
        seen_urls = set()

        for page in (1, 2):
            url = f"https://www.scienceall.com/brd/board/407/L/menu/293?thisPage={page}"
            html = self.fetch_url(url)
            if not html:
                continue
            soup = BeautifulSoup(html, "html.parser")
            for a in soup.select('a[href*="bbsSn="]'):
                href = a.get("href", "")
                card = a.find_parent("li") or a.find_parent("tr") or a
                item = self.parse_scienceall_item(card, href, today_str)
                if item and item.url not in seen_urls and not any(x.title == item.title for x in items):
                    seen_urls.add(item.url)
                    items.append(item)

        self.enrich_items_links(
            items,
            max_workers=6,
            timeout=5,
            content_selector=".board_view, .view_cont, .bbs_view, main, #contents",
        )
        return items

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 사이언스올 실시간 과학행사 및 국립과천과학관 공식 포털 수집...")
        sci_items = self.scrape_scienceall()

        official_programs = [
            {
                "title": "국립과천과학관 천문대 주말 야간 천체관측 및 천체투영관 (사전예약)",
                "category": "과학관체험",
                "tags": ["#과천과학관", "#천문대", "#야간천체관측", "#우주체험"],
                "target_age": "7세 이상 및 온가족",
                "region": "경기도 과천시 대공원광장로",
                "place_name": "국립과천과학관 천문대 및 천체투영관",
                "address": "경기도 과천시 상하벌로 110",
                "cost_type": "유료",
                "cost_info": "온라인 예매 (1인 10,000원 내외 / 천체관측 포함)",
                "url": "https://www.sciencecenter.go.kr",
                "description": "국립과천과학관 대형 망원경 야간 천체관측 및 천체투영관 돔 영상 관람 공식 예약 포털입니다.",
            },
            {
                "title": "국립과천과학관 유아체험관 놀이형 과학탐구 (상시예약)",
                "category": "과학관체험",
                "tags": ["#과천과학관", "#유아체험관", "#어린이과학", "#놀이과학"],
                "target_age": "미취학 유아 (7세 이하 및 보호자)",
                "region": "경기도 과천시 대공원광장로",
                "place_name": "국립과천과학관 1층 유아체험관",
                "address": "경기도 과천시 상하벌로 110",
                "cost_type": "무료",
                "cost_info": "상설전시관 입장권 구매 시 무료 (사전 온라인 예약제)",
                "url": "https://www.sciencecenter.go.kr",
                "description": "유아들의 감각과 상상력을 자극하는 놀이 중심 과학 탐구 체험관 공식 예약 안내입니다.",
            },
            {
                "title": "국립과천과학관 주말 창의과학교실 실험 탐구 프로그램 (상시예약)",
                "category": "과학관체험",
                "tags": ["#과천과학관", "#창의과학교실", "#과학실험", "#로봇코딩"],
                "target_age": "초등 1~6학년",
                "region": "경기도 과천시 대공원광장로",
                "place_name": "국립과천과학관 교육관",
                "address": "경기도 과천시 상하벌로 110",
                "cost_type": "유료",
                "cost_info": "과천과학관 교육예약시스템 온라인 접수",
                "url": "https://www.sciencecenter.go.kr",
                "description": "생명과학, 물리, 화학, 우주항공 등 분야별 실험 실습 중심의 과천과학관 정기 교육 예약 포털입니다.",
            },
        ]

        portal_items = [
            ActivityItem(
                source_key=self.source_key,
                source_name="국립과천과학관 공식",
                title=ev["title"],
                category=ev["category"],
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
            for ev in official_programs
        ]

        items = sci_items + portal_items
        logger.info(f"[{self.name}] 수집 완료: 사이언스올 {len(sci_items)}건 + 과천과학관 포털 {len(portal_items)}건 -> 총 {len(items)}건")
        self.enrich_items_links(
            items,
            max_workers=6,
            timeout=5,
            content_selector=".board_view, .view_cont, .bbs_view, main, #contents",
        )
        return items
