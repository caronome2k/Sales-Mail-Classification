# =============================================================================
# models.py
# Sales AI - SQLAlchemy ORM 모델 (테이블 정의)
#
# SQLite / PostgreSQL 공용으로 작성됨
# ENUM, JSON 등 DB별 차이는 SQLAlchemy 표준 방식으로 처리
# =============================================================================

import uuid
from datetime import datetime

from sqlalchemy import (
    Column, String, Text, Integer, Numeric,
    DateTime, Boolean, ForeignKey, Index
)
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID as PG_UUID, JSONB
from sqlalchemy import JSON

from database import Base
from config import DB_TYPE

# =============================================================================
# 헬퍼: DB_TYPE 에 따른 타입 선택
# =============================================================================

def _uuid_col(primary_key=False, foreign_key=None):
    """
    UUID 컬럼 생성.
    SQLite  → String(36)  으로 저장
    PostgreSQL → 네이티브 UUID 타입 사용
    """
    if DB_TYPE == "postgresql":
        col_type = PG_UUID(as_uuid=True)
    else:
        col_type = String(36)

    if primary_key:
        return Column(col_type, primary_key=True, default=lambda: str(uuid.uuid4()))
    elif foreign_key:
        return Column(col_type, ForeignKey(foreign_key), nullable=True)
    else:
        return Column(col_type, default=lambda: str(uuid.uuid4()))


def _json_col(nullable=True):
    """
    JSON 컬럼 생성.
    SQLite     → JSON (텍스트로 저장)
    PostgreSQL → JSONB (네이티브, 인덱싱 가능)
    """
    if DB_TYPE == "postgresql":
        return Column(JSONB, nullable=nullable)
    else:
        return Column(JSON, nullable=nullable)


def _now():
    return datetime.utcnow()


# =============================================================================
# T1. CUSTOMER
# =============================================================================
class Customer(Base):
    __tablename__ = "customer"

    customer_id   = _uuid_col(primary_key=True)
    customer_name = Column(String(200), nullable=False)
    domain        = Column(String(200), nullable=True, index=True)   # 메일 도메인 (자동 매핑용)
    alias_names   = _json_col()                                       # 고객사 별칭 목록
    sap_bp_code   = Column(String(50),  nullable=True)                # ▶ SAP 연계용 (나중에)
    created_at    = Column(DateTime, default=_now)
    updated_at    = Column(DateTime, default=_now, onupdate=_now)

    # Relationships
    deals = relationship("Deal", back_populates="customer")


# =============================================================================
# T2. SALES_PERSON
# =============================================================================
class SalesPerson(Base):
    __tablename__ = "sales_person"

    sales_person_id = _uuid_col(primary_key=True)
    name            = Column(String(100), nullable=False)
    email           = Column(String(200), nullable=False, unique=True, index=True)
    sap_user_id     = Column(String(50),  nullable=True)   # ▶ SAP 연계용 (나중에)
    created_at      = Column(DateTime, default=_now)

    # Relationships
    deals = relationship("Deal", back_populates="sales_person")


# =============================================================================
# T3. DEAL (Thread = 1 Deal)
# =============================================================================
class Deal(Base):
    __tablename__ = "deal"

    deal_id         = _uuid_col(primary_key=True)
    thread_id       = Column(String(500), nullable=True, index=True)   # 메일 conversationId
    thread_subject  = Column(String(500), nullable=True)               # 원본 메일 제목
    deal_type       = Column(String(50),  nullable=True)               # RFQ/NEGO/SALES_ORDER/RMA/GENERAL
    deal_status     = Column(String(50),  nullable=True, default="OPEN") # OPEN/IN_PROGRESS/PENDING/CLOSED/CANCELLED
    priority        = Column(String(20),  nullable=True, default="NORMAL") # LOW/NORMAL/HIGH/URGENT
    customer_id     = Column(String(36),  ForeignKey("customer.customer_id"), nullable=True)
    sales_person_id = Column(String(36),  ForeignKey("sales_person.sales_person_id"), nullable=True)
    opened_at       = Column(DateTime, nullable=True)    # Thread 최초 메일 일시
    last_activity_at= Column(DateTime, nullable=True)    # 가장 최근 메일 일시
    closed_at       = Column(DateTime, nullable=True)
    summary_ai      = Column(Text, nullable=True)         # AI 생성 Deal 요약
    sap_so_number   = Column(String(50), nullable=True)   # ▶ SAP 연계용 (나중에)

    # Thread 재구성 관련
    merge_flag      = Column(Boolean, default=False)      # Thread 병합 불확실 플래그
    merge_note      = Column(Text, nullable=True)         # 병합 판단 근거 메모

    created_at      = Column(DateTime, default=_now)
    updated_at      = Column(DateTime, default=_now, onupdate=_now)

    # Relationships
    customer     = relationship("Customer",     back_populates="deals")
    sales_person = relationship("SalesPerson",  back_populates="deals")
    mails        = relationship("DealMail",     back_populates="deal")
    line_items   = relationship("DealLineItem", back_populates="deal")
    rma_detail   = relationship("RmaDetail",    back_populates="deal", uselist=False)

    __table_args__ = (
        Index("ix_deal_customer_status", "customer_id", "deal_status"),
    )


# =============================================================================
# T4. DEAL_MAIL
# =============================================================================
class DealMail(Base):
    __tablename__ = "deal_mail"

    mail_id             = _uuid_col(primary_key=True)
    deal_id             = Column(String(36), ForeignKey("deal.deal_id"), nullable=False)

    # 메일 식별
    message_id          = Column(String(500), nullable=True, unique=True, index=True)  # 중복 방지 핵심
    in_reply_to         = Column(String(500), nullable=True)
    conversation_id     = Column(String(500), nullable=True, index=True)  # Graph API conversationId

    # 발신/수신 정보 (Forwarding 메타데이터)
    direction           = Column(String(20),  nullable=True)   # INBOUND/OUTBOUND/INTERNAL
    sender_email        = Column(String(200), nullable=True)
    recipient_emails    = _json_col()                          # To/CC 목록
    forwarded_by        = Column(String(200), nullable=True)   # Forwarding한 Sales Person
    original_sender     = Column(String(200), nullable=True)   # 실제 원본 발신자
    original_recipient  = Column(String(500), nullable=True)   # 실제 원본 수신자
    original_sent_at    = Column(DateTime, nullable=True)      # 원본 발송 시각
    forwarded_at        = Column(DateTime, nullable=True)      # AI 비서 수신 시각

    # 메일 내용
    subject             = Column(String(500), nullable=True)
    body_text           = Column(Text, nullable=True)          # 노이즈 제거 후 본문
    signature_raw       = Column(Text, nullable=True)          # 추출된 서명 원문
    language            = Column(String(10),  nullable=True)   # ko/en/mixed

    # 분류 결과 (Group 2)
    mail_type           = Column(String(50),  nullable=True)   # 메일 유형
    primary_type        = Column(String(50),  nullable=True)   # 주 Order Type
    secondary_types     = _json_col()                          # 부 Order Type 배열
    chain_position      = Column(String(50),  nullable=True)   # INITIATION/QUOTATION/NEGOTIATION 등
    chain_sequence      = Column(Integer,     nullable=True)   # Thread 내 순서

    # AI 신뢰도
    ai_confidence       = Column(Numeric(4, 3), nullable=True) # 0.000 ~ 1.000

    # 원본 참조
    raw_mail_ref        = Column(String(500), nullable=True)   # 원본 메일 저장 경로/ID

    created_at          = Column(DateTime, default=_now)

    # Relationships
    deal        = relationship("Deal",        back_populates="mails")
    attachments = relationship("Attachment",  back_populates="mail")

    __table_args__ = (
        Index("ix_deal_mail_deal_sent", "deal_id", "original_sent_at"),
    )


# =============================================================================
# T5. DEAL_LINE_ITEM
# =============================================================================
class DealLineItem(Base):
    __tablename__ = "deal_line_item"

    line_item_id      = _uuid_col(primary_key=True)
    deal_id           = Column(String(36), ForeignKey("deal.deal_id"), nullable=False)
    line_no           = Column(Integer, nullable=True)             # 라인 번호

    # 품목 정보 (원문 보존)
    product_name_raw  = Column(String(500), nullable=True)         # 메일 원문 품목명
    part_no_raw       = Column(String(200), nullable=True)         # 메일 원문 Part No.
    sap_material_code = Column(String(50),  nullable=True)         # ▶ SAP 연계용 (나중에)

    # 수량/단가 (최신값)
    quantity          = Column(Numeric(18, 4), nullable=True)
    unit              = Column(String(20),     nullable=True)      # EA/BOX/SET 등
    unit_price        = Column(Numeric(18, 4), nullable=True)
    currency          = Column(String(3),      nullable=True)      # KRW/USD/EUR
    total_price       = Column(Numeric(18, 4), nullable=True)

    # AI 신뢰도
    ai_confidence     = Column(Numeric(4, 3), nullable=True)

    created_at        = Column(DateTime, default=_now)
    updated_at        = Column(DateTime, default=_now, onupdate=_now)

    # Relationships
    deal    = relationship("Deal",             back_populates="line_items")
    history = relationship("LineItemHistory",  back_populates="line_item")


# =============================================================================
# T6. LINE_ITEM_HISTORY (Revision 이력)
# =============================================================================
class LineItemHistory(Base):
    __tablename__ = "line_item_history"

    history_id    = _uuid_col(primary_key=True)
    line_item_id  = Column(String(36), ForeignKey("deal_line_item.line_item_id"), nullable=False)
    mail_id       = Column(String(36), ForeignKey("deal_mail.mail_id"), nullable=True)

    revision_no   = Column(Integer,       nullable=False)          # 1, 2, 3...
    quantity      = Column(Numeric(18, 4), nullable=True)
    unit_price    = Column(Numeric(18, 4), nullable=True)
    currency      = Column(String(3),      nullable=True)
    change_note   = Column(Text,           nullable=True)          # AI 추출 변경 사유
    changed_at    = Column(DateTime,       default=_now)

    # Relationships
    line_item = relationship("DealLineItem", back_populates="history")


# =============================================================================
# T7. RMA_DETAIL
# =============================================================================
class RmaDetail(Base):
    __tablename__ = "rma_detail"

    rma_id                  = _uuid_col(primary_key=True)
    deal_id                 = Column(String(36), ForeignKey("deal.deal_id"), nullable=False, unique=True)  # 1:1

    rma_number              = Column(String(100), nullable=True, index=True)   # RMA 관리 번호
    origin_so_number        = Column(String(100), nullable=True)               # 원 Sales Order 번호
    origin_invoice_number   = Column(String(100), nullable=True)               # 원 Invoice 번호

    # 반품 요청 정보
    return_request_date     = Column(DateTime,    nullable=True)
    return_reason_raw       = Column(Text,        nullable=True)               # 반품 사유 원문
    return_reason_category  = Column(String(50),  nullable=True)               # DEFECT/WRONG_ITEM/WRONG_QTY/CUSTOMER_CHANGE/OTHER
    defect_description      = Column(Text,        nullable=True)               # 불량 상세

    # 처리 정보
    resolution_type         = Column(String(50),  nullable=True)               # REPLACE/REFUND/REPAIR/CREDIT_NOTE/PENDING
    return_shipping_due     = Column(DateTime,    nullable=True)               # 반품 회수 예정일
    replacement_ship_due    = Column(DateTime,    nullable=True)               # 교체품 출하 예정일
    rma_status              = Column(String(50),  nullable=True, default="REQUESTED")  # REQUESTED/APPROVED/REJECTED/ITEM_RECEIVED/PROCESSING/COMPLETED
    rejection_reason        = Column(Text,        nullable=True)
    warehouse_memo          = Column(Text,        nullable=True)

    # SAP 연계용 (나중에)
    sap_return_so_number    = Column(String(50),  nullable=True)               # ▶ SAP Return SO
    sap_credit_memo_number  = Column(String(50),  nullable=True)               # ▶ SAP Credit Memo

    created_at              = Column(DateTime, default=_now)
    updated_at              = Column(DateTime, default=_now, onupdate=_now)

    # Relationships
    deal           = relationship("Deal",             back_populates="rma_detail")
    status_history = relationship("RmaStatusHistory", back_populates="rma")


# =============================================================================
# T7-1. RMA_STATUS_HISTORY (RMA 상태 변경 이력)
# =============================================================================
class RmaStatusHistory(Base):
    __tablename__ = "rma_status_history"

    status_history_id = _uuid_col(primary_key=True)
    rma_id            = Column(String(36), ForeignKey("rma_detail.rma_id"), nullable=False)
    from_status       = Column(String(50), nullable=True)
    to_status         = Column(String(50), nullable=False)
    changed_at        = Column(DateTime,   default=_now)
    changed_by        = Column(String(200), nullable=True)   # mail_id 또는 Sales Person email
    memo              = Column(Text,        nullable=True)

    # Relationships
    rma = relationship("RmaDetail", back_populates="status_history")


# =============================================================================
# T8. ATTACHMENT
# =============================================================================
class Attachment(Base):
    __tablename__ = "attachment"

    attachment_id  = _uuid_col(primary_key=True)
    mail_id        = Column(String(36), ForeignKey("deal_mail.mail_id"), nullable=False)
    file_name      = Column(String(500), nullable=True)
    file_type      = Column(String(50),  nullable=True)    # pdf/xlsx/jpg 등
    file_path      = Column(String(500), nullable=True)    # 저장 경로
    parsed_status  = Column(String(20),  nullable=True, default="PENDING")  # PENDING/PARSED/FAILED
    parsed_content = _json_col()                           # 파싱된 구조화 데이터
    ai_confidence  = Column(Numeric(4, 3), nullable=True)
    created_at     = Column(DateTime, default=_now)

    # Relationships
    mail = relationship("DealMail", back_populates="attachments")


# =============================================================================
# T9. MASTER_MAPPING (SAP 마스터 매핑 준비 테이블)
# =============================================================================
class MasterMapping(Base):
    __tablename__ = "master_mapping"

    mapping_id    = _uuid_col(primary_key=True)
    entity_type   = Column(String(50),  nullable=False)    # CUSTOMER/MATERIAL/SALES_PERSON
    internal_id   = Column(String(36),  nullable=False)    # 우리 DB의 ID
    sap_code      = Column(String(100), nullable=True)     # SAP 코드
    mapped_at     = Column(DateTime,    nullable=True)
    mapped_by     = Column(String(50),  nullable=True)     # AUTO/HUMAN
    confidence    = Column(Numeric(4, 3), nullable=True)

    __table_args__ = (
        Index("ix_master_mapping_entity", "entity_type", "internal_id"),
    )


# =============================================================================
# T10. CONFIDENCE_DETAIL (필드 레벨 신뢰도)
# =============================================================================
class ConfidenceDetail(Base):
    __tablename__ = "confidence_detail"

    confidence_id  = _uuid_col(primary_key=True)
    target_table   = Column(String(50),  nullable=False)   # DEAL_MAIL/DEAL_LINE_ITEM/RMA_DETAIL
    target_id      = Column(String(36),  nullable=False)   # 해당 레코드 ID
    field_name     = Column(String(100), nullable=False)   # unit_price/quantity 등
    confidence     = Column(Numeric(4, 3), nullable=True)
    reason         = Column(Text,        nullable=True)    # 불확실 근거
    reviewed_by    = Column(String(200), nullable=True)    # Human 확인자
    reviewed_at    = Column(DateTime,    nullable=True)
    created_at     = Column(DateTime, default=_now)

    __table_args__ = (
        Index("ix_confidence_target", "target_table", "target_id"),
    )


# =============================================================================
# T11. CONFLICT_LOG (충돌 감지 로그)
# =============================================================================
class ConflictLog(Base):
    __tablename__ = "conflict_log"

    conflict_id     = _uuid_col(primary_key=True)
    deal_id         = Column(String(36), ForeignKey("deal.deal_id"), nullable=False)
    conflict_type   = Column(String(50), nullable=False)   # QUANTITY/PRICE/DATE/ITEM
    conflict_detail = Column(Text,       nullable=True)    # 충돌 내용 상세
    severity        = Column(String(20), nullable=True)    # URGENT/HIGH/NORMAL
    detected_at     = Column(DateTime,   default=_now)
    resolved_at     = Column(DateTime,   nullable=True)
    resolved_by     = Column(String(200), nullable=True)
    resolution_note = Column(Text,        nullable=True)


# =============================================================================
# T12. FEEDBACK_LOG (Human 검토 피드백)
# =============================================================================
class FeedbackLog(Base):
    __tablename__ = "feedback_log"

    feedback_id     = _uuid_col(primary_key=True)
    mail_id         = Column(String(36), ForeignKey("deal_mail.mail_id"), nullable=True)
    field_name      = Column(String(100), nullable=True)   # 어떤 필드에 대한 피드백
    ai_extracted    = Column(Text,        nullable=True)   # AI 추출값
    human_corrected = Column(Text,        nullable=True)   # 사람이 고친 값
    action          = Column(String(20),  nullable=True)   # CONFIRMED/CORRECTED/REJECTED
    reviewer_id     = Column(String(36),  nullable=True)   # Sales Person ID
    reviewed_at     = Column(DateTime,    default=_now)
