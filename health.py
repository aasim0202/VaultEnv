"""
health.py
=========
Secret-health checks: empty values, duplicate keys, and weak entropy.

Rules (per spec):
  * empty value            -> flagged (danger)
  * duplicate key in env   -> flagged (warning)
  * weak entropy           -> value < 8 chars OR all lowercase
        - for ``private_key`` secrets a weak value is escalated to danger.
"""

from __future__ import annotations

import math
from typing import Iterable, List


def is_weak(value: str) -> bool:
    """Return True if the value has weak entropy.

    Weak means fewer than 8 characters, or contains no uppercase letters
    (``str.islower()`` treats an all-lowercase / lowercase+digits string as
    "all lowercase").
    """
    if value is None:
        return True
    if len(value) < 8:
        return True
    if value.islower():
        return True
    return False


def char_class_count(value: str) -> int:
    """How many character classes (lower/upper/digit/symbol) are present."""
    classes = 0
    if any(c.islower() for c in value):
        classes += 1
    if any(c.isupper() for c in value):
        classes += 1
    if any(c.isdigit() for c in value):
        classes += 1
    if any(not c.isalnum() for c in value):
        classes += 1
    return classes


def shannon_entropy(value: str) -> float:
    """Approximate Shannon entropy (bits) of the value string."""
    if not value:
        return 0.0
    freq = {}
    for ch in value:
        freq[ch] = freq.get(ch, 0) + 1
    n = len(value)
    return -sum((c / n) * math.log2(c / n) for c in freq.values()) * n


def strength_label(value: str) -> str:
    """Human-friendly strength bucket: weak / fair / strong."""
    if is_weak(value):
        return "weak"
    score = char_class_count(value)
    if len(value) >= 16 and score >= 3:
        return "strong"
    return "fair"


def analyze_environment(secrets: Iterable) -> List[dict]:
    """Run every health rule over a list of Secret objects.

    Returns a list of issue dicts: ``{key, message, severity}`` where severity
    is one of ``danger`` / ``warn``.
    """
    issues: List[dict] = []
    seen = set()
    for s in secrets:
        if not (s.value or "").strip():
            issues.append({"key": s.key, "message": "Empty value", "severity": "danger"})
        if s.key in seen:
            issues.append({"key": s.key, "message": "Duplicate key in this environment",
                           "severity": "warn"})
        seen.add(s.key)
        if (s.value or "").strip() and is_weak(s.value):
            if s.type == "private_key":
                issues.append({
                    "key": s.key,
                    "message": "PRIVATE KEY has weak entropy — rotate immediately!",
                    "severity": "danger",
                })
            else:
                issues.append({
                    "key": s.key,
                    "message": "Weak entropy (under 8 chars or all lowercase)",
                    "severity": "warn",
                })
    return issues
