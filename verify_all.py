import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import requests

try:
    if sys.stdout.encoding != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
DATA_DIR = os.path.join(BASE_DIR, "data")
SCRAPERS_DIR = os.path.join(BASE_DIR, "scrapers")
sys.path.insert(0, BASE_DIR)

from core.models import ActivityItem, kst_now, kst_today
from core.storage import is_expired_or_closed
from core.deduplicator import ActivityDeduplicator

print("=" * 70)
print("[VERIFY] Kids_Activity_Finder 11개 채널 9단계 무결성 & 마감 누수 감사")
print("=" * 70)

results = []
summary_md = [
    "## 🎈 Kids Activity Finder 일일 자동 수집 & 출처 교차 검증 보고서",
    f"- **검증 일시**: {kst_now().strftime('%Y-%m-%d %H:%M:%S')} KST",
]

# [검증 1] 데이터 파일 존재 및 3중 경로 동기화 검사
print("\n[검증 1] 크롤링 데이터 파일 무결성 및 3중 경로 동기화 검사...")
data_path = os.path.join(DATA_DIR, "activities.json")
web_data_path = os.path.join(WEB_DIR, "activities.json")
root_data_path = os.path.join(BASE_DIR, "activities.json")

items = []
if os.path.exists(data_path) and os.path.exists(web_data_path) and os.path.exists(root_data_path):
    with open(data_path, "r", encoding="utf-8") as f:
        raw_data = json.load(f)
    with open(web_data_path, "r", encoding="utf-8") as f:
        web_raw = json.load(f)
    with open(root_data_path, "r", encoding="utf-8") as f:
        root_raw = json.load(f)

    items = raw_data.get("items", []) if isinstance(raw_data, dict) else raw_data
    web_cnt = len(web_raw.get("items", []) if isinstance(web_raw, dict) else web_raw)
    root_cnt = len(root_raw.get("items", []) if isinstance(root_raw, dict) else root_raw)
    total_cnt = len(items)
    synced = (total_cnt == web_cnt == root_cnt) and total_cnt > 0
    print(f"  [{'OK' if synced else 'FAIL'}] data={total_cnt}건 / web={web_cnt}건 / root={root_cnt}건")
    results.append(("데이터 파일 및 3중 동기화", synced, f"총 {total_cnt}건 (3경로 일치={synced})"))
else:
    print("  [FAIL] 데이터 파일 누락")
    results.append(("데이터 파일 및 3중 동기화", False, "파일 누락"))

# [검증 2] 11개 출처별 수집 건수 및 기간한정/상시운영 분포 검사
print("\n[검증 2] 11개 출처별 데이터 수집 건수 검사...")
sources_map = {}
for it in items:
    sources_map.setdefault(it.get("source_key", "unknown"), []).append(it)

expected_sources = [
    ("seongnam_lib", "공공도서관 문화체험 (성남·포항·인천 연수)", 4),
    ("contests", "어린이 미술·글짓기·AI 대회 (위비티·콘테스트코리아·씽굿·올콘·알럽콘)", 20),
    ("conventions", "코엑스 & 킨텍스 전시 (공식박람회)", 2),
    ("regional_museums_sports", "경기·인천·포항 박물관·미술관", 5),
    ("seoul_yeyak", "서울시 공공서비스예약 (어린이·가족)", 3),
    ("seongnam_city", "지자체 시청 & 청소년재단 (공식포털)", 4),
    ("concerts", "음악회·콩쿠르·키즈콘서트 (클래식허브·공식예매)", 10),
    ("sports_events", "스포츠·태권도·가족마라톤 (실시간·공식협회)", 5),
    ("gwacheon_sci", "국립과천과학관 & 사이언스올 과학행사", 5),
    ("museum", "국립중앙박물관 (공식예약)", 3),
    ("kids_platforms", "키즈플랫폼·백화점 문화센터", 5),
]

is_ci = os.environ.get("GITHUB_ACTIONS", "").lower() == "true"
total_cnt = len(items)

ongoing_cnt = sum(1 for it in items if it.get("is_ongoing"))
live_cnt = total_cnt - ongoing_cnt
direct_link_cnt = sum(1 for it in items if (it.get("apply_url") or it.get("homepage_url")))
print(f"  [*] 구성: 기간한정(실시간) {live_cnt}건 + 상시운영(공식포털) {ongoing_cnt}건 (직접 링크 {direct_link_cnt}건)")

summary_md.append("\n### 📊 채널별 수집 건수 및 상태 검증")
summary_md.append("| 채널 키 | 출처명 | 수집 건수 | 최소 기대치 | 상태 |")
summary_md.append("| :--- | :--- | :---: | :---: | :---: |")

portal_required_keys = {"seongnam_city", "museum", "kids_platforms"}
all_sources_ok = True
ci_warn_sources = []
for s_key, s_name, min_expected in expected_sources:
    actual_count = len(sources_map.get(s_key, []))
    is_ok = actual_count >= min_expected
    if is_ok:
        status_str = "✅ PASS"
    elif is_ci and s_key not in portal_required_keys:
        status_str = "⚠️ WARN (CI 해외IP/일시지연)"
        ci_warn_sources.append(f"{s_key}({actual_count}/{min_expected})")
    else:
        status_str = "❌ FAIL"
        all_sources_ok = False
    print(f"  [{status_str}] {s_name:<35} | {actual_count:>2}건 (기준: {min_expected}건 이상)")
    summary_md.append(f"| `{s_key}` | {s_name} | **{actual_count}건** | {min_expected}건 | {status_str} |")

if is_ci and (live_cnt < 30 or total_cnt < 60):
    all_sources_ok = False
    print(f"  [❌ FAIL] CI 최소 수집 임계 미달: live={live_cnt}(>=30), total={total_cnt}(>=60)")

warn_suffix = f" · CI 경고: {', '.join(ci_warn_sources)}" if ci_warn_sources else ""
results.append(("11개 출처 수집 검증", all_sources_ok, f"기간한정 {live_cnt}건 + 상시 {ongoing_cnt}건 (직접링크 {direct_link_cnt}건{warn_suffix})"))

# [검증 3] 스크래퍼 엔진 감사 (실시간 파싱 & 가짜 롤링 날짜 금지)
print("\n[검증 3] 11개 스크래퍼 소스코드 감사 (실시간 파서 & 가짜 롤링 날짜 배제)...")
real_crawlers = [
    "seongnam_lib.py",
    "contests.py",
    "conventions.py",
    "regional_museums_sports.py",
    "seoul_yeyak.py",
    "concerts.py",
    "sports_events.py",
    "gwacheon_sci.py",
]
portal_connectors = ["museum.py", "seongnam_city.py", "kids_platforms.py"]

audit_passed = True
for s_file in real_crawlers:
    fp = os.path.join(SCRAPERS_DIR, s_file)
    with open(fp, "r", encoding="utf-8") as f:
        code = f.read()
    has_soup = "BeautifulSoup" in code
    has_fetch = "fetch_url" in code
    if not (has_soup and has_fetch):
        audit_passed = False
        print(f"  [FAIL] {s_file}: 실시간 HTML 파싱 누락")
    else:
        print(f"  [OK] {s_file:<28} | Real-time HTML Crawler")

for s_file in portal_connectors:
    fp = os.path.join(SCRAPERS_DIR, s_file)
    with open(fp, "r", encoding="utf-8") as f:
        code = f.read()
    has_ongoing = "is_ongoing=True" in code
    has_fake_rolling = "timedelta(days=" in code
    if not has_ongoing or has_fake_rolling:
        audit_passed = False
        print(f"  [FAIL] {s_file}: is_ongoing={has_ongoing}, fake_rolling={has_fake_rolling}")
    else:
        print(f"  [OK] {s_file:<28} | Official Ongoing Portal (No Fake D-Day)")

results.append(("스크래퍼 코드 감사", audit_passed, "실시간 크롤러 8종 + 상시포털 3종 기준 충족"))

# [검증 4] 만료/마감 누수 전수 감사 (가장 중요)
print("\n[검증 4] 만료/마감 누수 전수 감사 (KST 기준)...")
today_str = kst_today().isoformat()
leaked = []
for it in items:
    obj = ActivityItem(**it)
    if is_expired_or_closed(obj, today_str):
        leaked.append((it.get("source_key"), it.get("title"), it.get("apply_end"), it.get("event_end"), it.get("status")))

if leaked:
    for row in leaked[:10]:
        print(f"  [❌ LEAKED] {row}")
    results.append(("만료/마감 누수 감사", False, f"마감 누수 {len(leaked)}건 발견!"))
else:
    print(f"  [OK] 만료/마감 누수 0건 확인 (KST 기준일: {today_str})")
    results.append(("만료/마감 누수 감사", True, f"마감 누수 0건 ({today_str} KST)"))

# [검증 5] 전체 수집 데이터 웹 URL 실시간 생존 감사 (병렬 404/410 차단)
print("\n[검증 5] 전체 고유 URL 실시간 생존 감사 (병렬 검사)...")
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}
unique_url_items = {}
ongoing_urls = set()
for it in items:
    u = it.get("url", "").strip()
    if u:
        if u not in unique_url_items:
            unique_url_items[u] = it.get("title", "")
        if it.get("is_ongoing"):
            ongoing_urls.add(u)


def check_url(pair):
    u, t = pair
    try:
        r = requests.get(u, headers=headers, timeout=6, allow_redirects=True)
        if r.status_code in (404, 410):
            return (t, u, r.status_code)
    except requests.exceptions.SSLError:
        try:
            r = requests.get(u, headers=headers, timeout=6, allow_redirects=True, verify=False)
            if r.status_code in (404, 410):
                return (t, u, r.status_code)
        except Exception:
            pass
    except Exception:
        pass
    return None


dead_links = []
with ThreadPoolExecutor(max_workers=12) as ex:
    futures = [ex.submit(check_url, pair) for pair in unique_url_items.items()]
    for fut in as_completed(futures):
        res_dead = fut.result()
        if res_dead:
            dead_links.append(res_dead)
            print(f"  [❌ HTTP {res_dead[2]}] {res_dead[0][:35]} -> {res_dead[1]}")

dead_ongoing = [d for d in dead_links if d[1] in ongoing_urls]
if dead_ongoing or (dead_links and not is_ci) or (is_ci and len(dead_links) > 3):
    results.append(("URL 실시간 생존 감사", False, f"404/410 깨진 링크 {len(dead_links)}건 발견 (상시포털 {len(dead_ongoing)}건)"))
elif dead_links:
    print(f"  [WARN] CI 실시간 외부 게시글 일시 404/410 {len(dead_links)}건 감지 (허용치 <=3건)")
    results.append(("URL 실시간 생존 감사", True, f"고유 URL {len(unique_url_items)}개 검증 (CI 경고 {len(dead_links)}건)"))
else:
    print(f"  [OK] 고유 URL {len(unique_url_items)}개 검증 완료 (404/410 없음)")
    results.append(("URL 실시간 생존 감사", True, f"고유 URL {len(unique_url_items)}개 검증 통과"))

# [검증 6] 중복 제거 에이전트 무결성 감사
print("\n[검증 6] 동일/유사 행사 카드 중복 제거 무결성 감사...")
activity_objs = [ActivityItem(**it) for it in items]
_, redundant_cnt = ActivityDeduplicator.deduplicate(activity_objs, threshold=ActivityDeduplicator.DEFAULT_THRESHOLD)
if redundant_cnt == 0:
    print("  [OK] 잔여 중복 카드 0건")
    results.append(("중복 정제 에이전트 감사", True, "잔여 중복 0건"))
else:
    print(f"  [FAIL] 잔여 중복 카드 {redundant_cnt}건 발견")
    results.append(("중복 정제 에이전트 감사", False, f"잔여 중복 {redundant_cnt}건"))

# [검증 7] 날짜 포맷 및 상태/D-Day 정합성 감사
print("\n[검증 7] 전체 데이터 날짜 포맷 및 상태/D-Day 교차 검증...")
date_pattern = re.compile(r"^\d{4}-\d{2}-\d{2}$")
invalid_dates = []
status_anomalies = []
today_kst = kst_today()

for idx, it in enumerate(items, 1):
    ap_s = it.get("apply_start", "")
    ap_e = it.get("apply_end", "")
    ev_s = it.get("event_start", "")
    ev_e = it.get("event_end", "")
    st = it.get("status", "")
    title = it.get("title", "")

    for field_name, d_val in [("apply_start", ap_s), ("apply_end", ap_e), ("event_start", ev_s), ("event_end", ev_e)]:
        if d_val and not date_pattern.match(d_val[:10]):
            invalid_dates.append((idx, title, field_name, d_val))

    if it.get("is_ongoing"):
        if st != "상시운영":
            status_anomalies.append((idx, title, f"is_ongoing=True인데 상태='{st}'"))
    elif ap_s and date_pattern.match(ap_s[:10]):
        s_date = datetime.strptime(ap_s[:10], "%Y-%m-%d").date()
        if today_kst < s_date and st != "접수예정":
            status_anomalies.append((idx, title, f"접수시작 미래({ap_s})인데 상태='{st}'"))

date_status_ok = len(invalid_dates) == 0 and len(status_anomalies) == 0
print(f"  - 날짜 형식 오류: {len(invalid_dates)}건 | 상태 매핑 이상: {len(status_anomalies)}건")
results.append(("날짜 및 상태 무결성", date_status_ok, f"오류 {len(invalid_dates) + len(status_anomalies)}건"))

# [검증 8] 프론트엔드 PWA 필수 파일 및 루트<->web/ 100% 일치 검사
print("\n[검증 8] 프론트엔드 PWA 파일 및 루트<->web/ 100% 일치 검사...")
web_files = ["index.html", "style.css", "app.js", "manifest.json", "activities.json", "data.js"]
sync_check_files = ["index.html", "style.css", "app.js", "manifest.json", ".nojekyll"]
all_web_ok = True
for wf in web_files:
    wfp = os.path.join(WEB_DIR, wf)
    if not os.path.exists(wfp):
        print(f"  [FAIL] web/{wf} 누락")
        all_web_ok = False
for sf in sync_check_files:
    rp = os.path.join(BASE_DIR, sf)
    wp = os.path.join(WEB_DIR, sf)
    if not (os.path.exists(rp) and os.path.exists(wp)):
        all_web_ok = False
        print(f"  [FAIL] {sf} 누락")
        continue
    with open(rp, "r", encoding="utf-8") as f1, open(wp, "r", encoding="utf-8") as f2:
        if f1.read().replace("\r\n", "\n") != f2.read().replace("\r\n", "\n"):
            all_web_ok = False
            print(f"  [FAIL] 루트/{sf} != web/{sf}")
if all_web_ok:
    print("  [OK] web/ 필수 6종 존재 및 루트<->web/ 100% 일치")
results.append(("프론트엔드 동기화", all_web_ok, "PWA 파일 및 루트<->web/ 일치"))

# [검증 9] GitHub Pages 배포 설정, .bat ASCII 전용 & 대시보드 연동 검사
print("\n[검증 9] GitHub Pages 배포 설정, .bat ASCII 전용 & 대시보드 검사...")
deploy_files = [".nojekyll", "web/.nojekyll", "data.js", "push_to_github.bat", "run.bat", ".github/workflows/daily_crawler.yml"]
all_deploy_ok = True
for f_rel in deploy_files:
    if not os.path.exists(os.path.join(BASE_DIR, f_rel)):
        print(f"  [FAIL] 누락: {f_rel}")
        all_deploy_ok = False

for bat_name in ("run.bat", "push_to_github.bat"):
    bp = os.path.join(BASE_DIR, bat_name)
    if os.path.exists(bp):
        with open(bp, "rb") as f:
            raw_bytes = f.read()
        if any(b > 127 for b in raw_bytes):
            print(f"  [FAIL] {bat_name} 비-ASCII 바이트 포함")
            all_deploy_ok = False
        else:
            print(f"  [OK] {bat_name} 100% ASCII 확인")

dashboard_candidates = [
    os.path.abspath(os.path.join(BASE_DIR, "..", "Tool_Dashboard", "programs.json")),
    os.path.abspath(os.path.join(BASE_DIR, "..", "..", "Tool_Dashboard", "programs.json")),
]
dashboard_programs_path = next((p for p in dashboard_candidates if os.path.exists(p)), "")
if dashboard_programs_path:
    with open(dashboard_programs_path, "r", encoding="utf-8") as f:
        dash_data = json.load(f)
        progs = dash_data if isinstance(dash_data, list) else dash_data.get("programs", [])
        kids_prog = next((p for p in progs if "Kids" in p.get("id", "") or "kids" in p.get("id", "") or "키즈" in p.get("name", "")), None)
        if kids_prog:
            target_path = kids_prog.get("target_path", "")
            if target_path and not os.path.exists(target_path):
                print(f"  [FAIL] Tool_Dashboard 실행 경로 미존재: {target_path}")
                all_deploy_ok = False
            else:
                print(f"  [OK] Tool_Dashboard 등록 확인: {kids_prog.get('name')}")
        else:
            print("  [FAIL] Tool_Dashboard 미등록")
            all_deploy_ok = False
else:
    print("  [OK] CI 클라우드 환경 (로컬 대시보드 스킵)")

results.append(("배포·배치ASCII·대시보드", all_deploy_ok, "배포 설정 및 ASCII 규칙 확인"))

# 최종 결과 요약
print("\n" + "=" * 70)
print("[RESULT] 최종 검증 결과 요약:")
summary_md.append("\n### 📋 종합 검증 결과 요약")
summary_md.append("| 검증 항목 | 판정 | 세부 결과 |")
summary_md.append("| :--- | :---: | :--- |")

all_passed = True
for name, passed, detail in results:
    status_icon = "PASS" if passed else "FAIL"
    badge_icon = "✅ PASS" if passed else "❌ FAIL"
    print(f"  - [{status_icon}] | {name}: {detail}")
    summary_md.append(f"| {name} | {badge_icon} | {detail} |")
    if not passed:
        all_passed = False

print("=" * 70)
if all_passed:
    print("[SUCCESS] 9단계 전수 무결성 & 마감 누수 감사 완벽 통과(PASS)!")
else:
    print("[FAIL] 일부 검증 항목에 실패했습니다. 위 로그를 확인하세요.")
print("=" * 70)

gh_summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
if gh_summary_path:
    try:
        with open(gh_summary_path, "a", encoding="utf-8") as f:
            f.write("\n".join(summary_md) + "\n")
    except Exception as e:
        print(f"GitHub Step Summary 쓰기 오류: {e}")

sys.exit(0 if all_passed else 1)
