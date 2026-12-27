import copy
import unittest

from studio import custom_schema, ingest, package


class CustomSchemaTests(unittest.TestCase):
    def test_presets_compile_and_use_existing_training_formats(self):
        for preset in custom_schema.presets():
            definition, records = preset["definition"], preset["records"]
            result = custom_schema.compile_records(definition, records)
            self.assertEqual(result["status"], "draft")
            self.assertEqual(len(result["schema_sha256"]), 64)
            self.assertEqual(result["schema_sha256"],
                             custom_schema.compile_records(definition, records)["schema_sha256"])
            row = ingest.record(result["rows"][0], result["kind"], {}, "Test", "")
            self.assertEqual(row["state"], "pending")
            self.assertNotIn("rights", row)
            mode = package.FORMATS[result["kind"]][0]
            output = package.training(row, result["kind"], mode)
            self.assertIn("prompt", output)
            if mode == "sft":
                self.assertIn("completion", output)
            if mode == "dpo":
                self.assertIn("chosen", output)
                self.assertIn("rejected", output)

    def test_schema_validation(self):
        example = custom_schema.presets()[0]
        definition, records = example["definition"], example["records"]
        bad = copy.deepcopy(definition)
        bad["mapping"]["completion"] = "does_not_exist"
        with self.assertRaises(ValueError):
            custom_schema.compile_records(bad, records)
        bad = copy.deepcopy(definition)
        bad["fields"].append(copy.deepcopy(bad["fields"][0]))
        with self.assertRaises(ValueError):
            custom_schema.compile_records(bad, records)
        bad = copy.deepcopy(definition)
        bad["fields"].append(dict(key="unused", label="Unused", type="text", required=False))
        with self.assertRaises(ValueError):
            custom_schema.compile_records(bad, records)
        bad = copy.deepcopy(records)
        bad[0]["strategy"] = "unknown"
        with self.assertRaises(ValueError):
            custom_schema.compile_records(definition, bad)
        bad = copy.deepcopy(records)
        bad[0]["context"] = "mail@example.org"
        with self.assertRaises(ValueError):
            custom_schema.compile_records(definition, bad)
        bad = copy.deepcopy(records)
        bad[0]["approved"] = True
        with self.assertRaises(ValueError):
            custom_schema.compile_records(definition, bad)
        new = copy.deepcopy(definition)
        new["version"] += 1
        self.assertNotEqual(custom_schema.compile_records(new, records)["schema_sha256"],
                            custom_schema.compile_records(definition, records)["schema_sha256"])

    def test_typed_literals(self):
        self.assertEqual(custom_schema.literal(False, dict(type="boolean", label="A", required=True)), "false")
        self.assertEqual(custom_schema.literal(0, dict(type="number", label="A", required=True)), "0")
        with self.assertRaises(ValueError):
            custom_schema.literal("false", dict(type="boolean", label="A", required=True))
        with self.assertRaises(ValueError):
            custom_schema.literal(float("inf"), dict(type="number", label="A", required=True))


if __name__ == "__main__":
    unittest.main()
