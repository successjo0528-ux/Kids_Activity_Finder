import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bs4 import BeautifulSoup
from core.models import ActivityItem, kst_now, kst_today
from core.deduplicator import ActivityDeduplicator
from core import storage
from scrapers.base import BaseScraper
from scrapers.contests import ContestsScraper
from scrapers.seongnam_lib import SeongnamLibraryScraper
from scrapers.seoul_yeyak import SeoulYeyakScraper
from scrapers.regional_museums_sports import RegionalMuseumsSportsScraper
from scrapers.concerts import ConcertsScraper
from scrapers.sports_events import SportsEventsScraper
from scrapers.gwacheon_sci import GwacheonScienceScraper


class TestActivityModels(unittest.TestCase):
    def test_status_transitions_kst(self):
        today = kst_today()
        tomorrow = (today + timedelta(days=1)).isoformat()
        in_2d = (today + timedelta(days=2)).isoformat()
        in_10d = (today + timedelta(days=10)).isoformat()
        yesterday = (today - timedelta(days=1)).isoformat()

        upcoming = ActivityItem("k", "s", "미래접수", apply_start=tomorrow, apply_end=in_10d)
        self.assertEqual(upcoming.status, "접수예정")
        self.assertEqual(upcoming.d_day, "D-1")

        today_close = ActivityItem("k", "s", "오늘마감", apply_start=yesterday, apply_end=today.isoformat())
        self.assertEqual(today_close.status, "마감임박")
        self.assertEqual(today_close.d_day, "오늘마감")

        urgent = ActivityItem("k", "s", "임박", apply_start=yesterday, apply_end=in_2d)
        self.assertEqual(urgent.status, "마감임박")
        self.assertEqual(urgent.d_day, "D-2")

        expired = ActivityItem("k", "s", "지남", apply_start=yesterday, apply_end=yesterday)
        self.assertEqual(expired.status, "마감")

        multiday = ActivityItem("k", "s", "다일간전시", event_start=yesterday, event_end=in_2d)
        self.assertEqual(multiday.status, "진행중")
        self.assertEqual(multiday.d_day, "진행중")

        ended_event = ActivityItem("k", "s", "종료전시", event_start=yesterday, event_end=yesterday)
        self.assertEqual(ended_event.status, "종료")

        ongoing = ActivityItem("k", "s", "상설관", is_ongoing=True)
        self.assertEqual(ongoing.status, "상시운영")
        self.assertEqual(ongoing.d_day, "상시")

        unverified = ActivityItem("k", "s", "날짜미상", date_verified=False)
        self.assertEqual(unverified.status, "일정확인")
        self.assertEqual(unverified.d_day, "상세확인")


class TestClosureAndDeduplication(unittest.TestCase):
    def test_closed_patterns(self):
        self.assertTrue(BaseScraper.is_closed_announcement("[마감] 어린이 코딩교실"))
        self.assertTrue(BaseScraper.is_closed_announcement("겨울방학 특강 (선착순 마감)"))
        self.assertTrue(BaseScraper.is_closed_announcement("청소년 AI 대회 성료"))
        self.assertTrue(BaseScraper.is_closed_announcement("글짓기 대회 대상 수상"))
        self.assertTrue(BaseScraper.is_closed_announcement("제목", "접수가 마감되었습니다."))
        self.assertFalse(BaseScraper.is_closed_announcement("어린이 미술대회 마감임박"))
        self.assertFalse(BaseScraper.is_closed_announcement("사전등록 마감 시 무료입장"))

    def test_wevity_and_ilove_day_parser(self):
        today = date(2026, 12, 20)
        self.assertIsNone(ContestsScraper._parse_wevity_day("D+3 마감", today))
        self.assertIsNone(ContestsScraper._parse_wevity_day("접수종료", today))
        self.assertIsNone(ContestsScraper._parse_wevity_day("모집마감", today))
        self.assertIsNone(ContestsScraper._parse_wevity_day("알수없음", today))

        res = ContestsScraper._parse_wevity_day("D-5 접수중", today)
        self.assertEqual(res, ("2026-12-20", "2026-12-25", True))

        up = ContestsScraper._parse_wevity_day("D-7 접수예정", today)
        self.assertEqual(up, ("2026-12-27", "2027-01-26", True))

        self.assertIsNone(ContestsScraper._parse_ilove_day("대회명 D+2", today))
        self.assertIsNone(ContestsScraper._parse_ilove_day("대회명 마감", today))
        self.assertEqual(ContestsScraper._parse_ilove_day("대회명 D-10", today), ("2026-12-20", "2026-12-30", True))

    def test_deduplicator_counts_exact_and_year_norm(self):
        self.assertEqual(
            ActivityDeduplicator.normalize_title("2026 키즈 페스타"),
            ActivityDeduplicator.normalize_title("2028 키즈 페스타"),
        )
        a = ActivityItem("k", "s", "동일행사", url="https://example.com/1", description="짧음")
        b = ActivityItem("k", "s", "동일행사", url="https://example.com/1", description="더 긴 설명입니다")
        unique, removed = ActivityDeduplicator.deduplicate([a, b])
        self.assertEqual(len(unique), 1)
        self.assertEqual(removed, 1)
        self.assertEqual(unique[0].description, "더 긴 설명입니다")


class TestSeongnamLibAndStorage(unittest.TestCase):
    def test_library_text_date_parsing_and_no_fake_20d(self):
        lib = SeongnamLibraryScraper()
        sample_text = (
            "1. 우주과학특강\n"
            "🌟 일\xa0 시:\n"
            "2026. 12. 28.(월) 14:00\n"
            "🌟 장\xa0 소: 중원어린이도서관 3층 꿈나무극장\n"
            "🌟 대\xa0 상: 초등 4학년 이상\n"
            "🌟 신\xa0 청: 성남시 배움숲 선착순 / 2026. 12. 21.(월) ~ 2026. 12. 26.(토)\n"
        )
        parsed = lib._extract_dates_from_text(sample_text, ref_date=date(2026, 12, 20))
        self.assertEqual(parsed["apply_start"], "2026-12-21")
        self.assertEqual(parsed["apply_end"], "2026-12-26")
        self.assertEqual(parsed["event_start"], "2026-12-28")

        # 연도 넘김 테스트 (12월에 1월 일정 공지)
        cross_year = BaseScraper.parse_korean_date("1.15", ref_date=date(2026, 12, 20))
        self.assertEqual(cross_year, "2027-01-15")

        # 날짜 누락 + 14일 초과 공지는 스킵, 최근 공지는 date_verified=False(가짜 +20일 없음)
        old_skip = lib._resolve_dates_and_filter("겨울방학 특강", "2026-11-01", {"is_closed": False}, date(2026, 12, 20))
        self.assertIsNone(old_skip)

        recent = lib._resolve_dates_and_filter("겨울방학 특강", "2026-12-18", {"is_closed": False}, date(2026, 12, 20))
        self.assertEqual(recent, ("2026-12-18", "", "", "", False))

    def test_library_past_day_in_title_excluded(self):
        lib = SeongnamLibraryScraper()
        today = date(2026, 12, 20)
        past_notice = lib._resolve_dates_and_filter(
            "독서동아리 재능기부 프로그램(12월 19일) 안내", "2026-12-16", {"is_closed": False}, today
        )
        self.assertIsNone(past_notice)

        jan_notice = lib._resolve_dates_and_filter(
            "겨울방학 특강(1월 15일) 안내", "2026-12-18", {"is_closed": False}, today
        )
        self.assertEqual(jan_notice, ("2026-12-18", "", "", "", False))

    def test_storage_replaces_succeeded_source_and_falls_back_failed_source(self):
        today = kst_today()
        future = (today + timedelta(days=5)).isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = os.path.join(tmp, "data")
            web_dir = os.path.join(tmp, "web")
            with patch.object(storage, "BASE_DIR", tmp), \
                 patch.object(storage, "DATA_DIR", data_dir), \
                 patch.object(storage, "WEB_DIR", web_dir), \
                 patch.object(storage, "JSON_PATH", os.path.join(data_dir, "activities.json")), \
                 patch.object(storage, "WEB_JSON_PATH", os.path.join(web_dir, "activities.json")), \
                 patch.object(storage, "ROOT_JSON_PATH", os.path.join(tmp, "activities.json")):
                ghost = ActivityItem("contests", "알럽콘", "유령공모전", apply_end=future, url="https://example.com/ghost")
                failed_keep = ActivityItem("seongnam_lib", "성남", "유효캐시도서관", apply_end=future, url="https://example.com/lib")
                storage.save_activities([ghost, failed_keep], succeeded_sources={"contests", "seongnam_lib"})

                # 2차 실행: contests는 성공(신규 1건만 존재 -> ghost 제거돼야 함), seongnam_lib는 실패(캐시 유지돼야 함)
                fresh = ActivityItem("contests", "위비티", "신규공모전", apply_end=future, url="https://example.com/fresh")
                cnt = storage.save_activities([fresh], succeeded_sources={"contests"})
                self.assertEqual(cnt, 2)
                loaded_titles = {it.title for it in storage.load_activities()}
                self.assertEqual(loaded_titles, {"신규공모전", "유효캐시도서관"})


class TestNewCrawlersParsing(unittest.TestCase):
    def test_seoul_yeyak_filtering(self):
        today_str = "2026-12-20"
        open_html = """
        <li>
          <a href="#" onclick="fnDetailPage('S261124094217488897', '', ''); return false;">
            <img src="/cmsdata/web_upload/svc/poster.jpg" />
            접수중 무료 선착순 문화체험 전시/관람 [개인예약] 서울생활사박물관 어린이체험실 관람
            장소명 서울생활사박물관(노원구) 이용대상 가족 접수기간 2026.12.19 ~ 2026.12.31 이용기간 2027.01.01 ~ 2027.01.31
          </a>
        </li>
        """
        closed_html = """
        <li>
          <a href="#" onclick="fnDetailPage('S999', '', ''); return false;">
            예약마감 무료 문화체험 어린이 체험
            장소명 서울 박물관 이용대상 가족 접수기간 2026.12.01 ~ 2026.12.15
          </a>
        </li>
        """
        cpr_html = """
        <li>
          <a href="#" onclick="fnDetailPage('S888', '', ''); return false;">
            접수중 무료 선착순 교육강좌 기타 도봉구보건소 법정의무 대상자 심폐소생술 교육
            장소명 도봉구보건소 이용대상 제한없음 접수기간 2026.12.16 ~ 2026.12.31
          </a>
        </li>
        """
        li_open = BeautifulSoup(open_html, "html.parser").select_one("li")
        li_closed = BeautifulSoup(closed_html, "html.parser").select_one("li")
        li_cpr = BeautifulSoup(cpr_html, "html.parser").select_one("li")

        item = SeoulYeyakScraper.parse_card_element(li_open, today_str)
        self.assertIsNotNone(item)
        self.assertEqual(item.source_key, "seoul_yeyak")
        self.assertEqual(item.apply_end, "2026-12-31")
        self.assertTrue(item.image_url.startswith("https://yeyak.seoul.go.kr/cmsdata/"))
        self.assertIsNone(SeoulYeyakScraper.parse_card_element(li_closed, today_str))
        self.assertIsNone(SeoulYeyakScraper.parse_card_element(li_cpr, today_str))

    def test_contestkorea_and_poma_parsing(self):
        today = date(2026, 12, 20)
        ck_ok_html = """
        <li>
          <a href="view.php?int_gbn=1&Txt_bcode=0306&str_no=202612090035">종로구 어린이 캐릭터 그리기 공모전</a>
          주최 . 종로구의회 대상 . 유치원 , 초등학생 접수 12.18~01.31 D-42 접수중
        </li>
        """
        ck_audition_html = """
        <li>
          <a href="view.php?int_gbn=1&Txt_bcode=0316&str_no=202612090009">아이돌 걸그룹 오디션</a>
          주최 . 엔터사 대상 . 유치원 , 초등학생 , 고등학생 접수 12.07~12.28 D-8 접수중
        </li>
        """
        li_ok = BeautifulSoup(ck_ok_html, "html.parser").select_one("li")
        li_aud = BeautifulSoup(ck_audition_html, "html.parser").select_one("li")
        ck_item = ContestsScraper.parse_contestkorea_li(li_ok, today)
        self.assertIsNotNone(ck_item)
        self.assertEqual(ck_item.apply_start, "2026-12-18")
        self.assertEqual(ck_item.apply_end, "2027-01-31")
        self.assertIsNone(ContestsScraper.parse_contestkorea_li(li_aud, today))

        poma_open = """
        <li>
          <a href="/poma/bbs/board.php?bo_table=exhibition&wr_id=6326">《변화하는 형상》 전시기간 2026-09-22 ~ 2027-01-03 전시장소 포항시립미술관 1전시실</a>
        </li>
        """
        poma_closed = """
        <li>
          <a href="/poma/bbs/board.php?bo_table=family&wr_id=250">POMA 어린이 프로그램 접수마감 교육일자 2026.8.26 ~ 2026.9.4</a>
        </li>
        """
        c_open = BeautifulSoup(poma_open, "html.parser").select_one("li")
        c_closed = BeautifulSoup(poma_closed, "html.parser").select_one("li")
        p_item = RegionalMuseumsSportsScraper.parse_poma_card(
            c_open, "/poma/bbs/board.php?bo_table=exhibition&wr_id=6326", "exhibition", "2026-12-20"
        )
        self.assertIsNotNone(p_item)
        self.assertEqual(p_item.event_end, "2027-01-03")
        self.assertIsNone(RegionalMuseumsSportsScraper.parse_poma_card(
            c_closed, "/poma/bbs/board.php?bo_table=family&wr_id=250", "family", "2026-12-20"
        ))

    def test_thinkcontest_and_allcon_parsing(self):
        today = date(2026, 12, 20)
        tc_ok = {
            "contest_pk": 113738,
            "program_nm": "\ufeff2027 제11회 ACO 아시아창의력올림피아드 참가자 모집",
            "host_company": "한국창의력협회",
            "enter_qualified_nm": "어린이, 초등학생, 중학생",
            "contest_field_nm": "과학/공학, 아이디어",
            "accept_dt": "2026-12-16 00:00:00.0",
            "finish_dt": "2027-01-10 00:00:00.0",
            "process": "ING",
        }
        tc_end = dict(tc_ok, contest_pk=99999, process="END", finish_dt="2025-12-31 00:00:00.0")
        tc_survey = {
            "contest_pk": 99997,
            "program_nm": "공식 블로그 만족도 설문조사 이벤트",
            "host_company": "테스트",
            "enter_qualified_nm": "어린이, 초등학생, 일반인",
            "contest_field_nm": "이벤트",
            "accept_dt": "2026-12-01 00:00:00.0",
            "finish_dt": "2027-01-10 00:00:00.0",
            "process": "ING",
        }
        tc_item = ContestsScraper.parse_thinkcontest_row(tc_ok, today)
        self.assertIsNotNone(tc_item)
        self.assertEqual(tc_item.apply_end, "2027-01-10")
        self.assertFalse(tc_item.title.startswith("\ufeff"))
        self.assertIsNone(ContestsScraper.parse_thinkcontest_row(tc_end, today))
        self.assertIsNone(ContestsScraper.parse_thinkcontest_row(tc_survey, today))

        ac_ok = {
            "cl_srl": "546266",
            "cl_title": "<a href='/view/contest/546266'>제2회 어린이 패턴 그림 공모</a>",
            "cl_host": "화이트샌즈",
            "cl_status": "<span class='badge'>접수중</span><br>D-11",
            "cl_cate": '<span class="badge">디자인·그림·웹툰</span><span class="badge">제한없음</span>',
            "cl_date": "26.12.08~26.12.31",
        }
        ac_closed = dict(ac_ok, cl_srl="546000", cl_status="<span class='badge'>마감</span><br>D+2")
        ac_adult = dict(
            ac_ok,
            cl_srl="546111",
            cl_title="<a href='/view/contest/546111'>청년 1인가구 조리 영상 공모전</a>",
            cl_cate='<span class="badge">대학생</span><span class="badge">일반인</span>',
        )
        ac_item = ContestsScraper.parse_allcon_row(ac_ok, today)
        self.assertIsNotNone(ac_item)
        self.assertEqual(ac_item.apply_end, "2026-12-31")
        self.assertIsNone(ContestsScraper.parse_allcon_row(ac_closed, today))
        self.assertIsNone(ContestsScraper.parse_allcon_row(ac_adult, today))

    def test_classichub_and_roadrun_and_scienceall_parsing(self):
        today = date(2026, 12, 20)
        ch_ok_html = """
        <a href="/events/seed-comp-1">
          <img src="https://www.classichub.co.kr/poster.jpg" />
          피아노 성악 2027 프리모 전국음악콩쿠르 주최/주관: 프리모 음악예술기획 2026-12-01 ~ 2027-02-23
        </a>
        """
        ch_test_html = """
        <a href="/events/test-contest">
          피아노 [테스트] 클래식허브 청소년 음악 콩쿠르 주최/주관: 클래식허브 ~ 2027-01-20
        </a>
        """
        ch_ok = ConcertsScraper.parse_classichub_card(
            BeautifulSoup(ch_ok_html, "html.parser").select_one("a"), "2026-12-20"
        )
        self.assertIsNotNone(ch_ok)
        self.assertEqual(ch_ok.title, "2027 프리모 전국음악콩쿠르")
        self.assertEqual(ch_ok.apply_end, "2027-02-23")
        self.assertIn("#피아노", ch_ok.tags)
        self.assertIsNone(ConcertsScraper.parse_classichub_card(
            BeautifulSoup(ch_test_html, "html.parser").select_one("a"), "2026-12-20"
        ))

        rr_ok_html = """
        <table><tr>
          <td>12/27 (일)</td>
          <td><a href="javascript:open_window('win','view.php?no=41787',0,0,550,550)">성남 가족 건강 마라톤 10km,5km,걷기</a></td>
          <td>탄천종합운동장</td>
          <td>성남시체육회 ☎031-000-0000</td>
        </tr></table>
        """
        rr_cancel_html = """
        <table><tr>
          <td>12/28 (월)</td>
          <td><a href="javascript:open_window('win','view.php?no=41806',0,0,550,550)">대회취소 10km,5km</a></td>
          <td>대회취소</td>
          <td>대회취소</td>
        </tr></table>
        """
        rr_item = SportsEventsScraper.parse_roadrun_row(
            BeautifulSoup(rr_ok_html, "html.parser").select_one("tr"), 2026, today
        )
        self.assertIsNotNone(rr_item)
        self.assertEqual(rr_item.region, "경기도 성남시")
        self.assertEqual(rr_item.event_start, "2026-12-27")
        self.assertIsNone(SportsEventsScraper.parse_roadrun_row(
            BeautifulSoup(rr_cancel_html, "html.parser").select_one("tr"), 2026, today
        ))

        sci_ok_html = """
        <li><a href="/brd/board/407/L/menu/293?brdType=R&thisPage=1&bbsSn=416559">
          축제·행사 전체 [국립과천과학관] 겨울방학 AI 로봇 과학 체험 2026-12-01 ~ 2027-02-28 국립과천과학관
        </a></li>
        """
        sci_expired_html = """
        <li><a href="/brd/board/407/L/menu/293?brdType=R&thisPage=1&bbsSn=100">
          교육·캠프 서울 지난 과학 교실 2026-11-01 ~ 2026-12-10 서울시립과학관
        </a></li>
        """
        sci_a = BeautifulSoup(sci_ok_html, "html.parser").select_one("a")
        sci_item = GwacheonScienceScraper.parse_scienceall_item(
            BeautifulSoup(sci_ok_html, "html.parser").select_one("li"), sci_a["href"], "2026-12-20"
        )
        self.assertIsNotNone(sci_item)
        self.assertEqual(sci_item.region, "경기도 과천시")
        self.assertEqual(sci_item.event_end, "2027-02-28")
        sci_exp_a = BeautifulSoup(sci_expired_html, "html.parser").select_one("a")
        self.assertIsNone(GwacheonScienceScraper.parse_scienceall_item(
            BeautifulSoup(sci_expired_html, "html.parser").select_one("li"), sci_exp_a["href"], "2026-12-20"
        ))

    def test_classichub_new_programs_korean_dates_and_links(self):
        ch_new_html = """
        <a href="/programs/seed-comp-ck-202612030015">
          콩쿠르 작곡 AiM 크리스마스 캐롤 공모전 주최: 나인뮤직 아카데미 2026년 12월 1일 ~ 12월 28일 D-3
        </a>
        """
        ch_tilde_html = """
        <a href="/programs/seed-comp-cg-sdQMKyQvpDLqclO8JeQK">
          콩쿠르 피아노 성악 2027 빈국제음악콩쿠르 주최: 소리아트공연기획 ~ 2026년 12월 30일 D-5
        </a>
        """
        item1 = ConcertsScraper.parse_classichub_card(
            BeautifulSoup(ch_new_html, "html.parser").select_one("a"), "2026-12-25"
        )
        self.assertIsNotNone(item1)
        self.assertEqual(item1.title, "AiM 크리스마스 캐롤 공모전")
        self.assertEqual(item1.apply_start, "2026-12-01")
        self.assertEqual(item1.apply_end, "2026-12-28")
        self.assertEqual(item1.url, "https://www.classichub.co.kr/programs/seed-comp-ck-202612030015")

        item2 = ConcertsScraper.parse_classichub_card(
            BeautifulSoup(ch_tilde_html, "html.parser").select_one("a"), "2026-12-25"
        )
        self.assertIsNotNone(item2)
        self.assertEqual(item2.title, "2027 빈국제음악콩쿠르")
        self.assertEqual(item2.apply_end, "2026-12-30")

    def test_external_link_extraction_and_noise_filter(self):
        html = """
        <html>
          <header><a href="https://example.org/nav-link">바로가기</a></header>
          <main>
            <table>
              <tr><th>홈페이지</th><td><a href="https://official-organizer.kr">https://official-organizer.kr</a></td></tr>
              <tr><th>접수</th><td><a href="https://forms.gle/abc123">온라인 접수하기</a></td></tr>
            </table>
            <a href="https://www.instagram.com/official">인스타그램</a>
            <a href="https://www.wevity.com/?c=find">내부링크</a>
          </main>
        </html>
        """
        soup = BeautifulSoup(html, "html.parser")
        hp, ap = BaseScraper.extract_external_links_from_soup(
            soup, "https://www.wevity.com/?c=find&ix=1"
        )
        self.assertEqual(hp, "https://official-organizer.kr")
        self.assertEqual(ap, "https://forms.gle/abc123")

    def test_hybrid_source_preserves_live_cache_when_only_ongoing_returns(self):
        today = kst_today()
        future = (today + timedelta(days=5)).isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = os.path.join(tmp, "data")
            web_dir = os.path.join(tmp, "web")
            with patch.object(storage, "BASE_DIR", tmp), \
                 patch.object(storage, "DATA_DIR", data_dir), \
                 patch.object(storage, "WEB_DIR", web_dir), \
                 patch.object(storage, "JSON_PATH", os.path.join(data_dir, "activities.json")), \
                 patch.object(storage, "WEB_JSON_PATH", os.path.join(web_dir, "activities.json")), \
                 patch.object(storage, "ROOT_JSON_PATH", os.path.join(tmp, "activities.json")):
                live_cached = ActivityItem("concerts", "클래식허브", "기존콩쿠르", apply_end=future, url="https://example.com/c1")
                portal_old = ActivityItem("concerts", "성남아트센터", "공식예매", is_ongoing=True, url="https://example.com/p1")
                storage.save_activities([live_cached, portal_old], succeeded_sources={"concerts"}, live_succeeded_sources={"concerts"})

                # 2차 실행: 클래식허브 실시간 0건, 상시 포털 1건만 성공한 하이브리드 상태
                portal_new = ActivityItem("concerts", "성남아트센터", "공식예매", is_ongoing=True, url="https://example.com/p1", homepage_url="https://example.com/p1")
                cnt = storage.save_activities([portal_new], succeeded_sources={"concerts"}, live_succeeded_sources=set())
                self.assertEqual(cnt, 2)
                loaded_titles = {it.title for it in storage.load_activities()}
                self.assertEqual(loaded_titles, {"기존콩쿠르", "공식예매"})

    def test_sanitize_text_double_escaped_entities(self):
        self.assertEqual(
            storage.sanitize_text("12월 23일 영등포티톡 &amp;#39;메리딸기 케이크 만들기&amp;#39;"),
            "12월 23일 영등포티톡 '메리딸기 케이크 만들기'",
        )


if __name__ == "__main__":
    unittest.main()
