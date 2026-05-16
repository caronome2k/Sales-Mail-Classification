# =============================================================================
# llm_client.py
# Sales AI - LLM 호출 추상화 레이어
#
# NETWORK_MODE = "open"   → Claude API (Anthropic)
# NETWORK_MODE = "closed" → 사내 LLM API (폐쇄망)
#
# 사용법:
#   from llm_client import call_llm
#   response = call_llm(prompt="분석해줘", system="너는 전문가야")
# =============================================================================

import os
import json
import requests
from typing import Optional
from config import NETWORK_MODE


# =============================================================================
# 공통 인터페이스
# =============================================================================

def call_llm(
    prompt: str,
    system: str = "",
    temperature: float = 0.0,
    max_tokens: int = 2000,
) -> str:
    """
    LLM 호출 단일 인터페이스.
    NETWORK_MODE 에 따라 Claude API 또는 사내 LLM 으로 자동 분기.

    Args:
        prompt      : 사용자 프롬프트
        system      : 시스템 프롬프트 (역할/지시)
        temperature : 창의성 (0.0 = 일관성 최대, 분류/추출 시 0.0 권장)
        max_tokens  : 최대 응답 토큰 수

    Returns:
        LLM 응답 텍스트 (str)

    Raises:
        RuntimeError: API 호출 실패 시
    """
    if NETWORK_MODE == "open":
        return _call_claude(prompt, system, temperature, max_tokens)
    elif NETWORK_MODE == "closed":
        return _call_inhouse_llm(prompt, system, temperature, max_tokens)
    else:
        raise ValueError(f"지원하지 않는 NETWORK_MODE: '{NETWORK_MODE}'")


def call_llm_json(
    prompt: str,
    system: str = "",
    temperature: float = 0.0,
    max_tokens: int = 2000,
) -> dict:
    """
    LLM 을 호출하고 JSON 응답을 파싱해서 dict 로 반환.
    JSON 파싱 실패 시 빈 dict 반환 + 오류 로그 출력.
    """
    raw = call_llm(prompt, system, temperature, max_tokens)
    return _parse_json_response(raw)


# =============================================================================
# 오픈망: Claude API
# =============================================================================

def _call_claude(
    prompt: str,
    system: str,
    temperature: float,
    max_tokens: int,
) -> str:
    """
    Anthropic Claude API 호출.
    """
    try:
        import anthropic
    except ImportError:
        raise RuntimeError(
            "anthropic 라이브러리가 없습니다. pip install anthropic"
        )

    api_key = os.getenv("CLAUDE_API_KEY", "")
    model   = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-5")

    if not api_key or api_key == "your-claude-api-key-here":
        raise RuntimeError(
            ".env 파일에 CLAUDE_API_KEY 를 설정해주세요."
        )

    client = anthropic.Anthropic(api_key=api_key)

    kwargs = {
        "model":      model,
        "max_tokens": max_tokens,
        "messages":   [{"role": "user", "content": prompt}],
    }
    if system:
        kwargs["system"] = system

    response = client.messages.create(**kwargs)
    return response.content[0].text


# =============================================================================
# 폐쇄망: 사내 LLM API
# =============================================================================

def _call_inhouse_llm(
    prompt: str,
    system: str,
    temperature: float,
    max_tokens: int,
) -> str:
    """
    사내 LLM API 호출.
    OpenAI 호환 API 형식 기준 (대부분의 사내 LLM 이 이 형식을 따름).
    실제 사내 API 스펙에 맞게 수정 필요.
    """
    api_url = os.getenv("INHOUSE_LLM_API_URL", "")
    api_key = os.getenv("INHOUSE_LLM_API_KEY", "")
    model   = os.getenv("INHOUSE_LLM_MODEL",   "")

    if not api_url:
        raise RuntimeError(
            ".env 파일에 INHOUSE_LLM_API_URL 을 설정해주세요."
        )

    # OpenAI 호환 형식 (사내 API 스펙에 맞게 수정)
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model":       model,
        "messages":    messages,
        "temperature": temperature,
        "max_tokens":  max_tokens,
    }

    headers = {
        "Content-Type":  "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    try:
        resp = requests.post(
            api_url,
            headers=headers,
            json=payload,
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()

        # OpenAI 호환 응답 형식
        return data["choices"][0]["message"]["content"]

    except requests.exceptions.Timeout:
        raise RuntimeError("사내 LLM API 타임아웃 (60초)")
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"사내 LLM API 호출 실패: {e}")
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"사내 LLM API 응답 파싱 실패: {e}\n응답: {resp.text[:500]}")


# =============================================================================
# JSON 응답 파싱 유틸
# =============================================================================

def _parse_json_response(raw: str) -> dict:
    """
    LLM 응답에서 JSON 추출 및 파싱.
    ```json ... ``` 마크다운 코드블록도 처리.
    """
    import re

    text = raw.strip()

    # ```json ... ``` 블록 추출
    match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text)
    if match:
        text = match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # 첫 번째 { } 블록만 추출 시도
        match = re.search(r"\{[\s\S]+\}", text)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass

    print(f"  ⚠️  JSON 파싱 실패. 원본 응답:\n{raw[:300]}")
    return {}


# =============================================================================
# 테스트
# =============================================================================

if __name__ == "__main__":
    from config import print_config
    print_config()

    print(f"\nLLM 호출 테스트 (NETWORK_MODE={NETWORK_MODE})")
    print("-" * 50)

    try:
        result = call_llm(
            prompt="안녕하세요. 간단히 '테스트 성공'이라고만 답해주세요.",
            system="당신은 Sales AI 어시스턴트입니다.",
        )
        print(f"응답: {result}")
        print("✅ LLM 호출 성공")
    except Exception as e:
        print(f"❌ LLM 호출 실패: {e}")