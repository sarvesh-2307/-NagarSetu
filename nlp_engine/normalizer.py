"""
Text normalisation layer for English, Hinglish, Roman-Hindi, and typo-heavy
civic complaints.
"""

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Dict, Tuple

from django.conf import settings

try:
    from rapidfuzz import fuzz

    def _ratio(a: str, b: str) -> float:
        return fuzz.ratio(a, b)
except ImportError:  # pragma: no cover
    from difflib import SequenceMatcher

    def _ratio(a: str, b: str) -> float:
        return SequenceMatcher(None, a, b).ratio() * 100.0


_LEXICON_PATH = Path(__file__).resolve().parent / "data" / "hinglish_lexicon.json"

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)?\d{6,10}\b")
_NON_ASCII_RE = re.compile(r"[^\x20-\x7E\s]")
_REPEAT_CHAR_RE = re.compile(r"(.)\1{2,}")
_PUNCT_RE = re.compile(r"[^a-zA-Z0-9\s]")
_MULTI_SPACE_RE = re.compile(r"\s+")


@lru_cache(maxsize=1)
def load_lexicon() -> Tuple[Tuple[Tuple[re.Pattern, str], ...], Dict[str, str]]:
    """Load and cache phrase patterns and token mappings from JSON."""
    with _LEXICON_PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    phrases = data.get("phrases", {})
    # Longest phrases first so specific multi-word expressions win
    sorted_phrases = sorted(phrases.items(), key=lambda kv: len(kv[0]), reverse=True)
    compiled_phrases = tuple(
        (re.compile(rf"\b{re.escape(src)}\b", re.IGNORECASE), dst)
        for src, dst in sorted_phrases
    )
    tokens: Dict[str, str] = {k.lower(): v.lower() for k, v in data.get("tokens", {}).items()}
    return compiled_phrases, tokens


def _get_fuzzy_threshold() -> int:
    try:
        return int(getattr(settings, "NLP_FUZZY_THRESHOLD", 85))
    except Exception:
        return 85


@lru_cache(maxsize=2048)
def normalize_text(text: str, use_fuzzy: bool = True) -> str:
    """
    Normalize complaint text for NLP classification while leaving DB text intact.
    """
    if not text:
        return ""

    cleaned = str(text).lower()
    cleaned = _URL_RE.sub(" ", cleaned)
    cleaned = _EMAIL_RE.sub(" ", cleaned)
    cleaned = _PHONE_RE.sub(" ", cleaned)
    cleaned = _NON_ASCII_RE.sub(" ", cleaned)
    cleaned = _REPEAT_CHAR_RE.sub(r"\1\1", cleaned)
    cleaned = _PUNCT_RE.sub(" ", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()

    if not cleaned:
        return ""

    phrase_patterns, token_map = load_lexicon()
    for pattern, replacement in phrase_patterns:
        cleaned = pattern.sub(replacement, cleaned)

    threshold = _get_fuzzy_threshold()
    fuzzy_candidates = [k for k in token_map if len(k) >= 5] if use_fuzzy else []

    out_words = []
    for word in cleaned.split():
        if word in token_map:
            out_words.append(token_map[word])
            continue
        if use_fuzzy and len(word) >= 5:
            best_match = None
            best_score = 0.0
            for cand in fuzzy_candidates:
                if abs(len(cand) - len(word)) > 2:
                    continue
                score = _ratio(word, cand)
                if score >= threshold and score > best_score:
                    best_score = score
                    best_match = token_map[cand]
            if best_match is not None:
                out_words.append(best_match)
                continue
        out_words.append(word)

    return _MULTI_SPACE_RE.sub(" ", " ".join(out_words)).strip()
