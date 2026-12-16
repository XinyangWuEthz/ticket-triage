"""All tickets below are fictional and contain no company data."""

import pytest

from app import handler


@pytest.fixture(autouse=True)
def use_keyword_backend(monkeypatch):
    monkeypatch.setenv("TRIAGE_BACKEND", "keyword")


def test_ac_abbreviation_takes_precedence_over_generic_leak():
    assert handler({"text": "AC leaking on floor 3"}, None) == {
        "category": "HVAC",
        "urgency": "high",
    }


@pytest.mark.parametrize(
    ("text", "category", "urgency"),
    [
        ("The air conditioner is leaking on floor 3; the meeting room is unusable", "HVAC", "high"),
        ("The restroom pipe is leaking", "PLUMBING", "high"),
        ("There are sparks from the meeting room socket", "ELECTRICAL", "high"),
        ("The air conditioning is not cooling well", "HVAC", "medium"),
        ("Schedule a routine air conditioner inspection next week", "HVAC", "low"),
        ("Smoke found at the electrical panel during a routine inspection", "ELECTRICAL", "high"),
        ("The access card reader responds slowly", "OTHER", "medium"),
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


def test_accepts_input_at_character_limit():
    assert handler({"text": "door" * 1000}, None) == {
        "category": "OTHER",
        "urgency": "medium",
    }


@pytest.mark.parametrize("backend", ["keyword", "bedrock"])
def test_rejects_oversized_input_before_selecting_backend(backend, monkeypatch):
    monkeypatch.setenv("TRIAGE_BACKEND", backend)
    with pytest.raises(ValueError, match="at most 4000 characters"):
        handler({"text": "door" * 1000 + "x"}, None)


def test_rejects_unknown_backend(monkeypatch):
    monkeypatch.setenv("TRIAGE_BACKEND", "unconfigured-provider")
    with pytest.raises(RuntimeError, match="TRIAGE_BACKEND"):
        handler({"text": "AC leaking"}, None)


def test_ac_does_not_match_inside_another_word():
    assert handler({"text": "Cracked pipe is leaking"}, None) == {
        "category": "PLUMBING",
        "urgency": "high",
    }
