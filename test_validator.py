import hashlib
import tempfile
import unittest
from pathlib import Path
from validator import validate, export

def sample(**changes):
    return dict(id="Q1", subject="Math", topic="Arithmetic", source_ref="original/example",
                rights_status="VERIFIED", review_status="APPROVED", prepared_by="author",
                reviewed_by="reviewer", split="train", question_text="2 + 2?",
                correct_answer="4", solution="Add two and two.", **{}) | changes

class ValidatorTests(unittest.TestCase):
    def test_valid(self):
        accepted, errors = validate([sample()], "question")
        self.assertEqual(len(accepted), 1)
        self.assertEqual(errors, [])

    def test_unapproved(self):
        self.assertTrue(validate([sample(review_status="PENDING")], "question")[1])

    def test_self_review(self):
        self.assertTrue(validate([sample(reviewed_by="author")], "question")[1])

    def test_leakage(self):
        _, errors = validate([sample(), sample(id="Q2", split="test")], "question")
        self.assertIn("Exact content leakage across splits", errors[0]["issues"])

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "release"
            manifest = export([sample()], "question", path)
            actual = hashlib.sha256((path / "train.jsonl").read_bytes()).hexdigest()
            self.assertEqual(actual, manifest["files"]["train.jsonl"]["sha256"])

if __name__ == "__main__":
    unittest.main()
