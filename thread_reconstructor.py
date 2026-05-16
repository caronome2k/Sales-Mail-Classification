# =============================================================================
# thread_reconstructor.py
# Sales AI - Thread 재구성 핵심 로직
#
# 처리 순서:
#   1. message_id 중복 체크 → 중복이면 즉시 Skip
#   2. conversationId 로 기존 DEAL 검색 → 있으면 병합
#   3. Subject 유사도 + 고객 이메일 + 날짜로 기존 DEAL 검색 → 있으면 병합
#   4. 모두 해당 없으면 신규 DEAL 생성
# =============================================================================

import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from sqlalchemy.orm import Session

from config import (
    THREAD_SUBJECT_SIMILARITY_THRESHOLD,
    THREAD_MERGE_WINDOW_DAYS,
)
from models import Deal, DealMail, Customer, SalesPerson
from database import get_db, init_db


# =============================================================================
# Subject 정규화 & 유사도 계산
# =============================================================================

# RE:, FW:, 답장:, 전달: 등 제거 패턴
_SUBJECT_PREFIX_PATTERN = re.compile(
    r"^(RE|FW|FWD|답장|전달|회신)\s*:\s*",
    flags=re.IGNORECASE
)

def normalize_subject(subject: str) -> str:
    """
    Subject 에서 RE:, FW: 등 반복 접두어를 모두 제거하고
    공백을 정리한 순수 제목만 반환.
    예) "RE: RE: FW: 견적 문의 - XYZ" → "견적 문의 - XYZ"
    """
    if not subject:
        return ""
    s = subject.strip()
    # RE:/FW: 가 여러 겹 붙어 있을 수 있으므로 반복 제거
    while True:
        new_s = _SUBJECT_PREFIX_PATTERN.sub("", s).strip()
        if new_s == s:
            break
        s = new_s
    return s.lower()


def subject_similarity(subject_a: str, subject_b: str) -> float:
    """
    두 Subject 의 유사도 반환 (0.0 ~ 1.0).
    RE:/FW: 제거 후 비교.
    """
    a = normalize_subject(subject_a)
    b = normalize_subject(subject_b)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


# =============================================================================
# 고객사 식별 / Sales Person 식별
# =============================================================================

def _is_internal_email(email: str) -> bool:
    """이메일이 내부 도메인(우리 회사)인지 확인"""
    from config import INTERNAL_DOMAINS
    if not email or "@" not in email:
        return False
    return email.split("@")[-1].lower() in INTERNAL_DOMAINS


def _get_or_create_customer(db: Session, email: str) -> Customer:
    """
    외부 도메인 이메일로 고객사 조회.
    없으면 신규 생성.
    내부 도메인이면 None 반환 (고객사 아님).
    """
    if not email:
        return None

    # 내부 도메인은 고객사가 아님
    if _is_internal_email(email):
        return None

    domain = email.split("@")[-1].lower() if "@" in email else ""

    customer = db.query(Customer).filter(
        Customer.domain == domain
    ).first()

    if not customer:
        customer = Customer(
            customer_name=domain,   # 일단 도메인으로 저장 (나중에 Human이 수정)
            domain=domain,
            alias_names=[],
        )
        db.add(customer)
        db.flush()
        print(f"    [신규 고객] 도메인: {domain} → customer_id: {customer.customer_id}")

    return customer


def _get_or_create_sales_person(db: Session, email: str) -> SalesPerson:
    """
    내부 도메인 이메일로 Sales Person 조회.
    없으면 신규 생성.
    외부 도메인이면 None 반환 (Sales Person 아님).
    """
    if not email:
        return None

    # 외부 도메인은 Sales Person 아님
    if not _is_internal_email(email):
        return None

    sp = db.query(SalesPerson).filter(
        SalesPerson.email == email.lower()
    ).first()

    if not sp:
        sp = SalesPerson(
            name=email.split("@")[0],   # 이메일 앞부분을 임시 이름으로
            email=email.lower(),
        )
        db.add(sp)
        db.flush()
        print(f"    [신규 Sales Person] {email} → id: {sp.sales_person_id}")

    return sp


def _resolve_customer_and_sales_person(db: Session, mail_data: dict):
    """
    메일 방향에 따라 고객사와 Sales Person을 올바르게 식별.

    INBOUND  (고객 → 우리):
        고객사      = original_sender 도메인
        Sales Person = original_recipient (수신한 우리 직원)
                     + forwarded_by (Forwarding한 직원, 다를 수 있음)

    OUTBOUND (우리 → 고객):
        고객사      = original_recipient 도메인
        Sales Person = original_sender (발신한 우리 직원)
                     + forwarded_by (Forwarding한 직원)

    반환: (customer, sales_person, customer_id, sales_person_id)
    """
    direction          = mail_data.get("direction", "INBOUND")
    original_sender    = mail_data.get("original_sender", "")
    original_recipient = mail_data.get("original_recipient", "")
    forwarded_by       = mail_data.get("forwarded_by", "")

    # 수신자에서 이메일 주소만 추출 (To: Name <email> 형식 대응)
    import re as _re
    def _clean_email(raw: str) -> str:
        if not raw:
            return ""
        # <email> 형식 추출
        m = _re.search(r"<([^>]+)>", raw)
        if m:
            return m.group(1).strip().lower()
        # @ 기준 추출
        m = _re.search(r"[\w.+\-]+@[\w.\-]+\.\w+", raw)
        if m:
            return m.group(0).strip().lower()
        return raw.strip().lower()

    sender_email    = _clean_email(original_sender)
    recipient_email = _clean_email(original_recipient)
    forwarder_email = _clean_email(forwarded_by)

    if direction == "INBOUND":
        # 고객사: 발신자 (외부)
        customer = _get_or_create_customer(db, sender_email)
        # Sales Person: 수신자 (우리 직원) 우선, 없으면 forwarded_by
        sales_person = _get_or_create_sales_person(db, recipient_email)                     or _get_or_create_sales_person(db, forwarder_email)

    elif direction == "OUTBOUND":
        # 고객사: 수신자 (외부)
        customer = _get_or_create_customer(db, recipient_email)
        # Sales Person: 발신자 (우리 직원) 우선, 없으면 forwarded_by
        sales_person = _get_or_create_sales_person(db, sender_email)                     or _get_or_create_sales_person(db, forwarder_email)

    else:  # INTERNAL
        customer = None
        sales_person = _get_or_create_sales_person(db, forwarder_email)

    # forwarded_by 도 Sales Person 테이블에 등록 (누락 방지)
    if forwarded_by:
        _get_or_create_sales_person(db, forwarded_by)

    customer_id     = customer.customer_id         if customer     else None
    sales_person_id = sales_person.sales_person_id if sales_person else None

    return customer, sales_person, customer_id, sales_person_id


# =============================================================================
# DEAL 검색 로직
# =============================================================================

def _find_deal_by_conversation_id(db: Session, conversation_id: str) -> Deal:
    """
    1차: conversationId 로 기존 DEAL 검색.
    """
    if not conversation_id:
        return None
    return db.query(Deal).filter(
        Deal.thread_id == conversation_id
    ).first()


def _find_deal_by_similarity(
    db: Session,
    subject: str,
    customer_id: str,
    sent_at: datetime,
) -> Deal:
    """
    2차: Subject 유사도 + 고객 + 날짜 범위로 기존 DEAL 검색.
    FW: 로 Thread 가 끊긴 케이스 대응.
    """
    if not subject or not customer_id:
        return None

    # 날짜 범위: sent_at 기준 ±THREAD_MERGE_WINDOW_DAYS 일
    date_from = sent_at - timedelta(days=THREAD_MERGE_WINDOW_DAYS)
    date_to   = sent_at + timedelta(days=THREAD_MERGE_WINDOW_DAYS)

    # 동일 고객 + 날짜 범위 내 DEAL 후보 조회
    candidates = db.query(Deal).filter(
        Deal.customer_id    == customer_id,
        Deal.opened_at      >= date_from,
        Deal.last_activity_at <= date_to,
    ).all()

    best_deal  = None
    best_score = 0.0

    for deal in candidates:
        score = subject_similarity(subject, deal.thread_subject or "")
        if score > best_score:
            best_score = score
            best_deal  = deal

    if best_score >= THREAD_SUBJECT_SIMILARITY_THRESHOLD:
        print(f"    [유사도 매칭] Subject 유사도: {best_score:.2f} → DEAL: {best_deal.deal_id}")
        return best_deal

    return None


# =============================================================================
# 핵심: Thread 재구성 메인 함수
# =============================================================================

def reconstruct_thread(db: Session, mail_data: dict) -> dict:
    """
    메일 1건을 받아 Thread 재구성 처리.

    반환값:
        {
            "result":  "DUPLICATE" | "MERGED" | "NEW_DEAL",
            "deal_id": str,
            "mail_id": str | None,   (DUPLICATE 이면 None)
            "note":    str,
        }
    """

    message_id      = mail_data.get("message_id")
    conversation_id = mail_data.get("conversation_id")
    subject         = mail_data.get("subject", "")
    original_sender = mail_data.get("original_sender", "")
    forwarded_by    = mail_data.get("forwarded_by", "")
    sent_at         = mail_data.get("original_sent_at") or datetime.utcnow()
    forwarded_at    = mail_data.get("forwarded_at")     or datetime.utcnow()

    print(f"\n{'='*60}")
    print(f"  처리 중: {subject}")
    print(f"  발신: {original_sender} | conversationId: {conversation_id}")

    # ------------------------------------------------------------------
    # STEP 1. message_id 중복 체크
    # ------------------------------------------------------------------
    if message_id:
        existing_mail = db.query(DealMail).filter(
            DealMail.message_id == message_id
        ).first()
        if existing_mail:
            print(f"  ★ [DUPLICATE] message_id 중복 → Skip")
            print(f"    기존 mail_id: {existing_mail.mail_id}")
            return {
                "result":  "DUPLICATE",
                "deal_id": existing_mail.deal_id,
                "mail_id": None,
                "note":    f"message_id 중복: {message_id}",
            }

    # ------------------------------------------------------------------
    # STEP 2. 고객사 & Sales Person 식별
    # 방향(INBOUND/OUTBOUND)에 따라 발신자/수신자 역할이 달라짐
    # ------------------------------------------------------------------
    customer, sales_person, customer_id, sales_person_id =         _resolve_customer_and_sales_person(db, mail_data)

    # ------------------------------------------------------------------
    # STEP 3. conversationId 로 기존 DEAL 검색
    # ------------------------------------------------------------------
    deal      = None
    merge_note = ""

    deal = _find_deal_by_conversation_id(db, conversation_id)
    if deal:
        print(f"  ★ [MERGED - conversationId] 기존 DEAL: {deal.deal_id}")
        merge_note = f"conversationId 매칭: {conversation_id}"

    # ------------------------------------------------------------------
    # STEP 4. conversationId 실패 → Subject 유사도로 검색
    # ------------------------------------------------------------------
    if not deal and customer_id:
        deal = _find_deal_by_similarity(db, subject, customer_id, sent_at)
        if deal:
            print(f"  ★ [MERGED - 유사도] 기존 DEAL: {deal.deal_id}")
            merge_note = f"Subject 유사도 매칭 (conversationId 불일치: {conversation_id})"
            # 불확실 병합이므로 플래그 설정
            deal.merge_flag = True
            deal.merge_note = merge_note

    # ------------------------------------------------------------------
    # STEP 5. 모두 실패 → 신규 DEAL 생성
    # ------------------------------------------------------------------
    if not deal:
        deal = Deal(
            thread_id        = conversation_id,
            thread_subject   = subject,
            deal_type        = _infer_deal_type(subject),
            deal_status      = "OPEN",
            priority         = "NORMAL",
            customer_id      = customer_id,
            sales_person_id  = sales_person_id,
            opened_at        = sent_at,
            last_activity_at = sent_at,
        )
        db.add(deal)
        db.flush()
        print(f"  ★ [NEW_DEAL] 신규 DEAL 생성: {deal.deal_id}")
        merge_note = "신규 DEAL 생성"

    # ------------------------------------------------------------------
    # STEP 6. DEAL_MAIL 저장
    # ------------------------------------------------------------------
    new_mail = DealMail(
        deal_id           = deal.deal_id,
        message_id        = message_id,
        in_reply_to       = mail_data.get("in_reply_to"),
        conversation_id   = conversation_id,
        direction         = mail_data.get("direction"),
        original_sender   = original_sender,
        forwarded_by      = forwarded_by,
        original_sent_at  = sent_at,
        forwarded_at      = forwarded_at,
        subject           = subject,
        body_text         = mail_data.get("body_text"),
        language          = mail_data.get("language"),
    )
    db.add(new_mail)

    # DEAL 최신 활동 시각 업데이트 (timezone 통일 후 비교)
    def _to_naive(dt):
        """timezone 정보 제거 → naive datetime 으로 통일"""
        if dt is None:
            return None
        return dt.replace(tzinfo=None) if dt.tzinfo else dt

    sent_naive = _to_naive(sent_at)
    last_naive = _to_naive(deal.last_activity_at)

    if not last_naive or (sent_naive and sent_naive > last_naive):
        deal.last_activity_at = sent_naive

    db.flush()

    result_type = "NEW_DEAL" if merge_note == "신규 DEAL 생성" else "MERGED"

    return {
        "result":  result_type,
        "deal_id": deal.deal_id,
        "mail_id": new_mail.mail_id,
        "note":    merge_note,
    }


# =============================================================================
# 보조: Subject 키워드로 Deal Type 추론
# =============================================================================

def _infer_deal_type(subject: str) -> str:
    """
    Subject 키워드로 Deal Type 1차 추론.
    정확한 분류는 Group 2 에서 LLM이 처리.
    """
    s = subject.lower()
    if any(k in s for k in ["반품", "rma", "return", "불량", "교체"]):
        return "RMA"
    if any(k in s for k in ["po", "발주", "purchase order", "정식"]):
        return "SALES_ORDER"
    if any(k in s for k in ["nego", "협상", "조정", "discount"]):
        return "NEGO"
    return "RFQ"   # 기본값: 견적 문의


# =============================================================================
# 결과 출력 헬퍼
# =============================================================================

def print_summary(db: Session):
    """처리 결과 요약 출력"""
    deals = db.query(Deal).all()
    print(f"\n{'='*60}")
    print(f"  처리 결과 요약")
    print(f"{'='*60}")
    print(f"  총 DEAL 수: {len(deals)}")
    print()
    for deal in deals:
        mails = db.query(DealMail).filter(DealMail.deal_id == deal.deal_id).all()
        flag  = " ⚠️ [병합 불확실]" if deal.merge_flag else ""
        print(f"  DEAL: {deal.deal_id[:8]}...")
        print(f"    Subject   : {deal.thread_subject}")
        print(f"    Type      : {deal.deal_type}")
        print(f"    메일 수   : {len(mails)}건{flag}")
        if deal.merge_note:
            print(f"    병합 메모 : {deal.merge_note}")
        print()


# =============================================================================
# 실행 (테스트)
# =============================================================================

if __name__ == "__main__":
    from test_data import get_sample_mails
    from database import reset_db

    # DB 초기화 (테스트이므로 매번 리셋)
    print("DB 초기화 중...")
    reset_db()
    init_db()

    mails = get_sample_mails()
    results = []

    with get_db() as db:
        for mail in mails:
            result = reconstruct_thread(db, mail)
            results.append(result)

        print_summary(db)

    # 결과 통계
    print(f"{'='*60}")
    print("  케이스별 처리 결과")
    print(f"{'='*60}")
    for i, (mail, result) in enumerate(zip(mails, results)):
        print(f"  [{i+1:02d}] {result['result']:12s} | {mail['subject'][:40]}")
        if result["note"]:
            print(f"        → {result['note']}")