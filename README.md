# 🎈 Kids Activity Finder (키즈 & 온가족 문화·체험·스포츠·AI 탐색기)

> **성남·경기 권역 중심의 공공도서관, 박물관, 미술관, 음악회, 스포츠 시설 및 어린이·청소년 AI·미술·글짓기 공모전까지!**  
> PC 단독 앱과 스마트폰(LTE/Wi-Fi)에서 마감된 행사 없이 유효한 정보만 확인하는 통합 스마트 탐색기 (v4.2)

---

## 🌐 서비스 접속 및 GitHub 저장소

* **📱 모바일/스마트폰 웹앱 (PWA):**  
  👉 **[https://successjo0528-ux.github.io/Kids_Activity_Finder/](https://successjo0528-ux.github.io/Kids_Activity_Finder/)**
* **💻 GitHub 공식 저장소:**  
  👉 **[https://github.com/successjo0528-ux/Kids_Activity_Finder](https://github.com/successjo0528-ux/Kids_Activity_Finder)**
* **🖥️ PC 실행:** `Tool_Dashboard`에서 **[Kids Activity Finder] ➡️ [실행]** 또는 폴더 내 **`run.bat`** 실행
* **📦 아카이브 보관 경로:** `G:\My Program\[Archive]\Kids_Activity_Finder\`

---

## 🎯 주요 개선 특징 (v4.2)

* **🔗 공식 홈페이지 · 신청 페이지 바로가기 직결:**
  * 공모전·콩쿠르·마라톤·도서관·전시·과학관 상세 페이지에서 추출한 주최사 공식 홈페이지(`homepage_url`)와 온라인 신청 페이지(`apply_url`)를 상세 모달 상단 전용 섹션, 하단 고정 버튼, 카드 `바로가기 ↗`로 즉시 열 수 있습니다.

* **🛑 마감 누수 원천 차단:**
  * 마감(`D+N`, `선착순 마감`, `모집완료`) 및 날짜 미확인 공지에 가짜 날짜를 붙이지 않고 즉시 제외합니다.
  * 성공한 크롤링 채널은 최신 결과로 완전 교체해 조기 마감된 옛 공지가 유령처럼 남지 않습니다.
  * 웹앱에서도 브라우저 KST 날짜를 기준으로 만료 여부를 실시간 재계산해 자동 숨김 처리합니다.
* **🏛️ 11대 채널 통합 수집 (실시간 크롤러 8종 + 상시운영 포털 3종):**
  * **대회·공모전·콩쿠르 확장:** 위비티·콘테스트코리아·**씽굿·올콘·알럽콘·한국코드페어·소년한국일보**, **클래식허브(음악 콩쿠르)**, **마라톤온라인(5km·가족런)·대한/경기도태권도협회**
  * **체험·전시·도서관·과학관:** 서울시 공공서비스예약, **사이언스올**, GGCF 3관(경기도어린이박물관·경기도미술관·실학박물관), 포항시립미술관(POMA), 성남시립·포항시립·인천 연수구립도서관, 코엑스
  * **상시운영 포털:** 국립중앙박물관, 성남시·포항시·인천시 포털, 문화센터 등 (`기간한정` 필터 지원)
* **⚡ 즉각 실행 PC 런처 (`launcher.py`):**
  * 실행 즉시 창이 열리고 백그라운드에서 최신 데이터를 자동 수집·갱신하며, 창을 닫으면 백그라운드 서버도 깔끔하게 종료됩니다.

---

## ⚙️ 실행 및 배포

1. **PC 원클릭 실행:** `run.bat` (또는 `Tool_Dashboard`) 실행 → Edge 단독 앱 창 즉시 팝업
2. **수동 크롤링 & 전수 검증:**
   - `python crawler_runner.py` (전체 수집)
   - `python verify_all.py` (9단계 무결성·마감 누수·URL 생존 검증)
   - `python -m unittest test_core.py -v` (핵심 로직 단위 테스트)
3. **클라우드 자동화 (`.github/workflows/daily_crawler.yml`):** 매일 06:30 KST 자동 스케줄 + `workflow_dispatch` Webhook 지원
4. **수동 GitHub 동기화:** **`push_to_github.bat`** 실행 시 원격 변경사항 Rebase 후 안전하게 푸시
