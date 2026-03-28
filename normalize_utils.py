from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Iterable


NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
WHITESPACE_RE = re.compile(r"\s+")
PRICE_RE = re.compile(r"[-+]?\d[\d,]*\.?\d*")


def clean_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def normalize_key(value: object) -> str:
    text = clean_text(value).lower()
    text = NON_ALNUM_RE.sub(" ", text)
    return WHITESPACE_RE.sub(" ", text).strip()


def normalize_compact(value: object) -> str:
    return normalize_key(value).replace(" ", "")


def tokenize(value: object) -> list[str]:
    text = normalize_key(value)
    return [token for token in text.split(" ") if token]


def similarity(a: object, b: object) -> float:
    left = normalize_key(a)
    right = normalize_key(b)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    if left in right or right in left:
        return 0.92
    left_tokens = set(tokenize(left))
    right_tokens = set(tokenize(right))
    overlap = len(left_tokens & right_tokens) / max(len(left_tokens | right_tokens), 1)
    ratio = SequenceMatcher(None, left, right).ratio()
    return max(ratio, overlap)


def parse_number(value: object) -> float | None:
    text = clean_text(value)
    if not text:
        return None
    match = PRICE_RE.search(text.replace(",", ""))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def unique_preserving_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if not value:
            continue
        key = normalize_key(value)
        if key in seen:
            continue
        seen.add(key)
        ordered.append(value)
    return ordered
