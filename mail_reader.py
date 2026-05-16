# =============================================================================
# mail_reader.py
# Sales AI - 메일 파일 읽기 + Thread 재구성 파이프라인
#
# 지원 포맷:
#   .msg  → Microsoft Outlook MSG 파일 (extract-msg 라이브러리)
#   .eml  → RFC 2822 표준 EML 파일 (Python 내장 email 라이브러리)
#
# 사용법:
#   python mail_reader.py --dir ./mail_folder
#   python mail_reader.py --file ./sample.msg
#   python mail_reader.py --dir ./mail_folder --ext msg   # MSG만
#   python mail_reader.py --dir ./mail_folder --ext eml   # EML만
# =============================================================================

import os
import re
import base64
import argparse
from datetime import datetime, timezone
from typing import Optional

# =============================================================================
# 메일 파싱 결과 표준 구조
# =============================================================================

def _empty_mail() -> dict:
    """표준 메일 딕셔너리 (thread_reconstructor.py 가 기대하는 형식)"""
    return {
        "message_id":        None,
        "conversation_id":   None,
        "in_reply_to":       None,
        "subject":           "",
        "original_sender":   "",
        "original_recipient": "",
        "original_sent_at":  None,
        "forwarded_by":      None,   # MSG/EML 직접 읽기 시 None (Forwarding 아님)
        "forwarded_at":      None,
        "body_text":         "",
        "direction":         "INBOUND",   # 기본값 (나중에 도메인 분석으로 보정)
        "language":          None,
        "source_file":       "",    # 원본 파일 경로 (추적용)
        "source_format":     "",    # "msg" 또는 "eml"
    }


# =============================================================================
# MSG 파일 파싱 (.msg → dict)
# =============================================================================

def parse_msg(filepath: str) -> Optional[dict]:
    """
    Outlook .msg 파일을 읽어 표준 메일 딕셔너리로 반환.
    실패 시 None 반환.
    """
    try:
        import extract_msg
    except ImportError:
        print("  ❌ extract-msg 라이브러리가 없습니다. pip install extract-msg")
        return None

    try:
        msg = extract_msg.Message(filepath)
        mail = _empty_mail()

        # 기본 헤더
        mail["message_id"]      = _clean(getattr(msg, "messageId",       None))
        mail["in_reply_to"]     = _clean(getattr(msg, "inReplyTo",       None))
        mail["conversation_id"] = _clean(getattr(msg, "conversationId",  None)) \
                               or _clean(getattr(msg, "conversationTopic", None))
        mail["subject"]         = _clean(getattr(msg, "subject",         "")) or ""

        # 발신자
        sender = getattr(msg, "sender", None) or ""
        mail["original_sender"] = _extract_email(sender) or _clean(sender) or ""

        # 수신자 (To)
        to_field = getattr(msg, "to", None) or ""
        mail["original_recipient"] = _clean(to_field) or ""

        # 날짜
        date_val = getattr(msg, "date", None)
        if date_val:
            if isinstance(date_val, datetime):
                mail["original_sent_at"] = date_val.replace(tzinfo=timezone.utc) \
                    if date_val.tzinfo is None else date_val
            else:
                mail["original_sent_at"] = _parse_date(str(date_val))

        # 본문 (plain text 우선, 없으면 HTML 태그 제거)
        body = getattr(msg, "body", None) or ""
        if not body:
            html = getattr(msg, "htmlBody", None) or b""
            if isinstance(html, bytes):
                html = html.decode("utf-8", errors="replace")
            body = _strip_html(html)
        mail["body_text"] = _clean(body) or ""

        # 방향 결정 (내부 도메인 기반)
        mail["direction"] = _infer_direction(
            mail["original_sender"],
            mail["original_recipient"],
        )

        # 파일 메타
        mail["source_file"]   = filepath
        mail["source_format"] = "msg"

        msg.close()
        return mail

    except Exception as e:
        print(f"  ❌ MSG 파싱 실패 [{os.path.basename(filepath)}]: {e}")
        return None


# =============================================================================
# EML 파일 파싱 (.eml → dict)
# =============================================================================

def parse_eml(filepath: str) -> Optional[dict]:
    """
    RFC 2822 .eml 파일을 읽어 표준 메일 딕셔너리로 반환.
    실패 시 None 반환.
    """
    import email as email_lib
    from email.header import decode_header as _dh
    from email.utils import parsedate_to_datetime

    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read()

        msg = email_lib.message_from_string(raw)
        mail = _empty_mail()

        # message-id
        mail["message_id"]      = _clean(msg.get("Message-ID"))
        mail["in_reply_to"]     = _clean(msg.get("In-Reply-To"))
        mail["conversation_id"] = _clean(msg.get("X-Conversation-ID")) \
                               or _clean(msg.get("Thread-Index"))

        # subject (MIME 인코딩 디코딩)
        mail["subject"] = _decode_mime_header(msg.get("Subject", ""))

        # 발신자
        from_raw = msg.get("From", "")
        mail["original_sender"] = _extract_email(from_raw) or _clean(from_raw) or ""

        # 수신자
        mail["original_recipient"] = _clean(msg.get("To", "")) or ""

        # 날짜
        date_str = msg.get("Date", "")
        if date_str:
            try:
                mail["original_sent_at"] = parsedate_to_datetime(date_str)
            except Exception:
                mail["original_sent_at"] = _parse_date(date_str)

        # 본문
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                ct = part.get_content_type()
                if ct == "text/plain":
                    payload = part.get_payload(decode=True)
                    charset = part.get_content_charset() or "utf-8"
                    body = payload.decode(charset, errors="replace") if payload else ""
                    break
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or "utf-8"
                body = payload.decode(charset, errors="replace")
            else:
                # base64 문자열로 저장된 경우 (eml_writer.py 방식)
                raw_payload = msg.get_payload()
                if raw_payload and isinstance(raw_payload, str):
                    try:
                        body = base64.b64decode(raw_payload).decode("utf-8")
                    except Exception:
                        body = raw_payload

        mail["body_text"] = _clean(body) or ""

        # 방향 결정
        mail["direction"] = _infer_direction(
            mail["original_sender"],
            mail["original_recipient"],
        )

        # 파일 메타
        mail["source_file"]   = filepath
        mail["source_format"] = "eml"

        return mail

    except Exception as e:
        print(f"  ❌ EML 파싱 실패 [{os.path.basename(filepath)}]: {e}")
        return None


# =============================================================================
# 공통 유틸
# =============================================================================

def _clean(value) -> Optional[str]:
    """None/빈값/공백 정리"""
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None


def _extract_email(text: str) -> Optional[str]:
    """
    'Name <email@domain.com>' 또는 'email@domain.com' 에서 이메일 추출.
    """
    if not text:
        return None
    match = re.search(r"<([^>]+)>", text)
    if match:
        return match.group(1).strip().lower()
    match = re.search(r"[\w.+-]+@[\w.-]+\.\w+", text)
    if match:
        return match.group(0).lower()
    return None


def _decode_mime_header(value: str) -> str:
    """MIME 인코딩된 헤더 값 디코딩 (=?utf-8?b?...?= 형식)"""
    from email.header import decode_header
    if not value:
        return ""
    parts = decode_header(value)
    result = []
    for bstr, charset in parts:
        if isinstance(bstr, bytes):
            result.append(bstr.decode(charset or "utf-8", errors="replace"))
        else:
            result.append(bstr)
    return "".join(result)


def _strip_html(html: str) -> str:
    """HTML 태그 제거하여 plain text 추출"""
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _parse_date(date_str: str) -> Optional[datetime]:
    """다양한 날짜 포맷 파싱"""
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(date_str)
    except Exception:
        pass
    for fmt in ["%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y/%m/%d %H:%M"]:
        try:
            return datetime.strptime(date_str, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _infer_direction(sender_email: str, recipient_email: str) -> str:
    """
    발신자/수신자 도메인으로 메일 방향 추론.
    config.py 의 도메인 설정을 기준으로 판단.

    판단 순서:
      1. 발신자가 OUTBOUND 전용 도메인  → OUTBOUND (뉴스레터, noreply 등)
      2. 발신자가 내부 도메인
           수신자도 내부               → INTERNAL
           수신자가 외부               → OUTBOUND
      3. 그 외                         → INBOUND

    config.py 에서 설정:
      INTERNAL_DOMAINS      : 우리 회사 직원 메일 도메인
      OUTBOUND_ONLY_DOMAINS : 발송 전용 도메인 (뉴스레터, noreply 등)
      PARTNER_DOMAINS       : 외부지만 신뢰하는 협력사 (INBOUND 로 처리)
    """
    from config import INTERNAL_DOMAINS, OUTBOUND_ONLY_DOMAINS

    sender_domain    = sender_email.split("@")[-1].lower()    if "@" in sender_email    else ""
    recipient_domain = recipient_email.split("@")[-1].lower() if "@" in recipient_email else ""

    # OUTBOUND 전용 도메인 (뉴스레터, noreply 등) → 무조건 OUTBOUND
    if sender_domain in OUTBOUND_ONLY_DOMAINS:
        return "OUTBOUND"

    sender_internal    = sender_domain    in INTERNAL_DOMAINS
    recipient_internal = recipient_domain in INTERNAL_DOMAINS

    if sender_internal and recipient_internal:
        return "INTERNAL"
    elif sender_internal:
        return "OUTBOUND"
    else:
        return "INBOUND"


# =============================================================================
# 파일 확장자별 파싱 디스패처
# =============================================================================

def parse_mail_file(filepath: str) -> Optional[dict]:
    """
    파일 확장자를 보고 자동으로 MSG 또는 EML 파서를 선택.
    """
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".msg":
        return parse_msg(filepath)
    elif ext == ".eml":
        return parse_eml(filepath)
    else:
        print(f"  ⚠️  지원하지 않는 파일 형식: {ext} ({os.path.basename(filepath)})")
        return None


def load_mail_files(directory: str, ext_filter: str = None) -> list:
    """
    디렉토리에서 MSG/EML 파일을 모두 읽어 파싱된 메일 목록 반환.
    ext_filter: "msg" 또는 "eml" 지정 시 해당 포맷만 읽음
    """
    if not os.path.isdir(directory):
        print(f"❌ 디렉토리를 찾을 수 없습니다: {directory}")
        return []

    # 파일 목록 수집
    files = []
    for fname in sorted(os.listdir(directory)):
        ext = os.path.splitext(fname)[1].lower()
        if ext not in (".msg", ".eml"):
            continue
        if ext_filter and ext != f".{ext_filter.lower()}":
            continue
        files.append(os.path.join(directory, fname))

    if not files:
        print(f"  ⚠️  대상 파일이 없습니다: {directory}")
        return []

    print(f"총 {len(files)}개 파일 발견")
    print("-" * 60)

    mails = []
    for fpath in files:
        fname = os.path.basename(fpath)
        mail = parse_mail_file(fpath)
        if not mail:
            print(f"  ❌ {fname} → 파싱 실패, 건너뜀\n")
            continue

        # AI 비서 본인 발신 메일 제외 (자동 응답, 시스템 알림 등)
        from config import AI_ASSISTANT_EMAIL
        if mail["original_sender"].lower() == AI_ASSISTANT_EMAIL:
            print(f"  ⏭️  {fname} → AI 비서 발신 메일, 건너뜀\n")
            continue

        # 파트너 도메인 플래그 부여
        from config import PARTNER_DOMAINS
        sender_domain = mail["original_sender"].split("@")[-1].lower()                         if "@" in mail["original_sender"] else ""
        mail["is_partner"] = sender_domain in PARTNER_DOMAINS

        print(f"  ✅ {fname}")
        print(f"     제목  : {mail['subject']}")
        print(f"     발신  : {mail['original_sender']}")
        print(f"     방향  : {mail['direction']}"
              + (" [파트너]" if mail.get("is_partner") else ""))
        print(f"     날짜  : {mail['original_sent_at']}")
        print()
        mails.append(mail)

    print(f"파싱 성공: {len(mails)}/{len(files)}건")
    return mails


# =============================================================================
# Thread 재구성 파이프라인 실행
# =============================================================================

def run_pipeline(directory: str, ext_filter: str = None, reset: bool = False):
    """
    1. 디렉토리에서 메일 파일 읽기
    2. Thread 재구성
    3. DB 저장
    4. 결과 출력

    reset=True  : DB 전체 초기화 후 처리 (--reset 옵션)
    reset=False : 기존 DB 유지하며 추가 처리 (기본값)
    """
    from database import init_db, reset_db, get_db
    from thread_reconstructor import reconstruct_thread, print_summary

    print("=" * 60)
    print("  Sales AI - 메일 파일 → Thread 재구성 파이프라인")
    print("=" * 60)

    # DB 초기화
    print("\n[1단계] DB 초기화")
    if reset:
        print("  ⚠️  --reset 옵션: 기존 DB를 모두 삭제하고 새로 시작합니다.")
        reset_db()
    init_db()
    print(f"  모드: {'전체 리셋' if reset else '기존 데이터 유지 (추가 처리)'}")

    # 메일 파싱
    print(f"\n[2단계] 메일 파일 읽기 ({directory})")
    mails = load_mail_files(directory, ext_filter)

    if not mails:
        print("처리할 메일이 없습니다.")
        return

    # Thread 재구성
    print(f"\n[3단계] Thread 재구성")
    results = []
    with get_db() as db:
        for mail in mails:
            result = reconstruct_thread(db, mail)
            results.append((mail, result))

        # 결과 요약
        print_summary(db)

    # 처리 결과 통계
    print("=" * 60)
    print("  파일별 처리 결과")
    print("=" * 60)
    counts = {"NEW_DEAL": 0, "MERGED": 0, "DUPLICATE": 0, "FAILED": 0}
    for mail, result in results:
        status = result.get("result", "FAILED")
        counts[status] = counts.get(status, 0) + 1
        fname = os.path.basename(mail.get("source_file", ""))
        print(f"  {status:12s} | {fname}")
        if result.get("note"):
            print(f"               → {result['note']}")

    print()
    print(f"  신규 DEAL   : {counts['NEW_DEAL']}건")
    print(f"  기존 병합   : {counts['MERGED']}건")
    print(f"  중복 Skip   : {counts['DUPLICATE']}건")
    if counts["FAILED"]:
        print(f"  실패        : {counts['FAILED']}건")


# =============================================================================
# CLI 진입점
# =============================================================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="MSG/EML 메일 파일을 읽어 Thread 재구성 후 DB에 저장"
    )
    parser.add_argument(
        "--dir",
        default="/mnt/user-data/outputs/sample_msgs",
        help="메일 파일이 있는 디렉토리 경로 (기본: sample_msgs)",
    )
    parser.add_argument(
        "--file",
        default=None,
        help="단일 파일 처리 (--dir 대신 사용)",
    )
    parser.add_argument(
        "--ext",
        default=None,
        choices=["msg", "eml"],
        help="파일 형식 필터 (기본: msg+eml 모두)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        default=False,
        help="DB 전체 초기화 후 처리. 생략 시 기존 데이터 유지하며 추가 처리.",
    )
    args = parser.parse_args()

    if args.file:
        # 단일 파일 처리
        print("=" * 60)
        print("  Sales AI - 단일 파일 처리")
        print("=" * 60)
        print(f"\n파일: {args.file}")

        mail = parse_mail_file(args.file)
        if mail:
            from database import init_db, reset_db, get_db
            from thread_reconstructor import reconstruct_thread, print_summary

            print("\n[1단계] DB 초기화")
            if args.reset:
                print("  ⚠️  --reset 옵션: 기존 DB를 모두 삭제하고 새로 시작합니다.")
                reset_db()
            init_db()
            print(f"  모드: {'전체 리셋' if args.reset else '기존 데이터 유지 (추가 처리)'}")

            print("\n[2단계] 메일 파싱 결과")
            print(f"  제목  : {mail['subject']}")
            print(f"  발신  : {mail['original_sender']}")
            print(f"  수신  : {mail['original_recipient']}")
            print(f"  방향  : {mail['direction']}")
            print(f"  날짜  : {mail['original_sent_at']}")
            print(f"  본문  : {mail['body_text'][:80]}...")

            print("\n[3단계] Thread 재구성")
            with get_db() as db:
                result = reconstruct_thread(db, mail)
                print_summary(db)

            print("=" * 60)
            print(f"  처리 결과 : {result['result']}")
            print(f"  DEAL ID  : {result['deal_id']}")
            if result.get("note"):
                print(f"  비고     : {result['note']}")
        else:
            print("  ❌ 파일 파싱 실패")
    else:
        # 디렉토리 일괄 처리
        run_pipeline(args.dir, args.ext, reset=args.reset)