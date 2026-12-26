import csv
import io
import json
import unittest

from studio import ingest, quality, templates


class PreparationTemplatesTests(unittest.TestCase):
    def test_examples_match_import_schema_and_quality_checks(self):
        for kind in ingest.KINDS:
            with self.subTest(kind=kind):
                columns = templates.columns(kind)
                raw, ext, _ = templates.download(kind)
                self.assertEqual(ext, "csv")
                self.assertEqual(list(csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";")), [list(columns)])
                for fmt in ("csv-example", "jsonl"):
                    raw, ext, _ = templates.download(kind, fmt)
                    rows = ingest.parse("sample." + ext, raw, kind, {})
                    self.assertEqual(len(rows), 1)
                    row = rows[0]
                    self.assertEqual(row["data"], {k: v for k, v in templates.example(kind).items() if k != "split"})
                    row.update(rights=True, state="pending")
                    quality.inspect({"kind": kind, "rows": rows, "locks": {}})
                    self.assertEqual(row["errors"], [])
                    self.assertEqual(row["state"], "pending")
                jsonl, _, _ = templates.download(kind, "jsonl")
                self.assertEqual(list(json.loads(jsonl)), list(columns))

    def test_prompts_share_schema_version_and_required_rules(self):
        self.assertEqual(set(templates.RULES), set(ingest.KINDS))
        for kind in ingest.KINDS:
            with self.subTest(kind=kind):
                prompt = templates.prompt(kind)
                self.assertIn(templates.VERSION, prompt)
                self.assertIn(", ".join(templates.columns(kind)), prompt)
                self.assertIn(", ".join(("subject", "topic", "language", "source_ref", *quality.REQUIRED[kind])), prompt)
                self.assertIn("split alanını boş bırak", prompt)
                self.assertIn("uydurma", prompt)
                self.assertIn("sentetiktir", prompt)
                self.assertIn(templates.RULES[kind], prompt)

    def test_invalid_format(self):
        with self.assertRaises(ValueError):
            templates.download("question", "html")


if __name__ == "__main__":
    unittest.main()
