import re
from datetime import timedelta
from typing import List, Optional, Tuple
from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_today
from .base import BaseScraper, logger

_ADULT_EXCLUDE_KWS = [
    "대학생", "대학원", "취업", "창업", "멘토 모집", "멘토링", "서포터즈", "논문",
    "스포츠토토", "제조데이터", "l.l.m", "서비스 기획자", "직장인", "성인", "시니어",
    "여성백일장", "신인작품상", "신인상", "작가아카데미", "문예창작", "라이팅아카데미",
    "신입생", "편입생", "신.편입생", "대학문학상", "일반부 전용", "경력직",
    "오디션", "걸그룹", "보이그룹", "시인투데이", "월간 작품상", "학술 논문", "뷰티", "트롯",
    "문예지", "원고 공모", "설문조사", "만족도 조사", "청년 1인가구", "대학생·일반인 전용",
    "신인문학상", "공모 결과",
]

_KIDS_REQUIRED_KWS = [
    "어린이", "초등", "유치", "유아", "청소년", "아동", "학생", "키즈", "주니어",
    "가족", "동화", "동시", "그림", "미술", "사생", "포스터", "만화", "웹툰",
    "ai", "코딩", "로봇", "과학", "발명", "sw", "백일장", "독후감", "해커톤", "캐릭터",
]

_CK_PREFIX_RE = re.compile(
    r"^(?:사진[•·]영상[•·]영화제|미술[•·]디자인[•·]웹툰|문학[•·]글[•·]시나리오|"
    r"과학[•·]공학[•·]IT|학문[•·]과학[•·]IT|음악[•·]콩쿠르[•·]댄스|"
    r"아이디어[•·]기획|음악[•·]공연[•·]연예|게임[•·]소프트웨어|"
    r"건축[•·]인테리어|네이밍[•·]슬로건|기타)\s+"
)


class ContestsScraper(BaseScraper):
    """
    유소년·어린이·청소년 공모전·대회 7중 실시간 크롤러 엔진:
    1. 위비티 (wevity.com): 공식 어린이(cidx=31)·청소년(cidx=30) 타겟 필터 수집
    2. 콘테스트코리아 (contestkorea.com): 유치원·초등학생 타겟 필터 수집 (1~4페이지)
    3. 씽굿 (thinkcontest.com): 어린이·초등학생 공식 JSON API 수집
    4. 올콘 (all-con.co.kr): 청소년 공모전 JSON API 수집
    5. 알럽콘 (ilovecontest.com): 전국 유소년 미술/백일장/AI 공모전 수집
    6. 한국코드페어 (kcf.or.kr) · 소년한국일보 미술대회 (kidshankookgongmo.kr)
    - 마감(D+N, 마감, 종료) 및 날짜 미확인 항목 즉시 폐기
    """

    def __init__(self):
        super().__init__(
            name="어린이 미술·글짓기·AI 대회 (위비티·콘테스트코리아·씽굿·올콘·알럽콘)",
            source_key="contests"
        )

    @staticmethod
    def _is_adult_noise(title: str) -> bool:
        low = (title or "").lower()
        return any(kw in low for kw in _ADULT_EXCLUDE_KWS)

    @staticmethod
    def _parse_wevity_day(day_text: str, today) -> Optional[Tuple[str, str, bool]]:
        txt = re.sub(r'\s+', ' ', day_text or "").strip()
        if not txt:
            return None
        if re.search(r'D\+\d+', txt) or "종료" in txt:
            return None
        if "마감" in txt and "마감임박" not in txt:
            return None

        d_match = re.search(r'D-(\d+)', txt)
        if "접수예정" in txt:
            if not d_match:
                return None
            days_until_open = int(d_match.group(1))
            start_dt = today + timedelta(days=days_until_open)
            end_dt = start_dt + timedelta(days=30)
            return start_dt.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d"), True

        if d_match:
            days_left = int(d_match.group(1))
            end_dt = today + timedelta(days=days_left)
            return today.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d"), True

        if "D-Day" in txt or "D-0" in txt or "오늘마감" in txt:
            today_str = today.strftime("%Y-%m-%d")
            return today_str, today_str, True

        if "마감임박" in txt:
            end_dt = today + timedelta(days=1)
            return today.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d"), False

        return None

    @staticmethod
    def _parse_ilove_day(parent_text: str, today) -> Optional[Tuple[str, str, bool]]:
        txt = re.sub(r'\s+', ' ', parent_text or "").strip()
        if not txt:
            return None
        if re.search(r'D\+\d+', txt) or "종료" in txt:
            return None
        if "마감" in txt and "마감임박" not in txt:
            return None

        d_match = re.search(r'D-(\d+)', txt)
        if d_match:
            days_left = int(d_match.group(1))
            end_dt = today + timedelta(days=days_left)
            return today.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d"), True

        if "D-Day" in txt or "D-0" in txt:
            today_str = today.strftime("%Y-%m-%d")
            return today_str, today_str, True

        if "마감임박" in txt:
            end_dt = today + timedelta(days=1)
            return today.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d"), False

        return None

    @classmethod
    def parse_contestkorea_li(cls, li, today) -> Optional[ActivityItem]:
        """콘테스트코리아 단일 공모전 li 파싱 (유치원·초등학생 대상만 선별)"""
        a = li.select_one('a[href*="str_no="]')
        if not a:
            return None

        raw_text = re.sub(r"\s+", " ", li.get_text(" ", strip=True)).strip()
        if not raw_text or len(raw_text) < 12:
            return None

        if re.search(r"D\+\d+", raw_text) or "종료" in raw_text:
            return None
        if "마감" in raw_text and "마감임박" not in raw_text:
            return None

        # 대상 확인: 반드시 유치원 또는 초등학생 포함
        target_m = re.search(r"대상\s*\.\s*(.+?)(?:\s+접수|$)", raw_text)
        target_str = target_m.group(1).strip() if target_m else ""
        if not any(k in target_str for k in ("유치원", "초등학생")):
            return None

        title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
        title = _CK_PREFIX_RE.sub("", title).strip()
        if len(title) < 4 or cls.is_closed_announcement(title) or cls._is_adult_noise(title):
            return None

        low_all = f"{title} {raw_text}".lower()
        if any(ex in low_all for ex in ("오디션", "걸그룹", "보이그룹", "학술 논문", "신인상")):
            return None
        if not any(kw in low_all for kw in _KIDS_REQUIRED_KWS):
            return None

        # 접수 기간 MM.DD~MM.DD 파싱
        apply_start = ""
        apply_end = ""
        date_m = re.search(r"접수\s+(\d{1,2}\.\d{1,2})\s*~\s*(\d{1,2}\.\d{1,2})", raw_text)
        if date_m:
            apply_start = cls.parse_korean_date(date_m.group(1), ref_date=today)
            apply_end = cls.parse_korean_date(date_m.group(2), ref_date=today)
        if not apply_end:
            d_m = re.search(r"D-(\d+)", raw_text)
            if d_m:
                apply_start = today.strftime("%Y-%m-%d")
                apply_end = (today + timedelta(days=int(d_m.group(1)))).strftime("%Y-%m-%d")

        if not apply_end or apply_end < today.strftime("%Y-%m-%d"):
            return None

        organ_m = re.search(r"주최\s*\.\s*(.+?)\s+대상", raw_text)
        organ = organ_m.group(1).strip()[:30] if organ_m else "공식 주최사"

        href = a.get("href", "").strip()
        if href.startswith("http"):
            full_url = href
        elif href.startswith("/"):
            full_url = f"https://www.contestkorea.com{href}"
        else:
            full_url = f"https://www.contestkorea.com/sub/{href}"

        cost_type = "유료" if "유료" in raw_text else "무료"
        category, tags = cls._classify_contest(title)
        tags.extend(["#콘테스트코리아", f"#{organ}"])

        return ActivityItem(
            source_key="contests",
            source_name=f"콘테스트코리아 ({organ})",
            title=title,
            category=category,
            tags=tags,
            target_age="유치부·초등부 및 청소년",
            region="전국 / 온라인 접수",
            place_name=f"{organ} 공식 접수처",
            address="전국 온라인 접수",
            cost_type=cost_type,
            cost_info="공식 요강 참조 (유료/무료 구분)",
            apply_start=apply_start or today.strftime("%Y-%m-%d"),
            apply_end=apply_end,
            event_start=apply_end,
            event_end=apply_end,
            url=full_url,
            image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
            description=f"{title}\n- 주최: {organ}\n- 대상: {target_str[:60]}\n- 접수기간: {apply_start} ~ {apply_end}",
            date_verified=True,
        )

    def scrape_contestkorea(self, today) -> List[ActivityItem]:
        """콘테스트코리아 유치원·초등학생·청소년 타겟 실시간 크롤링"""
        items: List[ActivityItem] = []
        base_url = "https://www.contestkorea.com/sub/list.php?int_gbn=1&Txt_code1[0]=98&Txt_code1[1]=27&Txt_code1[2]=28&Txt_code1[3]=29"

        for page in (1, 2, 3, 4):
            url = f"{base_url}&page={page}"
            try:
                html = self.fetch_url(url)
                if not html:
                    continue
                soup = BeautifulSoup(html, "html.parser")
                for li in soup.select("div.list_style_2 > ul > li, ul.list_style_2 > li"):
                    item = self.parse_contestkorea_li(li, today)
                    if item and not any(x.title == item.title or x.url == item.url for x in items):
                        items.append(item)
            except Exception as e:
                logger.warning(f"[{self.name}] 콘테스트코리아 page={page} 오류: {e}")

        return items

    def scrape_wevity(self, today) -> List[ActivityItem]:
        items: List[ActivityItem] = []
        wevity_targets = [
            ("https://www.wevity.com/?c=find&s=1&gub=2&cidx=31&gp=1", "어린이·초등", True),
            ("https://www.wevity.com/?c=find&s=1&gub=2&cidx=31&gp=2", "어린이·초등", True),
            ("https://www.wevity.com/?c=find&s=1&gub=2&cidx=30&gp=1", "청소년·초중고", False),
            ("https://www.wevity.com/?c=find&s=1&gub=2&cidx=30&gp=2", "청소년·초중고", False),
            ("https://www.wevity.com/?c=find&s=1&gub=2&cidx=30&gp=3", "청소년·초중고", False),
        ]

        for target_url, target_label, is_kids_target in wevity_targets:
            try:
                html = self.fetch_url(target_url)
                if not html:
                    continue

                soup = BeautifulSoup(html, "html.parser")
                for li in soup.select("ul.list li"):
                    tit_el = li.select_one(".tit a")
                    if not tit_el:
                        continue

                    for badge in tit_el.select("span"):
                        badge.decompose()
                    title = tit_el.get_text(" ", strip=True)
                    title = re.sub(r'\s*(?:SPECIAL|IDEA|HOT|신규|대기업)+\s*$', '', title).strip()
                    title = re.sub(r'[\r\n\t]+', ' ', title).strip()
                    if len(title) < 5:
                        continue
                    if self.is_closed_announcement(title) or self._is_adult_noise(title):
                        continue

                    if not is_kids_target:
                        low = title.lower()
                        if not any(kw in low for kw in _KIDS_REQUIRED_KWS):
                            continue

                    href = tit_el.get("href", "").strip()
                    if href.startswith("?"):
                        full_url = f"https://www.wevity.com/{href}"
                    elif href.startswith("/"):
                        full_url = f"https://www.wevity.com{href}"
                    else:
                        full_url = href
                    if not full_url.startswith("http"):
                        continue

                    day_el = li.select_one(".day") or li.select_one(".dday")
                    day_text = day_el.get_text(" ", strip=True) if day_el else ""
                    parsed_dates = self._parse_wevity_day(day_text, today)
                    if not parsed_dates:
                        continue
                    apply_start, apply_end, date_verified = parsed_dates

                    if any(x.title == title or x.url == full_url for x in items):
                        continue

                    organ_el = li.select_one(".organ")
                    organ = organ_el.get_text(strip=True) if organ_el else "공식 주최사"

                    category, tags = self._classify_contest(title)
                    tags.extend(["#위비티", f"#{organ}"])

                    items.append(ActivityItem(
                        source_key=self.source_key,
                        source_name=f"위비티 ({organ})",
                        title=title,
                        category=category,
                        tags=tags,
                        target_age=target_label,
                        region="전국 / 온라인 접수",
                        place_name=f"{organ} 공식 온라인 접수처",
                        address="전국 온라인 접수",
                        cost_type="무료",
                        cost_info="공식 요강 참조 (대부분 참가비 무료)",
                        apply_start=apply_start,
                        apply_end=apply_end,
                        event_start=apply_end,
                        event_end=apply_end,
                        url=full_url,
                        image_url="https://www.wevity.com/images/common/logo.png",
                        description=f"{title}\n- 주최: {organ}\n- 대상: {target_label}\n- 접수 상태: {day_text}",
                        date_verified=date_verified,
                    ))
            except Exception as e:
                logger.warning(f"[{self.name}] 위비티 {target_url} 오류: {e}")

        return items

    def scrape_ilovecontest(self, today) -> List[ActivityItem]:
        items: List[ActivityItem] = []
        ilove_urls = [
            ("https://ilovecontest.com/bbs/board.php?bo_table=contest", "알럽콘 공모전"),
            ("https://ilovecontest.com/bbs/board.php?bo_table=contest_schedule_day", "알럽콘 백일장/대회"),
        ]

        for target_url, source_label in ilove_urls:
            try:
                html = self.fetch_url(target_url)
                if not html:
                    continue

                soup = BeautifulSoup(html, "html.parser")
                for a in soup.find_all("a"):
                    href = a.get("href", "")
                    if "wr_id=" not in href or "comment" in href:
                        continue

                    raw_text = a.get_text(" ", strip=True)
                    if not raw_text or len(raw_text) < 5:
                        continue

                    parent = a.find_parent("div") or a.find_parent("li") or a.find_parent("tr")
                    parent_text = parent.get_text(" ", strip=True) if parent else raw_text

                    parsed_dates = self._parse_ilove_day(parent_text, today)
                    if not parsed_dates:
                        continue
                    apply_start, apply_end, date_verified = parsed_dates

                    title = re.sub(r'(?:D[-+](?:Day|\d+)|마감임박|접수중|마감|종료)', '', raw_text).strip()
                    title = re.sub(r'[\r\n\t]+', ' ', title).strip()
                    if len(title) < 5:
                        continue

                    if self.is_closed_announcement(title) or self._is_adult_noise(title):
                        continue

                    low = title.lower()
                    if not any(kw in low for kw in _KIDS_REQUIRED_KWS):
                        continue

                    if href.startswith("http"):
                        full_url = href
                    elif href.startswith("/"):
                        full_url = f"https://ilovecontest.com{href}"
                    else:
                        full_url = f"https://ilovecontest.com/bbs/{href}"

                    if any(x.title == title or x.url == full_url for x in items):
                        continue

                    category, tags = self._classify_contest(title)
                    tags.append("#알럽콘")

                    items.append(ActivityItem(
                        source_key=self.source_key,
                        source_name=f"알럽콘 ({source_label})",
                        title=title,
                        category=category,
                        tags=tags,
                        target_age="유치부·초등부·청소년",
                        region="전국 / 온라인 접수",
                        place_name="알럽콘 공식 온라인 접수처",
                        address="전국 온라인 접수",
                        cost_type="무료",
                        cost_info="공식 요강 참조 (대부분 무료)",
                        apply_start=apply_start,
                        apply_end=apply_end,
                        event_start=apply_end,
                        event_end=apply_end,
                        url=full_url,
                        image_url="https://ilovecontest.com/img/logo.png",
                        description=f"{title} - 알럽콘 공식 공모전·백일장 세부 요강 및 온라인 접수 안내입니다.",
                        date_verified=date_verified,
                    ))
            except Exception as e:
                logger.warning(f"[{self.name}] 알럽콘 {target_url} 오류: {e}")

        return items

    @classmethod
    def parse_thinkcontest_row(cls, row: dict, today) -> Optional[ActivityItem]:
        """씽굿 JSON 단일 항목 파싱 (어린이·초등학생 진행/접수예정 대회 선별)"""
        if not isinstance(row, dict):
            return None
        process = (row.get("process") or "").strip()
        if process not in ("ING", "INGEND", "YET"):
            return None

        pk = row.get("contest_pk")
        if not pk:
            return None

        title = (row.get("program_nm") or "").replace("\ufeff", "")
        title = re.sub(r"^[^/]{0,30}//\s*", "", title)
        title = re.sub(r"\s+", " ", title).strip()
        if len(title) < 4 or cls.is_closed_announcement(title) or cls._is_adult_noise(title):
            return None

        qual = row.get("enter_qualified_nm") or ""
        if not any(k in qual for k in ("어린이", "초등학생")):
            return None

        field_nm = row.get("contest_field_nm") or ""
        low_combo = f"{title} {field_nm}".lower()
        is_promo = any(p in low_combo for p in ("이벤트", "설문", "네이밍", "슬로건"))
        if is_promo and not any(kw in low_combo for kw in _KIDS_REQUIRED_KWS):
            return None
        if not any(kw in low_combo for kw in _KIDS_REQUIRED_KWS) and not any(
            k in low_combo for k in ("콩쿠르", "올림피아드", "사진", "영상", "디자인")
        ):
            return None

        today_str = today.strftime("%Y-%m-%d")
        accept_dt = (row.get("accept_dt") or "").strip()
        finish_dt = (row.get("finish_dt") or "").strip()
        apply_start = accept_dt[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", accept_dt) else ""
        apply_end = finish_dt[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", finish_dt) else ""

        if not apply_end:
            rp = row.get("receive_period") or ""
            m_rp = re.search(r"(\d{4}-\d{2}-\d{2})\s*~\s*(\d{4}-\d{2}-\d{2})", rp)
            if m_rp:
                apply_start = apply_start or m_rp.group(1)
                apply_end = m_rp.group(2)

        if not apply_end or apply_end < today_str:
            return None

        organ = (row.get("host_company") or row.get("supervises_company") or "공식 주최사").strip()[:30]
        organ = re.sub(r"\s+", " ", organ)

        category, tags = cls._classify_contest(title)
        if any(k in title for k in ("콩쿠르", "콩쿨", "음악", "피아노", "성악", "동요")) and category not in ("AI코딩대회",):
            category = "음악공연"
            if "#음악콩쿠르" not in tags:
                tags.append("#음악콩쿠르")
        tags.extend(["#씽굿", f"#{organ}"])

        raw_hp = cls.normalize_http_url(row.get("hompage_url") or row.get("homepage_url") or "")
        hp_url, ap_url = "", ""
        if raw_hp:
            if any(k in raw_hp.lower() for k in ("/apply", "form", "forms.gle", "naver.me")):
                ap_url = raw_hp
            else:
                hp_url = raw_hp

        return ActivityItem(
            source_key="contests",
            source_name=f"씽굿 ({organ})",
            title=title,
            category=category,
            tags=tags,
            target_age="어린이·초등학생 및 청소년",
            region="전국 / 온라인 접수",
            place_name=f"{organ} 공식 접수처",
            address="전국 온라인 접수",
            cost_type="무료",
            cost_info="공식 요강 참조 (유료/무료 구분)",
            apply_start=apply_start or today_str,
            apply_end=apply_end,
            event_start=apply_end,
            event_end=apply_end,
            url=f"https://www.thinkcontest.com/thinkgood/user/contest/view.do?contest_pk={pk}",
            homepage_url=hp_url,
            apply_url=ap_url,
            image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
            description=f"{title}\n- 주최: {organ}\n- 분야: {field_nm}\n- 대상: {qual[:60]}\n- 접수기간: {apply_start or today_str} ~ {apply_end}",
            date_verified=True,
        )

    def scrape_thinkcontest(self, today) -> List[ActivityItem]:
        """씽굿 공식 JSON API 실시간 수집 (어린이·초등학생 접수중/접수예정)"""
        items: List[ActivityItem] = []
        url = "https://www.thinkcontest.com/thinkgood/user/contest/subList.do"
        headers = {
            "Content-Type": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://www.thinkcontest.com/thinkgood/user/contest/index.do",
        }
        seen_pks = set()

        for eq in ("PCQF001", "PCQF002"):
            for sp in ("ING", "YET"):
                for page in (1, 2, 3):
                    try:
                        res = self.session.post(
                            url,
                            json={
                                "recordsPerPage": 20,
                                "currentPageNo": page,
                                "enter_qualified": eq,
                                "searchProcess": sp,
                            },
                            headers=headers,
                            timeout=self.timeout,
                        )
                        if res.status_code != 200:
                            break
                        data = res.json()
                        rows = data.get("listJsonData") or []
                        if not rows:
                            break
                        for row in rows:
                            pk = row.get("contest_pk")
                            if pk in seen_pks:
                                continue
                            item = self.parse_thinkcontest_row(row, today)
                            if item and not any(x.title == item.title or x.url == item.url for x in items):
                                seen_pks.add(pk)
                                items.append(item)
                    except Exception as e:
                        logger.warning(f"[{self.name}] 씽굿 eq={eq} sp={sp} page={page} 오류: {e}")
                        break

        return items

    @classmethod
    def parse_allcon_row(cls, row: dict, today) -> Optional[ActivityItem]:
        """올콘 JSON 단일 항목 파싱"""
        if not isinstance(row, dict):
            return None
        cl_srl = str(row.get("cl_srl") or "").strip()
        if not cl_srl:
            return None

        title_html = row.get("cl_title") or ""
        title = re.sub(r"\s+", " ", BeautifulSoup(title_html, "html.parser").get_text(" ", strip=True)).strip()
        if len(title) < 4 or cls.is_closed_announcement(title):
            return None

        status_txt = re.sub(r"\s+", " ", BeautifulSoup(row.get("cl_status") or "", "html.parser").get_text(" ", strip=True))
        if re.search(r"D\+\d+", status_txt) or "종료" in status_txt:
            return None
        if "마감" in status_txt and "마감임박" not in status_txt:
            return None

        cate_txt = re.sub(r"\s+", " ", BeautifulSoup(row.get("cl_cate") or "", "html.parser").get_text(" ", strip=True))
        has_adult_only = any(a in cate_txt for a in ("대학생", "대학원생", "일반인"))
        has_youth_open = any(y in cate_txt for y in ("제한없음", "청소년", "초등학생", "어린이"))
        if has_adult_only and not has_youth_open:
            return None

        low_all = f"{title} {cate_txt}".lower()
        if cls._is_adult_noise(low_all):
            return None
        if not any(kw in low_all for kw in _KIDS_REQUIRED_KWS):
            return None

        cl_date = (row.get("cl_date") or "").strip()
        apply_start = ""
        apply_end = ""
        if "~" in cl_date:
            p1, p2 = [p.strip() for p in cl_date.split("~", 1)]
            apply_start = cls.parse_korean_date(p1, ref_date=today)
            apply_end = cls.parse_korean_date(p2, ref_date=today)

        today_str = today.strftime("%Y-%m-%d")
        if not apply_end or apply_end < today_str:
            return None

        organ = re.sub(r"\s+", " ", (row.get("cl_host") or "공식 주최사")).strip()[:30]
        category, tags = cls._classify_contest(title)
        tags.extend(["#올콘", f"#{organ}"])

        return ActivityItem(
            source_key="contests",
            source_name=f"올콘 ({organ})",
            title=title,
            category=category,
            tags=tags,
            target_age="어린이·청소년 및 가족",
            region="전국 / 온라인 접수",
            place_name=f"{organ} 공식 접수처",
            address="전국 온라인 접수",
            cost_type="무료",
            cost_info="공식 요강 참조",
            apply_start=apply_start or today_str,
            apply_end=apply_end,
            event_start=apply_end,
            event_end=apply_end,
            url=f"https://www.all-con.co.kr/view/contest/{cl_srl}",
            image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
            description=f"{title}\n- 주최: {organ}\n- 분류: {cate_txt}\n- 접수기간: {apply_start or today_str} ~ {apply_end}",
            date_verified=True,
        )

    def scrape_allcon(self, today) -> List[ActivityItem]:
        """올콘 청소년 공모전 AJAX JSON 실시간 수집 (1~4페이지)"""
        items: List[ActivityItem] = []
        url = "https://www.all-con.co.kr/page/ajax.contest_list.php"
        headers = {
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://www.all-con.co.kr/list/contest/3",
        }
        seen_srls = set()

        for page in (1, 2, 3, 4):
            try:
                res = self.session.post(
                    url,
                    data={"t": "3", "page": str(page), "sortname": "cl_order", "sortorder": "asc"},
                    headers=headers,
                    timeout=self.timeout,
                )
                if res.status_code != 200:
                    break
                rows = res.json().get("rows") or []
                if not rows:
                    break
                for row in rows:
                    srl = str(row.get("cl_srl") or "")
                    if srl in seen_srls:
                        continue
                    item = self.parse_allcon_row(row, today)
                    if item and not any(x.title == item.title or x.url == item.url for x in items):
                        seen_srls.add(srl)
                        items.append(item)
            except Exception as e:
                logger.warning(f"[{self.name}] 올콘 page={page} 오류: {e}")
                break

        return items

    def scrape_kcf(self, today) -> List[ActivityItem]:
        """한국코드페어(kcf.or.kr) 공지 실시간 수집 (접수/모집 진행중일 때만 포함)"""
        items: List[ActivityItem] = []
        today_str = today.strftime("%Y-%m-%d")
        html = self.fetch_url("https://www.kcf.or.kr/84")
        if not html:
            return items

        soup = BeautifulSoup(html, "html.parser")
        seen_urls = set()
        for a in soup.select('a[href*="bmode=view"]'):
            title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
            if len(title) < 6:
                continue
            if any(x in title for x in ("결과", "수상", "확정자", "시상식", "면접", "시간표")):
                continue
            if self.is_closed_announcement(title):
                continue
            if not any(k in title for k in ("모집", "접수", "개최", "요강", "안내")):
                continue

            href = a.get("href", "").strip()
            full_url = f"https://www.kcf.or.kr{href}" if href.startswith("/") else href
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            detail_html = self.fetch_url(full_url)
            if not detail_html:
                continue
            d_txt = BeautifulSoup(detail_html, "html.parser").get_text(" ", strip=True)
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

            apply_end = future_dates[-1]
            items.append(ActivityItem(
                source_key=self.source_key,
                source_name="한국코드페어 공식",
                title=f"[한국코드페어] {title}",
                category="AI코딩대회",
                tags=["#한국코드페어", "#SW공모전", "#AI코딩대회", "#과기정통부"],
                target_age="초·중·고등학생 (청소년)",
                region="전국 / 온라인 접수",
                place_name="한국코드페어 공식 포털",
                address="전국 온라인 접수",
                cost_type="무료",
                cost_info="과기정통부 주최 무료 참가",
                apply_start=today_str,
                apply_end=apply_end,
                event_start=apply_end,
                event_end=apply_end,
                url=full_url,
                image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
                description=f"{title}\n- 출처: 한국코드페어(KCF)\n- 확인된 마감/일정일: {apply_end}",
                date_verified=True,
            ))
            if len(items) >= 3:
                break

        return items

    def scrape_kidshankook(self, today) -> List[ActivityItem]:
        """소년한국일보 미술대회 공식 접수처 실시간 확인 (접수 기간 내에만 포함)"""
        items: List[ActivityItem] = []
        today_str = today.strftime("%Y-%m-%d")
        html = self.fetch_url("https://kidshankookgongmo.kr/")
        if not html:
            return items

        txt = re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
        m_title = re.search(r"(제\s*\d+회\s*소년한국일보\s*미술대회)", txt)
        m_period = re.search(
            r"접수기간\s*(\d{4}년\s*\d{1,2}월\s*\d{1,2}일)[^~]*~\s*((?:\d{4}년\s*)?\d{1,2}월\s*\d{1,2}일)",
            txt,
        )
        if not (m_title and m_period):
            return items

        title = re.sub(r"\s+", " ", m_title.group(1)).strip()
        if self.is_closed_announcement(title):
            return items

        apply_start = self.parse_korean_date(m_period.group(1), ref_date=today)
        end_raw = m_period.group(2)
        if "년" not in end_raw and apply_start:
            end_raw = f"{apply_start[:4]}년 {end_raw}"
        apply_end = self.parse_korean_date(end_raw, ref_date=today)

        if not apply_end or apply_end < today_str:
            return items

        items.append(ActivityItem(
            source_key=self.source_key,
            source_name="소년한국일보 공모전",
            title=title,
            category="미술글짓기",
            tags=["#소년한국일보", "#어린이미술대회", "#그림대회", "#전국공모전"],
            target_age="유치원·초등학생",
            region="전국 / 온라인 접수",
            place_name="소년한국일보 미술대회 공식 사이트",
            address="전국 온라인·우편 접수",
            cost_type="무료",
            cost_info="공식 요강 참조",
            apply_start=apply_start or today_str,
            apply_end=apply_end,
            event_start=apply_end,
            event_end=apply_end,
            url="https://kidshankookgongmo.kr/",
            image_url="https://ssl.pstatic.net/sstatic/search/favicon/favicon_191118_pc.ico",
            description=f"{title}\n- 접수기간: {apply_start} ~ {apply_end}",
            date_verified=True,
        ))
        return items

    def scrape(self) -> List[ActivityItem]:
        logger.info(f"[{self.name}] 위비티·콘테스트코리아·씽굿·올콘·알럽콘 실시간 크롤링 시작...")
        today = kst_today()
        wevity_items = self.scrape_wevity(today)
        ck_items = self.scrape_contestkorea(today)
        think_items = self.scrape_thinkcontest(today)
        allcon_items = self.scrape_allcon(today)
        ilove_items = self.scrape_ilovecontest(today)
        kcf_items = self.scrape_kcf(today)
        shankook_items = self.scrape_kidshankook(today)

        items: List[ActivityItem] = []
        for it in wevity_items + ck_items + think_items + allcon_items + ilove_items + kcf_items + shankook_items:
            if not any(x.title == it.title or x.url == it.url for x in items):
                items.append(it)

        # 위비티·콘테스트코리아·올콘 등 공식 홈페이지/온라인 접수 링크 미보유 항목 병렬 추출
        to_enrich = [it for it in items if not it.homepage_url and not it.apply_url]
        self.enrich_items_links(to_enrich, max_workers=8, timeout=5)

        logger.info(
            f"[{self.name}] 실시간 공모전 수집 완료: 위비티 {len(wevity_items)}건, "
            f"콘테스트코리아 {len(ck_items)}건, 씽굿 {len(think_items)}건, "
            f"올콘 {len(allcon_items)}건, 알럽콘 {len(ilove_items)}건, "
            f"KCF {len(kcf_items)}건, 소년한국일보 {len(shankook_items)}건 -> 총 {len(items)}건"
        )
        return items

    @staticmethod
    def _classify_contest(title: str):
        category = "미술글짓기"
        tags = ["#전국공모전", "#공식접수"]

        if any(kw in title.upper() for kw in ["AI", "인공지능", "코딩", "소프트웨어", "SW", "디지털", "로봇", "앱", "과학", "수소", "발명", "해커톤", "창의력"]):
            category = "AI코딩대회"
            tags += ["#AI대회", "#SW코딩대회", "#과학창작"]
        elif any(kw in title for kw in ["미술", "그림", "그리기", "포스터", "웹툰", "만화", "사생", "사진", "디자인", "일러스트", "캐릭터"]):
            category = "미술글짓기"
            tags += ["#어린이그림대회", "#미술공모전", "#그림그리기"]
        elif any(kw in title for kw in ["백일장", "글짓기", "독후감", "문학", "스토리", "시", "수필", "동시", "산문", "독서", "에세이", "동요", "콩쿠르"]):
            category = "미술글짓기"
            tags += ["#창작문학", "#글짓기대회", "#백일장"]

        return category, tags
