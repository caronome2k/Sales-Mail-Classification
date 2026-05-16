# =============================================================================
# database.py
# Sales AI - SQLAlchemy 엔진 & 세션 관리
#
# config.py 의 DB_TYPE 에 따라 SQLite / PostgreSQL 자동 분기
# 이 파일은 수정할 필요 없음 - config.py 만 바꾸면 됨
# =============================================================================

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base
from config import DATABASE_URL, ENGINE_OPTIONS, DB_TYPE

# =============================================================================
# Base - 모든 모델(테이블)이 상속받는 기본 클래스
# =============================================================================
Base = declarative_base()

# =============================================================================
# Engine 생성
# =============================================================================
engine = create_engine(DATABASE_URL, **ENGINE_OPTIONS)

# -----------------------------------------------------------------------------
# SQLite 전용 설정: WAL 모드 활성화
# WAL(Write-Ahead Logging): SQLite 에서 읽기/쓰기 동시성 향상
# PostgreSQL 은 자체적으로 처리하므로 불필요
# -----------------------------------------------------------------------------
if DB_TYPE == "sqlite":
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")   # 동시 읽기/쓰기 허용
        cursor.execute("PRAGMA foreign_keys=ON")    # 외래키 제약 활성화 (SQLite 기본 OFF)
        cursor.close()

# =============================================================================
# Session 팩토리
# =============================================================================
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,   # 수동 commit/rollback
    autoflush=False,    # 수동 flush
)

# =============================================================================
# DB 세션 컨텍스트 매니저
# 사용법:
#   with get_db() as db:
#       db.query(...)
# =============================================================================
from contextlib import contextmanager

@contextmanager
def get_db():
    """
    DB 세션을 컨텍스트 매니저로 제공.
    with 블록이 끝나면 자동으로 닫힘.
    예외 발생 시 자동 rollback.
    """
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

# =============================================================================
# 테이블 생성 (모든 models.py 의 테이블을 DB에 생성)
# =============================================================================
def init_db():
    """
    DB 테이블 초기화.
    최초 1회 또는 스키마 변경 시 호출.
    기존 테이블이 있으면 건드리지 않음 (checkfirst=True 기본값).
    """
    import models  # noqa: F401 - 모델 등록을 위해 import 필요
    Base.metadata.create_all(bind=engine)
    print(f"[DB] 테이블 초기화 완료 ({DB_TYPE})")
    print(f"[DB] 연결: {DATABASE_URL}")


# =============================================================================
# 테이블 전체 삭제 후 재생성 (개발 중 스키마 리셋용)
# ★ 운영 환경에서는 절대 사용 금지
# =============================================================================
def reset_db():
    """
    개발 중 스키마가 바뀌었을 때 전체 리셋.
    모든 데이터가 삭제되므로 개발 환경에서만 사용.
    """
    if DB_TYPE == "postgresql":
        confirm = input("PostgreSQL DB를 리셋합니다. 계속하시겠습니까? (yes 입력): ")
        if confirm != "yes":
            print("취소됨.")
            return

    import models  # noqa: F401
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    print(f"[DB] 리셋 완료 ({DB_TYPE})")


if __name__ == "__main__":
    init_db()
