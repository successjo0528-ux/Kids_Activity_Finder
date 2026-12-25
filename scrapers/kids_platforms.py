from typing import List
from core.models import ActivityItem
from .base import BaseScraper, logger


class KidsPlatformsScraper(BaseScraper):
    """
    키즈 플랫폼 및 백화점 문화센터 공식 포털 안내 (is_ongoing=True):
    - 놀이의발견, 키즈노트, 하이클래스, 현대백화점 판교점, 신세계아카데미 경기점
    """

    def __init__(self):
        super().__init__(
            name="키즈플랫폼 & 백화점 문화센터 (공식사이트)",
            source_key="kids_platforms"
        )

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 키즈 플랫폼 및 문화센터 공식 포털 구성...")

        platform_events = [
            {
                "title": "놀이의발견 주말 키즈 액티비티 & 원데이 클래스 / 키즈카페 (상시예약)",
                "category": "문화센터",
                "tags": ["#놀이의발견", "#키즈액티비티", "#원데이클래스", "#키즈카페", "#주말체험"],
                "target_age": "3세~초등 6학년 및 가족",
                "region": "전국 (수도권 성남·경기·인천 및 전국)",
                "place_name": "놀이의발견 제휴 키즈 체험존 및 테마파크",
                "address": "서울특별시 강남구 테헤란로 (놀이의발견)",
                "cost_type": "유료",
                "cost_info": "놀이의발견 앱/웹 상시 할인 예매",
                "source_name": "놀이의발견 공식",
                "url": "https://www.nolbal.com",
                "description": "국내 키즈 놀이·체험 플랫폼 놀이의발견 공식 포털에서 주말 베이킹·도예 클래스, 키즈카페 및 테마파크를 예약할 수 있습니다.",
            },
            {
                "title": "키즈노트 주말 영유아 오감발달 놀이 & 창의체험단 (공식포털)",
                "category": "문화센터",
                "tags": ["#키즈노트", "#영유아체험", "#오감놀이", "#창의체험단"],
                "target_age": "3세~7세 영유아 및 부모",
                "region": "전국 온라인 및 수도권 연계 제휴처",
                "place_name": "키즈노트 공식 체험존 및 제휴센터",
                "address": "서울특별시 강남구 테헤란로 (키즈노트 본사)",
                "cost_type": "무료",
                "cost_info": "키즈노트 앱/웹 회원 이벤트 응모",
                "source_name": "키즈노트 공식",
                "url": "https://www.kidsnote.com",
                "description": "영유아 플랫폼 키즈노트에서 상시 진행되는 어린이 교구 체험 및 가족 이벤트 공식 포털입니다.",
            },
            {
                "title": "하이클래스 초등 창의융합 방과후 라이브 클래스 (공식포털)",
                "category": "문화센터",
                "tags": ["#하이클래스", "#초등클래스", "#방과후", "#창의융합", "#AI코딩"],
                "target_age": "초등 1~6학년",
                "region": "전국 온라인 라이브 & 초등학교 연계",
                "place_name": "하이클래스 디지털 배움터",
                "address": "서울특별시 구로구 디지털로",
                "cost_type": "무료",
                "cost_info": "하이클래스 학부모 포털 온라인 수강신청",
                "source_name": "하이클래스 공식",
                "url": "https://www.hiclass.net",
                "description": "초등학교 알림장 하이클래스에서 제공하는 초등학생 대상 라이브 체험 및 방과후 클래스 공식 안내 포털입니다.",
            },
            {
                "title": "현대백화점 판교점 문화센터 주말 키즈 원데이 클래스 (상시접수)",
                "category": "문화센터",
                "tags": ["#현대백화점판교", "#키즈쿠킹", "#원데이클래스", "#유아미술"],
                "target_age": "5세~초등 저학년",
                "region": "경기도 성남시 분당구 백현동",
                "place_name": "현대백화점 판교점 9층 문화센터",
                "address": "경기도 성남시 분당구 판교역로 146번길 20",
                "cost_type": "유료",
                "cost_info": "현대백화점 문화센터 온라인 수강신청",
                "source_name": "현대백화점 문화센터 공식",
                "url": "https://www.ehyundai.com/culture/",
                "description": "현대백화점 판교점 문화센터 공식 홈페이지에서 주말 키즈 쿠킹·창의 드로잉 원데이 강좌를 확인·접수할 수 있습니다.",
            },
            {
                "title": "신세계백화점 경기점 신세계아카데미 유소년 창의·로봇 교실 (상시접수)",
                "category": "문화센터",
                "tags": ["#신세계경기점", "#신세계아카데미", "#로봇코딩", "#창의메이커"],
                "target_age": "6세~초등 4학년",
                "region": "경기도 용인시 수지구 죽전동",
                "place_name": "신세계백화점 경기점 7층 아카데미",
                "address": "경기도 용인시 수지구 포은대로 536",
                "cost_type": "유료",
                "cost_info": "신세계아카데미 온라인 정기/단기 접수",
                "source_name": "신세계아카데미 공식",
                "url": "https://www.shinsegae.com/culture/",
                "description": "신세계아카데미 경기점 공식 수강신청 페이지에서 유소년 로봇·코딩 및 창의 강좌를 확인·접수할 수 있습니다.",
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
            for ev in platform_events
        ]

        logger.info(f"[{self.name}] 키즈 플랫폼 & 문화센터 수집 완료: 총 {len(items)}건")
        return items
