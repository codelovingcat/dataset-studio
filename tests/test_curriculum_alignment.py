import io
import json
import unittest
import zipfile

from studio import curriculum_alignment as catalog, ingest, package, templates
from studio.db import sha


class CurriculumAlignmentTests(unittest.TestCase):
    def test_verified_candidates_do_not_invent_target_grade(self):
        raw = ("Soru: 400 TL olan bir çantaya yüzde 15 indirim uygulanıyor. Yeni fiyat kaç TL olur?\n"
               "Cevap: 340\nÇözüm: 400 - 60 = 340").encode()
        row = ingest.parse("TYT matematik.txt", raw, "question", {"program": "TYT"})[0]
        self.assertEqual(row["data"]["grade"], "")
        matches = catalog.alignment(row["data"])
        self.assertEqual([(m["grade"], m["outcome_code"]) for m in matches], [("6", "MAT.6.1.7")])
        self.assertEqual(matches[0]["status"], "candidate")
        self.assertEqual(row["data"]["outcome_code"], "")
        explicit = ingest.parse("6. sınıf matematik.txt", raw, "question", {"grade": "9"})[0]
        self.assertEqual(explicit["data"]["grade"], "9")
        self.assertEqual(catalog.alignment(explicit["data"])[0]["grade"], "6")
        inferred = ingest.parse("6. sınıf matematik.txt", raw, "question", {})[0]
        self.assertEqual(inferred["data"]["grade"], "6")
        self.assertIn("grade", inferred["inferred_fields"])
        self.assertEqual(catalog.grade_from_heading("5. sınıf ve 6. sınıf"), "")
        self.assertEqual(catalog.alignment({"subject": "Matematik", "topic": "Yüzde problemleri",
                         "question_text": "Yüzde sembolü hangisidir?"}), [])

    def test_grade_heading_does_not_become_question(self):
        raw = ("5. Sınıf Matematik\n"
               "1. Kenarları 5 ve 8 olan dikdörtgenin çevresi kaçtır?\n"
               "Cevap: 26\nÇözüm: 2 × 13\n"
               "2. Dikdörtgenin alanı nedir?\n"
               "Cevap: 40\nÇözüm: 5 × 8").encode()
        rows = ingest.parse("test.txt", raw, "question", {})
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["data"]["grade"] for r in rows], ["5", "5"])
        self.assertTrue(all("grade" in r["inferred_fields"] for r in rows))
        self.assertEqual(catalog.alignment(rows[0]["data"])[0]["outcome_code"], "MAT.5.4.4")

    def test_canonical_export_pins_candidate_without_changing_training_prompt(self):
        data = templates.example("question")
        data.update(question_text="400 TL çantaya %15 indirim yapılırsa fiyat nedir?",
                    topic="Yüzde problemleri", grade="9", program="TYT",
                    correct_answer="340", solution="400 - 60 = 340")
        data.pop("split", None)
        row = dict(data=data, id="row-1", state="approved", split="train",
                   errors=[], warnings=[], rights=True, reviewer="reviewer",
                   editors=["author"], method="Metin", source_sha="source", location="Test")
        blob, _ = package.build({"id": "set-1", "kind": "question", "revision": 1}, [row], 1)
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            canonical = json.loads(archive.read("canonical/train.jsonl"))
            self.assertEqual(canonical["grade"], "9")
            self.assertEqual(canonical["curriculum_alignment"][0]["grade"], "6")
            self.assertEqual(canonical["outcome_code"], "")
            self.assertEqual(json.loads(archive.read("sft/train.jsonl"))["prompt"], data["question_text"])
        from training_input import verify
        self.assertEqual(verify(blob, sha(blob))["records"], 1)


if __name__ == "__main__":
    unittest.main()
