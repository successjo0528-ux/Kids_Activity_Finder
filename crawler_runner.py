import sys
import os
import time
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Tuple, List

# Windows 콘솔 UTF-8 출력 보정
try:
    if sys.stdout.encoding != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# 프로젝트 루트를 sys.path에 추가
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scrapers import ALL_SCRAPERS
from core.storage import save_activities
from core.models import ActivityItem


def run_single_scraper(scraper_cls) -> Tuple[str, List[ActivityItem], bool]:
    """단일 스크래퍼 인스턴스화 및 실행: (source_key, 결과 목록, 성공 여부) 반환"""
    scraper = scraper_cls()
    try:
        start = time.time()
        results = scraper.scrape()
        elapsed = time.time() - start
        live_cnt = sum(1 for it in results if not it.is_ongoing)
        ong_cnt = len(results) - live_cnt
        print(f"[OK] [{scraper.name}] 수집 성공: {len(results)}건 (실시간 {live_cnt}건, 상시 {ong_cnt}건, {elapsed:.2f}초)")
        return scraper.source_key, results, True
    except Exception as e:
        print(f"[FAIL] [{scraper_cls.__name__}] 수집 실패: {e}")
        return scraper.source_key, [], False


def run_all_crawlers(parallel: bool = True) -> int:
    """모든 등록된 스크래퍼 실행 및 데이터 저장"""
    print("=" * 60)
    print("[Kids_Activity_Finder] 통합 크롤러 엔진 가동 시작")
    print(f"[*] 대상 채널 수: {len(ALL_SCRAPERS)}개 | 모드: {'병렬' if parallel else '순차'}")
    print("=" * 60)

    all_collected_items: List[ActivityItem] = []
    succeeded_sources = set()
    live_succeeded_sources = set()

    if parallel:
        with ThreadPoolExecutor(max_workers=4) as executor:
            future_to_scraper = {executor.submit(run_single_scraper, cls): cls for cls in ALL_SCRAPERS}
            for future in as_completed(future_to_scraper):
                source_key, items, ok = future.result()
                all_collected_items.extend(items)
                if ok and len(items) > 0:
                    succeeded_sources.add(source_key)
                if ok and any(not it.is_ongoing for it in items):
                    live_succeeded_sources.add(source_key)
    else:
        for cls in ALL_SCRAPERS:
            source_key, items, ok = run_single_scraper(cls)
            all_collected_items.extend(items)
            if ok and len(items) > 0:
                succeeded_sources.add(source_key)
            if ok and any(not it.is_ongoing for it in items):
                live_succeeded_sources.add(source_key)
            time.sleep(0.3)

    print("-" * 60)
    total_saved = save_activities(
        all_collected_items,
        succeeded_sources=succeeded_sources,
        live_succeeded_sources=live_succeeded_sources,
        prune_dead_urls=True,
    )
    print(f"[완료] 모든 수집 완료! 총 {total_saved}개의 활동 데이터가 data/, web/, 루트 폴더에 동기화되었습니다.")
    print("=" * 60)
    return total_saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kids Activity Finder Crawler Runner")
    parser.add_argument("--sync", action="store_true", help="순차 동기식 실행")
    args = parser.parse_args()

    run_all_crawlers(parallel=not args.sync)
