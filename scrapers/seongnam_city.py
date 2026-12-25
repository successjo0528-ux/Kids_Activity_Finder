from typing import List
from core.models import ActivityItem
from .base import BaseScraper, logger


class SeongnamCityScraper(BaseScraper):
    """
    지자체 시청 및 청소년재단 공식 예약 포털 안내:
    - 성남시 배움숲, 성남시청소년청년재단, 포항시, 인천광역시 공식 예약 포털 연동 (is_ongoing=True)
    """

    def __init__(self):
        super().__init__(
            name="지자체 시청 & 청소년재단 (공식포털)",
            source_key="seongnam_city"
        )

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 지자체 시청 공식 포털 안내 항목 구성...")

        official_city_events = [
            {
                "title": "성남시 배움숲 판교환경생태학습원 주말 생태체험 (공식예약)",
                "category": "지자체체험",
                "tags": ["#성남시청", "#판교생태원", "#생태체험", "#환경교육"],
                "target_age": "6세~초등학생 가족",
                "region": "경기도 성남시 분당구 판교동",
                "place_name": "판교환경생태학습원 온실/야외",
                "address": "경기도 성남시 분당구 대왕판교로 645번길 21",
                "cost_type": "무료",
                "cost_info": "성남시 배움숲 사전 온라인 무료 예약",
                "source_name": "성남시청 공식",
                "url": "https://sugang.seongnam.go.kr/",
                "description": "성남시 배움숲 통합예약시스템에서 상시 신청하는 판교환경생태학습원 주말 온실 생태탐방 및 환경체험 포털입니다.",
            },
            {
                "title": "성남시청소년청년재단 판교청소년수련관 메이커·체험 (공식예약)",
                "category": "지자체체험",
                "tags": ["#성남청소년재단", "#판교수련관", "#메이커", "#3D프린팅"],
                "target_age": "초등 3학년~중고등학생",
                "region": "경기도 성남시 분당구 판교동",
                "place_name": "판교청소년수련관 3D메이커실",
                "address": "경기도 성남시 분당구 운중로 225번길 9",
                "cost_type": "무료",
                "cost_info": "성남시청소년청년재단 온라인 접수 (무료)",
                "source_name": "성남시청소년청년재단",
                "url": "https://www.snyouth.or.kr/intro",
                "description": "성남시청소년청년재단 통합포털에서 확인·신청 가능한 청소년 맞춤형 3D프린팅, 드론, 메이커 강좌 안내입니다.",
            },
            {
                "title": "포항시 흥해 청소년문화의집 주말 창의체험 교실 (공식포털)",
                "category": "지자체체험",
                "tags": ["#포항시", "#흥해문화의집", "#청소년체험", "#창의메이커"],
                "target_age": "초등 3학년~중고등학생",
                "region": "경북 포항시 북구 흥해읍",
                "place_name": "흥해 청소년문화의집",
                "address": "경상북도 포항시 북구 흥해읍 한동로 60",
                "cost_type": "무료",
                "cost_info": "포항시 공식 포털 온라인 접수",
                "source_name": "포항시청소년재단",
                "url": "https://www.pohang.go.kr",
                "description": "포항시 공식 포털에서 안내하는 3D펜 아트, 드론 코딩, 로봇 메이커 강좌 안내입니다.",
            },
            {
                "title": "인천광역시 청소년 창의융합 캠프 & 체험활동 (공식포털)",
                "category": "지자체체험",
                "tags": ["#인천청소년센터", "#창의캠프", "#과학체험"],
                "target_age": "초등 4학년~중학생",
                "region": "인천광역시 남동구/서구",
                "place_name": "인천 서구청소년수련관",
                "address": "인천광역시 서구 원창로 21",
                "cost_type": "무료",
                "cost_info": "인천광역시 공식 포털 무료 신청",
                "source_name": "인천광역시 공식",
                "url": "https://www.incheon.go.kr",
                "description": "인천광역시 공식 포털에서 확인 가능한 주말 과학탐구 및 로봇 코딩 캠프 프로그램 안내입니다.",
            },
        ]

        items = [
            ActivityItem(
                source_key=self.source_key,
                source_name=ev["source_name"],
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
            for ev in official_city_events
        ]

        logger.info(f"[{self.name}] 지자체 시청 공식 포털 수집 완료: 총 {len(items)}건")
        return items
