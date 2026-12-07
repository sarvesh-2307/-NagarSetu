import csv
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .classifier import (
    TRAINING_DATA,
    _cached_predict_departments,
    get_classifier,
    predict_department,
    predict_departments,
)
from .normalizer import normalize_text
from .segmenter import segment_complaint


class NormalizerTests(SimpleTestCase):
    def test_hinglish_and_typo_normalization(self):
        text = "road me gaada h sath me light bhi band h 2 dino se to bhut sare accident horhe h"
        norm = normalize_text(text)
        self.assertIn("pothole on road", norm)
        self.assertIn("street light not working", norm)
        self.assertIn("very", norm)
        self.assertIn("ho rahe", norm)

    def test_repeated_chars_urls_emojis_stripped(self):
        norm = normalize_text("pleaseee help 💡 https://example.com 9876543210")
        self.assertNotIn("https", norm)
        self.assertNotIn("9876543210", norm)
        self.assertIn("pleasee", norm)

    def test_fuzzy_typo_correction(self):
        norm = normalize_text("big pathol on sadak")
        self.assertIn("pothole", norm)
        self.assertIn("road", norm)


class SegmenterTests(SimpleTestCase):
    def test_empty_and_whitespace(self):
        self.assertEqual(segment_complaint("").segments, [])
        self.assertEqual(segment_complaint("   \n\t  ").segments, [])
        self.assertEqual(segment_complaint(None).segments, [])

    def test_screenshot_6_hinglish_splits_on_sath_me(self):
        text = "road me gaada h sath me light bhi band h 2 dino se to bhut sare accident horhe h"
        res = segment_complaint(text)
        self.assertEqual(len(res.segments), 2)

    def test_numbered_and_bulleted_list(self):
        text = (
            "1. Street light is not working.\n"
            "2. Garbage is not collected.\n"
            "- Water pipeline is leaking."
        )
        res = segment_complaint(text)
        self.assertEqual(len(res.segments), 3)
        self.assertFalse(res.truncated_remainder)

    def test_connectors_and_single_sentence_two_issues(self):
        text = (
            "Street light not working near my house and also "
            "garbage is not collected for 3 days"
        )
        res = segment_complaint(text)
        self.assertEqual(len(res.segments), 2)

        single_sentence = "Street light is not working and garbage is not collected"
        res2 = segment_complaint(single_sentence)
        self.assertEqual(len(res2.segments), 2)

    def test_filler_and_duplicate_deduplication(self):
        text = (
            "Sir, please help. Street light is not working. "
            "Street light is not working! Thank you."
        )
        res = segment_complaint(text)
        self.assertEqual(len(res.segments), 1)
        self.assertIn("Street light is not working", res.segments[0])

    @override_settings(NLP_MAX_INPUT_LENGTH=80, NLP_MAX_SEGMENTS=2)
    def test_extremely_long_text_and_segment_cap(self):
        long_text = (
            "Street light is not working. "
            "Garbage is not collected. "
            "Water pipeline is leaking. "
            "There is a big pothole on the road."
        )
        res = segment_complaint(long_text)
        self.assertTrue(res.truncated_remainder)
        self.assertLessEqual(len(res.segments), 2)


class ClassifierTests(SimpleTestCase):
    def setUp(self):
        _cached_predict_departments.cache_clear()

    def test_singleton_classifier(self):
        self.assertIs(get_classifier(), get_classifier())

    def test_screenshot_6_hinglish_classified(self):
        text = "road me gaada h sath me light bhi band h 2 dino se to bhut sare accident horhe h"
        res = predict_departments(text)
        self.assertFalse(res["needs_review"])
        codes = {d["department_code"] for d in res["departments"]}
        self.assertEqual(codes, {"ROAD", "ELEC"})

    def test_screenshot_5_english_classified(self):
        text = "street light is not working since 2 days and one pathole on road due to this multiple accident can occur"
        res = predict_departments(text)
        self.assertFalse(res["needs_review"])
        codes = {d["department_code"] for d in res["departments"]}
        self.assertEqual(codes, {"ELEC", "ROAD"})

    def test_multi_issue_csv_suite(self):
        csv_path = Path(__file__).resolve().parent / "data" / "multi_issue_test.csv"
        with csv_path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        for row in rows:
            res = predict_departments(row["text"])
            got = {d["department_code"] for d in res["departments"]}
            expected = set(row["expected_departments"].split("|"))
            self.assertEqual(got, expected, f"Failed on: {row['text']}")

    def test_two_complaints_same_department(self):
        text = "Street light is not working. Also transformer is making noise."
        res = predict_departments(text)
        self.assertFalse(res["needs_review"])
        codes = [d["department_code"] for d in res["departments"]]
        self.assertEqual(codes, ["ELEC"])

    def test_vague_and_empty_text_goes_to_manual_review(self):
        for bad in ["Please look into this matter as soon as possible", "   ", ""]:
            res = predict_departments(bad)
            self.assertTrue(res["needs_review"])
            self.assertEqual(res["departments"], [])

    def test_partial_manual_review_flags_only_bad_segment(self):
        text = "Street light is not working. Also xyzzy plugh blarg."
        res = predict_departments(text)
        self.assertFalse(res["needs_review"])
        codes = [d["department_code"] for d in res["departments"]]
        self.assertEqual(codes, ["ELEC"])
        self.assertEqual(len(res["review_segments"]), 1)

    @override_settings(NLP_MAX_INPUT_LENGTH=60)
    def test_extremely_long_text_safe_handling(self):
        text = "Street light is not working. " + ("garbage is not collected. " * 20)
        res = predict_departments(text)
        self.assertFalse(res["needs_review"])
        self.assertTrue(res.get("truncated"))
        self.assertTrue(len(res["review_segments"]) >= 1)

    def test_duplicate_sentence_text(self):
        text = "Drain is blocked. Drain is blocked. Drain is blocked."
        res = predict_departments(text)
        self.assertFalse(res["needs_review"])
        codes = [d["department_code"] for d in res["departments"]]
        self.assertEqual(codes, ["DRAIN"])

    def test_fallback_on_segmentation_error(self):
        with patch("nlp_engine.classifier.segment_complaint", side_effect=RuntimeError("boom")):
            res = predict_departments("Street light is not working")
            self.assertFalse(res["needs_review"])
            self.assertEqual(res["departments"][0]["department_code"], "ELEC")

    def test_single_complaint_regression_against_training_samples(self):
        for text, expected_dept in TRAINING_DATA:
            res = predict_departments(text)
            self.assertFalse(res["needs_review"], f"Unexpected review for: {text}")
            codes = [d["department_code"] for d in res["departments"]]
            self.assertIn(expected_dept, codes, f"Mismatch for: {text}")
            legacy = predict_department(text)
            self.assertIsNotNone(legacy)
