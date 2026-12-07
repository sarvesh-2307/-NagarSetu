"""
Lightweight, thread-safe complaint text segmenter.

Splits multi-issue citizen complaints into individual, deduplicated complaint
segments while handling edge cases (lists, connectors, Hinglish, URLs,
phone numbers, emojis, filler phrases, and length/segment caps).
"""

from dataclasses import dataclass, field
import re
from typing import List, Optional

from django.conf import settings


# ==========================================
# PRE-COMPILED REGEX PATTERNS (MODULE LEVEL)
# ==========================================

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)?\d{6,10}\b")

# Strip non-ASCII emojis/symbols while keeping standard ASCII punctuation
_NON_ASCII_RE = re.compile(r"[^\x20-\x7E\n\r\t]")

# Bullet / numbered list prefixes at start of line or after punctuation
_LIST_MARKER_RE = re.compile(r"(?:^|[\n\r]+)\s*(?:\d{1,2}[.)]\s*|[-*•]+\s*)")
_INLINE_NUMBERED_RE = re.compile(r"\s+(?=\d{1,2}[.)]\s+[A-Za-z])")

# Sentence and clause boundaries
_SENTENCE_SPLIT_RE = re.compile(r"[.!?\n\r;]+")

# Explicit multi-issue connectors (English + Hinglish)
_CONNECTOR_SPLIT_RE = re.compile(
    r"(?:,?\s*\b(?:and\s+also|also|another\s+(?:issue|problem|complaint)|"
    r"secondly|thirdly|fourthly|besides|moreover|furthermore|additionally|"
    r"apart\s+from\s+(?:this|that)|on\s+top\s+of\s+that|"
    r"sath\s+me(?:in)?|saath\s+me(?:in)?|iske\s+alawa|is\s+ke\s+alawa|tatha)\b\s*[,:-]?)",
    re.IGNORECASE,
)

# Clause-level "and" / "aur" that introduces a distinct complaint subject
_CLAUSE_AND_RE = re.compile(
    r",?\s+\b(?:and|aur)\b\s+(?=(?:there\s+(?:is|are)|my|our|the|a|an|no|"
    r"one|two|some|many|several|big|huge|broken|damaged|blocked|"
    r"overflowing|leaking|dirty|open|hanging|"
    r"water|street\s*light|streetlight|lamp\w*|electric\w*|power|"
    r"garbage|dustbin|road|pothole\w*|pathole\w*|speed\s+breaker\w*|"
    r"footpath|drain\w*|sew\w*|gutter|manhole|park|garden|"
    r"tree\w*|grass|mosquito\w*|dengue|stray|dead|bijli|batti|kachra|kooda|safai|"
    r"paani|pani|sadak|gaddh\w*|gaad\w*|khadd\w*|naali|nali|machhar|machar)\b)",
    re.IGNORECASE,
)

_WHITESPACE_RE = re.compile(r"\s+")
_ALNUM_WORD_RE = re.compile(r"[a-zA-Z0-9]+")

# Purely polite / filler phrases that are not standalone complaints
_FILLER_PHRASES = frozenset({
    "please help",
    "help me",
    "thank you",
    "thanks",
    "thank you so much",
    "thanks in advance",
    "please resolve",
    "please fix",
    "please look into this",
    "kindly look into this",
    "kindly help",
    "urgent",
    "very urgent",
    "sir",
    "madam",
    "dear sir",
    "hello",
    "hi",
})

_FILLER_PREFIX_RE = re.compile(
    r"^(?:sir|madam|dear\s+sir|hello|hi|please|kindly)\s*[,:-]*\s*",
    re.IGNORECASE,
)

_CONTEXT_ONLY_PREFIX_RE = re.compile(
    r"^(?:near|in|at|around|opposite|behind|beside|outside)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SegmentationResult:
    """Immutable result of segmenting a complaint text."""

    segments: List[str] = field(default_factory=list)
    truncated_remainder: bool = False
    original_length: int = 0


def _get_setting(name: str, default: int) -> int:
    try:
        return int(getattr(settings, name, default))
    except Exception:
        return default


def sanitize_text(text: str) -> str:
    """Remove URLs, emails, phone numbers, and emojis while keeping structure."""
    if not text:
        return ""
    cleaned = _URL_RE.sub(" ", str(text))
    cleaned = _EMAIL_RE.sub(" ", cleaned)
    cleaned = _PHONE_RE.sub(" ", cleaned)
    cleaned = _NON_ASCII_RE.sub(" ", cleaned)
    return cleaned


def _normalize_key(segment: str) -> str:
    return " ".join(_ALNUM_WORD_RE.findall(segment.lower()))


def _is_filler(segment: str, min_words: int) -> bool:
    norm = _normalize_key(segment)
    if not norm:
        return True
    if norm in _FILLER_PHRASES:
        return True
    words = norm.split()
    if len(words) < min_words:
        return True
    return False


def segment_complaint(
    text: Optional[str],
    max_input_length: Optional[int] = None,
    max_segments: Optional[int] = None,
    min_words: Optional[int] = None,
) -> SegmentationResult:
    """
    Split a complaint string into clean, standalone complaint segments.

    Returns a SegmentationResult containing the ordered, deduplicated list of
    segments and a flag indicating whether input/segments were truncated.
    """
    if not text or not isinstance(text, str):
        return SegmentationResult(segments=[], truncated_remainder=False, original_length=0)

    max_len = max_input_length if max_input_length is not None else _get_setting("NLP_MAX_INPUT_LENGTH", 5000)
    max_segs = max_segments if max_segments is not None else _get_setting("NLP_MAX_SEGMENTS", 20)
    min_w = min_words if min_words is not None else _get_setting("NLP_MIN_SEGMENT_WORDS", 2)

    original_length = len(text)
    truncated = False

    working = text.strip()
    if not working:
        return SegmentationResult(segments=[], truncated_remainder=False, original_length=original_length)

    if len(working) > max_len:
        # Cut at last whitespace before max_len to avoid chopping words in half
        cut = working[:max_len]
        last_space = cut.rfind(" ")
        working = cut[:last_space] if last_space > max_len // 2 else cut
        truncated = True

    working = sanitize_text(working)

    # Normalize list markers into newline boundaries so they split cleanly
    working = _LIST_MARKER_RE.sub("\n", working)
    working = _INLINE_NUMBERED_RE.sub("\n", working)

    # Stage 1: sentence & newline boundaries
    raw_chunks = _SENTENCE_SPLIT_RE.split(working)

    # Stage 2 & 3: split each chunk on connectors and clause-level "and"
    split_chunks: List[str] = []
    for chunk in raw_chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        for sub in _CONNECTOR_SPLIT_RE.split(chunk):
            sub = sub.strip(" ,:-")
            if not sub:
                continue
            for clause in _CLAUSE_AND_RE.split(sub):
                clause = clause.strip(" ,:-")
                if clause:
                    split_chunks.append(clause)

    # Post-process: strip polite prefixes, merge short/context fragments, drop fillers
    merged_segments: List[str] = []
    for raw_seg in split_chunks:
        seg = _WHITESPACE_RE.sub(" ", raw_seg).strip()
        seg_no_prefix = _FILLER_PREFIX_RE.sub("", seg).strip()
        if seg_no_prefix:
            seg = seg_no_prefix

        if not _normalize_key(seg):
            continue

        if _normalize_key(seg) in _FILLER_PHRASES:
            continue

        word_count = len(_ALNUM_WORD_RE.findall(seg))
        if word_count < min_w or _CONTEXT_ONLY_PREFIX_RE.match(seg) and word_count <= 4:
            if merged_segments:
                merged_segments[-1] = f"{merged_segments[-1]} {seg}"
            elif not _is_filler(seg, 1):
                merged_segments.append(seg)
            continue

        merged_segments.append(seg)

    # Deduplicate while preserving order
    deduped: List[str] = []
    seen = set()
    for seg in merged_segments:
        key = _normalize_key(seg)
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(seg)

    if len(deduped) > max_segs:
        deduped = deduped[:max_segs]
        truncated = True

    return SegmentationResult(
        segments=deduped,
        truncated_remainder=truncated,
        original_length=original_length,
    )
