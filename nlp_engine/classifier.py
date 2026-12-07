from functools import lru_cache
import logging
from pathlib import Path
import re
import threading
import time
from typing import Dict, List, Optional, Tuple

from django.conf import settings
import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

try:
    from rapidfuzz import fuzz

    def _fuzz_ratio(a: str, b: str) -> float:
        return fuzz.ratio(a, b)
except ImportError:  # pragma: no cover - fallback if rapidfuzz is unavailable
    from difflib import SequenceMatcher

    def _fuzz_ratio(a: str, b: str) -> float:
        return SequenceMatcher(None, a, b).ratio() * 100.0

from .normalizer import normalize_text
from .segmenter import segment_complaint

logger = logging.getLogger(__name__)


# ==========================================
# PRE-COMPILED REGEX PATTERNS (MODULE LEVEL)
# ==========================================

_NON_ALNUM_RE = re.compile(r"[^a-zA-Z0-9\s]")
_MULTI_SPACE_RE = re.compile(r"\s+")


# ==========================================
# 1. TRAINING DATA
# ==========================================

TRAINING_DATA = [

    # Electrical Department
    ("Street light is not working", "ELEC"),
    ("Electric pole has sparks", "ELEC"),
    ("Power supply is not available", "ELEC"),
    ("Bijli ki light kharab hai", "ELEC"),
    ("Street light band hai", "ELEC"),
    ("Electric wire is hanging dangerously", "ELEC"),
    ("Transformer is making noise", "ELEC"),
    ("Bijli ka khamba toot gaya hai", "ELEC"),
    ("There is no electricity in my area", "ELEC"),
    ("Electricity pole se current aa raha hai", "ELEC"),

    # Sanitation Department
    ("Garbage is not collected", "SANI"),
    ("Dustbin is overflowing", "SANI"),
    ("Road is full of garbage", "SANI"),
    ("Kachra nahi uthaya ja raha hai", "SANI"),
    ("Safai nahi ho rahi hai", "SANI"),
    ("Garbage is lying on the street", "SANI"),
    ("Dirty surroundings near my house", "SANI"),
    ("Dustbin is completely full", "SANI"),
    ("There is garbage everywhere", "SANI"),
    ("Nagar nigam ki safai gaadi nahi aayi", "SANI"),

    # Water Department
    ("Water supply is not coming", "WATER"),
    ("There is no water in our area", "WATER"),
    ("Water pipeline is leaking", "WATER"),
    ("Pani nahi aa raha hai", "WATER"),
    ("Ganda pani supply ho raha hai", "WATER"),
    ("Water pressure is very low", "WATER"),
    ("Water tap is broken", "WATER"),
    ("Drinking water problem in my area", "WATER"),
    ("Pipeline se pani leak ho raha hai", "WATER"),
    ("Nalkoop is not working", "WATER"),

    # Road Maintenance Department
    ("There is a big pothole on the road", "ROAD"),
    ("Road is damaged", "ROAD"),
    ("Road repair is required", "ROAD"),
    ("Sadak par bahut bade gaddhe hain", "ROAD"),
    ("Road construction is incomplete", "ROAD"),
    ("Footpath is broken", "ROAD"),
    ("Road surface is damaged", "ROAD"),
    ("Accidents are happening due to potholes", "ROAD"),
    ("Sadak toot gayi hai", "ROAD"),
    ("Road needs maintenance", "ROAD"),

    # Drainage Department
    ("Drain is blocked", "DRAIN"),
    ("Sewage water is overflowing", "DRAIN"),
    ("Drainage system is damaged", "DRAIN"),
    ("Nali jam ho gayi hai", "DRAIN"),
    ("Gutter ka pani road par aa raha hai", "DRAIN"),
    ("Drain water is not flowing", "DRAIN"),
    ("Sewer line is blocked", "DRAIN"),
    ("Nali ka pani ghar mein aa raha hai", "DRAIN"),
    ("Manhole is overflowing", "DRAIN"),
    ("Bad smell from drainage", "DRAIN"),

    # Garden Department
    ("Park is not maintained", "GARDEN"),
    ("Trees need trimming", "GARDEN"),
    ("Grass in the park is overgrown", "GARDEN"),
    ("Park mein safai nahi hai", "GARDEN"),
    ("Garden plants are damaged", "GARDEN"),
    ("Tree branches are dangerous", "GARDEN"),
    ("Park swing is broken", "GARDEN"),
    ("Public garden needs maintenance", "GARDEN"),
    ("Ped paudhon ki dekhbhal nahi ho rahi", "GARDEN"),
    ("Park mein ghaas bahut badh gayi hai", "GARDEN"),

    # Public Health Department
    ("Mosquitoes are spreading diseases", "HEALTH"),
    ("There is a dengue problem in our area", "HEALTH"),
    ("Public health inspection is required", "HEALTH"),
    ("Machhar bahut ho gaye hain", "HEALTH"),
    ("Stray animals are creating problems", "HEALTH"),
    ("Dead animal is lying on the road", "HEALTH"),
    ("Fogging is required in our area", "HEALTH"),
    ("Mosquito fogging has not been done", "HEALTH"),
    ("Public health problem in our locality", "HEALTH"),
    ("Dead dog is lying near my house", "HEALTH"),
]


# ==========================================
# 2. TEXT CLEANING (CACHED)
# ==========================================

@lru_cache(maxsize=2048)
def clean_text(text: str) -> str:
    """Normalize text to lowercase alphanumeric tokens with single spaces."""
    if text is None:
        return ""
    cleaned = _NON_ALNUM_RE.sub(" ", str(text).lower())
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)
    return cleaned.strip()


# ==========================================
# 3. KEYWORD RULES
# ==========================================

KEYWORD_RULES = {

    "ELEC": [
        "street light",
        "streetlight",
        "lamp",
        "electric pole",
        "electricity pole",
        "electric wire",
        "power supply",
        "electricity",
        "transformer",
        "bijli",
        "light band",
        "khamba",
        "current",
    ],

    "SANI": [
        "garbage",
        "dustbin",
        "kachra",
        "safai",
        "waste collection",
        "cleanliness",
        "cleaning vehicle",
    ],

    "WATER": [
        "water supply",
        "water leakage",
        "water pipeline",
        "drinking water",
        "pani",
        "nal",
        "nalkoop",
        "tap water",
    ],

    "ROAD": [
        "pothole",
        "pathole",
        "speed breaker",
        "road damage",
        "road repair",
        "broken road",
        "footpath",
        "sadak",
        "gaddha",
    ],

    "DRAIN": [
        "drain",
        "drainage",
        "sewage",
        "sewer",
        "gutter",
        "nali",
        "manhole",
    ],

    "GARDEN": [
        "park",
        "garden",
        "tree trimming",
        "grass",
        "plants",
        "paudhe",
        "ped",
    ],

    "HEALTH": [
        "mosquito",
        "dengue",
        "fogging",
        "stray animal",
        "dead animal",
        "machhar",
        "health inspection",
    ],

}


# ==========================================
# 4. THREAD-SAFE LAZY SINGLETON ENGINE
# ==========================================

class _ClassifierEngine:
    """Thread-safe singleton holding the trained ML pipeline and keyword index."""

    MODEL_PATH = Path(__file__).resolve().parent / "model.joblib"

    def __init__(self) -> None:
        if self.MODEL_PATH.exists():
            self.pipeline = joblib.load(self.MODEL_PATH)
        else:
            x_train = [clean_text(item[0]) for item in TRAINING_DATA]
            y_train = [item[1] for item in TRAINING_DATA]

            self.pipeline = Pipeline([
                (
                    "tfidf",
                    TfidfVectorizer(
                        ngram_range=(1, 2),
                        sublinear_tf=True,
                    ),
                ),
                (
                    "model",
                    LogisticRegression(
                        max_iter=1000,
                        class_weight="balanced",
                        random_state=42,
                    ),
                ),
            ])
            self.pipeline.fit(x_train, y_train)

        # Pre-clean keywords once so requests never repeat clean_text(keyword)
        self.prepared_keywords: Dict[str, List[Tuple[str, str, int, int]]] = {}
        for dept_code, keywords in KEYWORD_RULES.items():
            entries = []
            for kw in keywords:
                cleaned_kw = clean_text(kw)
                kw_words = cleaned_kw.split()
                kw_nospace_len = len(cleaned_kw.replace(" ", ""))
                entries.append((kw, cleaned_kw, len(kw_words), kw_nospace_len))
            self.prepared_keywords[dept_code] = entries


_engine_lock = threading.Lock()
_engine_instance: Optional[_ClassifierEngine] = None


def get_classifier() -> _ClassifierEngine:
    """Return the singleton classifier engine, initializing it once on first use."""
    global _engine_instance
    if _engine_instance is None:
        with _engine_lock:
            if _engine_instance is None:
                _engine_instance = _ClassifierEngine()
    return _engine_instance


# Backward-compatible module attribute
classifier = get_classifier().pipeline


# ==========================================
# 5. FUZZY KEYWORD MATCHING
# ==========================================

def _fuzzy_match_prepared(
    words: List[str],
    padded_text: str,
    cleaned_keyword: str,
    keyword_length: int,
    nospace_len: int,
) -> bool:
    # Fast exact token-sequence check before sliding windows
    if f" {cleaned_keyword} " in padded_text:
        return True

    # Short keywords require exact token match to avoid false positives
    if nospace_len < 5:
        return False

    threshold = 85 if nospace_len >= 8 else 80
    min_window = max(1, keyword_length - 1)
    max_window = keyword_length + 1
    num_words = len(words)

    for window_size in range(min_window, max_window + 1):
        if window_size > num_words:
            continue
        for i in range(num_words - window_size + 1):
            candidate = " ".join(words[i:i + window_size])
            if _fuzz_ratio(candidate, cleaned_keyword) >= threshold:
                return True

    return False


def fuzzy_keyword_match(text: str, keyword: str) -> bool:
    """Check whether keyword matches text exactly or fuzzily."""
    if not text or not keyword:
        return False
    words = text.split()
    padded_text = f" {text} "
    kw_words = keyword.split()
    return _fuzzy_match_prepared(
        words=words,
        padded_text=padded_text,
        cleaned_keyword=keyword,
        keyword_length=len(kw_words),
        nospace_len=len(keyword.replace(" ", "")),
    )


def _match_keywords_for_text(
    cleaned_text: str,
    engine: _ClassifierEngine,
) -> List[Dict]:
    """Return all keyword-matched departments for a single cleaned text."""
    words = cleaned_text.split()
    if not words:
        return []
    padded_text = f" {cleaned_text} "
    matched: List[Dict] = []

    for dept_code, entries in engine.prepared_keywords.items():
        hits = [
            raw_kw
            for raw_kw, cleaned_kw, kw_len, nospace_len in entries
            if _fuzzy_match_prepared(words, padded_text, cleaned_kw, kw_len, nospace_len)
        ]
        if hits:
            matched.append({
                "department_code": dept_code,
                "confidence": 0.95,
                "matched_keywords": hits,
            })
    return matched


# ==========================================
# 6. LEGACY FALLBACK (WHOLE-TEXT)
# ==========================================

def _get_confidence_threshold() -> float:
    try:
        return float(getattr(settings, "NLP_CONFIDENCE_THRESHOLD", 0.40))
    except Exception:
        return 0.40


def _legacy_predict_departments(complaint_text: str, threshold: float) -> Dict:
    """Original whole-text classification used as a safe fallback."""
    cleaned_text = clean_text(complaint_text)
    if not cleaned_text:
        return {
            "departments": [],
            "needs_review": True,
            "review_segments": [],
            "segment_results": [],
        }

    engine = get_classifier()
    detected = _match_keywords_for_text(cleaned_text, engine)
    if detected:
        return {
            "departments": detected,
            "needs_review": False,
            "review_segments": [],
            "segment_results": [],
        }

    probabilities = engine.pipeline.predict_proba([cleaned_text])[0]
    best_index = int(probabilities.argmax())
    confidence = float(probabilities[best_index])
    department_code = engine.pipeline.classes_[best_index]

    if confidence < threshold:
        return {
            "departments": [],
            "needs_review": True,
            "review_segments": [complaint_text],
            "segment_results": [],
        }

    return {
        "departments": [
            {
                "department_code": department_code,
                "confidence": round(confidence, 4),
                "matched_keywords": [],
            }
        ],
        "needs_review": False,
        "review_segments": [],
        "segment_results": [],
    }


# ==========================================
# 7. SEGMENTED & BATCHED CLASSIFICATION
# ==========================================

@lru_cache(maxsize=1024)
def _cached_predict_departments(complaint_text: str, threshold: float) -> Dict:
    """
    Segment complaint text, match keywords, batch-predict unmatched segments,
    and aggregate into per-department assignments plus per-segment review flags.
    """
    start_time = time.perf_counter()
    engine = get_classifier()

    seg_result = segment_complaint(complaint_text)
    segments = seg_result.segments

    if not segments:
        return {
            "departments": [],
            "needs_review": True,
            "review_segments": [],
            "segment_results": [],
            "truncated": seg_result.truncated_remainder,
        }

    # Step 1: Clean all segments for a single batched ML prediction
    segment_records: List[Dict] = []
    valid_indices: List[int] = []
    valid_cleaned: List[str] = []

    for idx, seg in enumerate(segments):
        cleaned_seg = normalize_text(seg)
        if not cleaned_seg:
            segment_records.append({
                "segment": seg,
                "department_code": None,
                "confidence": 0.0,
                "matched_keywords": [],
                "needs_review": True,
            })
            continue

        segment_records.append({
            "segment": seg,
            "cleaned": cleaned_seg,
            "kw_hits": None,
            "needs_review": False,
        })
        valid_indices.append(idx)
        valid_cleaned.append(cleaned_seg)

    # Step 2: Batch-predict all valid segments in ONE predict_proba call
    if valid_cleaned:
        probs_matrix = engine.pipeline.predict_proba(valid_cleaned)
        classes = engine.pipeline.classes_

        for batch_pos, seg_idx in enumerate(valid_indices):
            probs = probs_matrix[batch_pos]
            best_idx = int(probs.argmax())
            conf = float(probs[best_idx])
            dept_code = str(classes[best_idx])
            rec = segment_records[seg_idx]

            if conf >= threshold:
                rec["department_code"] = dept_code
                rec["confidence"] = round(conf, 4)
                rec["matched_keywords"] = []
                rec["needs_review"] = False
            else:
                # Light keyword hint boost only for low-confidence ML cases
                kw_hits = _match_keywords_for_text(rec["cleaned"], engine)
                if kw_hits:
                    for hit in kw_hits:
                        hit["confidence"] = max(round(conf, 4), 0.85)
                    rec["kw_hits"] = kw_hits
                    rec["needs_review"] = False
                else:
                    rec["department_code"] = None
                    rec["confidence"] = round(conf, 4)
                    rec["matched_keywords"] = []
                    rec["needs_review"] = True

    # Step 3: Aggregate per-segment results by department
    aggregated: Dict[str, Dict] = {}
    review_segments: List[str] = []
    flat_segment_log: List[Dict] = []

    for rec in segment_records:
        seg_text = rec["segment"]
        if rec.get("needs_review"):
            review_segments.append(seg_text)
            flat_segment_log.append({
                "department_code": None,
                "confidence": rec.get("confidence", 0.0),
                "needs_review": True,
            })
            continue

        kw_hits = rec.get("kw_hits")
        if kw_hits:
            entries = kw_hits
        else:
            entries = [{
                "department_code": rec["department_code"],
                "confidence": rec["confidence"],
                "matched_keywords": rec.get("matched_keywords", []),
            }]

        for entry in entries:
            code = entry["department_code"]
            conf = entry["confidence"]
            kws = entry.get("matched_keywords", [])
            flat_segment_log.append({
                "department_code": code,
                "confidence": conf,
                "needs_review": False,
            })

            if code not in aggregated:
                aggregated[code] = {
                    "department_code": code,
                    "confidence": conf,
                    "matched_keywords": list(kws),
                    "segments": [seg_text],
                }
            else:
                existing = aggregated[code]
                if conf > existing["confidence"]:
                    existing["confidence"] = conf
                for kw in kws:
                    if kw not in existing["matched_keywords"]:
                        existing["matched_keywords"].append(kw)
                if seg_text not in existing["segments"]:
                    existing["segments"].append(seg_text)

    if seg_result.truncated_remainder:
        review_segments.append(
            "Additional complaint content exceeded input/segment limits and requires manual review."
        )

    departments = list(aggregated.values())
    needs_review = len(departments) == 0

    elapsed_ms = (time.perf_counter() - start_time) * 1000.0
    logger.info(
        "Classified complaint: segments=%d, departments=%s, review_segments=%d, elapsed_ms=%.2f",
        len(segments),
        [(d["department_code"], d["confidence"]) for d in departments],
        len(review_segments),
        elapsed_ms,
    )

    return {
        "departments": departments,
        "needs_review": needs_review,
        "review_segments": review_segments,
        "segment_results": flat_segment_log,
        "truncated": seg_result.truncated_remainder,
    }


def predict_departments(complaint_text: str) -> Dict:
    """
    Classify a single or multi-issue complaint into one or more departments.

    Falls back to whole-text classification if segmentation fails.
    """
    threshold = _get_confidence_threshold()
    try:
        text_key = "" if complaint_text is None else str(complaint_text)
        return _cached_predict_departments(text_key, threshold)
    except Exception:
        logger.exception("Segmented classification failed; falling back to legacy whole-text mode.")
        return _legacy_predict_departments(complaint_text, threshold)


# ==========================================
# 8. OLD SINGLE-DEPARTMENT FUNCTION
# ==========================================

def predict_department(complaint_text: str) -> Dict:
    """Legacy single-department wrapper kept for backward compatibility."""
    result = predict_departments(complaint_text)
    departments = result["departments"]

    if result["needs_review"] or not departments:
        return {
            "department_code": None,
            "confidence": 0.0,
            "needs_review": True,
        }

    if len(departments) == 1:
        return {
            "department_code": departments[0]["department_code"],
            "confidence": departments[0]["confidence"],
            "needs_review": False,
        }

    return {
        "department_code": None,
        "confidence": 0.0,
        "needs_review": True,
    }
