"""Keyword-based building maintenance triage using synthetic examples."""

import re

# Match specific equipment before generic plumbing symptoms such as a leak.
CATEGORY_RULES = (
    ("HVAC", (
        "hvac", "ac", "air conditioning",
        "air conditioner", "air conditioners", "heating", "ventilation",
    )),
    ("ELECTRICAL", (
        "electrical",
        "socket", "sockets", "outlet", "outlets", "light", "lights", "lighting",
        "power outage",
    )),
    ("PLUMBING", (
        "plumbing",
        "pipe", "pipes", "faucet", "toilet", "drain", "leak", "leaks", "leaking",
    )),
)

HIGH_URGENCY_KEYWORDS = (
    "leak", "leaks", "leaking", "smoke", "spark", "sparks", "electric shock",
    "flood", "flooding", "unusable", "urgent", "power outage",
)
LOW_URGENCY_KEYWORDS = (
    "routine", "scheduled maintenance", "inspection",
)


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    for keyword in keywords:
        # Words must not match inside other words, e.g. light/slightly.
        if re.search(rf"\b{re.escape(keyword)}\b", text):
            return True
    return False


def classify(text: str) -> dict[str, str]:
    """Apply the v2 keyword rules without interpreting negation."""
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
