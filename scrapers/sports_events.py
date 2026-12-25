import re
from datetime import date, datetime, timedelta
from typing import List, Optional
from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_today
from .base import BaseScraper, logger

_KIDS_RUN_KWS = (
    "5km", "5k", "4km", "4k", "3km", "3k", "걷기", "가족", "키즈",
    "어린이", "패밀리", "커플", "청소년", "유소년",
)
_RUN_EXCLUDE_KWS = ("대회취소", "취소", "울트라", "100km")
_TAEKWONDO_EXCLUDE_KWS = (
    "심판", "국군", "실업", "대학", "일반부", "교육과정", "강습회", "지도자", "용품",
    "평생교육원", "학점은행제", "신입생", "모집요강", "성료", "결과", "대진표", "합격", "선발오디션",
    "유니버시아드", "국가대표", "성인",
)


class SportsEventsScraper(BaseScraper):
    """
    스포츠·태권도·가족마라톤 실시간 크롤러 & 공식 협회 포털 통합기:
    - 마라톤온라인 (roadrun.co.kr): 5km·걷기·가족·어린이 참여 가능 전국/수도권 대회 실시간 수집
    - 대한태권도협회 (koreataekwondo.co.kr) & 경기도태권도협회 (kgta.org): 유소년·초등 태권도 대회 실시간 수집
    - 대한태권도협회·성남도시개발공사·대한줄넘기협회: 상시운영 공식 포털 안내 (is_ongoing=True)
    """

    def __init__(self):
        super().__init__(
            name="스포츠·태권도·가족마라톤 (실시간·공식협회)",
            source_key="sports_events"
        )

    @staticmethod
    def _infer_region(place: str, title: str) -> str:
        text = f"{place} {title}"
        if "성남" in text or "탄천" in text:
            return "경기도 성남시"
        if any(k in text for k in ("인천", "송도", "영종", "청라")):
            return "인천광역시"
        if "포항" in text:
            return "경북 포항시"
        if any(k in text for k in ("서울", "한강", "상암", "여의도", "잠실", "뚝섬", "올림픽", "마포", "영등포", "고척", "미사")):
            return "서울특별시"
        if any(k in text for k in (
            "전북", "전주", "여수", "전남", "부산", "대구", "광주", "대전", "울산",
            "제주", "강원", "충남", "충북", "경남", "경북", "세종",
        )):
            return "전국"
        if "경기도" in text or re.search(r"경기(?!장)", text) or any(k in text for k in (
            "수원", "용인", "하남", "화성", "고양", "일산", "광명", "안양",
            "시흥", "부천", "김포", "파주", "안산", "평택", "의정부", "남양주", "과천", "구리",
        )):
            return "경기도"
        return "전국"

    @classmethod
    def parse_roadrun_row(cls, tr, target_year: int, today: date) -> Optional[ActivityItem]:
        """마라톤온라인 테이블 행 파싱 (어린이·가족 참여 가능 5km/걷기/키즈런 선별)"""
        a = tr.select_one('a[href*="view.php?no="]')
        if not a:
            return None

        tds = [re.sub(r"\s+", " ", td.get_text(" ", strip=True)) for td in tr.find_all("td")]
        if len(tds) < 4:
            return None

        m_date = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})", tds[0])
        if not m_date:
            return None

        try:
            ev_dt = date(target_year, int(m_date.group(1)), int(m_date.group(2)))
        except ValueError:
            return None

        max_dt = today + timedelta(days=120)
        if ev_dt < today or ev_dt > max_dt:
            return None

        title_and_dist = tds[1].strip()
        place = tds[2].strip()
        organ = re.sub(r"☎.*$", "", tds[3]).strip()[:30] or "대회 조직위원회"

        if not title_and_dist or len(title_and_dist) < 4:
            return None
        if any(ex in title_and_dist for ex in _RUN_EXCLUDE_KWS) or cls.is_closed_announcement(title_and_dist):
            return None

        low = title_and_dist.lower()
        if not any(kw in low for kw in _KIDS_RUN_KWS):
            return None

        m_no = re.search(r"view\.php\?no=(\d+)", a.get("href", ""))
        if not m_no:
            return None

        region = cls._infer_region(place, title_and_dist)
        ev_str = ev_dt.strftime("%Y-%m-%d")

        return ActivityItem(
            source_key="sports_events",
            source_name=f"마라톤온라인 ({organ})",
            title=title_and_dist,
            category="스포츠대회",
            tags=["#가족마라톤", "#어린이러닝", "#5km", "#걷기대회", "#마라톤온라인"],
            target_age="어린이·온가족 (5km/걷기 코스)",
            region=region,
            place_name=place or region,
            address=place or region,
            cost_type="유료",
            cost_info="대회별 참가비 상이 (상세 페이지 확인)",
            apply_start="",
            apply_end="",
            event_start=ev_str,
            event_end=ev_str,
            url=f"http://www.roadrun.co.kr/schedule/view.php?no={m_no.group(1)}",
            image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
            description=f"{title_and_dist}\n- 대회일: {ev_str} {tds[0]}\n- 장소: {place}\n- 주최: {organ}",
            is_ongoing=False,
            date_verified=True,
        )

    def scrape_roadrun(self, today: date) -> List[ActivityItem]:
        """마라톤온라인 올해 및 내년 상반기 가족·키즈 러닝 일정 수집"""
        items: List[ActivityItem] = []
        targets = [
            ("http://www.roadrun.co.kr/schedule/list.php", today.year),
            (f"http://www.roadrun.co.kr/schedule/list.php?syear_key={today.year + 1}", today.year + 1),
        ]

        seen_urls = set()
        for url, year in targets:
            html = self.fetch_url(url)
            if not html:
                continue
            soup = BeautifulSoup(html, "html.parser")
            for tr in soup.select("tr"):
                item = self.parse_roadrun_row(tr, year, today)
                if item and item.url not in seen_urls:
                    seen_urls.add(item.url)
                    items.append(item)

        items.sort(
            key=lambda it: (
                0 if any(r in it.region for r in ("성남", "경기", "서울", "인천", "포항")) else 1,
                it.event_start or "9999-99-99",
                it.title,
            )
        )
        selected = items[:20]
        self.enrich_items_links(selected, max_workers=6, timeout=5, encoding="euc-kr")
        return selected

    def scrape_kta(self, today: date) -> List[ActivityItem]:
        """대한태권도협회 연간일정(/e001) 및 연맹/시도 공지(/f002) 실시간 수집"""
        items: List[ActivityItem] = []
        today_str = today.strftime("%Y-%m-%d")

        # 1. 연간일정(/e001)
        html_sched = self.fetch_url("https://www.koreataekwondo.co.kr/e001")
        if html_sched:
            soup = BeautifulSoup(html_sched, "html.parser")
            cur_title, cur_place = "", ""
            for tr in soup.select("tr"):
                txt = re.sub(r"\s+", " ", tr.get_text(" ", strip=True)).strip()
                if txt.startswith("행사명"):
                    cur_title = re.sub(r"^행사명\s*", "", txt).strip()
                    cur_place = ""
                elif txt.startswith("장 소") or txt.startswith("장소"):
                    cur_place = re.sub(r"^장\s*소\s*", "", txt).strip()
                elif (txt.startswith("날 짜") or txt.startswith("날짜")) and cur_title:
                    date_body = re.sub(r"^날\s*짜\s*", "", txt).strip()
                    if not any(ex in cur_title for ex in _TAEKWONDO_EXCLUDE_KWS) and not self.is_closed_announcement(cur_title):
                        pairs = re.findall(r"(\d{2})-(\d{2})", date_body)
                        if pairs:
                            y_base = today.year + 1 if (f"{today.year + 1}" in cur_title) else today.year
                            try:
                                s_dt = date(y_base, int(pairs[0][0]), int(pairs[0][1]))
                                e_dt = date(y_base, int(pairs[-1][0]), int(pairs[-1][1]))
                                if e_dt >= today:
                                    items.append(ActivityItem(
                                        source_key=self.source_key,
                                        source_name="대한태권도협회 (연간일정)",
                                        title=cur_title,
                                        category="스포츠대회",
                                        tags=["#대한태권도협회", "#태권도대회", "#유소년태권도"],
                                        target_age="어린이·청소년 (대회별 상이)",
                                        region=self._infer_region(cur_place, cur_title),
                                        place_name=cur_place or "대한태권도협회 지정 경기장",
                                        address=cur_place or "전국 대회장",
                                        cost_type="무료",
                                        cost_info="관람 무료 (협회 연간일정 확인)",
                                        event_start=s_dt.strftime("%Y-%m-%d"),
                                        event_end=e_dt.strftime("%Y-%m-%d"),
                                        url="https://www.koreataekwondo.co.kr/e001",
                                        image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                                        description=f"{cur_title}\n- 장소: {cur_place}\n- 일정: {s_dt} ~ {e_dt}",
                                        is_ongoing=False,
                                        date_verified=True,
                                    ))
                            except ValueError:
                                pass
                    cur_title, cur_place = "", ""

        # 2. 시도지부 및 연맹 공지(/f002) - 최근 21일 이내 초등/유소년 대회 공고
        html_f002 = self.fetch_url("https://www.koreataekwondo.co.kr/f002")
        if html_f002:
            soup = BeautifulSoup(html_f002, "html.parser")
            cutoff_str = (today - timedelta(days=21)).strftime("%Y-%m-%d")
            for tr in soup.select("tr"):
                row_txt = re.sub(r"\s+", " ", tr.get_text(" ", strip=True)).strip()
                m_dt = re.search(r"(\d{4}-\d{2}-\d{2})", row_txt)
                a = tr.find("a", href=True)
                if not (m_dt and a):
                    continue
                write_date = m_dt.group(1)
                if write_date < cutoff_str:
                    continue
                title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
                if len(title) < 5 or any(ex in title for ex in _TAEKWONDO_EXCLUDE_KWS):
                    continue
                if self.is_closed_announcement(title):
                    continue
                if not any(k in title for k in ("초등", "어린이", "유소년", "청소년", "태권도대회", "품새", "격파")):
                    continue
                if any(x.title == title for x in items):
                    continue

                items.append(ActivityItem(
                    source_key=self.source_key,
                    source_name="대한태권도협회 (연맹공지)",
                    title=title,
                    category="스포츠대회",
                    tags=["#대한태권도협회", "#초등태권도", "#태권도대회"],
                    target_age="초등학생 및 유소년",
                    region=self._infer_region("", title),
                    place_name="대한태권도협회 시도·연맹 공지",
                    address="협회 공지 참조",
                    cost_type="무료",
                    cost_info="대회 관람 무료 (공지 요강 확인)",
                    apply_start=write_date,
                    url="https://www.koreataekwondo.co.kr/f002",
                    image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                    description=f"{title}\n- 공지일: {write_date}\n- 대한태권도협회 시도지부·연맹 공지사항에서 세부 요강을 확인하세요.",
                    is_ongoing=False,
                    date_verified=False,
                ))
                if len(items) >= 5:
                    break

        return [it for it in items if not it.event_end or it.event_end >= today_str]

    def scrape_kgta(self, today: date) -> List[ActivityItem]:
        """경기도태권도협회(/41) 대회 공지 실시간 수집 (미래 일정 확인 시만 포함)"""
        items: List[ActivityItem] = []
        today_str = today.strftime("%Y-%m-%d")
        html = self.fetch_url("https://www.kgta.org/41")
        if not html:
            return items

        soup = BeautifulSoup(html, "html.parser")
        candidates = []
        seen_idx = set()
        for a in soup.select('a[href*="bmode=view"][href*="idx="]'):
            title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
            title = re.sub(r"^공지\s+", "", title).strip()
            if len(title) < 6 or title == "게시판 썸네일":
                continue
            if any(ex in title for ex in _TAEKWONDO_EXCLUDE_KWS) or self.is_closed_announcement(title):
                continue
            m_idx = re.search(r"idx=(\d+)", a.get("href", ""))
            if not m_idx or m_idx.group(1) in seen_idx:
                continue
            seen_idx.add(m_idx.group(1))
            candidates.append((m_idx.group(1), title))
            if len(candidates) >= 5:
                break

        for idx, title in candidates:
            detail_url = f"https://www.kgta.org/41/?bmode=view&idx={idx}"
            d_html = self.fetch_url(detail_url)
            if not d_html:
                continue
            d_txt = BeautifulSoup(d_html, "html.parser").get_text(" ", strip=True)
            if self.is_closed_announcement(title, d_txt):
                continue
            found_dates = []
            for m in re.findall(r"(202[6-9]\s*[.\-년]\s*\d{1,2}\s*[.\-월]\s*\d{1,2})", d_txt):
                nd = self.parse_korean_date(m, ref_date=today)
                if nd:
                    found_dates.append(nd)
            future_dates = sorted(d for d in set(found_dates) if d >= today_str)
            if not future_dates:
                continue

            ev_start = future_dates[0]
            ev_end = future_dates[-1]
            items.append(ActivityItem(
                source_key=self.source_key,
                source_name="경기도태권도협회 공식",
                title=title,
                category="스포츠대회",
                tags=["#경기도태권도협회", "#경기도", "#태권도대회", "#유소년스포츠"],
                target_age="유치부·초등부·청소년",
                region="경기도",
                place_name="경기도태권도협회 지정 경기장",
                address="경기도 관내 대회장",
                cost_type="무료",
                cost_info="관람 무료 (협회 요강 확인)",
                event_start=ev_start,
                event_end=ev_end,
                url=detail_url,
                image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                description=f"{title}\n- 확인된 일정: {ev_start} ~ {ev_end}",
                is_ongoing=False,
                date_verified=True,
            ))

        return items

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 마라톤온라인·태권도협회 실시간 수집 및 공식 포털 구성...")
        today = kst_today()

        roadrun_items = self.scrape_roadrun(today)
        kta_items = self.scrape_kta(today)
        kgta_items = self.scrape_kgta(today)

        sports_portals = [
            {
                "title": "대한태권도협회 전국 태권도 대회 & 시범공연 공식 일정",
                "category": "스포츠대회",
                "tags": ["#태권도격파대회", "#대한태권도협회", "#태권도시범", "#무료관람"],
                "target_age": "유소년~성인 (관람 전연령)",
                "region": "경기도 성남시 / 전국",
                "place_name": "대한태권도협회 공식 대회장",
                "address": "서울특별시 송파구 올림픽로 424 (협회)",
                "cost_type": "무료",
                "cost_info": "대회별 무료 관람 안내 (협회 공식 일정 확인)",
                "source_name": "대한태권도협회 공식",
                "url": "https://www.koreataekwondo.co.kr/",
                "description": "대한태권도협회 공식 홈페이지에서 전국 유소년·성인 격파·품새·겨루기 대회 및 시범공연 일정을 확인할 수 있습니다.",
            },
            {
                "title": "성남도시개발공사 탄천·성남종합운동장 유소년 수영·체육 강좌",
                "category": "스포츠대회",
                "tags": ["#탄천종합운동장", "#성남수영장", "#성남도시개발공사", "#유소년스포츠"],
                "target_age": "초등학생 및 유소년 가족",
                "region": "경기도 성남시 분당구 야탑동",
                "place_name": "탄천종합운동장 실내수영장",
                "address": "경기도 성남시 분당구 탄천로 215",
                "cost_type": "유료",
                "cost_info": "성남도시개발공사 공식 홈페이지 강좌·행사 안내 확인",
                "source_name": "성남도시개발공사 공식",
                "url": "https://www.isdc.co.kr/",
                "description": "성남도시개발공사 공식 포털에서 탄천종합운동장 및 성남종합운동장의 유소년 수영·체육 프로그램 및 대회 일정을 확인합니다.",
            },
            {
                "title": "대한민국 줄넘기협회 전국 줄넘기 대회 & 시범단 일정",
                "category": "스포츠대회",
                "tags": ["#음악줄넘기", "#더블더치", "#대한줄넘기협회", "#가족체육"],
                "target_age": "전연령 (어린이 및 학부모)",
                "region": "서울·경기 및 전국",
                "place_name": "대한줄넘기협회 공식 대회장",
                "address": "경기도 성남·서울 일대 대회장",
                "cost_type": "무료",
                "cost_info": "행사별 관람 안내 (협회 공식 공지 확인)",
                "source_name": "대한줄넘기협회 공식",
                "url": "https://www.jumprope.co.kr/",
                "description": "대한줄넘기협회 공식 사이트에서 음악줄넘기·더블더치 대회 및 시범공연 최신 일정을 확인할 수 있습니다.",
            },
        ]

        portal_items = [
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
            for ev in sports_portals
        ]

        items = roadrun_items + kta_items + kgta_items + portal_items
        logger.info(
            f"[{self.name}] 스포츠 수집 완료: 마라톤온라인 {len(roadrun_items)}건, "
            f"대한태권도 {len(kta_items)}건, 경기태권도 {len(kgta_items)}건, 공식포털 {len(portal_items)}건 -> 총 {len(items)}건"
        )
        return items
