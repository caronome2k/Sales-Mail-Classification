# =============================================================================
# attachment_processor.py
# Sales AI - 첨부파일 처리 파이프라인
#
# 처리 순서:
#   1. 첨부파일 타입 분류
#   2. 타입별 파싱 (텍스트 문서 / OCR 필요 문서 / 스프레드시트)
#   3. LLM 으로 구조화 데이터 추출
#   4. ATTACHMENT 테이블 저장
#
# 지원 파일 형식:
#   텍스트 추출: PDF, JPG, PNG, BMP, TIFF (OCR)
#   직접 파싱:   XLSX, XLS, CSV (openpyxl / pandas)
#   직접 파싱:   DOCX (python-docx)
#   저장만:      기타 형식 (ZIP, EXE 등)
# =============================================================================

import os
import json
from pathlib import Path
from typing import Optional
from datetime import datetime

from sqlalchemy.orm import Session
from models import Attachment
from config import NETWORK_MODE


# 파일 형식 분류
OCR_FORMATS      = {".pdf", ".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}
EXCEL_FORMATS    = {".xlsx", ".xls", ".csv"}
WORD_FORMATS     = {".docx", ".doc"}
TEXT_FORMATS     = {".txt", ".text"}
SKIP_FORMATS     = {".zip", ".exe", ".dll", ".bat"}   # 파싱 없이 저장만


# =============================================================================
# 메인 처리 함수
# =============================================================================

def process_attachment(
    db: Session,
    mail_id: str,
    filepath: str,
    save_dir: str = "./attachments",
) -> Optional[Attachment]:
    """
    첨부파일 1개를 처리하여 ATTACHMENT 테이블에 저장.

    Args:
        db       : DB 세션
        mail_id  : 연결할 DEAL_MAIL ID
        filepath : 첨부파일 경로
        save_dir : 첨부파일 저장 디렉토리

    Returns:
        저장된 Attachment 객체 (실패 시 None)
    """
    if not os.path.exists(filepath):
        print(f"  ❌ 파일 없음: {filepath}")
        return None

    fname    = Path(filepath).name
    ext      = Path(filepath).suffix.lower()
    filesize = os.path.getsize(filepath)

    print(f"\n  📎 첨부파일 처리: {fname} ({filesize:,} bytes)")

    # 저장 경로 확정
    os.makedirs(save_dir, exist_ok=True)
    dest_path = os.path.join(save_dir, fname)
    if filepath != dest_path:
        import shutil
        shutil.copy2(filepath, dest_path)

    # ATTACHMENT 레코드 초기 생성 (PENDING 상태)
    attachment = Attachment(
        mail_id       = mail_id,
        file_name     = fname,
        file_type     = ext.lstrip("."),
        file_path     = dest_path,
        parsed_status = "PENDING",
    )
    db.add(attachment)
    db.flush()   # attachment_id 채번

    # 파일 형식별 파싱
    parsed_content = None
    confidence     = 0.0

    try:
        if ext in SKIP_FORMATS:
            print(f"    ⏭️  파싱 생략 (저장만): {ext}")
            attachment.parsed_status = "SKIPPED"
            return attachment

        elif ext in OCR_FORMATS:
            parsed_content, confidence = _process_ocr_file(filepath)

        elif ext in EXCEL_FORMATS:
            parsed_content, confidence = _process_excel_file(filepath)

        elif ext in WORD_FORMATS:
            parsed_content, confidence = _process_word_file(filepath)

        elif ext in TEXT_FORMATS:
            parsed_content, confidence = _process_text_file(filepath)

        else:
            print(f"    ⚠️  미지원 형식: {ext} (저장만)")
            attachment.parsed_status = "SKIPPED"
            return attachment

        # 파싱 성공
        if parsed_content:
            attachment.parsed_content = parsed_content
            attachment.ai_confidence  = confidence
            attachment.parsed_status  = "PARSED"
            print(f"    ✅ 파싱 완료 (신뢰도: {confidence:.2f})")
        else:
            attachment.parsed_status = "FAILED"
            print(f"    ❌ 파싱 실패")

    except Exception as e:
        print(f"    ❌ 처리 중 오류: {e}")
        attachment.parsed_status = "FAILED"

    return attachment


def process_attachments_from_mail(
    db: Session,
    mail_id: str,
    attachment_files: list,
    save_dir: str = "./attachments",
) -> list:
    """
    메일 1건의 첨부파일 목록을 일괄 처리.

    Args:
        attachment_files: [{"filename": str, "data": bytes}, ...] 형식
    """
    results = []
    for att in attachment_files:
        filename = att.get("filename", "unknown")
        data     = att.get("data", b"")

        # 임시 파일로 저장
        tmp_path = os.path.join(save_dir, filename)
        os.makedirs(save_dir, exist_ok=True)
        with open(tmp_path, "wb") as f:
            f.write(data)

        result = process_attachment(db, mail_id, tmp_path, save_dir)
        if result:
            results.append(result)

    return results


# =============================================================================
# 파일 형식별 파싱
# =============================================================================

def _process_ocr_file(filepath: str) -> tuple:
    """
    이미지 / PDF → OCR → LLM 구조화
    반환: (parsed_content_dict, confidence)
    """
    from ocr_client import extract_structured_data_from_file

    result     = extract_structured_data_from_file(filepath)
    confidence = float(result.get("confidence", 0.5))

    return result, confidence


def _process_excel_file(filepath: str) -> tuple:
    """
    Excel / CSV → 테이블 파싱 → LLM 구조화
    반환: (parsed_content_dict, confidence)
    """
    ext = Path(filepath).suffix.lower()

    try:
        if ext == ".csv":
            text = _read_csv(filepath)
        else:
            text = _read_excel(filepath)

        if not text:
            return None, 0.0

        # LLM 으로 구조화
        from llm_client import call_llm_json

        system = "당신은 Sales 문서 분석 전문가입니다."
        prompt = f"""아래는 Excel/CSV 문서의 내용입니다.
Sales 관련 핵심 정보를 추출하여 JSON 으로 반환하세요.

추출 항목:
- po_number: PO 번호 (없으면 null)
- quote_number: 견적 번호 (없으면 null)
- items: 품목 목록 (배열) - 각 항목: {{name, part_no, quantity, unit, unit_price, currency, total_price}}
- delivery_date: 납기일 (없으면 null)
- payment_terms: 지급 조건 (없으면 null)
- confidence: 추출 신뢰도 (0.0~1.0)

반드시 JSON만 반환하세요.

문서 내용:
{text[:3000]}
"""
        result     = call_llm_json(prompt, system)
        confidence = float(result.get("confidence", 0.7))
        result["raw_text"] = text

        return result, confidence

    except Exception as e:
        print(f"    ❌ Excel 파싱 오류: {e}")
        return None, 0.0


def _process_word_file(filepath: str) -> tuple:
    """
    DOCX → 텍스트 추출 → LLM 구조화
    반환: (parsed_content_dict, confidence)
    """
    try:
        import docx
        doc  = docx.Document(filepath)
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())

        if not text:
            return None, 0.0

        from llm_client import call_llm_json

        system = "당신은 Sales 문서 분석 전문가입니다."
        prompt = f"""아래는 Word 문서의 내용입니다.
Sales 관련 핵심 정보를 추출하여 JSON 으로 반환하세요.

추출 항목:
- po_number: PO 번호 (없으면 null)
- quote_number: 견적 번호 (없으면 null)
- items: 품목 목록 (배열) - 각 항목: {{name, part_no, quantity, unit, unit_price, currency, total_price}}
- delivery_date: 납기일 (없으면 null)
- payment_terms: 지급 조건 (없으면 null)
- special_notes: 특이사항 (없으면 null)
- confidence: 추출 신뢰도 (0.0~1.0)

반드시 JSON만 반환하세요.

문서 내용:
{text[:3000]}
"""
        result     = call_llm_json(prompt, system)
        confidence = float(result.get("confidence", 0.8))
        result["raw_text"] = text

        return result, confidence

    except ImportError:
        print("    ⚠️  python-docx 미설치. pip install python-docx")
        return None, 0.0
    except Exception as e:
        print(f"    ❌ Word 파싱 오류: {e}")
        return None, 0.0


def _process_text_file(filepath: str) -> tuple:
    """
    TXT → 텍스트 읽기 → LLM 구조화
    반환: (parsed_content_dict, confidence)
    """
    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()

        if not text.strip():
            return None, 0.0

        from llm_client import call_llm_json

        system = "당신은 Sales 문서 분석 전문가입니다."
        prompt = f"""아래는 텍스트 문서의 내용입니다.
Sales 관련 핵심 정보를 추출하여 JSON 으로 반환하세요.

추출 항목:
- po_number, quote_number, items, delivery_date, payment_terms, confidence

반드시 JSON만 반환하세요.

문서 내용:
{text[:3000]}
"""
        result     = call_llm_json(prompt, system)
        confidence = float(result.get("confidence", 0.8))
        result["raw_text"] = text

        return result, confidence

    except Exception as e:
        print(f"    ❌ 텍스트 파싱 오류: {e}")
        return None, 0.0


# =============================================================================
# Excel / CSV 읽기 유틸
# =============================================================================

def _read_excel(filepath: str) -> str:
    """Excel 파일을 텍스트로 변환"""
    try:
        import openpyxl
        wb    = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        lines = []
        for sheet in wb.sheetnames:
            ws = wb[sheet]
            lines.append(f"[시트: {sheet}]")
            for row in ws.iter_rows(values_only=True):
                row_text = "\t".join(
                    str(c) if c is not None else "" for c in row
                )
                if row_text.strip():
                    lines.append(row_text)
        return "\n".join(lines)

    except ImportError:
        print("    ⚠️  openpyxl 미설치. pip install openpyxl")
        return ""
    except Exception as e:
        print(f"    ❌ Excel 읽기 오류: {e}")
        return ""


def _read_csv(filepath: str) -> str:
    """CSV 파일을 텍스트로 변환"""
    try:
        with open(filepath, "r", encoding="utf-8-sig", errors="replace") as f:
            return f.read()
    except Exception as e:
        print(f"    ❌ CSV 읽기 오류: {e}")
        return ""


# =============================================================================
# 테스트
# =============================================================================

if __name__ == "__main__":
    import sys
    from database import init_db, get_db
    from config import print_config

    print_config()
    print(f"\n첨부파일 처리 테스트 (NETWORK_MODE={NETWORK_MODE})")
    print("-" * 50)

    if len(sys.argv) < 3:
        print("사용법: python attachment_processor.py <mail_id> <파일경로>")
        print("예시:   python attachment_processor.py 'test-mail-001' ./sample.pdf")
        sys.exit(1)

    mail_id  = sys.argv[1]
    filepath = sys.argv[2]

    init_db()
    with get_db() as db:
        result = process_attachment(db, mail_id, filepath)
        if result:
            print(f"\n저장 완료:")
            print(f"  attachment_id : {result.attachment_id}")
            print(f"  file_name     : {result.file_name}")
            print(f"  parsed_status : {result.parsed_status}")
            print(f"  ai_confidence : {result.ai_confidence}")
            if result.parsed_content:
                print(f"  parsed_content: {json.dumps(result.parsed_content, ensure_ascii=False, indent=2)[:500]}")