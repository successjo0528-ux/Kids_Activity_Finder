import hashlib
from datetime import datetime, date, timezone, timedelta
from typing import List, Optional, Dict, Any
from dataclasses import dataclass, field, asdict

# KST (Korea Standard Time, UTC+9)
KST = timezone(timedelta(hours=9))


def kst_now() -> datetime:
    """한국 표준시(KST) 기준 현재 datetime 반환"""
    return datetime.now(KST)


def kst_today() -> date:
    """한국 표준시(KST) 기준 오늘 date 반환"""
    return kst_now().date()


def _parse_ymd(val: Optional[str]) -> Optional[date]:
    if not val or len(val) < 10:
        return None
    try:
        return datetime.strptime(val[:10], "%Y-%m-%d").date()
    except Exception:
        return None


@dataclass
class ActivityItem:
    """체험, 행사, 대회 통합 데이터 모델 (순수 표준 dataclass 기반)"""
    source_key: str
    source_name: str
    title: str
    category: str = "기타체험"
    tags: List[str] = field(default_factory=list)
    target_age: str = "전연령"
    region: str = "성남시"
    place_name: str = ""
    address: str = ""
    cost_type: str = "무료"
    cost_info: str = ""
    apply_start: Optional[str] = ""
    apply_end: Optional[str] = ""
    event_start: Optional[str] = ""
    event_end: Optional[str] = ""
    status: str = "진행중"
    d_day: str = ""
    url: str = ""
    homepage_url: str = ""
    apply_url: str = ""
    image_url: str = ""
    description: str = ""
    created_at: str = field(default_factory=lambda: kst_now().isoformat())
    id: str = ""
    is_ongoing: bool = False
    date_verified: bool = True

    def __post_init__(self):
        # 고유 ID가 없으면 제목, 출처, 장소, 행사일/URL 기반으로 해시 생성
        if not self.id:
            raw = f"{self.source_key}_{self.title}_{self.place_name}_{self.event_start or self.url}"
            self.id = hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]

        # KST 기준 D-Day 및 상태 자동 계산
        self._calculate_status_and_d_day()

    def _calculate_status_and_d_day(self):
        if self.is_ongoing:
            self.status = "상시운영"
            self.d_day = "상시"
            return

        today = kst_today()
        start_date = _parse_ymd(self.apply_start)
        end_date = _parse_ymd(self.apply_end)

        # 1. 접수 시작일이 아직 미래인 경우 -> 접수예정
        if start_date and today < start_date:
            diff = (start_date - today).days
            self.status = "접수예정"
            self.d_day = f"D-{diff}"
            return

        # 2. 접수 마감일이 있는 경우 -> 마감 / 마감임박 / 접수중
        if end_date:
            diff = (end_date - today).days
            if diff < 0:
                self.status = "마감"
                self.d_day = "마감"
            elif diff == 0:
                self.status = "마감임박"
                self.d_day = "오늘마감"
            elif diff <= 3:
                self.status = "마감임박"
                self.d_day = f"D-{diff}"
            else:
                self.status = "접수중"
                self.d_day = f"D-{diff}"
            return

        # 3. 접수 일정이 없고 행사 시작/종료일만 있는 경우 (다일간 전시 포함)
        ev_start = _parse_ymd(self.event_start)
        ev_end = _parse_ymd(self.event_end)
        if ev_start or ev_end:
            ev_s = ev_start or ev_end
            ev_e = ev_end or ev_start
            if ev_e < today:
                self.status = "종료"
                self.d_day = "종료"
            elif ev_s <= today <= ev_e:
                self.status = "진행중"
                self.d_day = "진행중"
            else:
                diff = (ev_s - today).days
                self.status = "진행예정"
                self.d_day = f"D-{diff}"
            return

        # 4. 날짜 정보가 없고 상시운영도 아닌 경우
        self.status = "일정확인"
        self.d_day = "상세확인"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
