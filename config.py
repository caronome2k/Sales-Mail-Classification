# =============================================================================
# config.py
# Sales AI - 전역 설정 파일
#
# ★ DB 전환 방법 ★
#   DB_TYPE = "sqlite"      → 로컬 개발용 SQLite
#   DB_TYPE = "postgresql"  → 운영용 PostgreSQL
#
# PostgreSQL 전환 시 추가로 .env 파일의 PostgreSQL 항목도 채워야 함
# =============================================================================

import os
from dotenv import load_dotenv

load_dotenv()  # .env 파일 로드

# =============================================================================
# ★★★ DB 타입 스위치 - 여기만 바꾸면 됨 ★★★
# =============================================================================
DB_TYPE = "sqlite"          # "sqlite" 또는 "postgresql"
# =============================================================================

# =============================================================================
# ★★★ 네트워크 모드 스위치 - 여기만 바꾸면 됨 ★★★
# =============================================================================
NETWORK_MODE = "open"       # "open"   → 오픈망: Claude API + Claude Vision
                            # "closed" → 폐쇄망: 사내 LLM + Upstage AI-OCR
# =============================================================================

# =============================================================================
# ★★★ PDF 처리 모드 스위치 - 여기만 바꾸면 됨 ★★★
# =============================================================================
PDF_MODE = "auto"           # "auto"       → 텍스트 추출 시도 후 자동 분기 (권장)
                            #                텍스트 있으면 pdfplumber 사용
                            #                스캔 PDF 감지 시 llm/ocr 로 fallback
                            # "pdfplumber" → 텍스트 기반 PDF 직접 파싱 (빠름, 비용 없음)
                            # "llm"        → LLM Vision API 전송 (NETWORK_MODE 따라 분기)
                            # "ocr"        → OCR API 전송 (NETWORK_MODE 따라 분기)
# =============================================================================

# -----------------------------------------------------------------------------
# SQLite 설정
# -----------------------------------------------------------------------------
SQLITE_DB_PATH = os.getenv("SQLITE_DB_PATH", "sales_ai.db")  # DB 파일 경로
SQLITE_URL = f"sqlite:///{SQLITE_DB_PATH}"

# -----------------------------------------------------------------------------
# PostgreSQL 설정 (.env 파일에서 읽어옴)
# -----------------------------------------------------------------------------
PG_HOST     = os.getenv("PG_HOST",     "localhost")
PG_PORT     = os.getenv("PG_PORT",     "5432")
PG_DATABASE = os.getenv("PG_DATABASE", "sales_ai")
PG_USER     = os.getenv("PG_USER",     "")
PG_PASSWORD = os.getenv("PG_PASSWORD", "")
POSTGRESQL_URL = (
    f"postgresql://{PG_USER}:{PG_PASSWORD}"
    f"@{PG_HOST}:{PG_PORT}/{PG_DATABASE}"
)

# -----------------------------------------------------------------------------
# 활성 DATABASE_URL (DB_TYPE 에 따라 자동 선택)
# -----------------------------------------------------------------------------
if DB_TYPE == "sqlite":
    DATABASE_URL = SQLITE_URL
elif DB_TYPE == "postgresql":
    DATABASE_URL = POSTGRESQL_URL
else:
    raise ValueError(f"지원하지 않는 DB_TYPE: '{DB_TYPE}'. 'sqlite' 또는 'postgresql' 만 허용.")

# -----------------------------------------------------------------------------
# SQLAlchemy 엔진 옵션 (DB_TYPE 별로 다르게 적용)
# -----------------------------------------------------------------------------
if DB_TYPE == "sqlite":
    ENGINE_OPTIONS = {
        "connect_args": {"check_same_thread": False},  # SQLite 멀티스레드 허용
        "echo": False,   # True 로 바꾸면 실행 SQL 콘솔 출력 (디버깅용)
    }
elif DB_TYPE == "postgresql":
    ENGINE_OPTIONS = {
        "pool_size":         5,      # 기본 커넥션 풀 크기
        "max_overflow":      10,     # 풀 초과 시 추가 허용 커넥션 수
        "pool_timeout":      30,     # 커넥션 대기 타임아웃 (초)
        "pool_recycle":      1800,   # 커넥션 재사용 주기 (초) - 세션 끊김 방지
        "echo":              False,  # True 로 바꾸면 실행 SQL 콘솔 출력
    }

# =============================================================================
# ★★★ 도메인 설정 - 회사 환경에 맞게 수정 ★★★
# =============================================================================

# 내부 도메인: 우리 회사 직원 메일 계정
# → 발신자가 여기 속하면 "우리가 보낸 메일"로 판단
# .env 예시: INTERNAL_DOMAINS=mycompany.com,mycompany.co.kr
INTERNAL_DOMAINS = {
    d.strip().lower()
    for d in os.getenv("INTERNAL_DOMAINS", "mycompany.com").split(",")
    if d.strip()
}

# OUTBOUND 전용 도메인: 외부 발송 전용 계정 (뉴스레터, 알림, noreply 등)
# → 발신자가 여기 속하면 무조건 OUTBOUND 처리
# .env 예시: OUTBOUND_ONLY_DOMAINS=newsletter.mycompany.com,noreply.mycompany.com
OUTBOUND_ONLY_DOMAINS = {
    d.strip().lower()
    for d in os.getenv("OUTBOUND_ONLY_DOMAINS", "").split(",")
    if d.strip()
}

# 파트너 도메인: 외부지만 신뢰하는 협력사
# → INBOUND 로 처리하되 is_partner=True 플래그 부여
# .env 예시: PARTNER_DOMAINS=trusted-partner.com,agent-co.kr
PARTNER_DOMAINS = {
    d.strip().lower()
    for d in os.getenv("PARTNER_DOMAINS", "").split(",")
    if d.strip()
}

# AI 비서 계정 이메일 (Forwarding 수신 전용 계정)
# → 이 계정이 발신자인 메일은 처리 대상에서 제외
AI_ASSISTANT_EMAIL = os.getenv("AI_ASSISTANT_EMAIL", "salesai@mycompany.com").lower()

# =============================================================================

# -----------------------------------------------------------------------------
# 공통 애플리케이션 설정
# -----------------------------------------------------------------------------

# Thread 재구성 관련
THREAD_SUBJECT_SIMILARITY_THRESHOLD = 0.85   # Subject 유사도 임계값 (85% 이상이면 같은 Thread로 판단)
THREAD_MERGE_WINDOW_DAYS            = 30     # Thread 병합 탐색 기간 (일)

# AI 신뢰도 임계값
CONFIDENCE_AUTO_CONFIRM  = 0.90   # 이상이면 자동 확정
CONFIDENCE_HUMAN_REVIEW  = 0.70   # 이상 ~ 자동확정 미만이면 Human Review Queue
# CONFIDENCE_HUMAN_REVIEW 미만이면 저장 보류 + 즉시 Human Review 요청

# 가격 추출 신뢰도 (가격은 더 엄격하게)
CONFIDENCE_PRICE_STRICT  = 0.95

# 충돌 감지 임계값
PRICE_CONFLICT_THRESHOLD = 0.20   # 직전 확정가 대비 ±20% 초과 시 경고

# -----------------------------------------------------------------------------
# 설정 확인 출력 (개발 중 디버깅용)
# -----------------------------------------------------------------------------
def print_config():
    print("=" * 55)
    print(f"  DB_TYPE              : {DB_TYPE}")
    print(f"  DATABASE_URL         : {DATABASE_URL}")
    print(f"  NETWORK_MODE         : {NETWORK_MODE}")
    print(f"  PDF_MODE             : {PDF_MODE}")
    print(f"  INTERNAL_DOMAINS     : {INTERNAL_DOMAINS}")
    print(f"  OUTBOUND_ONLY_DOMAINS: {OUTBOUND_ONLY_DOMAINS or '(없음)'}")
    print(f"  PARTNER_DOMAINS      : {PARTNER_DOMAINS or '(없음)'}")
    print(f"  AI_ASSISTANT_EMAIL   : {AI_ASSISTANT_EMAIL}")
    print("=" * 55)


if __name__ == "__main__":
    print_config()