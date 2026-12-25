import html
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import fields
from datetime import datetime, timedelta
from typing import List, Optional, Set
import requests
from .models import ActivityItem, KST, kst_now, kst_today

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
WEB_DIR = os.path.join(BASE_DIR, "web")
JSON_PATH = os.path.join(DATA_DIR, "activities.json")
WEB_JSON_PATH = os.path.join(WEB_DIR, "activities.json")
ROOT_JSON_PATH = os.path.join(BASE_DIR, "activities.json")

_ACTIVITY_FIELDS = {f.name for f in fields(ActivityItem)}

# 제목에 명시적으로 마감/종료/보도성 완료가 포함된 경우 차단 ("마감임박", "마감 시" 등은 제외)
CLOSED_TITLE_RE = re.compile(
    r'(\[\s*마감\s*\]|\(\s*마감\s*\)|'
    r'(?:접수|모집|신청|선착순|예약)\s*(?:마감|종료|완료)|'
    r'마감되었습니다|행사\s*종료|모집\s*완료|'
    r'성료|대상\s*수상|수상자\s*발표|당선작\s*발표)'
)


def ensure_dirs():
    """데이터 및 웹 디렉토리 존재 확인 및 생성"""
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(WEB_DIR, exist_ok=True)


def sanitize_text(text: str) -> str:
    """깨진 한글 복구, U+FFFD 제거 및 다중 이스케이프 HTML 엔티티 정제"""
    if not text or not isinstance(text, str):
        return text or ""
    for _ in range(3):
        unescaped = html.unescape(text)
        if unescaped == text:
            break
        text = unescaped
    if any(c in text for c in ["ì", "ë", "í", "ê", "â", "ã", "å"]):
        try:
            recovered = text.encode("latin1").decode("utf-8")
            if re.search(r'[가-힣]', recovered):
                text = recovered
        except Exception:
            pass
    text = text.replace("\ufffd", "").strip()
    return text


def is_corrupted_item(item: ActivityItem) -> bool:
    """아이템의 핵심 정보(제목 등)가 복구 불가능하게 깨져있는지 판정"""
    if not item.title:
        return True
    mojibake_matches = re.findall(r'[ìëíê][\x80-\xff]', item.title)
    if len(mojibake_matches) >= 2 or '\ufffd' in item.title:
        return True
    return False


def _clean_http_url(url: str) -> str:
    """유효한 http/https URL만 남기고 공백·잘못된 문자열 정제"""
    s = (url or "").strip()
    return s if re.match(r'^https?://', s, re.IGNORECASE) else ""


def sanitize_activity_item(item: ActivityItem) -> ActivityItem:
    """ActivityItem의 모든 문자열 및 URL 필드를 정제"""
    item.title = sanitize_text(item.title)
    item.description = sanitize_text(item.description)
    item.place_name = sanitize_text(item.place_name)
    item.address = sanitize_text(item.address)
    item.target_age = sanitize_text(item.target_age)
    item.cost_info = sanitize_text(item.cost_info)
    item.source_name = sanitize_text(item.source_name)
    item.region = sanitize_text(item.region)
    item.url = _clean_http_url(item.url)
    item.homepage_url = _clean_http_url(item.homepage_url)
    item.apply_url = _clean_http_url(item.apply_url)
    return item


def is_expired_or_closed(item: ActivityItem, today_str: Optional[str] = None) -> bool:
    """KST 오늘 날짜와 상태·제목 기반으로 만료/마감/종료 항목 판별"""
    if today_str is None:
        today_str = kst_today().isoformat()

    if CLOSED_TITLE_RE.search(item.title or ""):
        return True

    if item.is_ongoing:
        return False

    if item.status in ("마감", "종료") or item.d_day in ("마감", "종료"):
        return True

    if item.apply_end and len(item.apply_end) >= 10:
        if item.apply_end[:10] < today_str:
            return True

    if not item.apply_end:
        ev_ref = item.event_end if item.event_end else item.event_start
        if ev_ref and len(ev_ref) >= 10 and ev_ref[:10] < today_str:
            return True

    return False


def _is_recent_cache(item: ActivityItem, cutoff_dt: datetime) -> bool:
    """폴백 캐시 아이템의 created_at이 최근 7일 이내인지 확인"""
    if not item.created_at:
        return False
    try:
        dt = datetime.fromisoformat(item.created_at)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt >= cutoff_dt
    except Exception:
        return False


def load_activities() -> List[ActivityItem]:
    """저장된 전체 활동 목록 불러오기 (배열 또는 메타데이터 래핑 객체 호환 및 데이터 정제)"""
    ensure_dirs()
    if not os.path.exists(JSON_PATH):
        return []

    try:
        with open(JSON_PATH, "r", encoding="utf-8", errors="replace") as f:
            raw = json.load(f)
            items_data = raw.get("items", []) if isinstance(raw, dict) else raw
            loaded = []
            for it_data in items_data:
                if not isinstance(it_data, dict):
                    continue
                try:
                    filtered = {k: v for k, v in it_data.items() if k in _ACTIVITY_FIELDS}
                    item = ActivityItem(**filtered)
                    item = sanitize_activity_item(item)
                    if not is_corrupted_item(item):
                        loaded.append(item)
                except Exception:
                    continue
            return loaded
    except Exception as e:
        print(f"데이터 로드 실패: {e}")
        return []


def _check_dead_url(url: str, timeout: int = 5) -> bool:
    """명시적 404/410 응답인 경우에만 True(죽은 링크) 반환"""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    try:
        r = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True, stream=True)
        status = r.status_code
        r.close()
        return status in (404, 410)
    except requests.exceptions.SSLError:
        try:
            r = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True, stream=True, verify=False)
            status = r.status_code
            r.close()
            return status in (404, 410)
        except Exception:
            return False
    except Exception:
        return False


def _filter_dead_live_urls(items: List[ActivityItem], max_workers: int = 16) -> List[ActivityItem]:
    """실시간 항목 중 HTTP 404/410이 확인된 죽은 URL 항목만 사전 제거"""
    urls_to_check = sorted({it.url for it in items if not it.is_ongoing and it.url})
    if not urls_to_check:
        return items

    dead_urls: Set[str] = set()
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        fut_map = {executor.submit(_check_dead_url, u): u for u in urls_to_check}
        for fut in as_completed(fut_map):
            u = fut_map[fut]
            try:
                if fut.result():
                    dead_urls.add(u)
            except Exception:
                pass

    if not dead_urls:
        return items

    kept = [it for it in items if it.is_ongoing or it.url not in dead_urls]
    removed = len(items) - len(kept)
    if removed > 0:
        print(f"[*] 404/410 만료 링크 {removed}건을 저장 전 자동 제거했습니다.")
    return kept


def save_activities(
    items: List[ActivityItem],
    succeeded_sources: Optional[Set[str]] = None,
    live_succeeded_sources: Optional[Set[str]] = None,
    prune_dead_urls: bool = False,
) -> int:
    """
    활동 목록을 data/, web/ 및 루트 경로에 KST 메타데이터와 함께 3중 자동 동기화 저장:
    - [유령 데이터 차단] 이번 실행에서 성공한 채널(상시/실시간 구분)은 최신 결과로 완전 교체
    - [실패 채널 폴백] 이번 실행에서 실패/0건인 채널에 한해 최근 7일 이내 유효 캐시만 보존
    - [자동 정제] 마감/종료/과거 일정 및 마감 키워드 항목 100% 배제
    - [중복 제거] URL 및 행사명 유사도 기반 지능형 중복 제거
    """
    ensure_dirs()
    now_kst = kst_now()
    today_str = now_kst.strftime("%Y-%m-%d")
    cache_cutoff = now_kst - timedelta(days=7)

    # 1. 신규 수집 아이템 정제
    cleaned_new_items: List[ActivityItem] = []
    for it in items:
        it = sanitize_activity_item(it)
        if not is_corrupted_item(it):
            cleaned_new_items.append(it)

    if succeeded_sources is None:
        succeeded_sources = {it.source_key for it in cleaned_new_items}
    if live_succeeded_sources is None:
        live_succeeded_sources = set(succeeded_sources)

    combined_pool = list(cleaned_new_items)

    # 2. 이번 실행에서 실패한 채널에 한해 최근 7일 이내 유효 캐시만 제한적 폴백 보존
    existing_items = load_activities()
    for ex in existing_items:
        if ex.is_ongoing and ex.source_key in succeeded_sources:
            continue
        if (not ex.is_ongoing) and ex.source_key in live_succeeded_sources:
            continue
        if is_corrupted_item(ex) or is_expired_or_closed(ex, today_str):
            continue
        if not _is_recent_cache(ex, cache_cutoff):
            continue
        if not any(x.id == ex.id or (x.title == ex.title and x.source_key == ex.source_key) for x in combined_pool):
            combined_pool.append(ex)

    # 3. 마감/종료 및 과거 일정 데이터 100% 배제
    active_items = [item for item in combined_pool if not is_expired_or_closed(item, today_str)]

    # 4. 지능형 중복 제거 전담 에이전트 실행
    from .deduplicator import ActivityDeduplicator
    merged_list, removed_cnt = ActivityDeduplicator.deduplicate(
        active_items, threshold=ActivityDeduplicator.DEFAULT_THRESHOLD
    )
    if removed_cnt > 0:
        print(f"[*] 중복 제거 에이전트가 동일/유사 중복 카드 {removed_cnt}건을 성공적으로 정제했습니다.")

    # 5. 크롤러 실행 시 404/410 죽은 링크 사전 정리
    if prune_dead_urls:
        merged_list = _filter_dead_live_urls(merged_list)

    # 5. 직렬화 및 KST 메타데이터 생성
    serialized_items = [item.to_dict() for item in merged_list]
    ongoing_count = sum(1 for item in merged_list if item.is_ongoing)
    live_count = len(merged_list) - ongoing_count

    weekday_kr = ["월", "화", "수", "목", "금", "토", "일"][now_kst.weekday()]
    date_str = f"{now_kst.year}년 {now_kst.month:02d}월 {now_kst.day:02d}일 ({weekday_kr})"

    payload = {
        "metadata": {
            "title": "Kids Activity Finder",
            "schema_version": "4.0",
            "updated_at": now_kst.strftime("%Y-%m-%d %H:%M:%S"),
            "kst_date": today_str,
            "date_str": date_str,
            "total_count": len(merged_list),
            "live_count": live_count,
            "ongoing_count": ongoing_count,
        },
        "items": serialized_items,
    }

    # 1. data/activities.json (개발/감사 가독성을 위해 indent=2 유지)
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    # 2. 웹/루트 JSON & data.js (축소 직렬화로 로딩 속도 및 Git 히스토리 크기 최적화)
    compact_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    for json_p in (WEB_JSON_PATH, ROOT_JSON_PATH):
        with open(json_p, "w", encoding="utf-8") as f:
            f.write(compact_json)

    js_content = f"window.__ACTIVITIES_DATA__={compact_json};\n"
    for js_p in (
        os.path.join(DATA_DIR, "data.js"),
        os.path.join(WEB_DIR, "data.js"),
        os.path.join(BASE_DIR, "data.js"),
    ):
        with open(js_p, "w", encoding="utf-8") as f:
            f.write(js_content)

    print(
        f"총 {len(merged_list)}건 저장 완료 (기간한정 {live_count}건 · 상시운영 {ongoing_count}건, "
        f"갱신: {payload['metadata']['updated_at']} KST)"
    )
    return len(merged_list)
