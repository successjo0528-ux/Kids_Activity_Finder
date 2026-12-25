from typing import List
from core.models import ActivityItem
from .base import BaseScraper, logger


class MuseumScraper(BaseScraper):
    """
    국립중앙박물관 상시 예약·체험 안내:
    - 어린이박물관, 특별전시·교육, 디지털 실감영상관 공식 예약 포털 연동 (is_ongoing=True)
    """

    def __init__(self):
        super().__init__(
            name="국립중앙박물관 (공식예약)",
            source_key="museum"
        )

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 국립중앙박물관 공식 안내 항목 구성...")

        core_programs = [
            {
                "title": "국립중앙박물관 어린이박물관 상설전시 오감체험 (사전예약)",
                "category": "박물관체험",
                "tags": ["#국립중앙박물관", "#어린이박물관", "#역사체험", "#오감체험"],
                "target_age": "유아 및 초등학생 가족",
                "region": "서울시 용산구 서빙고로",
                "place_name": "국립중앙박물관 어린이박물관",
                "address": "서울특별시 용산구 서빙고로 137",
                "cost_type": "무료",
                "cost_info": "온라인 사전 예약 필수 (관람료 전액 무료)",
                "url": "https://www.museum.go.kr/CHILD/main/index.do",
                "description": "국립중앙박물관 어린이박물관 공식 포털에서 예약하는 어린이 역사 문화 오감 체험 상설 전시 안내입니다.",
            },
            {
                "title": "국립중앙박물관 주말 가족 문화유산 탐구교실 및 특별기획전 (공식예약)",
                "category": "박물관체험",
                "tags": ["#국립중앙박물관", "#문화유산", "#특별전시", "#주말교육"],
                "target_age": "초등 1~6학년 및 학부모",
                "region": "서울시 용산구 서빙고로",
                "place_name": "국립중앙박물관 특별전시실 및 교육관",
                "address": "서울특별시 용산구 서빙고로 137",
                "cost_type": "무료",
                "cost_info": "국립중앙박물관 통합예약시스템 접수",
                "url": "https://www.museum.go.kr/MUSEUM/main/index.do",
                "description": "박물관 소장 유물을 직접 관찰하고 역사 스토리텔링과 만들기 활동을 함께하는 주말 가족 교육·특별전시 공식 포털입니다.",
            },
            {
                "title": "국립중앙박물관 디지털 실감영상관 인터랙티브 역사체험 (상시운영)",
                "category": "박물관체험",
                "tags": ["#국립중앙박물관", "#실감영상관", "#디지털체험", "#미디어아트"],
                "target_age": "전연령 (어린이 및 가족)",
                "region": "서울시 용산구 서빙고로",
                "place_name": "국립중앙박물관 실감영상관 1~3관",
                "address": "서울특별시 용산구 서빙고로 137",
                "cost_type": "무료",
                "cost_info": "현장 자율 관람 (무료)",
                "url": "https://www.museum.go.kr/MUSEUM/main/index.do",
                "description": "파노라마 스크린과 VR/AR 기술로 조선시대 기록화와 문화유산을 3D로 체험하는 상설 실감영상관 안내입니다.",
            },
        ]

        items = [
            ActivityItem(
                source_key=self.source_key,
                source_name="국립중앙박물관 공식",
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
            for ev in core_programs
        ]

        logger.info(f"[{self.name}] 국립중앙박물관 수집 완료: 총 {len(items)}건")
        return items
