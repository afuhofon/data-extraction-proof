import sys, unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from data_extractor import extract_one, run

TODAY = date(2026, 12, 25)

class TestExtract(unittest.TestCase):
    def test_full_message(self):
        r = extract_one({"id": "a", "message": "Hello, I am Marie Ndi. I need a hotel room tomorrow for 2 people. My number is +237 652 000 001."}, TODAY)
        self.assertEqual((r["name"], r["service"], r["date"], r["quantity"]), ("Marie Ndi", "hotel room", "2026-12-26", 2))
        self.assertFalse(r["needs_human_review"])

    def test_missing_never_invented(self):
        r = extract_one({"id": "b", "message": "Hi, I need a website for my shop, how much?"}, TODAY)
        self.assertIsNone(r["name"]); self.assertIsNone(r["phone"]); self.assertIsNone(r["date"])
        self.assertTrue(r["needs_human_review"])
        self.assertIn("contact", r["missing_fields"])

    def test_email_and_iso_date(self):
        r = extract_one({"id": "c", "message": "My name is John Smith. Clinic appointment on 2026-12-28. john@example.com"}, TODAY)
        self.assertEqual(r["date"], "2026-12-28"); self.assertEqual(r["email"], "john@example.com")

    def test_dmy_date(self):
        r = extract_one({"id": "d", "message": "I am Peter Jones. Table for 4 on 26/12/2026. peter@example.com"}, TODAY)
        self.assertEqual(r["date"], "2026-12-26"); self.assertEqual(r["quantity"], 4)

    def test_invalid_date_flagged(self):
        r = extract_one({"id": "e", "message": "I am Ana Ray. Hotel room on 31/02/2026. ana@example.com"}, TODAY)
        self.assertIsNone(r["date"]); self.assertTrue(r["needs_human_review"])

    def test_duplicate_skipped(self):
        msgs = [{"id": "1", "message": "I am Marie Ndi. Hotel room tomorrow for 2. +237 652 000 001"},
                {"id": "2", "message": "I am Marie Ndi. Hotel room tomorrow for 2. +237 652 000 001"}]
        kept, dupes, report, log = run(msgs, today=TODAY)
        self.assertEqual((len(kept), len(dupes)), (1, 1))
        self.assertEqual(dupes[0]["duplicate_of"], "1")

    def test_accuracy_report(self):
        msgs = [{"id": "1", "message": "I am Marie Ndi. Hotel room tomorrow for 2 people. +237 652 000 001"}]
        exp = [{"id": "1", "name": "Marie Ndi", "service": "hotel room", "date": "2026-12-26", "quantity": 2}]
        _, _, report, _ = run(msgs, exp, TODAY)
        self.assertEqual(report["accuracy_vs_expected"]["accuracy"], 1.0)

    def test_confidence_drops_with_missing(self):
        full = extract_one({"id": "a", "message": "I am Marie Ndi. Hotel room tomorrow for 2. +237 652 000 001"}, TODAY)
        thin = extract_one({"id": "b", "message": "I need a website"}, TODAY)
        self.assertGreater(full["confidence"], thin["confidence"])

if __name__ == "__main__":
    unittest.main()
