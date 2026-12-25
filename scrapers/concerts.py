from datetime import datetime
import re
from typing import List, Optional
from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_today
from .base import BaseScraper, logger

_PROGRAM_TYPE_TOKENS = (
    "콩쿠르", "평가회", "마스터클래스", "캠프·페스티벌", "장학·영재", "기타 프로그램",
)
_INSTRUMENT_TOKENS = (
    "피아노", "성악", "바이올린", "실내악", "작곡", "관악", "현악",
    "플룻", "플루트", "첼로", "비올라", "클래식기타", "타악기", "국악",
    "동요", "하프", "오르간", "목관", "금관",
)


class ConcertsScraper(BaseScraper):
    """
    음악회 및 음악 콩쿠르 통합 수집기:
    - 클래식허브 (classichub.co.kr): 전국 피아노·성악·현악·관악·작곡 콩쿠르 실시간 크롤링
    - 성남아트센터, 롯데콘서트홀, 세종문화회관: 상시 예매 포털 연동 (is_ongoing=True)
    """

    def __init__(self):
        super().__init__(
            name="음악회·콩쿠르·키즈콘서트 (클래식허브·공식예매)",
            source_key="concerts"
        )

    @classmethod
    def parse_classichub_card(cls, card_a, today_str: str) -> Optional[ActivityItem]:
        """클래식허브 단일 콩쿠르 카드 <a> 파싱 (/programs/ 및 레거시 /events/ 호환)"""
        href = (card_a.get("href") or "").strip()
        if not (href.startswith("/programs/") or href.startswith("/events/")) or "?" in href or "test" in href.lower():
            return None

        raw_text = re.sub(r"\s+", " ", card_a.get_text(" ", strip=True)).strip()
        if len(raw_text) < 8 or "[테스트]" in raw_text or "테스트" in raw_text:
            return None

        if re.search(r"D\+\d+", raw_text) or any(
            closed in raw_text for closed in ("접수마감", "모집마감", "접수종료", "모집종료")
        ):
            return None

        if "주최/주관:" in raw_text:
            head, tail = [p.strip() for p in raw_text.split("주최/주관:", 1)]
        elif "주최:" in raw_text:
            head, tail = [p.strip() for p in raw_text.split("주최:", 1)]
        else:
            head, tail = raw_text, ""

        inst_tags: List[str] = []
        title_work = head
        changed = True
        while changed:
            changed = False
            for ptok in _PROGRAM_TYPE_TOKENS:
                if title_work.startswith(ptok + " ") and len(title_work) > len(ptok) + 3:
                    title_work = title_work[len(ptok):].strip()
                    changed = True
                    break
            if changed:
                continue
            for tok in _INSTRUMENT_TOKENS:
                if title_work.startswith(tok + " ") and len(title_work) > len(tok) + 3:
                    inst_tags.append(f"#{tok}")
                    title_work = title_work[len(tok):].strip()
                    changed = True
                    break

        title = re.split(
            r"\s+(?:\d{4}[.\-]\d{1,2}[.\-]\d{1,2}|\d{4}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일)",
            title_work,
        )[0].strip()
        title = re.sub(r"(?:\s+~|\s+오늘\s*마감|\s+D-\d+|\s+접수중|\s+접수예정)+\s*$", "", title).strip()
        if len(title) < 4 or cls.is_closed_announcement(title):
            return None
        if any(ex in title for ex in ("대학부 전용", "일반부 전용", "성인 전용")):
            return None

        dates = [
            f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
            for y, m, d in re.findall(r"(\d{4})[.\-](\d{1,2})[.\-](\d{1,2})", raw_text)
        ]

        # 신규 한글 날짜 형식(2026년 12월 1일 ~ 12월 25일 / ~ 2026년 12월 30일) 파싱
        if not dates:
            today_dt = datetime.strptime(today_str, "%Y-%m-%d").date()
            ko_parts = re.findall(r"(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일", raw_text)
            if ko_parts:
                last_year = today_dt.year
                for y_s, m_s, d_s in ko_parts:
                    m_i, d_i = int(m_s), int(d_s)
                    if y_s:
                        y_i = int(y_s)
                        last_year = y_i
                    else:
                        y_i = last_year
                        if today_dt.month >= 11 and m_i <= 2 and last_year == today_dt.year:
                            y_i += 1
                    try:
                        dates.append(f"{y_i:04d}-{m_i:02d}-{d_i:02d}")
                    except ValueError:
                        pass

        if len(dates) >= 2:
            apply_start, apply_end = dates[0], dates[1]
        elif len(dates) == 1:
            apply_start, apply_end = today_str, dates[0]
        else:
            return None

        if apply_end < today_str:
            return None

        organ = "클래식허브 등록기관"
        if tail:
            organ_part = re.split(
                r"\s*(?:\d{4}[.\-]\d{1,2}[.\-]\d{1,2}|\d{4}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일|~|오늘\s*마감|D-\d+)",
                tail,
            )[0].strip()
            if organ_part:
                organ = organ_part[:30]

        img_tag = card_a.select_one("img")
        img_url = img_tag.get("src", "").strip() if img_tag else ""
        if img_url.startswith("/"):
            img_url = f"https://www.classichub.co.kr{img_url}"
        if not img_url.startswith("http"):
            img_url = "https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico"

        tags = ["#음악콩쿠르", "#클래식허브"] + inst_tags
        if "AI" in title.upper():
            tags.append("#AI")

        return ActivityItem(
            source_key="concerts",
            source_name=f"클래식허브 ({organ})",
            title=title,
            category="음악공연",
            tags=list(dict.fromkeys(tags)),
            target_age="유치부·초등부·청소년 (부문별 상이)",
            region="서울 / 전국",
            place_name=f"{organ} (클래식허브)",
            address="서울 및 전국 콩쿠르 지정 공연장",
            cost_type="유료",
            cost_info="부문별 참가비 상이 (클래식허브 요강 확인)",
            apply_start=apply_start,
            apply_end=apply_end,
            event_start=apply_end,
            event_end=apply_end,
            url=f"https://www.classichub.co.kr{href}",
            image_url=img_url,
            description=f"{title}\n- 주최/주관: {organ}\n- 접수기간: {apply_start} ~ {apply_end}",
            is_ongoing=False,
            date_verified=True,
        )

    def scrape_classichub(self) -> List[ActivityItem]:
        """클래식허브 전국 음악 콩쿠르 실시간 HTML 크롤링 (/programs 우선, /events 폴백)"""
        items: List[ActivityItem] = []
        today_str = kst_today().strftime("%Y-%m-%d")
        seen_urls = set()

        for target_url, selector in (
            ("https://www.classichub.co.kr/programs?type=contest", 'a[href^="/programs/"]'),
            ("https://www.classichub.co.kr/events?type=contest", 'a[href^="/events/"]'),
        ):
            html = self.fetch_url(target_url)
            if not html:
                continue
            soup = BeautifulSoup(html, "html.parser")
            for card_a in soup.select(selector):
                item = self.parse_classichub_card(card_a, today_str)
                if item and item.url not in seen_urls and not any(x.title == item.title for x in items):
                    seen_urls.add(item.url)
                    items.append(item)
            if items:
                break

        self.enrich_items_links(items, max_workers=6, timeout=5)
        return items

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 클래식허브 실시간 콩쿠르 및 공식 예매 포털 수집 시작...")
        items: List[ActivityItem] = self.scrape_classichub()
        live_cnt = len(items)

        concert_events = [
            {
                "title": "성남아트센터 키즈 클래식 & 가족 음악회 공식 예매",
                "category": "음악공연",
                "tags": ["#성남아트센터", "#키즈클래식", "#오케스트라", "#어린이음악회"],
                "target_age": "5세 이상 및 온가족",
                "region": "경기도 성남시 분당구 야탑동",
                "place_name": "성남아트센터 콘서트홀",
                "address": "경기도 성남시 분당구 성남대로 808",
                "cost_type": "유료",
                "cost_info": "성남문화재단(성남아트센터) 공식 예매 포털 확인",
                "source_name": "성남아트센터 공식",
                "url": "https://www.snart.or.kr/main/main.do",
                "description": "성남문화재단 성남아트센터 공식 홈페이지에서 현재 진행 중인 어린이 음악회·오케스트라 공연 일정을 실시간 확인하고 예매할 수 있습니다.",
            },
            {
                "title": "롯데콘서트홀 키즈 시네마·가족 오케스트라 공식 예매",
                "category": "음악공연",
                "tags": ["#롯데콘서트홀", "#디즈니콘서트", "#지브리OST", "#가족음악회"],
                "target_age": "4세 이상 및 온가족",
                "region": "서울시 송파구 잠실동",
                "place_name": "롯데콘서트홀 (잠실 롯데월드몰 8층)",
                "address": "서울특별시 송파구 올림픽로 300",
                "cost_type": "유료",
                "cost_info": "롯데콘서트홀 공식 티켓 예매 포털 확인",
                "source_name": "롯데콘서트홀 공식",
                "url": "https://www.lotteconcerthall.com/kor/Performance/Program",
                "description": "롯데콘서트홀 공식 프로그램 페이지에서 애니메이션 OST 및 가족 클래식 공연 최신 일정을 확인하실 수 있습니다.",
            },
            {
                "title": "세종문화회관 꿈나무·어린이 가족공연 공식 예매",
                "category": "음악공연",
                "tags": ["#세종문화회관", "#꿈나무페스티벌", "#어린이공연"],
                "target_age": "전연령 (가족 단위)",
                "region": "서울시 종로구 세종대로",
                "place_name": "세종문화회관 대극장",
                "address": "서울특별시 종로구 세종대로 175",
                "cost_type": "유료",
                "cost_info": "세종문화회관 홈페이지 온라인 예매 확인",
                "source_name": "세종문화회관 공식",
                "url": "https://www.sejongpac.or.kr/kr/performance/main/list.do",
                "description": "세종문화회관 공식 공연 일정에서 청소년·어린이 오케스트라 및 가족 음악회 공연을 예매할 수 있습니다.",
            },
        ]

        items.extend(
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
            for ev in concert_events
        )

        logger.info(f"[{self.name}] 음악회·콩쿠르 수집 완료: 클래식허브 {live_cnt}건 + 공식포털 3건 -> 총 {len(items)}건")
        return items
