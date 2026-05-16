# =============================================================================
# ocr_client.py
# Sales AI - OCR 호출 추상화 레이어
#
# NETWORK_MODE = "open"   → Claude Vision API (이미지 직접 분석)
# NETWORK_MODE = "closed" → Upstage AI-OCR API (폐쇄망)
#
# 지원 파일 형식:
#   이미지: JPG, PNG, BMP, TIFF
#   문서:   PDF (이미지 기반 스캔 문서)
#
# 사용법:
#   from ocr_client import extract_text_from_file
#   text = extract_text_from_file("path/to/file.pdf")
# =============================================================================

import os
import base64
import requests
from pathlib import Path
from typing import Optional
from config import NETWORK_MODE, PDF_MODE


# 지원 파일 형식
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}
PDF_EXTENSION    = ".pdf"
OCR_SUPPORTED    = IMAGE_EXTENSIONS | {PDF_EXTENSION}


# =============================================================================
# 공통 인터페이스
# =============================================================================

def extract_text_from_file(filepath: str) -> Optional[str]:
    """
    파일에서 텍스트 추출.
    PDF 는 PDF_MODE 에 따라, 이미지는 NETWORK_MODE 에 따라 처리 방식 분기.

    PDF_MODE:
      "auto"       → pdfplumber 시도 → 텍스트 부족 시 llm/ocr fallback (권장)
      "pdfplumber" → pdfplumber 만 사용 (텍스트 기반 PDF)
      "llm"        → LLM Vision API 만 사용
      "ocr"        → OCR API 만 사용

    NETWORK_MODE (이미지 및 PDF fallback):
      "open"   → Claude Vision API
      "closed" → Upstage AI-OCR API
    """
    ext = Path(filepath).suffix.lower()

    if ext not in OCR_SUPPORTED:
        print(f"  ⚠️  OCR 미지원 형식: {ext}")
        return None

    if not os.path.exists(filepath):
        print(f"  ❌ 파일 없음: {filepath}")
        return None

    fname = Path(filepath).name

    # ── PDF 처리 ─────────────────────────────────────────────
    if ext == ".pdf":
        return _process_pdf(filepath, fname)

    # ── 이미지 처리 ──────────────────────────────────────────
    print(f"  📄 이미지 OCR: {fname} (NETWORK_MODE={NETWORK_MODE})")
    if NETWORK_MODE == "open":
        return _ocr_with_claude(filepath, ext)
    elif NETWORK_MODE == "closed":
        return _ocr_with_upstage(filepath, ext)
    else:
        raise ValueError(f"지원하지 않는 NETWORK_MODE: '{NETWORK_MODE}'")


def _process_pdf(filepath: str, fname: str) -> Optional[str]:
    """
    PDF_MODE 에 따라 PDF 파싱 방식 분기.

      pdfplumber  → 텍스트 기반 PDF 직접 파싱 (빠름, API 비용 없음)
      llm         → LLM Vision API 로 전송
      ocr         → OCR API 로 전송
      auto        → pdfplumber 시도 후 텍스트 부족 시 자동 fallback
    """
    if PDF_MODE == "pdfplumber":
        print(f"  📄 PDF 파싱: {fname} (pdfplumber)")
        return _extract_text_with_pdfplumber(filepath)

    elif PDF_MODE == "llm":
        print(f"  📄 PDF 파싱: {fname} (LLM Vision / NETWORK_MODE={NETWORK_MODE})")
        return _ocr_with_claude(filepath, ".pdf")             if NETWORK_MODE == "open"             else _ocr_with_upstage(filepath, ".pdf")

    elif PDF_MODE == "ocr":
        print(f"  📄 PDF 파싱: {fname} (OCR API / NETWORK_MODE={NETWORK_MODE})")
        return _ocr_with_upstage(filepath, ".pdf")             if NETWORK_MODE == "closed"             else _ocr_with_claude(filepath, ".pdf")

    elif PDF_MODE == "auto":
        # 1차: pdfplumber 로 텍스트 추출 시도
        print(f"  📄 PDF 파싱: {fname} (auto → pdfplumber 시도)")
        text = _extract_text_with_pdfplumber(filepath)

        if text and len(text.strip()) >= 50:
            print(f"    ✅ pdfplumber 성공 ({len(text)}자) → 텍스트 기반 PDF")
            return text

        # 2차: 스캔 PDF 감지 → LLM/OCR fallback
        extracted_len = len(text.strip()) if text else 0
        print(f"    ⚠️  텍스트 부족 ({extracted_len}자) → 스캔 PDF, "
              f"fallback (NETWORK_MODE={NETWORK_MODE})")
        if NETWORK_MODE == "open":
            return _ocr_with_claude(filepath, ".pdf")
        else:
            return _ocr_with_upstage(filepath, ".pdf")

    else:
        raise ValueError(
            f"지원하지 않는 PDF_MODE: '{PDF_MODE}'. "
            f"auto / pdfplumber / llm / ocr 중 하나여야 합니다."
        )


def _extract_text_with_pdfplumber(filepath: str) -> Optional[str]:
    """
    pdfplumber 로 텍스트 기반 PDF 에서 텍스트 추출.
    표(테이블)는 CSV 형태로 변환하여 포함.
    """
    try:
        import pdfplumber
    except ImportError:
        print("  ⚠️  pdfplumber 미설치. pip install pdfplumber")
        return None

    try:
        text_parts = []
        with pdfplumber.open(filepath) as pdf:
            for page_no, page in enumerate(pdf.pages, start=1):
                page_text = page.extract_text() or ""

                # 테이블 추출 (품목 목록 등이 표 형태인 경우)
                tables = page.extract_tables()
                table_text = ""
                for table in tables:
                    for row in table:
                        row_str = "	".join(
                            str(cell).strip() if cell else ""
                            for cell in row
                        )
                        if row_str.strip():
                            table_text += row_str + "\n"

                if page_text or table_text:
                    text_parts.append(f"[페이지 {page_no}]")
                    if page_text:
                        text_parts.append(page_text)
                    if table_text:
                        text_parts.append("[테이블]")
                        text_parts.append(table_text)

        return "\n".join(text_parts) if text_parts else ""

    except Exception as e:
        print(f"  ❌ pdfplumber 오류: {e}")
        return None


def extract_structured_data_from_file(filepath: str) -> dict:
    """
    파일에서 텍스트 추출 후 Sales 관련 구조화 데이터 파싱.
    OCR → LLM 분석 순서로 처리.

    Returns:
        {
            "raw_text":    str,          # OCR 원문
            "items":       list,         # 품목 목록
            "po_number":   str,          # PO 번호
            "quantities":  list,         # 수량 목록
            "prices":      list,         # 가격 목록
            "dates":       dict,         # 날짜 정보
            "confidence":  float,        # 추출 신뢰도
        }
    """
    raw_text = extract_text_from_file(filepath)
    if not raw_text:
        return {"raw_text": "", "confidence": 0.0}

    # OCR 결과를 LLM 으로 구조화
    from llm_client import call_llm_json

    system = """당신은 Sales 문서 분석 전문가입니다.
OCR로 추출된 텍스트에서 Sales 관련 핵심 정보를 추출하세요."""

    prompt = f"""아래는 첨부 문서의 OCR 추출 텍스트입니다.
다음 정보를 추출하여 JSON 형식으로 반환하세요.

추출 항목:
- po_number: PO 번호 (없으면 null)
- quote_number: 견적 번호 (없으면 null)
- invoice_number: Invoice 번호 (없으면 null)
- items: 품목 목록 (배열) - 각 항목: {{name, part_no, quantity, unit, unit_price, currency, total_price}}
- delivery_date: 납기일 (없으면 null)
- payment_terms: 지급 조건 (없으면 null)
- incoterms: 인코텀즈 (없으면 null)
- special_notes: 특이사항 (없으면 null)
- confidence: 추출 신뢰도 (0.0~1.0, 텍스트 품질과 정보 명확성 기준)

반드시 JSON만 반환하세요. 설명 텍스트 없이.

OCR 텍스트:
{raw_text}
"""

    result = call_llm_json(prompt, system)
    result["raw_text"] = raw_text
    return result


# =============================================================================
# 오픈망: Claude Vision API
# =============================================================================

def _ocr_with_claude(filepath: str, ext: str) -> Optional[str]:
    """
    Claude Vision API 로 이미지/PDF 에서 텍스트 추출.
    """
    try:
        import anthropic
    except ImportError:
        raise RuntimeError("anthropic 라이브러리가 없습니다. pip install anthropic")

    api_key = os.getenv("CLAUDE_API_KEY", "")
    model   = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514")

    if not api_key or api_key == "your-claude-api-key-here":
        raise RuntimeError(".env 파일에 CLAUDE_API_KEY 를 설정해주세요.")

    # 파일을 base64로 인코딩
    with open(filepath, "rb") as f:
        file_bytes = f.read()
    b64_data = base64.b64encode(file_bytes).decode("utf-8")

    # 미디어 타입 결정
    media_type_map = {
        ".jpg":  "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png":  "image/png",
        ".bmp":  "image/bmp",
        ".tiff": "image/tiff",
        ".tif":  "image/tiff",
        ".webp": "image/webp",
        ".pdf":  "application/pdf",
    }
    media_type = media_type_map.get(ext, "application/octet-stream")

    client = anthropic.Anthropic(api_key=api_key)

    # PDF vs 이미지 처리 분기
    if ext == ".pdf":
        content = [
            {
                "type": "document",
                "source": {
                    "type":       "base64",
                    "media_type": media_type,
                    "data":       b64_data,
                },
            },
            {
                "type": "text",
                "text": "이 문서의 모든 텍스트를 정확하게 추출해주세요. "
                        "표 형식은 가능한 원본 구조를 유지해주세요.",
            },
        ]
    else:
        content = [
            {
                "type": "image",
                "source": {
                    "type":       "base64",
                    "media_type": media_type,
                    "data":       b64_data,
                },
            },
            {
                "type": "text",
                "text": "이 이미지의 모든 텍스트를 정확하게 추출해주세요. "
                        "표 형식은 가능한 원본 구조를 유지해주세요.",
            },
        ]

    try:
        response = client.messages.create(
            model=model,
            max_tokens=4000,
            messages=[{"role": "user", "content": content}],
        )
        return response.content[0].text

    except Exception as e:
        print(f"  ❌ Claude OCR 실패: {e}")
        return None


# =============================================================================
# 폐쇄망: Upstage AI-OCR API
# =============================================================================

def _ocr_with_upstage(filepath: str, ext: str) -> Optional[str]:
    """
    Upstage Document Digitization API 호출.
    https://developers.upstage.ai/docs/apis/document-digitization
    """
    api_url = os.getenv(
        "UPSTAGE_OCR_API_URL",
        "https://api.upstage.ai/v1/document-digitization"
    )
    api_key = os.getenv("UPSTAGE_OCR_API_KEY", "")

    if not api_key or api_key == "your-upstage-api-key-here":
        raise RuntimeError(".env 파일에 UPSTAGE_OCR_API_KEY 를 설정해주세요.")

    headers = {
        "Authorization": f"Bearer {api_key}",
    }

    try:
        with open(filepath, "rb") as f:
            files = {"document": (Path(filepath).name, f, _get_mime_type(ext))}
            data  = {"ocr": "force"}   # 스캔 문서도 강제 OCR

            resp = requests.post(
                api_url,
                headers=headers,
                files=files,
                data=data,
                timeout=120,   # OCR 은 시간이 걸릴 수 있음
            )
            resp.raise_for_status()

        result = resp.json()

        # Upstage API 응답에서 텍스트 추출
        # 응답 구조: {"content": {"html": "...", "markdown": "...", "text": "..."}}
        content = result.get("content", {})

        # 텍스트 우선순위: markdown > text > html
        text = (
            content.get("markdown") or
            content.get("text")     or
            _strip_html(content.get("html", ""))
        )

        if text:
            return text.strip()

        print(f"  ⚠️  Upstage OCR 응답에서 텍스트를 찾을 수 없음")
        return None

    except requests.exceptions.Timeout:
        print(f"  ❌ Upstage OCR 타임아웃 (120초)")
        return None
    except requests.exceptions.RequestException as e:
        print(f"  ❌ Upstage OCR API 호출 실패: {e}")
        return None
    except Exception as e:
        print(f"  ❌ Upstage OCR 처리 실패: {e}")
        return None


# =============================================================================
# 유틸
# =============================================================================

def _get_mime_type(ext: str) -> str:
    mime_map = {
        ".pdf":  "application/pdf",
        ".jpg":  "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png":  "image/png",
        ".bmp":  "image/bmp",
        ".tiff": "image/tiff",
        ".tif":  "image/tiff",
        ".webp": "image/webp",
    }
    return mime_map.get(ext.lower(), "application/octet-stream")


def _strip_html(html: str) -> str:
    """HTML 태그 제거"""
    import re
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# =============================================================================
# 테스트
# =============================================================================

if __name__ == "__main__":
    import sys
    from config import print_config

    print_config()
    print(f"\nOCR 테스트 (NETWORK_MODE={NETWORK_MODE})")
    print("-" * 50)

    if len(sys.argv) > 1:
        filepath = sys.argv[1]
        print(f"파일: {filepath}")
        text = extract_text_from_file(filepath)
        if text:
            print(f"\n추출 텍스트 (처음 500자):\n{text[:500]}")
        else:
            print("❌ 텍스트 추출 실패")
    else:
        print("사용법: python ocr_client.py <파일경로>")
        print("예시:   python ocr_client.py ./sample.pdf")