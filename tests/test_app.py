"""All tickets below are fictional and contain no company data."""

import pytest

from app import handler


def test_ac_abbreviation_takes_precedence_over_generic_leak():
    assert handler({"text": "AC leaking on floor 3"}, None) == {
        "category": "HVAC",
        "urgency": "high",
    }


@pytest.mark.parametrize(
    ("text", "category", "urgency"),
    [
        ("3楼空调漏水，会议室不能用", "HVAC", "high"),
        ("洗手间水管漏水", "PLUMBING", "high"),
        ("会议室插座冒火花", "ELECTRICAL", "high"),
        ("空调制冷效果差", "HVAC", "medium"),
        ("安排下周空调例行检查", "HVAC", "low"),
        ("例行检查时发现配电箱冒烟", "ELECTRICAL", "high"),
        ("门禁刷卡反应慢", "OTHER", "medium"),
        ("  AIR   CONDITIONER is leaking\n", "HVAC", "high"),
        ("The toilet flushes slightly slowly", "PLUMBING", "medium"),
    ],
)
def test_classifies_synthetic_tickets(text, category, urgency):
    assert handler({"text": text}, None) == {
        "category": category,
        "urgency": urgency,
    }


@pytest.mark.parametrize("event", [{}, {"text": None}, {"text": 123}, {"text": " \n\t"}])
def test_rejects_missing_or_invalid_text(event):
    with pytest.raises(ValueError, match="text must be a non-empty string"):
        handler(event, None)


@pytest.mark.parametrize("event", [None, [], "a ticket"])
def test_rejects_non_object_events(event):
    with pytest.raises(ValueError, match="event must be a JSON object"):
        handler(event, None)
