/**
 * Kids Activity Finder - 메인 프론트엔드 인터랙션 로직 (v4.0)
 * - 실시간 KST 기준 D-Day 재계산 및 만료 항목 자동 숨김
 * - XSS 방어(escapeHtml / safeUrl) 및 안전한 이벤트 처리
 * - 운영유형/권역/세부지역/연령/비용/정렬 3종 및 다일간 캘린더 지원
 */

let allActivities = [];
let filteredActivities = [];
let currentMainRegion = "경기권역";
let currentCategory = "전체";
let currentView = "cards"; // 'cards', 'calendar', 'bookmarks'
let currentCalendarDate = new Date();
let selectedCalendarDateStr = null;
let currentModalActivity = null;
let localPollTimer = null;

const BOOKMARKS_KEY = "kids_finder_bookmarks_v1";
const CLOSED_TITLE_RE = /(\[\s*마감\s*\]|\(\s*마감\s*\)|(?:접수|모집|신청|선착순|예약)\s*(?:마감|종료|완료)|마감되었습니다|행사\s*종료|모집\s*완료|성료|대상\s*수상|수상자\s*발표|당선작\s*발표)/;

// 보안 유틸: HTML 이스케이프 및 URL 프로토콜 검증
function escapeHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeUrl(url) {
  const s = String(url ?? "").trim();
  return /^https?:\/\//i.test(s) ? s : "#";
}

function getDomainLabel(url) {
  try {
    return new URL(url).hostname.replace(/^www\./i, "");
  } catch {
    return "";
  }
}

function buildItemLinks(item) {
  const links = [];
  const seen = new Set();

  const pushLink = (urlRaw, label, kind) => {
    const href = safeUrl(urlRaw);
    if (href === "#" || seen.has(href)) return;
    seen.add(href);
    links.push({ href, label, kind, domain: getDomainLabel(href) });
  };

  const applyHref = safeUrl(item.apply_url);
  const homeHref = safeUrl(item.homepage_url);
  const srcHref = safeUrl(item.url);

  if (applyHref !== "#") {
    pushLink(applyHref, "온라인 신청 / 접수 페이지 바로가기", "apply");
  }
  if (homeHref !== "#") {
    pushLink(homeHref, "공식 홈페이지 바로가기", "homepage");
  }
  if (srcHref !== "#") {
    const hasDirect = applyHref !== "#" || homeHref !== "#";
    const fallbackLabel = item.is_ongoing
      ? "공식 홈페이지 / 예약 페이지 바로가기"
      : "공식 상세 / 신청 페이지 바로가기";
    pushLink(srcHref, hasDirect ? "상세 공지 / 요강 원문 보기" : fallbackLabel, hasDirect ? "source" : "primary");
  }
  return links;
}

function linkifyDescription(text) {
  const raw = String(text ?? "");
  const urlRe = /https?:\/\/[^\s<>"'()]+/gi;
  let out = "";
  let lastIdx = 0;
  let match;
  while ((match = urlRe.exec(raw)) !== null) {
    out += escapeHtml(raw.slice(lastIdx, match.index));
    const cleaned = match[0].replace(/[),.;\]]+$/, "");
    const trailing = match[0].slice(cleaned.length);
    const href = safeUrl(cleaned);
    if (href !== "#") {
      out += `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer" class="text-indigo-600 underline break-all hover:text-indigo-800">${escapeHtml(cleaned)}</a>`;
    } else {
      out += escapeHtml(cleaned);
    }
    out += escapeHtml(trailing);
    lastIdx = urlRe.lastIndex;
  }
  out += escapeHtml(raw.slice(lastIdx));
  return out;
}

// KST 날짜 유틸 (UTC 오차 방지)
function getKstTodayStr() {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" }).format(new Date());
  } catch {
    const kst = new Date(Date.now() + 9 * 3600 * 1000);
    return kst.toISOString().slice(0, 10);
  }
}

function diffDaysYmd(targetYmd, baseYmd) {
  const t = Date.parse(`${targetYmd}T00:00:00Z`);
  const b = Date.parse(`${baseYmd}T00:00:00Z`);
  if (Number.isNaN(t) || Number.isNaN(b)) return null;
  return Math.round((t - b) / 86400000);
}

// 브라우저 KST 오늘 날짜 기준으로 실시간 상태·D-Day·만료 여부 재계산
function computeLiveStatus(item, todayStr) {
  const title = item.title || "";
  if (CLOSED_TITLE_RE.test(title)) {
    return { status: "마감", d_day: "마감", expired: true, sortOrder: 99999 };
  }

  if (item.is_ongoing) {
    return { status: "상시운영", d_day: "상시", expired: false, sortOrder: 9000 };
  }

  const apStart = (item.apply_start || "").slice(0, 10);
  const apEnd = (item.apply_end || "").slice(0, 10);
  const evStart = (item.event_start || "").slice(0, 10);
  const evEnd = (item.event_end || "").slice(0, 10) || evStart;

  if (apStart && /^\d{4}-\d{2}-\d{2}$/.test(apStart) && todayStr < apStart) {
    const diff = diffDaysYmd(apStart, todayStr);
    return { status: "접수예정", d_day: `D-${diff}`, expired: false, sortOrder: 2000 + diff };
  }

  if (apEnd && /^\d{4}-\d{2}-\d{2}$/.test(apEnd)) {
    const diff = diffDaysYmd(apEnd, todayStr);
    if (diff < 0) {
      return { status: "마감", d_day: "마감", expired: true, sortOrder: 99999 };
    }
    if (diff === 0) {
      return { status: "마감임박", d_day: "오늘마감", expired: false, sortOrder: 0 };
    }
    if (diff <= 3) {
      return { status: "마감임박", d_day: `D-${diff}`, expired: false, sortOrder: diff };
    }
    return { status: "접수중", d_day: `D-${diff}`, expired: false, sortOrder: diff };
  }

  if ((evStart && /^\d{4}-\d{2}-\d{2}$/.test(evStart)) || (evEnd && /^\d{4}-\d{2}-\d{2}$/.test(evEnd))) {
    const s = evStart || evEnd;
    const e = evEnd || evStart;
    if (e < todayStr) {
      return { status: "종료", d_day: "종료", expired: true, sortOrder: 99999 };
    }
    if (s <= todayStr && todayStr <= e) {
      return { status: "진행중", d_day: "진행중", expired: false, sortOrder: 1000 };
    }
    const diff = diffDaysYmd(s, todayStr);
    return { status: "진행예정", d_day: `D-${diff}`, expired: false, sortOrder: 3000 + diff };
  }

  if (item.status === "마감" || item.status === "종료" || item.d_day === "마감" || item.d_day === "종료") {
    return { status: "마감", d_day: "마감", expired: true, sortOrder: 99999 };
  }

  return { status: "일정확인", d_day: "상세확인", expired: false, sortOrder: 5000 };
}

function updateStatusBadge(updatedAtStr, todayStr) {
  const badge = document.getElementById("update-status-badge");
  const dot = document.getElementById("update-status-dot");
  const textElem = document.getElementById("last-updated-text");
  if (!textElem) return;

  const cleanTime = (updatedAtStr || "").replace("T", " ").slice(0, 16);
  const updatedDay = cleanTime.slice(0, 10);
  const staleDays = /^\d{4}-\d{2}-\d{2}$/.test(updatedDay) ? diffDaysYmd(todayStr, updatedDay) : 0;

  if (staleDays !== null && staleDays > 2) {
    textElem.textContent = `${cleanTime} 갱신 (${staleDays}일 전)`;
    if (badge) {
      badge.className = "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-amber-50 border border-amber-300 text-amber-800 text-[10px] sm:text-[11px] font-medium shadow-xs";
    }
    if (dot) {
      dot.className = "w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0";
    }
  } else {
    textElem.textContent = cleanTime ? `${cleanTime} 갱신` : "최신 상태";
    if (badge) {
      badge.className = "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10px] sm:text-[11px] font-medium shadow-xs";
    }
    if (dot) {
      dot.className = "w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse shrink-0";
    }
  }
}

// 1. 초기 로드
document.addEventListener("DOMContentLoaded", () => {
  initBookmarks();
  loadData();
  setupSearchEvents();
  checkLocalCrawlerStatus();
});

// 로컬 런처(127.0.0.1 / localhost)에서 백그라운드 수집 중이면 완료 시 자동 새로고침
async function checkLocalCrawlerStatus() {
  if (location.hostname !== "127.0.0.1" && location.hostname !== "localhost") {
    return;
  }
  try {
    const res = await fetch("/api/status", { cache: "no-store" });
    if (!res.ok) return;
    const st = await res.json();
    if (st && st.crawling) {
      const textElem = document.getElementById("last-updated-text");
      if (textElem) textElem.textContent = "최신 데이터 수집 중...";
      clearTimeout(localPollTimer);
      localPollTimer = setTimeout(checkLocalCrawlerStatus, 2500);
    } else if (st && st.completed) {
      loadData();
    }
  } catch {
    // 정적 파일/GitHub Pages 환경 등에서는 무시
  }
}

// 2. 데이터 불러오기
async function loadData() {
  const updateBadgeElem = document.getElementById("last-updated-text");
  const refreshIcon = document.getElementById("refresh-icon");
  if (refreshIcon) refreshIcon.classList.add("fa-spin");

  function processActivitiesData(data) {
    if (!data) return false;
    const todayStr = getKstTodayStr();
    const rawItems = Array.isArray(data) ? data : (data.items || []);

    allActivities = rawItems.map(item => {
      const live = computeLiveStatus(item, todayStr);
      return { ...item, _live: live };
    });

    let updatedStr = "";
    if (!Array.isArray(data) && data.metadata && data.metadata.updated_at) {
      updatedStr = data.metadata.updated_at;
    } else if (allActivities.length > 0) {
      const dates = allActivities.map(a => a.created_at || "").filter(Boolean).sort().reverse();
      if (dates.length > 0) updatedStr = dates[0];
    }
    if (updatedStr) {
      updateStatusBadge(updatedStr, todayStr);
    }

    applyFilters();
    return true;
  }

  let loadedFromWindow = false;
  if (window.__ACTIVITIES_DATA__) {
    loadedFromWindow = processActivitiesData(window.__ACTIVITIES_DATA__);
  }

  try {
    const res = await fetch("activities.json?t=" + Date.now(), {
      cache: "no-store",
      headers: { "Pragma": "no-cache", "Cache-Control": "no-cache" }
    });
    if (res.ok) {
      const data = await res.json();
      processActivitiesData(data);
    } else if (!loadedFromWindow) {
      throw new Error("JSON 파일을 찾을 수 없습니다.");
    }
  } catch (err) {
    if (!loadedFromWindow) {
      console.error("데이터 로드 실패:", err);
      if (updateBadgeElem) updateBadgeElem.textContent = "데이터 로드 실패";
      document.getElementById("cards-grid").innerHTML = `
        <div class="col-span-full text-center py-12 text-slate-500">
          <p class="text-base font-semibold mb-2">데이터를 불러오는 중입니다...</p>
          <p class="text-xs">잠시 후 새로고침 버튼을 눌러주세요.</p>
        </div>
      `;
    }
  } finally {
    if (refreshIcon) {
      setTimeout(() => refreshIcon.classList.remove("fa-spin"), 300);
    }
  }
}

function refreshData() {
  loadData();
}

// 3. 북마크 관리
function getBookmarks() {
  try {
    return JSON.parse(localStorage.getItem(BOOKMARKS_KEY)) || [];
  } catch {
    return [];
  }
}

function initBookmarks() {
  updateBookmarkBadge();
}

function updateBookmarkBadge() {
  const bookmarks = getBookmarks();
  const badge = document.getElementById("bookmark-badge");
  if (!badge) return;
  if (bookmarks.length > 0) {
    badge.textContent = bookmarks.length;
    badge.classList.remove("hidden");
  } else {
    badge.classList.add("hidden");
  }
}

function toggleBookmark(id, event) {
  if (event) event.stopPropagation();
  const bookmarks = getBookmarks();
  const idx = bookmarks.indexOf(id);
  if (idx > -1) {
    bookmarks.splice(idx, 1);
  } else {
    bookmarks.push(id);
  }
  localStorage.setItem(BOOKMARKS_KEY, JSON.stringify(bookmarks));
  updateBookmarkBadge();

  if (currentView === "bookmarks") {
    applyFilters();
  } else {
    renderCards();
  }
  if (currentModalActivity && currentModalActivity.id === id) {
    updateModalBookmarkBtn(id);
  }
}

// 4. 검색 이벤트
function setupSearchEvents() {
  const input = document.getElementById("search-input");
  const clearBtn = document.getElementById("clear-search");

  input.addEventListener("input", (e) => {
    if (e.target.value.trim().length > 0) {
      clearBtn.classList.remove("hidden");
    } else {
      clearBtn.classList.add("hidden");
    }
    applyFilters();
  });
}

function clearSearch() {
  const input = document.getElementById("search-input");
  input.value = "";
  document.getElementById("clear-search").classList.add("hidden");
  applyFilters();
}

// 5. 메인 권역 퀵 전환 (data-region 1:1 매칭)
function setMainRegion(region) {
  currentMainRegion = region;
  document.querySelectorAll("#region-chips .region-chip").forEach(chip => {
    chip.classList.toggle("active", chip.dataset.region === region);
  });
  document.getElementById("filter-region").value = "전체";
  applyFilters();
}

// 6. 카테고리 칩 선택
function setCategory(category) {
  currentCategory = category;
  document.querySelectorAll("#category-chips .chip").forEach(chip => {
    chip.classList.toggle("active", chip.dataset.category === category);
  });
  applyFilters();
}

// 7. 뷰 모드 전환
function switchView(viewName) {
  currentView = viewName;
  const tabCards = document.getElementById("tab-cards");
  const tabCalendar = document.getElementById("tab-calendar");
  const tabBookmarks = document.getElementById("tab-bookmarks");
  const viewCards = document.getElementById("view-cards-container");
  const viewCalendar = document.getElementById("view-calendar-container");

  [tabCards, tabCalendar, tabBookmarks].forEach(t => {
    t.className = "px-3 py-1.5 rounded-lg transition-all text-slate-600 hover:text-slate-900";
  });

  if (viewName === "cards") {
    tabCards.className = "px-3 py-1.5 rounded-lg transition-all active-tab shadow-sm bg-white text-indigo-600 font-bold";
    viewCards.classList.remove("hidden");
    viewCalendar.classList.add("hidden");
    applyFilters();
  } else if (viewName === "calendar") {
    tabCalendar.className = "px-3 py-1.5 rounded-lg transition-all active-tab shadow-sm bg-white text-indigo-600 font-bold";
    viewCards.classList.add("hidden");
    viewCalendar.classList.remove("hidden");
    applyFilters();
  } else if (viewName === "bookmarks") {
    tabBookmarks.className = "px-3 py-1.5 rounded-lg transition-all active-tab shadow-sm bg-white text-rose-600 font-bold flex items-center gap-1";
    viewCards.classList.remove("hidden");
    viewCalendar.classList.add("hidden");
    applyFilters();
  }
}

// 연령 필터 호환 매칭
function matchesAgeFilter(targetAgeRaw, ageFilter) {
  if (ageFilter === "전체") return true;
  const t = targetAgeRaw || "전연령";
  if (t.includes("전연령") || t.includes("온가족") || t.includes("누구나")) return true;
  if (ageFilter === "전연령") return t.includes("가족") || t.includes("전연령") || t.includes("누구나");
  if (ageFilter === "유아") return /유아|영유아|유치|미취학|[3-7]세/.test(t);
  if (ageFilter === "초등") return /초등|어린이|아동|주니어/.test(t);
  if (ageFilter === "초등 저학년") return /초등\s*저|초등학생|초등\s*1~|초등\s*2~|어린이|아동|유소년/.test(t);
  if (ageFilter === "초등 고학년") return /초등\s*고|초등학생|초등\s*1~|초등\s*[3-6]|어린이|청소년|유소년/.test(t);
  return t.includes(ageFilter);
}

// 8. 필터 적용 로직
function applyFilters() {
  const query = document.getElementById("search-input").value.trim().toLowerCase();
  const statusFilter = document.getElementById("filter-status")?.value || "전체";
  const subRegion = document.getElementById("filter-region").value;
  const age = document.getElementById("filter-age").value;
  const cost = document.getElementById("filter-cost").value;
  const sort = document.getElementById("filter-sort").value;
  const bookmarks = getBookmarks();

  filteredActivities = allActivities.filter(item => {
    const live = item._live || { status: item.status, d_day: item.d_day, expired: false, sortOrder: 9000 };

    // 0. KST 기준 만료/마감/종료 항목 100% 숨김
    if (live.expired) return false;

    // 찜목록 뷰
    if (currentView === "bookmarks" && !bookmarks.includes(item.id)) {
      return false;
    }

    // 0-1. 운영 유형 필터
    if (statusFilter === "limited" && item.is_ongoing) return false;
    if (statusFilter === "upcoming" && live.status !== "접수예정" && live.status !== "진행예정") return false;
    if (statusFilter === "ongoing" && !item.is_ongoing) return false;

    // 1. 메인 권역 필터 (세부 지역을 직접 고른 경우 권역 충돌 없이 해당 지역을 바로 탐색)
    const itemRegion = `${item.region || ""} ${item.place_name || ""} ${item.source_name || ""}`;
    if (subRegion === "전체") {
      if (currentMainRegion === "경기권역") {
        const isGyeonggiOrCapital =
          itemRegion.includes("성남") ||
          itemRegion.includes("경기") ||
          itemRegion.includes("분당") ||
          itemRegion.includes("판교") ||
          itemRegion.includes("수정") ||
          itemRegion.includes("중원") ||
          itemRegion.includes("용인") ||
          itemRegion.includes("수원") ||
          itemRegion.includes("과천") ||
          itemRegion.includes("고양") ||
          itemRegion.includes("서울") ||
          itemRegion.includes("전국") ||
          item.source_key === "contests" ||
          item.source_key === "conventions" ||
          item.source_key === "museum" ||
          item.source_key === "gwacheon_sci" ||
          item.source_key === "seongnam_lib" ||
          item.source_key === "seongnam_city" ||
          item.source_key === "kids_platforms" ||
          item.source_key === "seoul_yeyak";

        if (!isGyeonggiOrCapital) return false;

        // 인천/포항·타지역 전용 도서관·지자체·과학행사 항목은 해당 권역 탭에서 분리 노출
        const isIncheonOrPohang = itemRegion.includes("인천") || itemRegion.includes("포항") || itemRegion.includes("경북");
        if (isIncheonOrPohang && (item.source_key === "seongnam_lib" || item.source_key === "seongnam_city" || item.source_key === "gwacheon_sci")) {
          return false;
        }
        const isOtherLocalSci = item.source_key === "gwacheon_sci" && (itemRegion.includes("대구") || itemRegion.includes("부산") || itemRegion.includes("광주"));
        if (isOtherLocalSci) {
          return false;
        }
      } else if (currentMainRegion === "인천") {
        if (!itemRegion.includes("인천") && !itemRegion.includes("송도") && !itemRegion.includes("계양") && !itemRegion.includes("미추홀") && !itemRegion.includes("청라")) {
          return false;
        }
      } else if (currentMainRegion === "포항") {
        if (!itemRegion.includes("포항") && !itemRegion.includes("경북") && !itemRegion.includes("흥해")) {
          return false;
        }
      }
    }

    // 2. 세부 지역 드롭다운 필터
    if (subRegion !== "전체") {
      const regionSearchStr = `${item.region || ""} ${item.place_name || ""} ${item.address || ""} ${item.title || ""}`;
      if (!regionSearchStr.includes(subRegion)) return false;
    }

    // 3. 카테고리 필터
    if (currentCategory !== "전체") {
      if (currentCategory === "전시행사") {
        const isExpo = item.category === "전시행사" || item.category === "전시체험" || item.source_key === "conventions" || (item.tags || []).some(t => t.includes("전시") || t.includes("박람회") || t.includes("페어"));
        if (!isExpo) return false;
      } else if (currentCategory === "과학박물관") {
        const isSciMuseum = item.category === "과학박물관" || item.category === "과학체험" || item.category === "과학관체험" || item.category === "박물관체험" || item.category === "미술관체험" || item.source_key === "gwacheon_sci" || item.source_key === "museum" || item.source_key === "regional_museums_sports";
        if (!isSciMuseum) return false;
      } else if (currentCategory === "AI코딩대회") {
        const isAiCoding = item.category === "AI코딩대회" ||
          (item.tags || []).some(t => t.includes("AI") || t.includes("로봇") || t.includes("코딩") || t.includes("과학")) ||
          (item.title || "").includes("AI") || (item.title || "").includes("인공지능") || (item.title || "").includes("로봇") || (item.title || "").includes("코딩");
        if (!isAiCoding) return false;
      } else if (currentCategory === "미술글짓기") {
        const isArt = item.category === "미술글짓기" || (item.tags || []).some(t => t.includes("미술") || t.includes("그림") || t.includes("글짓기") || t.includes("백일장"));
        if (!isArt) return false;
      } else if (currentCategory === "스포츠대회") {
        const isSports = item.category === "스포츠대회" || item.source_key === "sports_events";
        if (!isSports) return false;
      } else if (currentCategory === "도서관체험") {
        const isLib = item.category === "도서관체험" || item.source_key === "seongnam_lib";
        if (!isLib) return false;
      } else if (currentCategory === "지자체체험") {
        const isCity = item.category === "지자체체험" || item.source_key === "seongnam_city";
        if (!isCity) return false;
      } else if (currentCategory === "음악공연") {
        const isMusic = item.category === "음악공연" || item.source_key === "concerts";
        if (!isMusic) return false;
      } else if (currentCategory === "키즈플랫폼") {
        const isPlatform = item.category === "키즈플랫폼" || item.category === "문화센터" || item.source_key === "kids_platforms";
        if (!isPlatform) return false;
      } else if (item.category !== currentCategory) {
        return false;
      }
    }

    // 4. 검색어 필터
    if (query) {
      const matchTitle = (item.title || "").toLowerCase().includes(query);
      const matchPlace = (item.place_name || "").toLowerCase().includes(query);
      const matchTags = (item.tags || []).some(t => t.toLowerCase().includes(query));
      const matchDesc = (item.description || "").toLowerCase().includes(query);
      if (!matchTitle && !matchPlace && !matchTags && !matchDesc) return false;
    }

    // 5. 대상 연령 필터
    if (!matchesAgeFilter(item.target_age, age)) return false;

    // 6. 비용 필터
    if (cost !== "전체") {
      if (cost === "무료" && item.cost_type !== "무료") return false;
      if (cost === "유료" && item.cost_type !== "유료") return false;
    }

    return true;
  });

  // 정렬 (3종 모두 정확 동작)
  if (sort === "dday") {
    filteredActivities.sort((a, b) => {
      const oa = a._live ? a._live.sortOrder : 9000;
      const ob = b._live ? b._live.sortOrder : 9000;
      if (oa !== ob) return oa - ob;
      return (a.title || "").localeCompare(b.title || "");
    });
  } else if (sort === "event") {
    filteredActivities.sort((a, b) => {
      const da = a.event_start || a.apply_end || "9999-99-99";
      const db = b.event_start || b.apply_end || "9999-99-99";
      if (da !== db) return da.localeCompare(db);
      return (a.title || "").localeCompare(b.title || "");
    });
  } else if (sort === "latest") {
    filteredActivities.sort((a, b) => {
      const ca = b.created_at || "";
      const cb = a.created_at || "";
      if (ca !== cb) return ca.localeCompare(cb);
      return (b.apply_start || "").localeCompare(a.apply_start || "");
    });
  }

  const countElem = document.getElementById("total-count");
  const countMobileElem = document.getElementById("total-count-mobile");
  if (countElem) countElem.textContent = filteredActivities.length;
  if (countMobileElem) countMobileElem.textContent = filteredActivities.length;

  if (currentView === "calendar") {
    renderCalendar();
  } else {
    renderCards();
  }
}

function resetFilters() {
  document.getElementById("search-input").value = "";
  document.getElementById("clear-search").classList.add("hidden");
  const statusSelect = document.getElementById("filter-status");
  if (statusSelect) statusSelect.value = "전체";
  document.getElementById("filter-region").value = "전체";
  document.getElementById("filter-age").value = "전체";
  document.getElementById("filter-cost").value = "전체";
  document.getElementById("filter-sort").value = "dday";
  setMainRegion("경기권역");
  setCategory("전체");
  switchView("cards");
}

// 9. 카드 뷰 렌더링 (XSS-safe)
function renderCards() {
  const container = document.getElementById("cards-grid");
  const emptyState = document.getElementById("empty-state");
  const bookmarks = getBookmarks();

  if (filteredActivities.length === 0) {
    container.innerHTML = "";
    emptyState.classList.remove("hidden");
    return;
  }

  emptyState.classList.add("hidden");

  container.innerHTML = filteredActivities.map(item => {
    const live = item._live || { status: item.status, d_day: item.d_day };
    const isBookmarked = bookmarks.includes(item.id);
    const safeId = escapeHtml(item.id);

    let ddayBadgeClass = "badge-dday-normal";
    let ddayLabel = live.d_day || live.status || "";
    if (live.status === "상시운영") {
      ddayBadgeClass = "badge-ongoing";
      ddayLabel = "🏛️ 상시운영";
    } else if (live.status === "진행중") {
      ddayBadgeClass = "badge-progress";
      ddayLabel = "✨ 진행중";
    } else if (live.status === "일정확인") {
      ddayBadgeClass = "badge-check";
      ddayLabel = "📋 상세확인";
    } else if (live.status === "접수예정") {
      ddayBadgeClass = "bg-sky-50 text-sky-700 border border-sky-300 font-semibold";
      ddayLabel = `접수예정 (${live.d_day})`;
    } else if (live.status === "진행예정") {
      ddayBadgeClass = "bg-indigo-50 text-indigo-700 border border-indigo-200 font-semibold";
      ddayLabel = `개막 ${live.d_day}`;
    } else if (live.d_day === "오늘마감" || live.d_day === "D-1" || live.d_day === "D-2" || live.d_day === "D-3") {
      ddayBadgeClass = "badge-dday-urgent";
    }

    const isFree = item.cost_type === "무료" || item.cost_type === "참관무료";
    const costBadge = isFree
      ? `<span class="badge-free px-2 py-0.5 rounded text-[10px] font-bold">${escapeHtml(item.cost_type)}</span>`
      : `<span class="bg-amber-50 text-amber-700 border border-amber-200 px-2 py-0.5 rounded text-[10px] font-bold">유료</span>`;

    let catBadgeColor = "bg-slate-100 text-slate-700";
    let catLabel = item.source_name || "";
    if (item.category === "음악공연") {
      catBadgeColor = "bg-sky-50 text-sky-700 border border-sky-200 font-bold";
      catLabel = "🎵 " + catLabel;
    } else if (item.category === "AI코딩대회") {
      catBadgeColor = "bg-purple-50 text-purple-700 border border-purple-200 font-bold";
      catLabel = "🤖 " + catLabel;
    } else if (item.category === "미술글짓기") {
      catBadgeColor = "bg-amber-50 text-amber-700 border border-amber-200 font-bold";
      catLabel = "🎨 " + catLabel;
    } else if (item.category === "스포츠대회") {
      catBadgeColor = "bg-emerald-50 text-emerald-700 border border-emerald-200 font-bold";
      catLabel = "🥋 " + catLabel;
    }

    let dateSummary = "상시 운영 · 공식 포털 확인";
    if (!item.is_ongoing) {
      if (item.event_start && item.event_end && item.event_end !== item.event_start) {
        dateSummary = `일시: ${item.event_start} ~ ${item.event_end}`;
      } else if (item.event_start) {
        dateSummary = `일시: ${item.event_start}`;
      } else if (item.apply_end) {
        dateSummary = `접수마감: ${item.apply_end}`;
      } else {
        dateSummary = "일정: 상세 공지 확인";
      }
    }

    const directHref = safeUrl(item.apply_url) !== "#"
      ? safeUrl(item.apply_url)
      : (safeUrl(item.homepage_url) !== "#" ? safeUrl(item.homepage_url) : safeUrl(item.url));
    const quickLinkHtml = directHref !== "#"
      ? `<a href="${escapeHtml(directHref)}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()" class="text-[11px] text-slate-500 hover:text-indigo-600 font-semibold flex items-center gap-0.5 px-1.5 py-0.5 rounded hover:bg-indigo-50 transition" title="공식 홈페이지/신청 페이지 바로가기">바로가기 <i class="fa-solid fa-arrow-up-right-from-square text-[9px]"></i></a>`
      : "";

    return `
      <div class="activity-card" onclick="openDetailModal('${safeId}')">
        <div>
          <div class="flex items-center justify-between gap-2 mb-2">
            <div class="flex items-center gap-1.5 flex-wrap">
              <span class="${catBadgeColor} px-2 py-0.5 rounded text-[10px] truncate max-w-[180px]">${escapeHtml(catLabel)}</span>
              ${costBadge}
            </div>
            <button onclick="toggleBookmark('${safeId}', event)" class="text-slate-300 hover:text-rose-500 transition p-1 text-sm" aria-label="찜하기">
              <i class="${isBookmarked ? "fa-solid text-rose-500" : "fa-regular"} fa-heart"></i>
            </button>
          </div>

          <h3 class="font-bold text-sm text-slate-900 leading-snug line-clamp-2 mb-2 hover:text-indigo-600 transition">
            ${escapeHtml(item.title)}
          </h3>

          <div class="space-y-1 text-xs text-slate-500 mb-3">
            <div class="flex items-center gap-1.5 truncate">
              <i class="fa-solid fa-location-dot text-slate-400 text-[11px] w-3"></i>
              <span class="truncate">${escapeHtml(item.place_name || item.region)}</span>
            </div>
            <div class="flex items-center gap-1.5 truncate">
              <i class="fa-solid fa-child text-slate-400 text-[11px] w-3"></i>
              <span class="truncate">${escapeHtml(item.target_age || "전연령")}</span>
            </div>
            <div class="flex items-center gap-1.5 truncate">
              <i class="fa-solid fa-calendar text-slate-400 text-[11px] w-3"></i>
              <span class="truncate">${escapeHtml(dateSummary)}</span>
            </div>
          </div>
        </div>

        <div class="pt-3 border-t border-slate-100 flex items-center justify-between gap-2">
          <span class="${ddayBadgeClass} px-2.5 py-0.5 rounded-full text-[11px] font-bold">
            ${escapeHtml(ddayLabel)}
          </span>
          <div class="flex items-center gap-1.5 shrink-0">
            ${quickLinkHtml}
            <span class="text-[11px] text-indigo-600 font-semibold flex items-center gap-1">
              상세보기 <i class="fa-solid fa-chevron-right text-[9px]"></i>
            </span>
          </div>
        </div>
      </div>
    `;
  }).join("");
}

function itemMatchesDate(item, dayStr) {
  if (item.is_ongoing) return false;
  const applyEnd = (item.apply_end || "").slice(0, 10);
  const evStart = (item.event_start || "").slice(0, 10);
  const evEnd = (item.event_end || "").slice(0, 10) || evStart;
  if (applyEnd && applyEnd === dayStr) return true;
  if (evStart && evEnd && evStart <= dayStr && dayStr <= evEnd) return true;
  return false;
}

// 10. 캘린더 뷰 렌더링
function renderCalendar() {
  const year = currentCalendarDate.getFullYear();
  const month = currentCalendarDate.getMonth();

  document.getElementById("calendar-month-title").textContent = `${year}년 ${month + 1}월`;

  const firstDay = new Date(year, month, 1).getDay();
  const lastDate = new Date(year, month + 1, 0).getDate();
  const todayStr = getKstTodayStr();
  if (!selectedCalendarDateStr) {
    selectedCalendarDateStr = todayStr;
  }

  const grid = document.getElementById("calendar-days-grid");
  grid.innerHTML = "";

  for (let i = 0; i < firstDay; i++) {
    grid.innerHTML += `<div class="cal-day opacity-30 bg-transparent border-transparent cursor-default"></div>`;
  }

  for (let day = 1; day <= lastDate; day++) {
    const dayStr = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    const isToday = dayStr === todayStr;
    const isSelected = dayStr === selectedCalendarDateStr;

    const dayItems = filteredActivities.filter(item => itemMatchesDate(item, dayStr));

    let dotsHtml = "";
    if (dayItems.length > 0) {
      dotsHtml = `<div class="mt-1 flex flex-wrap gap-0.5">` +
        dayItems.slice(0, 4).map(item => {
          let dotColor = "bg-indigo-500";
          if (item.category === "음악공연") dotColor = "bg-sky-500";
          if (item.category === "AI코딩대회") dotColor = "bg-purple-500";
          if (item.category === "스포츠대회") dotColor = "bg-emerald-500";
          if (item.category === "미술글짓기") dotColor = "bg-amber-500";
          if (item.category === "도서관체험") dotColor = "bg-blue-500";
          return `<span class="cal-event-dot ${dotColor}"></span>`;
        }).join("") +
        (dayItems.length > 4 ? `<span class="text-[9px] text-slate-400 font-bold">+${dayItems.length - 4}</span>` : "") +
      `</div>`;
    }

    grid.innerHTML += `
      <div class="cal-day ${isToday ? "today" : ""} ${isSelected ? "selected" : ""}" onclick="selectCalendarDate('${dayStr}')">
        <span class="text-xs font-semibold ${isToday ? "text-indigo-600" : "text-slate-700"}">${day}</span>
        ${dotsHtml}
      </div>
    `;
  }

  showCalendarDateDetails(selectedCalendarDateStr);
}

function prevMonth() {
  currentCalendarDate.setMonth(currentCalendarDate.getMonth() - 1);
  renderCalendar();
}

function nextMonth() {
  currentCalendarDate.setMonth(currentCalendarDate.getMonth() + 1);
  renderCalendar();
}

function currentMonth() {
  currentCalendarDate = new Date();
  selectCalendarDate(getKstTodayStr());
}

function selectCalendarDate(dateStr) {
  selectedCalendarDateStr = dateStr;
  renderCalendar();
}

function showCalendarDateDetails(dateStr) {
  const titleElem = document.getElementById("selected-date-title");
  const listElem = document.getElementById("selected-date-list");
  const dayItems = filteredActivities.filter(item => itemMatchesDate(item, dateStr));

  titleElem.innerHTML = `<i class="fa-solid fa-calendar-day text-indigo-500"></i> ${escapeHtml(dateStr)} 일정 (${dayItems.length}건)`;

  if (dayItems.length === 0) {
    listElem.innerHTML = `
      <div class="col-span-full text-slate-400 text-xs py-4 text-center bg-slate-50 rounded-xl border border-slate-100">
        선택한 날짜에 예정된 행사나 마감 일정이 없습니다.
      </div>
    `;
    return;
  }

  listElem.innerHTML = dayItems.map(item => {
    const live = item._live || { status: item.status, d_day: item.d_day };
    const safeId = escapeHtml(item.id);
    return `
      <div class="p-3 bg-white border border-slate-200 rounded-xl flex items-center justify-between gap-2 hover:border-indigo-400 cursor-pointer transition shadow-sm" onclick="openDetailModal('${safeId}')">
        <div class="truncate">
          <span class="text-[10px] font-bold text-indigo-600 bg-indigo-50 px-1.5 py-0.5 rounded">${escapeHtml(item.source_name)}</span>
          <h4 class="font-bold text-xs text-slate-800 truncate mt-1">${escapeHtml(item.title)}</h4>
          <p class="text-[11px] text-slate-500">${escapeHtml(item.place_name || item.region)} · ${escapeHtml(item.target_age)}</p>
        </div>
        <span class="shrink-0 text-xs font-bold text-rose-500 bg-rose-50 px-2 py-1 rounded-lg">${escapeHtml(live.d_day || live.status)}</span>
      </div>
    `;
  }).join("");
}

// 11. 모달 제어
function handleModalImageError() {
  const imgContainer = document.getElementById("modal-image-container");
  const modalImg = document.getElementById("modal-image");
  if (imgContainer) {
    imgContainer.style.display = "none";
    imgContainer.classList.add("hidden");
  }
  if (modalImg) modalImg.removeAttribute("src");
}

function openDetailModal(id) {
  try {
    const item = allActivities.find(a => a.id === id);
    if (!item) {
      console.warn("해당 ID의 행사를 찾을 수 없습니다:", id);
      return;
    }

    currentModalActivity = item;
    const live = item._live || { status: item.status, d_day: item.d_day };
    const setElemText = (elId, text) => {
      const el = document.getElementById(elId);
      if (el) el.textContent = text || "";
    };

    setElemText("modal-category-badge", item.category || "기타");
    setElemText("modal-dday-badge", live.d_day || live.status || "확인");
    setElemText("modal-cost-badge", item.cost_type || "무료");
    setElemText("modal-title", item.title || "행사 안내");
    setElemText("modal-place", item.place_name || item.region || "상세 안내 참조");
    setElemText("modal-address", item.address || item.place_name || "");
    setElemText("modal-source", item.source_name || "공식 주최 기관");
    setElemText("modal-age", item.target_age || "전연령");

    if (item.is_ongoing) {
      setElemText("modal-apply-period", "상시 운영 (공식 포털 접수 일정 확인)");
      setElemText("modal-event-period", "상시 운영 / 회차별 일정 확인");
    } else {
      const applyPeriod = (item.apply_start || item.apply_end)
        ? `${item.apply_start || "공지 참조"} ~ ${item.apply_end || "선착순 마감"}`
        : "상세 공지 확인";
      const eventPeriod = item.event_start
        ? `${item.event_start}${item.event_end && item.event_end !== item.event_start ? " ~ " + item.event_end : ""}`
        : "상세 공지 확인";
      setElemText("modal-apply-period", applyPeriod);
      setElemText("modal-event-period", eventPeriod);
    }

    setElemText("modal-cost-info", item.cost_info || item.cost_type || "무료");

    const descEl = document.getElementById("modal-description");
    if (descEl) {
      descEl.innerHTML = linkifyDescription(item.description || "상세 페이지를 통해 상세한 안내를 확인해 주세요.");
    }

    const links = buildItemLinks(item);
    const linksSection = document.getElementById("modal-links-section");
    const linksList = document.getElementById("modal-links-list");
    if (linksSection && linksList) {
      if (links.length > 0) {
        linksList.innerHTML = links.map(lk => {
          const styleMap = {
            apply: "bg-emerald-600 hover:bg-emerald-700 text-white border-emerald-600 shadow-xs",
            homepage: "bg-indigo-600 hover:bg-indigo-700 text-white border-indigo-600 shadow-xs",
            primary: "bg-indigo-600 hover:bg-indigo-700 text-white border-indigo-600 shadow-xs",
            source: "bg-white hover:bg-slate-100 text-slate-700 border-slate-200",
          };
          const cls = styleMap[lk.kind] || styleMap.source;
          const domainBadge = lk.domain
            ? `<span class="text-[10px] opacity-80 truncate max-w-[140px]">${escapeHtml(lk.domain)}</span>`
            : "";
          return `
            <a href="${escapeHtml(lk.href)}" target="_blank" rel="noopener noreferrer"
               class="w-full px-3 py-2 rounded-lg border text-xs font-semibold flex items-center justify-between gap-2 transition ${cls}">
              <span class="flex items-center gap-1.5 truncate">
                <i class="fa-solid fa-globe text-[11px] shrink-0"></i>
                <span class="truncate">${escapeHtml(lk.label)}</span>
              </span>
              <span class="flex items-center gap-1.5 shrink-0">
                ${domainBadge}
                <i class="fa-solid fa-arrow-up-right-from-square text-[10px]"></i>
              </span>
            </a>
          `;
        }).join("");
        linksSection.classList.remove("hidden");
      } else {
        linksList.innerHTML = `<div class="text-[11px] text-slate-500">제공된 공식 URL이 없습니다.</div>`;
        linksSection.classList.remove("hidden");
      }
    }

    const sourceLinkEl = document.getElementById("modal-source-link");
    if (sourceLinkEl) {
      const srcTarget = links[0] ? links[0].href : safeUrl(item.url);
      if (srcTarget !== "#") {
        sourceLinkEl.href = srcTarget;
        sourceLinkEl.classList.remove("pointer-events-none", "text-slate-500");
      } else {
        sourceLinkEl.removeAttribute("href");
        sourceLinkEl.classList.add("pointer-events-none", "text-slate-500");
      }
    }

    const tagsContainer = document.getElementById("modal-tags");
    if (tagsContainer) {
      tagsContainer.innerHTML = (item.tags || []).map(t => `<span class="bg-slate-100 text-slate-600 px-2 py-1 rounded-md text-[11px] font-medium">${escapeHtml(t)}</span>`).join("");
    }

    const imgContainer = document.getElementById("modal-image-container");
    const modalImg = document.getElementById("modal-image");
    if (imgContainer && modalImg) {
      const imgHref = safeUrl(item.image_url);
      if (imgHref !== "#" && !imgHref.includes("favicon") && !imgHref.endsWith(".ico")) {
        modalImg.src = imgHref;
        modalImg.alt = item.title || "포스터 이미지";
        imgContainer.style.display = "block";
        imgContainer.classList.remove("hidden");
      } else {
        handleModalImageError();
      }
    }

    const urlBtn = document.getElementById("modal-url-btn");
    const urlBtnLabel = document.getElementById("modal-url-btn-label");
    const sourceUrlBtn = document.getElementById("modal-source-url-btn");
    const primaryLink = links[0] || null;
    const rawSrcHref = safeUrl(item.url);

    if (urlBtn) {
      if (primaryLink) {
        urlBtn.href = primaryLink.href;
        urlBtn.classList.remove("opacity-50", "pointer-events-none");
        if (urlBtnLabel) {
          urlBtnLabel.textContent = primaryLink.kind === "apply"
            ? "신청 페이지 바로가기"
            : (primaryLink.kind === "homepage" ? "공식 홈페이지 바로가기" : "공식 예매/상세 페이지 바로가기");
        }
      } else {
        urlBtn.href = "#";
        urlBtn.classList.add("opacity-50", "pointer-events-none");
        if (urlBtnLabel) urlBtnLabel.textContent = "연결된 페이지 없음";
      }
    }

    if (sourceUrlBtn) {
      if (primaryLink && rawSrcHref !== "#" && rawSrcHref !== primaryLink.href) {
        sourceUrlBtn.href = rawSrcHref;
        sourceUrlBtn.classList.remove("hidden");
        sourceUrlBtn.classList.add("flex");
      } else {
        sourceUrlBtn.classList.add("hidden");
        sourceUrlBtn.classList.remove("flex");
      }
    }

    const modalBody = document.getElementById("modal-body");
    if (modalBody) modalBody.scrollTop = 0;

    updateModalBookmarkBtn(item.id);

    if (!window.location.hash.includes("detail")) {
      try {
        history.pushState({ modalOpen: true }, "", "#detail");
      } catch (e) {
        console.debug("History pushState skip:", e);
      }
    }

    const modal = document.getElementById("detail-modal");
    if (modal) {
      modal.style.display = "flex";
      modal.classList.remove("hidden");
      modal.classList.add("flex");
      document.body.style.overflow = "hidden";
    }
  } catch (err) {
    console.error("openDetailModal 오류:", err);
  }
}

function openOriginalImage() {
  if (currentModalActivity && currentModalActivity.image_url) {
    const u = safeUrl(currentModalActivity.image_url);
    if (u !== "#") window.open(u, "_blank", "noopener,noreferrer");
  }
}

function updateModalBookmarkBtn(id) {
  const bookmarks = getBookmarks();
  const isBookmarked = bookmarks.includes(id);
  const btn = document.getElementById("modal-bookmark-btn");
  if (btn) {
    if (isBookmarked) {
      btn.innerHTML = `<i class="fa-solid fa-heart text-rose-500"></i><span class="text-rose-600">찜취소</span>`;
    } else {
      btn.innerHTML = `<i class="fa-regular fa-heart text-rose-500"></i><span>찜하기</span>`;
    }
  }
}

function toggleModalBookmark() {
  if (currentModalActivity) {
    toggleBookmark(currentModalActivity.id);
  }
}

function closeModal() {
  const modal = document.getElementById("detail-modal");
  if (modal) {
    modal.style.display = "none";
    modal.classList.add("hidden");
    modal.classList.remove("flex");
    document.body.style.overflow = "auto";

    if (window.location.hash.includes("detail")) {
      try {
        history.back();
      } catch (e) {
        // ignore
      }
    }
  }
}

window.addEventListener("popstate", () => {
  const modal = document.getElementById("detail-modal");
  if (modal && modal.style.display !== "none" && !modal.classList.contains("hidden")) {
    modal.style.display = "none";
    modal.classList.add("hidden");
    modal.classList.remove("flex");
    document.body.style.overflow = "auto";
  }
});

window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeModal();
  }
});

window.addEventListener("click", (e) => {
  const modal = document.getElementById("detail-modal");
  if (e.target === modal) {
    closeModal();
  }
});
