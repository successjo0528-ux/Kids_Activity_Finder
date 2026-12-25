import re
from typing import List, Optional
from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_today
from .base import BaseScraper, logger

_GGCF_DATE_RE = re.compile(r"(\d{4})\s*[-.]\s*(\d{1,2})\s*[-.]\s*(\d{1,2})")


class RegionalMuseumsSportsScraper(BaseScraper):
    """
    수도권 및 지역 대표 박물관·미술관 실시간 수집기:
    - 경기도어린이박물관(gcm.ggcf.kr), 경기도미술관(gmoma.ggcf.kr), 실학박물관(silhak.ggcf.kr): GGCF 실시간 크롤링
    - 포항시립미술관 POMA(poma.pohang.go.kr): 현재·예정 전시 및 가족·어린이 교육 실시간 크롤링
    - 국립현대미술관 과천 어린이미술관, 인천어린이과학관, 국립생물자원관: 상시운영(is_ongoing=True) 공식 안내
    """

    def __init__(self):
        super().__init__(
            name="경기·인천·포항 박물관·미술관 (실시간·공식사이트)",
            source_key="regional_museums_sports",
        )

    @staticmethod
    def _extract_ggcf_dates(text: str) -> List[str]:
        dates: List[str] = []
        for y, m, d in _GGCF_DATE_RE.findall(text or ""):
            dates.append(f"{int(y):04d}-{int(m):02d}-{int(d):02d}")
        return dates

    def scrape_gcm(self) -> List[ActivityItem]:
        """경기도어린이박물관 공식 메인 페이지의 특별행사·교육 실시간 크롤링"""
        items: List[ActivityItem] = []
        today_str = kst_today().strftime("%Y-%m-%d")

        html = self.fetch_url("https://gcm.ggcf.kr/")
        if not html:
            return items

        soup = BeautifulSoup(html, "html.parser")
        seen_urls = set()

        for a in soup.select('a[href*="/events/"], a[href*="/edus/"]'):
            href = a.get("href", "").strip()
            if not href:
                continue
            full_url = f"https://gcm.ggcf.kr{href}" if href.startswith("/") else href
            if full_url in seen_urls:
                continue

            raw_text = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
            if len(raw_text) < 8:
                continue
            seen_urls.add(full_url)

            title_part = re.split(r"\s+(?:대상|장소|기간|전시 연계 교육|특별교육|전시실 체험)\s+", raw_text)[0].strip()
            if len(title_part) < 4 or self.is_closed_announcement(title_part):
                continue

            dates = self._extract_ggcf_dates(raw_text)
            event_start = dates[0] if len(dates) >= 1 else ""
            event_end = dates[1] if len(dates) >= 2 else event_start

            if event_end and event_end < today_str:
                continue

            is_ongoing = "[상설]" in title_part or "상설" in title_part or not event_end
            target_m = re.search(r"대상\s+(.+?)(?:\s+장소|\s+기간|$)", raw_text)
            target_age = target_m.group(1).strip()[:40] if target_m else "영유아 및 초등학생 가족"

            place_m = re.search(r"장소\s+(.+?)(?:\s+기간|$)", raw_text)
            place_name = place_m.group(1).strip()[:45] if place_m else "경기도어린이박물관"

            img_tag = a.select_one("img")
            img_url = img_tag.get("src", "").strip() if img_tag else ""
            if img_url.startswith("/"):
                img_url = f"https://gcm.ggcf.kr{img_url}"

            cost_type = "무료" if "무료" in raw_text else "유료"
            items.append(ActivityItem(
                source_key=self.source_key,
                source_name="경기도어린이박물관 공식",
                title=f"[경기도어린이박물관] {title_part}",
                category="박물관체험",
                tags=["#경기도어린이박물관", "#용인", "#어린이체험", "#경기문화재단"],
                target_age=target_age,
                region="경기도 용인시 기흥구",
                place_name=place_name,
                address="경기도 용인시 기흥구 상갈로 6",
                cost_type=cost_type,
                cost_info="경기도어린이박물관 입장권 및 온라인 사전 예약",
                apply_start="",
                apply_end="",
                event_start="" if is_ongoing else event_start,
                event_end="" if is_ongoing else event_end,
                url=full_url,
                homepage_url=full_url,
                image_url=img_url or "https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                description=raw_text[:350],
                is_ongoing=is_ongoing,
                date_verified=True,
            ))

        return items

    def scrape_ggcf_museums(self) -> List[ActivityItem]:
        """GGCF 산하 경기도미술관(안산)·실학박물관(남양주) 실시간 전시·교육 크롤링"""
        items: List[ActivityItem] = []
        today_str = kst_today().strftime("%Y-%m-%d")

        sites = [
            {
                "name": "경기도미술관",
                "base_url": "https://gmoma.ggcf.kr",
                "region": "경기도 안산시 단원구",
                "address": "경기도 안산시 단원구 동산로 268",
                "category": "미술관체험",
                "tag": "#경기도미술관",
            },
            {
                "name": "실학박물관",
                "base_url": "https://silhak.ggcf.kr",
                "region": "경기도 남양주시 조안면",
                "address": "경기도 남양주시 조안면 다산로747번길 16",
                "category": "박물관체험",
                "tag": "#실학박물관",
            },
        ]

        for site in sites:
            html = self.fetch_url(site["base_url"] + "/")
            if not html:
                continue

            soup = BeautifulSoup(html, "html.parser")
            seen_urls = set()

            for a in soup.select('a[href*="/exhibitions/"], a[href*="/edus/"], a[href*="/events/"]'):
                href = a.get("href", "").strip()
                if not href:
                    continue
                full_url = f"{site['base_url']}{href}" if href.startswith("/") else href
                if full_url in seen_urls:
                    continue

                raw_text = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
                if len(raw_text) < 5:
                    parent = a.find_parent("li") or a.parent
                    raw_text = re.sub(r"\s+", " ", parent.get_text(" ", strip=True)).strip() if parent else raw_text
                if len(raw_text) < 5:
                    continue
                seen_urls.add(full_url)

                # 제목에서 날짜/장소/진행기간 앞부분 추출
                title_part = re.split(r"\s+(?:\d{4}\s*[-.]|진행기간|장소|대상)\s*", raw_text)[0].strip()
                if len(title_part) < 3 or self.is_closed_announcement(title_part):
                    continue
                if any(ex in title_part for ex in ("수험표", "수능", "뮤지엄숍", "기념품 할인", "채용", "구인")):
                    continue

                dates = self._extract_ggcf_dates(raw_text)
                event_start = dates[0] if len(dates) >= 1 else ""
                event_end = dates[1] if len(dates) >= 2 else ("" if "—" in raw_text or "상설" in raw_text else event_start)

                if event_end and event_end < today_str:
                    continue

                is_ongoing = "상설" in title_part or "상설" in raw_text or (bool(event_start) and not event_end)

                img_tag = a.select_one("img")
                img_url = img_tag.get("src", "").strip() if img_tag else ""
                if img_url.startswith("/"):
                    img_url = f"{site['base_url']}{img_url}"

                items.append(ActivityItem(
                    source_key=self.source_key,
                    source_name=f"{site['name']} 공식",
                    title=f"[{site['name']}] {title_part}",
                    category=site["category"],
                    tags=[site["tag"], "#경기문화재단", "#가족체험", "#주말나들이"],
                    target_age="어린이 및 동반 가족",
                    region=site["region"],
                    place_name=site["name"],
                    address=site["address"],
                    cost_type="무료",
                    cost_info=f"{site['name']} 공식 홈페이지 안내 참조 (대부분 무료)",
                    apply_start="",
                    apply_end="",
                    event_start="" if is_ongoing else event_start,
                    event_end="" if is_ongoing else event_end,
                    url=full_url,
                    homepage_url=full_url,
                    image_url=img_url or "https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                    description=raw_text[:350],
                    is_ongoing=is_ongoing,
                    date_verified=bool(event_start or is_ongoing),
                ))

        return items

    @classmethod
    def parse_poma_card(cls, card, href: str, board_type: str, today_str: str) -> Optional[ActivityItem]:
        """포항시립미술관(POMA) 전시/가족교육 카드 파싱"""
        raw_text = re.sub(r"\s+", " ", card.get_text(" ", strip=True)).strip()
        if not raw_text or len(raw_text) < 6:
            return None

        if any(b in raw_text for b in ("접수마감", "모집마감", "신청마감", "종료")):
            return None

        # 제목 추출
        title_part = re.split(r"\s+(?:전시기간|교육일자|전시장소|교육장소|접수중|접수예정)\s*", raw_text)[0].strip()
        if len(title_part) < 4 or cls.is_closed_announcement(title_part):
            return None

        # 날짜 범위 추출 (YYYY-MM-DD ~ YYYY-MM-DD 또는 YYYY.M.D ~ YYYY.M.D)
        dates = []
        for y, m, d in re.findall(r"(\d{4})[.\-](\d{1,2})[.\-](\d{1,2})", raw_text):
            dates.append(f"{int(y):04d}-{int(m):02d}-{int(d):02d}")
        if not dates:
            return None

        event_start = dates[0]
        event_end = dates[1] if len(dates) >= 2 else event_start
        if event_end < today_str:
            return None

        target_m = re.search(r"교육대상\s+(.+?)(?:\s+자세히보기|$)", raw_text)
        target_age = target_m.group(1).strip()[:40] if target_m else "어린이 및 동반 가족"

        place_m = re.search(r"(?:전시장소|교육장소)\s+(.+?)(?:\s+전시작품|\s+교육대상|\s+참여작가|$)", raw_text)
        place_name = place_m.group(1).strip()[:45] if place_m else "포항시립미술관 (POMA)"

        img_tag = card.select_one("img")
        img_url = img_tag.get("src", "").strip() if img_tag else ""
        if img_url.startswith("/"):
            img_url = f"https://poma.pohang.go.kr{img_url}"

        full_url = f"https://poma.pohang.go.kr{href}" if href.startswith("/") else href
        label = "전시" if board_type == "exhibition" else "가족·어린이 교육"

        return ActivityItem(
            source_key="regional_museums_sports",
            source_name="포항시립미술관 (POMA)",
            title=f"[포항시립미술관] {title_part}",
            category="미술관체험",
            tags=["#포항시립미술관", "#POMA", "#포항", "#스페이스워크", "#어린이미술"],
            target_age=target_age,
            region="경북 포항시 북구 환호동",
            place_name=place_name,
            address="경상북도 포항시 북구 환호공원길 10",
            cost_type="무료",
            cost_info="포항시립미술관 무료 관람·참여",
            apply_start="",
            apply_end="",
            event_start=event_start,
            event_end=event_end,
            url=full_url,
            homepage_url=full_url,
            image_url=img_url or "https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
            description=f"[포항시립미술관 {label}] {raw_text[:320]}",
            is_ongoing=False,
            date_verified=True,
        )

    def scrape_poma(self) -> List[ActivityItem]:
        """포항시립미술관(POMA) 현재·예정 전시 및 가족교육 실시간 크롤링"""
        items: List[ActivityItem] = []
        today_str = kst_today().strftime("%Y-%m-%d")
        seen_urls = set()

        boards = [
            ("https://poma.pohang.go.kr/poma/bbs/board.php?bo_table=exhibition&ketime=current", "exhibition"),
            ("https://poma.pohang.go.kr/poma/bbs/board.php?bo_table=exhibition&ketime=future", "exhibition"),
            ("https://poma.pohang.go.kr/poma/bbs/board.php?bo_table=family", "family"),
        ]

        for board_url, board_type in boards:
            html = self.fetch_url(board_url)
            if not html:
                continue
            soup = BeautifulSoup(html, "html.parser")
            for a in soup.select('a[href*="wr_id="]'):
                href = a.get("href", "").strip()
                if not href or "comment" in href or href in seen_urls:
                    continue
                card = a.find_parent("li") or a.find_parent("tr") or (a.parent.parent if a.parent else a)
                if not card:
                    continue
                item = self.parse_poma_card(card, href, board_type, today_str)
                if item and item.url not in seen_urls:
                    seen_urls.add(href)
                    seen_urls.add(item.url)
                    items.append(item)

        if not items:
            items.append(ActivityItem(
                source_key=self.source_key,
                source_name="포항시립미술관 (POMA)",
                title="포항시립미술관(POMA) 기획전시 & 스페이스워크 연계 체험 (공식안내)",
                category="미술관체험",
                tags=["#포항시립미술관", "#POMA", "#포항", "#스페이스워크"],
                target_age="어린이 및 동반 가족",
                region="경북 포항시 북구 환호동",
                place_name="포항시립미술관 (환호공원)",
                address="경상북도 포항시 북구 환호공원길 10",
                cost_type="무료",
                cost_info="관람 무료 (교육 프로그램 사전 신청)",
                url="https://poma.pohang.go.kr/poma/",
                homepage_url="https://poma.pohang.go.kr/poma/",
                image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                description="포항 환호공원 내 위치한 포항시립미술관(POMA)의 기획전시 및 어린이·가족 교육 프로그램 공식 안내입니다.",
                is_ongoing=True,
            ))

        return items

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 경기·인천·포항 대표 문화시설 데이터 수집 시작...")
        items: List[ActivityItem] = []

        gcm_items = self.scrape_gcm()
        if not gcm_items:
            gcm_items = [ActivityItem(
                source_key=self.source_key,
                source_name="경기도어린이박물관 공식",
                title="경기도어린이박물관 상설체험 및 주말 가족 창의예술교실 (사전예약)",
                category="박물관체험",
                tags=["#경기도어린이박물관", "#용인", "#창의예술", "#어린이체험"],
                target_age="영유아 및 초등학생 가족",
                region="경기도 용인시 기흥구",
                place_name="경기도어린이박물관",
                address="경기도 용인시 기흥구 상갈로 6",
                cost_type="유료",
                cost_info="온라인 사전 100% 예약제 (입장료 4,000원 / 도민 50% 할인)",
                url="https://gcm.ggcf.kr/",
                homepage_url="https://gcm.ggcf.kr/",
                image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                description="경기문화재단 공식 홈페이지에서 사전 예약으로 운영되는 경기도 대표 어린이 전용 복합체험 박물관입니다.",
                is_ongoing=True,
            )]
        items.extend(gcm_items)

        items.extend(self.scrape_ggcf_museums())
        items.extend(self.scrape_poma())

        static_ongoing_places = [
            {
                "title": "국립현대미술관 과천 어린이미술관 인터랙티브 예술놀이 (상시예약)",
                "category": "미술관체험",
                "tags": ["#MMCA", "#어린이미술관", "#과천", "#현대미술체험"],
                "target_age": "어린이 및 동반 가족",
                "region": "경기도 과천시 광명로",
                "place_name": "국립현대미술관 과천 어린이미술관",
                "address": "경기도 과천시 광명로 313",
                "cost_type": "무료",
                "cost_info": "국립현대미술관 홈페이지 온라인 무료 예약",
                "source_name": "국립현대미술관 공식",
                "url": "https://www.mmca.go.kr/exhibitions/progressList.do",
                "description": "국립현대미술관 과천관 어린이미술관에서 현대미술 작품을 오감으로 체험하고 스스로 창작하는 상시 전시·교육 안내입니다.",
            },
            {
                "title": "인천어린이과학관 상설전시관 과학탐구 및 4D영상관 (상시예약)",
                "category": "과학관체험",
                "tags": ["#인천어린이과학관", "#계양구", "#과학실험", "#4D영상"],
                "target_age": "유아 및 초등학생",
                "region": "인천광역시 계양구",
                "place_name": "인천어린이과학관",
                "address": "인천광역시 계양구 방축로 21",
                "cost_type": "유료",
                "cost_info": "인천시설공단 온라인 예약 (어린이 2,000원, 어른 4,000원)",
                "source_name": "인천시설공단 공식",
                "url": "https://www.insiseol.or.kr/culture/icsmuseum/",
                "description": "인천시설공단 통합예약시스템에서 신청하는 기초과학, 도시과학, 환경과학 테마별 어린이 체험 전시관입니다.",
            },
            {
                "title": "국립생물자원관 생생채움 어린이 생태환경 체험전시 (상시운영)",
                "category": "과학관체험",
                "tags": ["#국립생물자원관", "#생생채움", "#생태체험", "#자연학습"],
                "target_age": "유아~초등학생 가족",
                "region": "인천광역시 서구 환경로",
                "place_name": "국립생물자원관 전시관",
                "address": "인천광역시 서구 환경로 42",
                "cost_type": "무료",
                "cost_info": "관람료 및 주차 무료 (교육프로그램 온라인 사전 신청)",
                "source_name": "국립생물자원관 공식",
                "url": "https://www.nibr.go.kr/",
                "description": "환경부 산하 국립생물자원관에서 운영하는 자생생물 표본 관찰 및 어린이 숲 생태 탐방 무료 전시·체험 프로그램입니다.",
            },
        ]

        for ev in static_ongoing_places:
            items.append(ActivityItem(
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
            ))

        logger.info(f"[{self.name}] 대표 문화시설 수집 완료: 총 {len(items)}건")
        return items
