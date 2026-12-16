"""Keyword-based building maintenance triage using synthetic examples."""

import re

# Match specific equipment before generic plumbing symptoms such as a leak.
CATEGORY_RULES = (
    ("HVAC", (
        "空调", "暖气", "通风", "制冷", "hvac", "ac", "air conditioning",
        "air conditioner", "air conditioners", "heating", "ventilation",
    )),
    ("ELECTRICAL", (
        "电路", "电源", "插座", "配电箱", "灯", "断电", "跳闸", "electrical",
        "socket", "sockets", "outlet", "outlets", "light", "lights", "lighting",
        "power outage",
    )),
    ("PLUMBING", (
        "水管", "水龙头", "下水道", "马桶", "排水", "漏水", "plumbing",
        "pipe", "pipes", "faucet", "toilet", "drain", "leak", "leaks", "leaking",
    )),
)

HIGH_URGENCY_KEYWORDS = (
    "漏水", "冒烟", "火花", "触电", "淹水", "不能用", "无法使用", "紧急", "断电",
    "leak", "leaks", "leaking", "smoke", "spark", "sparks", "electric shock",
    "flood", "flooding", "unusable", "urgent", "power outage",
)
LOW_URGENCY_KEYWORDS = (
    "例行", "定期", "保养", "例行检查", "routine", "scheduled maintenance", "inspection",
)


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    for keyword in keywords:
        if keyword.isascii():
            # English words must not match inside other words, e.g. light/slightly.
            if re.search(rf"\b{re.escape(keyword)}\b", text):
                return True
        elif keyword in text:
            return True
    return False


def handler(event: dict, context: object) -> dict[str, str]:
    """Classify a direct Lambda event containing a non-empty string ``text``.

    Invalid payloads raise ValueError. These rules do not interpret negation
    or separate multiple faults in one ticket.
    """
    if not isinstance(event, dict):
        raise ValueError("event must be a JSON object")

    text = event.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be a non-empty string")

    text = " ".join(text.casefold().split())
    category = "OTHER"
    for candidate, keywords in CATEGORY_RULES:
        if _contains_any(text, keywords):
            category = candidate
            break

    urgency = "medium"
    if _contains_any(text, HIGH_URGENCY_KEYWORDS):
        urgency = "high"
    elif _contains_any(text, LOW_URGENCY_KEYWORDS):
        urgency = "low"

    return {"category": category, "urgency": urgency}
