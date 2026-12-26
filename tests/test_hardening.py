import csv
import io
import json
import subprocess
import sys
import tracemalloc
import unittest
import zipfile
from unittest.mock import Mock, patch

from studio import api, ingest, package, quality
from studio.db import sha
from test_validator import sample
from validator import validate


def archive(*parts, mode=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", mode) as out:
        for n, part in enumerate(parts):
            out.writestr(f"item{n}.xml", part)
    return buf.getvalue()


class OfficeTests(unittest.TestCase):
    def test_boundary_and_combined_budget(self):
        for mode in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            data = archive(b"a" * 90_000, b"b" * 10_000, mode=mode)
            with patch.object(ingest, "MAX_UNPACKED", 100_000):
                ingest.unpack_guard(data)
            with patch.object(ingest, "MAX_UNPACKED", 99_999), self.assertRaises(ValueError):
                ingest.unpack_guard(data)
            with patch.object(ingest, "MAX_MEMBERS", 1), self.assertRaises(ValueError):
                ingest.unpack_guard(data)

    def test_stream_budget_independent_of_directory_size(self):
        # Simulate an unreliable size returned by the reader, using a normal ZIP fixture.
        data = archive(b"a" * 9000, b"b" * 3_000_000)
        original = zipfile.ZipFile.infolist

        def misreported(z):
            files = original(z)
            files[-1].file_size = 10
            return files

        with (
            patch.object(zipfile.ZipFile, "infolist", misreported),
            patch.object(ingest, "MAX_UNPACKED", 10000),
        ):
            tracemalloc.start()
            try:
                with self.assertRaisesRegex(ValueError, "çok büyük"):
                    ingest.unpack_guard(data)
                self.assertLess(tracemalloc.get_traced_memory()[1], 1_000_000)
            finally:
                tracemalloc.stop()

    def test_integrity_before_office_reader(self):
        data = archive(b"sample", mode=zipfile.ZIP_STORED)
        for ext, reader in (("docx", "docx.Document"), ("xlsx", "openpyxl.load_workbook")):
            for invalid in (data[:-12], data.replace(b"sample", b"broken"), b""):
                with patch(reader) as parse, self.assertRaises(ValueError):
                    ingest.parse("a." + ext, invalid, "text", {})
                parse.assert_not_called()

    def test_incomplete_deflate_rejected_even_if_output_fits(self):
        data = archive(b"tiny")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = z.infolist()[0]
            info.compress_size -= 1
            with (
                patch.object(zipfile.ZipFile, "infolist", return_value=[info]),
                self.assertRaises(ValueError),
            ):
                ingest.unpack_guard(data)


class ParserTests(unittest.TestCase):
    def test_blank_cells_allow_aliases_defaults_and_raw_text(self):
        fields = {
            "subject": "  ",
            "ders": "Matematik",
            "topic": "\t",
            "question_text": "\r\n",
            "soru": "  2 +  3?",
        }
        row = ingest.record(fields, "question", {"topic": "Sayılar"}, "row", "")
        self.assertEqual(row["data"]["subject"], "Matematik")
        self.assertEqual(row["data"]["topic"], "Sayılar")
        self.assertEqual(row["data"]["question_text"], "  2 +  3?")
        fallback = ingest.record({"text": " "}, "text", {}, "line", "    code", "Metin")
        self.assertEqual(fallback["data"]["text"], "    code")

    def test_option_validation_checks_trimmed_copy_only(self):
        raw = "  A\n"
        fields = {"soru": "Seçiniz", "cevap": raw, "çözüm": "Örnek", "options": "B) bir C) iki"}
        defaults = {"subject": "Ders", "topic": "Konu", "source_ref": "demo"}
        row = ingest.record(fields, "question", defaults, "x", "")
        row["rights"] = True
        dataset = {"rows": [row], "kind": "question"}
        quality.inspect(dataset)
        self.assertIn("Cevap seçeneklerde bulunamadı", row["errors"])
        row["data"]["options"] = " "
        quality.inspect(dataset)
        self.assertIn("Şık harfi var, seçenekler eksik", row["errors"])
        row["data"]["options"] = "A) bir B) iki"
        quality.inspect(dataset)
        self.assertEqual(row["errors"], [])
        self.assertEqual(package.training(row, "question", "grpo")["answer"], raw)

    def test_large_whitespace_is_bounded(self):
        # Isolate the timing guard so a regex regression cannot hang the suite.
        code = """
from studio.ingest import MARK, QUESTION, sections
import re
s = 'Soru:' + (' \\t\\n' * 300_000) + 'Soru' + ' ' * 500_000 + 'x'
assert len(list(MARK.finditer(s))) == 1
assert len(list(re.finditer(QUESTION, s))) == 1
assert len(list(sections(s, 'question'))) == 1
assert len(list(sections('a' + ' ' * 1_000_000 + 'b', 'text'))) == 1
"""
        subprocess.run([sys.executable, "-c", code], timeout=5, check=True)

    def test_turkish_markers_indentation_and_line_boundaries(self):
        src = (
            "Ders: Matematik\r\nKonu: Üslü sayılar\r\n  Soru 1： 2³ kaçtır?\r\n"
            "A) 8 B) 6\r\nDoğru Cevap: A\r\nÇözüm:\r\n    x = 2 ** 3\r\n\tprint(x)\r\n"
            "Soru 2: 3²?\nCevap: 9\nÇözüm: 3 × 3"
        )
        a, b = ingest.parse("a.txt", src.encode(), "question", {})
        self.assertEqual(
            [
                a["data"][k]
                for k in ("subject", "topic", "question_text", "options", "correct_answer", "solution")
            ],
            [
                "Matematik",
                "Üslü sayılar",
                "2³ kaçtır?",
                "A) 8 B) 6",
                "A",
                "    x = 2 ** 3\r\n\tprint(x)",
            ],
        )
        self.assertEqual(b["data"]["correct_answer"], "9")
        self.assertIsNone(ingest.MARK.search("Cevap\n   : yanlış"))
        self.assertEqual(len(list(ingest.blocks("1. Bir?\n2. İki?", "question"))), 2)

    def test_content_is_not_a_fingerprint(self):
        code = "\r\nif x:\r\n\tprint('a  b')  \r\n\r\n    # 𝑥² − √π ≥ ½\u2028e\u0301\n"
        self.assertNotEqual(quality.canonical(code), code)
        self.assertEqual(quality.canonical(code), quality.canonical(" ".join(code.split())))
        buf = io.StringIO(newline="")
        writer = csv.writer(buf)
        writer.writerow(["prompt", "completion"])
        writer.writerow(["Örnek", code])
        for ext, content in (
            ("csv", buf.getvalue()),
            ("jsonl", json.dumps({"prompt": "Örnek", "completion": code}, ensure_ascii=False)),
            (
                "json",
                json.dumps(
                    {
                        "messages": [
                            {"role": "user", "content": "Örnek"},
                            {"role": "assistant", "content": code},
                        ]
                    }
                ),
            ),
        ):
            row = ingest.parse("x." + ext, content.encode(), "instruction", {})[0]
            self.assertEqual(row["data"]["completion"], code)
            self.assertEqual(package.training(row, "instruction", "sft")["completion"], code)
        accepted, errors = validate([sample(solution=code)], "question")
        self.assertFalse(errors)
        self.assertEqual(accepted[0]["solution"], code)
        with self.assertRaises(ValueError):
            ingest.clean("a\x00b")


class LockTests(unittest.TestCase):
    def row(self, text, **kwargs):
        raw = json.dumps(dict(text=text, **kwargs)).encode()
        row = ingest.parse(
            "x.json", raw, "text", {"subject": "Ders", "topic": "Konu", "source_ref": "demo"}
        )[0]
        row.update(rights=True, source_sha="test", state="approved", reviewer="other")
        return row

    def test_historical_keys_apply_to_variants_and_reimports(self):
        text = (
            "Bir tren aynı hızla saatte otuz kilometre ilerlerse iki saat sonunda kaç kilometre gider?"
        )
        old = self.row(text, family="tren", source_id="q1", split="test")
        d = {"kind": "text", "rows": [old], "locks": {}}
        quality.inspect(d)
        quality.bind_split(d["locks"], old["keys"], "test")
        old["state"] = "rejected"
        for other in (
            self.row("  " + text),
            self.row(text.replace("iki", "üç"), family="tren"),
            self.row("Yeni metin", source_id="q1"),
            self.row("Yeni metin", id=old["id"]),
        ):
            d["rows"] = [old, other]
            quality.inspect(d)
            self.assertEqual(other["split"], "test")
            other["split_hint"] = "validation"
            quality.inspect(d)
            self.assertFalse(other["split"])
            self.assertTrue(any("sızıntı" in e for e in other["errors"]))

    def test_legacy_cloud_recovery_and_conflict(self):
        r = self.row("İlk sürüm", split="train")
        d = {"id": "x", "kind": "text", "revision": 1, "rows": [r], "locks": {}}
        quality.inspect(d)
        blob, _ = package.build(d, [r], 1)
        cloud = Mock()
        cloud.rpc.side_effect = lambda u, op, **kw: (
            [{"dataset_id": "x", "digest": sha(blob), "id": "abc"}] if op == "releases" else {}
        )
        cloud.read.return_value = blob
        r["data"]["text"] = "Daha önce düzenlenmiş kayıt"
        r["split_hint"] = "validation"
        api.restore_history(None, cloud, "owner", d, 1)
        self.assertTrue(r["errors"])
        self.assertEqual(d["locks"]["row:" + r["id"]], "train")
        d["locks"]["row:" + r["id"]] = "test"
        with self.assertRaisesRegex(ValueError, "çelişiyor"):
            api.restore_history(None, cloud, "owner", d, 1)
        cloud.read.return_value = b"broken"
        with self.assertRaises(api.HTTPException):
            api.restore_history(None, cloud, "owner", d, 1)

    def test_canonical_lineage_survives_changed_source_and_draft_edit(self):
        a = self.row("Bir metin", source_id="a", split="train")
        b = self.row("Diğer metin", source_id="b", split="test")
        d = {"id": "x", "kind": "text", "revision": 1, "rows": [a, b], "locks": {}}
        quality.inspect(d)
        for r in d["rows"]:
            quality.bind_split(d["locks"], r["keys"], r["split"])
        blob, _ = package.build(d, d["rows"], 1)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            item = json.loads(z.read("canonical/test.jsonl"))
        item.update(text="Yeni sürüm", source_id="yeni-kod")
        imported = ingest.parse("canonical.jsonl", json.dumps(item).encode(), "text", {})[0]
        imported["rights"] = True
        imported["data"].update(source_id="", text="İkinci düzenleme")
        b["state"] = "rejected"
        d["rows"].append(imported)
        quality.inspect(d)
        self.assertEqual(imported["split"], "test")
        imported["data"]["source_id"] = "a"
        a["state"] = "rejected"
        quality.inspect(d)
        self.assertFalse(imported["split"])
        self.assertTrue(any("sızıntı" in e for e in imported["errors"]))
