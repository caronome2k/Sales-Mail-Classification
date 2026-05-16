# =============================================================================
# test_data.py
# Sales AI - Thread 재구성 테스트용 샘플 메일 데이터
#
# 시나리오:
#   우리 회사 (Seller / Sales Person) : abcsemiconductor.com
#   고객사   (Buyer)                  : superdatacenter.com
#
# 케이스 A: 정상 RE: 체인
#           고객이 견적 요청 → 우리가 견적 발송 → 고객 Nego → 우리 수락 → 고객 PO 확정
# 케이스 B: FW: 로 끊긴 Thread → Subject 유사도로 병합
# 케이스 C: 고객사 두 담당자가 같은 메일을 각각 Forwarding → 중복 감지
# 케이스 D: 완전히 새로운 거래 → 신규 DEAL 생성
# 케이스 E: RMA - 고객이 반품 요청
# =============================================================================

from datetime import datetime, timedelta, timezone

NOW = datetime(2026, 5, 1, 9, 0, 0, tzinfo=timezone.utc)

SAMPLE_MAILS = [

    # =========================================================================
    # 케이스 A: 정상 RE: 체인 (conversationId = "CONV-001")
    # 고객(SDC)이 우리(ABC반도체)에 견적 요청
    # =========================================================================
    {
        "message_id":         "<msg-001@superdatacenter.com>",
        "conversation_id":    "CONV-001",
        "in_reply_to":        None,
        "subject":            "견적 요청 - DDR5 32GB Module 500EA",
        "original_sender":    "buyer01@superdatacenter.com",
        "original_recipient": "sales01@abcsemiconductor.com",
        "original_sent_at":   NOW - timedelta(days=10),
        "forwarded_by":       "sales01@abcsemiconductor.com",
        "forwarded_at":       NOW - timedelta(days=10) + timedelta(minutes=1),
        "body_text":          "안녕하세요. DDR5 32GB Module 500EA 견적 요청드립니다. "
                              "납기는 6월 말 희망하며, 단가 및 리드타임 회신 부탁드립니다.",
        "direction":          "INBOUND",
        "language":           "ko",
    },
    {
        "message_id":         "<msg-002@abcsemiconductor.com>",
        "conversation_id":    "CONV-001",
        "in_reply_to":        "<msg-001@superdatacenter.com>",
        "subject":            "RE: 견적 요청 - DDR5 32GB Module 500EA",
        "original_sender":    "sales01@abcsemiconductor.com",
        "original_recipient": "buyer01@superdatacenter.com",
        "original_sent_at":   NOW - timedelta(days=9),
        "forwarded_by":       "sales01@abcsemiconductor.com",
        "forwarded_at":       NOW - timedelta(days=9) + timedelta(minutes=1),
        "body_text":          "안녕하세요. DDR5 32GB Module 견적 회신드립니다. "
                              "단가 $48.00 USD / EA, 500EA 기준 납기 6월 25일 가능합니다. "
                              "견적 유효기간 2주입니다.",
        "direction":          "OUTBOUND",
        "language":           "ko",
    },
    {
        "message_id":         "<msg-003@superdatacenter.com>",
        "conversation_id":    "CONV-001",
        "in_reply_to":        "<msg-002@abcsemiconductor.com>",
        "subject":            "RE: RE: 견적 요청 - DDR5 32GB Module 500EA",
        "original_sender":    "buyer01@superdatacenter.com",
        "original_recipient": "sales01@abcsemiconductor.com",
        "original_sent_at":   NOW - timedelta(days=7),
        "forwarded_by":       "sales01@abcsemiconductor.com",
        "forwarded_at":       NOW - timedelta(days=7) + timedelta(minutes=1),
        "body_text":          "단가 $45.00 으로 조정 가능할까요? "
                              "수량을 600EA로 늘리는 조건입니다.",
        "direction":          "INBOUND",
        "language":           "ko",
    },
    {
        "message_id":         "<msg-004@abcsemiconductor.com>",
        "conversation_id":    "CONV-001",
        "in_reply_to":        "<msg-003@superdatacenter.com>",
        "subject":            "RE: RE: RE: 견적 요청 - DDR5 32GB Module 500EA",
        "original_sender":    "sales01@abcsemiconductor.com",
        "original_recipient": "buyer01@superdatacenter.com",
        "original_sent_at":   NOW - timedelta(days=6),
        "forwarded_by":       "sales01@abcsemiconductor.com",
        "forwarded_at":       NOW - timedelta(days=6) + timedelta(minutes=1),
        "body_text":          "$46.00 / EA, 600EA 조건으로 가능합니다. "
                              "납기는 6월 28일로 조정 부탁드립니다.",
        "direction":          "OUTBOUND",
        "language":           "ko",
    },
    {
        "message_id":         "<msg-005@superdatacenter.com>",
        "conversation_id":    "CONV-001",
        "in_reply_to":        "<msg-004@abcsemiconductor.com>",
        "subject":            "RE: RE: RE: RE: 견적 요청 - DDR5 32GB Module 500EA",
        "original_sender":    "buyer01@superdatacenter.com",
        "original_recipient": "sales01@abcsemiconductor.com",
        "original_sent_at":   NOW - timedelta(days=5),
        "forwarded_by":       "sales01@abcsemiconductor.com",
        "forwarded_at":       NOW - timedelta(days=5) + timedelta(minutes=1),
        "body_text":          "조건 수락합니다. PO 발행하겠습니다. "
                              "PO#: SDC-2026-0501. DDR5 32GB 600EA $46.00 납기 6/28.",
        "direction":          "INBOUND",
        "language":           "ko",
    },

    # =========================================================================
    # 케이스 B: FW: 로 끊긴 Thread
    # CONV-001 과 같은 건인데 납기 문의만 따로 Forwarding
    # =========================================================================
    {
        "message_id":         "<msg-006@superdatacenter.com>",
        "conversation_id":    "CONV-001-FW",
        "in_reply_to":        None,
        "subject":            "FW: 견적 요청 - DDR5 32GB Module 500EA",
        "original_sender":    "buyer01@superdatacenter.com",
        "original_recipient": "sales01@abcsemiconductor.com",
        "original_sent_at":   NOW - timedelta(days=4),
        "forwarded_by":       "sales01@abcsemiconductor.com",
        "forwarded_at":       NOW - timedelta(days=4) + timedelta(minutes=1),
        "body_text":          "납기를 6월 25일로 앞당길 수 있는지 확인 부탁드립니다.",
        "direction":          "INBOUND",
        "language":           "ko",
    },

    # =========================================================================
    # 케이스 C: 고객사 두 담당자가 같은 메일을 각각 Forwarding (중복)
    # =========================================================================
    {
        "message_id":         "<msg-007@superdatacenter.com>",
        "conversation_id":    "CONV-002",
        "in_reply_to":        None,
        "subject":            "견적 요청 - SSD NVMe 2TB 200EA",
        "original_sender":    "buyer02@superdatacenter.com",
        "original_recipient": "sales01@abcsemiconductor.com",
        "original_sent_at":   NOW - timedelta(days=3),
        "forwarded_by":       "sales01@abcsemiconductor.com",   # Sales Person A Forwarding
        "forwarded_at":       NOW - timedelta(days=3) + timedelta(minutes=1),
        "body_text":          "SSD NVMe 2TB 200EA 견적 요청드립니다. 납기는 7월 초 희망합니다.",
        "direction":          "INBOUND",
        "language":           "ko",
    },
    {
        "message_id":         "<msg-007@superdatacenter.com>",   # ← 동일 message_id (중복!)
        "conversation_id":    "CONV-002-B",
        "in_reply_to":        None,
        "subject":            "견적 요청 - SSD NVMe 2TB 200EA",
        "original_sender":    "buyer02@superdatacenter.com",
        "original_recipient": "sales02@abcsemiconductor.com",
        "original_sent_at":   NOW - timedelta(days=3),
        "forwarded_by":       "sales02@abcsemiconductor.com",   # Sales Person B도 Forwarding
        "forwarded_at":       NOW - timedelta(days=3) + timedelta(minutes=2),
        "body_text":          "SSD NVMe 2TB 200EA 견적 요청드립니다. 납기는 7월 초 희망합니다.",
        "direction":          "INBOUND",
        "language":           "ko",
    },

    # =========================================================================
    # 케이스 D: 완전히 새로운 거래 → 신규 DEAL 생성
    # =========================================================================
    {
        "message_id":         "<msg-009@superdatacenter.com>",
        "conversation_id":    "CONV-003",
        "in_reply_to":        None,
        "subject":            "신규 견적 문의 - LPDDR5X 16GB 1000EA",
        "original_sender":    "buyer03@superdatacenter.com",
        "original_recipient": "sales02@abcsemiconductor.com",
        "original_sent_at":   NOW - timedelta(days=1),
        "forwarded_by":       "sales02@abcsemiconductor.com",
        "forwarded_at":       NOW - timedelta(days=1) + timedelta(minutes=1),
        "body_text":          "LPDDR5X 16GB 1000EA 견적 요청드립니다. 납기는 8월 말 희망합니다.",
        "direction":          "INBOUND",
        "language":           "ko",
    },

    # =========================================================================
    # 케이스 E: RMA - 고객(SDC)이 우리(ABC반도체)에 반품 요청
    # 이전 PO(CONV-001) 납품 건 중 불량 발생
    # =========================================================================
    {
        "message_id":         "<msg-010@superdatacenter.com>",
        "conversation_id":    "CONV-004",
        "in_reply_to":        None,
        "subject":            "반품 요청 - DDR5 32GB 불량 건 (PO#: SDC-2026-0501)",
        "original_sender":    "buyer01@superdatacenter.com",
        "original_recipient": "sales01@abcsemiconductor.com",
        "original_sent_at":   NOW,
        "forwarded_by":       "sales01@abcsemiconductor.com",
        "forwarded_at":       NOW + timedelta(minutes=5),
        "body_text":          "안녕하세요. 지난번 납품된 DDR5 32GB 600EA 중 "
                              "20EA에서 불량이 발견되었습니다. "
                              "PO#: SDC-2026-0501, Invoice#: ABC-INV-2026-0528 건입니다. "
                              "불량품 반품 및 교체 요청드립니다.",
        "direction":          "INBOUND",
        "language":           "ko",
    },
]


def get_sample_mails():
    return SAMPLE_MAILS


if __name__ == "__main__":
    mails = get_sample_mails()
    print(f"샘플 메일 총 {len(mails)}건")
    print()
    for i, m in enumerate(mails):
        print(f"[{i+1:02d}] [{m['direction']:8s}] {m['subject']}")
        print(f"       발신: {m['original_sender']}")
        print(f"       수신: {m['original_recipient']}")
        print(f"       conversationId: {m['conversation_id']}")
        print()