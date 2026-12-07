"""
Complaint routing, priority scoring, and officer auto-assignment helpers.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Dict, Iterable, Optional

from django.contrib.auth import get_user_model
from django.db.models import Count, Q

if TYPE_CHECKING:
    from accounts.models import User as UserType

User = get_user_model()

_URGENT_RE = re.compile(
    r"\b(?:urgent|emergency|fatal|sparks?|current|hanging\s+wire|electrocution|"
    r"dead\s+(?:animal|dog|cow)|dengue)\b",
    re.IGNORECASE,
)
_HIGH_RE = re.compile(
    r"\b(?:accident\w*|dangerous\w*|overflow\w*|leak\w*|broken|choked|"
    r"blocked|sewage|manhole|no\s+(?:water|electricity|power))\b",
    re.IGNORECASE,
)


_PRIORITY_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "URGENT": 3}


def compute_priority(text: str, default: str = "MEDIUM") -> str:
    """Compute complaint priority from risk/urgency cues in segment text."""
    if not text:
        return default
    if _URGENT_RE.search(text):
        return "URGENT"
    if _HIGH_RE.search(text):
        return "HIGH"
    return default


def max_priority(p1: str, p2: str) -> str:
    """Return the higher of two priority levels."""
    return p1 if _PRIORITY_RANK.get(p1, 1) >= _PRIORITY_RANK.get(p2, 1) else p2


def derive_segment_title(segment_text: str, fallback_title: str, department_name: Optional[str] = None) -> str:
    """Derive a clean, concise complaint title from a segment."""
    cleaned = (segment_text or "").strip().rstrip(".!?;")
    if not cleaned:
        return (f"{department_name} - {fallback_title}" if department_name else fallback_title)[:200]
    if len(cleaned) > 120:
        cut = cleaned[:120]
        last_space = cut.rfind(" ")
        cleaned = (cut[:last_space] if last_space > 60 else cut) + "..."
    return (cleaned[0].upper() + cleaned[1:])[:200]


def get_officers_for_departments(department_ids: Iterable[int]) -> Dict[int, UserType]:
    """
    Fetch the least-loaded active OFFICER for each department in a single query.
    Returns a mapping {department_id: User}.
    """
    dept_ids = list(set(department_ids))
    if not dept_ids:
        return {}

    officers = (
        User.objects.filter(
            role="OFFICER",
            is_active=True,
            department_id__in=dept_ids,
        )
        .annotate(
            open_count=Count(
                "assigned_complaints",
                filter=Q(assigned_complaints__status__in=["SUBMITTED", "ASSIGNED", "IN_PROGRESS", "REOPENED"]),
            )
        )
        .order_by("open_count", "id")
    )

    officer_map: Dict[int, UserType] = {}
    for officer in officers:
        if officer.department_id not in officer_map:
            officer_map[officer.department_id] = officer
    return officer_map
