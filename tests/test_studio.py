import io
import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from kaggle_publish import main as kaggle_main
from kaggle_publish import verify
from studio import assistance, ingest, package, quality
from studio.api import create_app


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, STUDIO_SETUP_CODE="", STUDIO_ORIGIN="", STUDIO_AI_URL="")
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.app = create_app(tmp.name)
        self.owner = self.client()
        self.join(self.owner, "Owner")

    def client(self):
        return TestClient(self.app, headers={"X-Studio": "1"})

    def join(self, client, name, code=""):
        result = client.post(
            "/api/auth/join",
            json={"name": name, "login": name, "password": "ForTestOnly123", "invite": code},
        )
        self.assertEqual(result.status_code, 200, result.text)

    def member(self, role):
        client = self.client()
        code = self.owner.post("/api/invite/" + role).json()["code"]
        self.join(client, role, code)
        return client

    def test_preparation_template_endpoints(self):
        for kind in ingest.KINDS:
            path = "/api/template/" + kind
            self.assertEqual(self.client().get(path).status_code, 401)
            self.assertEqual(self.client().get(path + "/prompt").status_code, 401)
            prompt = self.owner.get(path + "/prompt")
            self.assertEqual(prompt.status_code, 200)
            self.assertIn(kind, prompt.json()["prompt"])
            self.assertTrue(prompt.json()["version"])
            for fmt in ("csv", "csv-example", "jsonl", "xlsx", "xlsx-example"):
                response = self.owner.get(path, params={"format": fmt})
                self.assertEqual(response.status_code, 200)
                self.assertIn("attachment;", response.headers["content-disposition"])
            self.assertEqual(self.owner.get(path, params={"format": "html"}).status_code, 400)
        self.assertEqual(self.owner.get("/api/template/invalid/prompt").status_code, 400)
        engineer = self.member("engineer")
        self.assertEqual(engineer.get("/api/template/text/prompt").status_code, 403)

    def test_excel_templates_and_draft_export(self):
        from openpyxl import load_workbook
        from studio import templates

        for kind in ingest.KINDS:
            for fmt in ("xlsx", "xlsx-example"):
                response = self.owner.get("/api/template/" + kind, params={"format": fmt})
                book = load_workbook(io.BytesIO(response.content), read_only=True)
                self.assertEqual(tuple(next(book.active.values)), templates.columns(kind))
                book.close()
                if fmt == "xlsx-example":
                    rows = ingest.parse("example.xlsx", response.content, kind, {})
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]["data"]["source_id"], "example-" + kind)
        source = json.dumps({"question_text": "=1+2", "solution": "Türkçe\nçözüm",
                             "correct_answer": "3", "source_id": "000123"}).encode()
        created = self.owner.post("/api/datasets", data={"subject": "Matematik", "topic": "Toplama"},
                                  files={"file": ("q.jsonl", source)})
        self.assertTrue(created.is_success, created.text)
        path = "/api/datasets/" + created.json()["id"] + "/sheet?format=xlsx"
        response = self.owner.get(path)
        self.assertTrue(response.is_success, response.text)
        self.assertIn("DRAFT", response.headers["content-disposition"])
        book = load_workbook(io.BytesIO(response.content), data_only=False)
        cells = dict(zip([c.value for c in book.active[1]], book.active[2]))
        self.assertEqual(cells["question_text"].value, "=1+2")
        self.assertEqual(cells["question_text"].data_type, "s")
        self.assertEqual(cells["source_id"].value, "000123")
        self.assertEqual(cells["solution"].value, "Türkçe\nçözüm")
        self.assertEqual(cells["review_state"].value, "pending")
        book.close()
        self.assertEqual(self.member("engineer").get(path).status_code, 403)

        # XML-incompatible source values remain unchanged in the dataset.
        data = [{"data": {"question_text": "bad\u000btext"}, "state": "pending"}]
        result = package.review_xlsx(data, "question")
        book = load_workbook(io.BytesIO(result), read_only=True)
        headers, values = list(book.active.values)
        self.assertEqual(values[headers.index("question_text")], r"bad\u000Btext")
        self.assertIn("question_text", values[headers.index("xlsx_export_note")])
        self.assertEqual(data[0]["data"]["question_text"], "bad\u000btext")
        book.close()

    def test_approved_excel_preserves_canonical_control_characters(self):
        from openpyxl import load_workbook
        from studio import templates
        from studio.db import sha

        original = "Türkçe\u000bçözüm"
        data = templates.example("question")
        data.update(question_text="=1+2", solution=original, source_id="000123")
        data.pop("split", None)
        row = dict(data=data, id="row-1", state="approved", split="train",
                   errors=[], warnings=[], rights=True, reviewer="reviewer",
                   editors=["author"], method="text", source_sha="source", location="Test")
        blob, manifest = package.build({"id": "set-1", "kind": "question", "revision": 1}, [row], 1)
        excel = package.release_xlsx(blob, sha(blob))
        book = load_workbook(io.BytesIO(excel), data_only=False)
        headers = [c.value for c in book.active[1]]
        cells = dict(zip(headers, book.active[2]))
        self.assertEqual(cells["solution"].value, r"Türkçe\u000Bçözüm")
        self.assertEqual(cells["question_text"].value, "=1+2")
        self.assertEqual(cells["question_text"].data_type, "s")
        self.assertEqual(cells["source_id"].value, "000123")
        self.assertEqual(cells["review_state"].value, "approved")
        self.assertIn("solution", cells["xlsx_export_note"].value)
        book.close()
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            canonical = json.loads(archive.read("canonical/train.jsonl"))
            self.assertEqual(canonical["solution"], original)
        self.assertEqual(row["data"]["solution"], original)
        self.assertEqual(manifest["records"], 1)

    def test_raw_workflow_counts_permissions_archive_and_self_check(self):
        reviewer = self.member("reviewer")
        contributor = self.member("contributor")
        raw = ("TYT Matematik\nÇözümlü çalışma kâğıdı\nKaynak: Sentetik\n"
               "Soru 1. Kenarları 8 ve 5 olan dikdörtgenin çevresi kaçtır?\n"
               "A) 26 B) 20\nCevap: A) 26\nÇözüm: 2 × (8 + 5) = 26\n"
               "Soru 2. Bir ifade hakkında ne söylenebilir?\nCevap: A\nÇözüm: Örnek.").encode()
        created = self.owner.post("/api/datasets", data={"subject": "Matematik", "topic": "Karma",
            "source_type": "synthetic", "program": "TYT"}, files={"file": ("ham.txt", raw)})
        self.assertTrue(created.is_success, created.text)
        path = "/api/datasets/" + created.json()["id"]
        d = self.owner.get(path).json()
        self.assertEqual(d["summary"]["total"], 2)
        self.assertEqual(d["summary"]["issues"], 2)
        self.assertEqual(d["summary"]["pending"], 0)
        first, second = d["rows"]
        self.assertEqual(first["data"]["topic"], "Geometri · Dikdörtgen")
        self.assertEqual(first["data"]["program"], "TYT")
        self.assertEqual(first["data"]["source_ref"], "ham.txt")
        self.assertEqual(first["inferred_fields"], ["topic"])
        self.assertFalse(second["data"]["topic"])
        self.assertEqual(self.owner.post(path + "/infer-topics", json={"revision": 1}).json(),
                         {"changed": 0, "missing": 1})
        body = dict(revision=1, source_id=d["sources"][0]["id"], source_type="synthetic", confirm=True)
        self.assertEqual(reviewer.post(path + "/source-rights", json=body).status_code, 403)
        self.assertEqual(self.owner.post(path + "/source-rights", json=dict(body, confirm=False)).status_code, 400)
        self.assertEqual(self.owner.post(path + "/source-rights", json=body).json()["changed"], 2)
        summary = self.owner.get(path).json()["summary"]
        self.assertEqual((summary["issues"], summary["pending"], summary["approved"]), (1, 1, 0))
        self.assertEqual(self.owner.get("/api/datasets").json()[0]["summary"]["pending"], 1)
        review = dict(revision=2, decision="approved", ids=[first["id"]], checked=True)
        self.assertEqual(self.owner.post(path + "/review", json=review).status_code, 403)
        self.assertTrue(self.owner.post(path + "/self-check/" + first["id"],
                                      json={"revision": 2, "confirm": True}).is_success)
        d = self.owner.get(path).json()
        self.assertTrue(d["rows"][0]["self_checked"])
        self.assertEqual(d["summary"]["approved"], 0)
        self.assertEqual(self.owner.post(path + "/release", json={"revision": 3}).status_code, 422)
        archive = {"revision": 3, "confirm": True}
        self.assertEqual(contributor.post(path + "/archive", json=archive).status_code, 403)
        self.assertTrue(self.owner.post(path + "/archive", json=archive).is_success)
        self.assertEqual(self.owner.get(path).status_code, 404)
        self.assertEqual(self.owner.get("/api/datasets").json(), [])
        self.assertEqual(self.owner.get("/api/datasets?archived=true").json()[0]["id"], created.json()["id"])
        self.assertEqual(reviewer.get("/api/datasets?archived=true").status_code, 403)
        self.assertTrue(self.owner.post(path + "/restore", json={"revision": 4, "confirm": True}).is_success)
        self.assertTrue(self.owner.get(path).is_success)
        self.assertTrue(reviewer.post(path + "/review", json=dict(review, revision=5)).is_success)
        self.assertEqual(self.owner.post(path + "/archive", json={"revision": 6, "confirm": True}).status_code, 409)
        duplicate = self.owner.post("/api/datasets", data={"did": created.json()["id"], "revision": 6},
                                    files={"file": ("renamed.txt", raw)})
        self.assertEqual(duplicate.status_code, 409)
        self.assertTrue(self.owner.post("/api/datasets", data={"title": "Yeni test"},
                                       files={"file": ("renamed.txt", raw)}).is_success)

    def test_repeat_demo_and_upload_preserve_edits_and_ignore_archives(self):
        def demo():
            return self.owner.post("/api/datasets", data={"demo": True}).json()

        item = demo()
        path = "/api/datasets/" + item["id"]
        record = self.owner.get(path).json()["rows"][0]
        changed = dict(record["data"], topic="Başka konu")
        self.assertTrue(self.owner.post(path + "/edit/" + record["id"],
            json=dict(revision=1, data=changed, rights=True)).is_success)
        before = self.owner.get("/api/audit").json()
        again = demo()
        self.assertTrue(again["reused"])
        self.assertEqual(again["id"], item["id"])
        self.assertEqual(self.owner.get(path).json()["rows"][0]["data"], changed)
        self.assertEqual(self.owner.get("/api/audit").json(), before)
        self.assertEqual(len(self.owner.get("/api/datasets").json()), 1)
        self.assertTrue(self.owner.post(path + "/archive", json=dict(revision=2, confirm=True)).is_success)
        self.assertNotEqual(demo()["id"], item["id"])

        def upload(filename, key=None):
            files = {"file": (filename, "question_id;soru\n1;İki kere iki?".encode())}
            if key:
                files["answer_key"] = ("key.csv", f"question_id;cevap\n1;{key}".encode())
            return self.owner.post("/api/datasets", files=files).json()
        first = upload("a.csv")
        self.assertEqual(first["id"], upload("renamed.csv")["id"])
        with_key = upload("a.csv", "4")
        self.assertNotEqual(with_key["id"], first["id"])
        self.assertEqual(with_key["id"], upload("b.csv", "4")["id"])
        self.assertNotEqual(with_key["id"], upload("b.csv", "dört")["id"])

    def test_owner_approval_is_explicit_audited_and_reset_by_edit(self):
        raw = {"soru": "Bir üçgenin kaç kenarı vardır?", "cevap": "3",
               "çözüm": "Üç kenarı vardır.", "owner_approved_by": "forged"}
        created = self.owner.post("/api/datasets", data={"rights": True},
                                  files={"file": ("sample.json", json.dumps(raw).encode())})
        path = "/api/datasets/" + created.json()["id"]
        row = self.owner.get(path).json()["rows"][0]
        self.assertNotIn("owner_approved_by", row)
        action = dict(revision=1, ids=[row["id"]], decision="approved", owner_approval=True)
        self.assertEqual(self.owner.post(path + "/review", json=action).status_code, 400)
        action["checked"] = True
        self.assertEqual(self.member("contributor").post(path + "/review", json=action).status_code, 403)
        self.assertTrue(self.owner.post(path + "/review", json=action).is_success)
        self.assertIn("Yönetici kendi kaydını", self.owner.get("/api/audit").text)
        approved = self.owner.get(path).json()["rows"][0]
        self.assertEqual(approved["reviewer"], approved["owner_approved_by"])
        self.assertEqual(self.owner.get("/api/datasets").json()[0]["summary"]["owner_approvals"], 1)
        del approved["owner_approved_by"]
        with self.assertRaises(ValueError):
            package.build({"kind": "question"}, [approved], 1)
        release = self.owner.post(path + "/release", json={"revision": 2})
        self.assertEqual(release.status_code, 200, release.text)
        blob = self.owner.get("/api/releases/" + release.json()["id"] + "/zip").content
        manifest = verify(blob, self.owner.get("/api/releases").json()[0]["digest"])
        self.assertEqual((manifest["gate"], manifest["owner_approvals"]), ("owner_review", 1))
        self.assertTrue(self.owner.post(path + "/edit/" + row["id"], json=dict(
            revision=2, data=dict(row["data"], topic="Geometri"), rights=True)).is_success)
        edited = self.owner.get(path).json()["rows"][0]
        self.assertNotIn("owner_approved_by", edited)
        self.assertEqual(self.owner.get("/api/datasets").json()[0]["summary"]["owner_approvals"], 0)
        self.assertEqual(edited["state"], "pending")
        self.assertEqual(self.owner.post(path + "/release", json={"revision": 3}).status_code, 422)

    def test_promoted_author_cannot_claim_owner_approval(self):
        author = self.member("contributor")
        created = author.post("/api/datasets", data={"demo": True}).json()
        path = "/api/datasets/" + created["id"]
        row = author.get(path).json()["rows"][0]
        uid = row["editors"][0]
        response = self.owner.post("/api/team/" + uid + "/role/reviewer", json={})
        self.assertTrue(response.is_success, response.text)
        self.assertTrue(author.post("/api/auth/login", json=dict(
            login="contributor", password="ForTestOnly123")).is_success)
        action = dict(revision=1, decision="approved", ids=[row["id"]], checked=True, owner_approval=True)
        self.assertEqual(author.post(path + "/review", json=action).status_code, 403)
        self.assertEqual(self.owner.post(path + "/review", json=action).status_code, 200)
        self.assertNotIn("owner_approved_by", self.owner.get(path).json()["rows"][0])

    def test_legacy_summary_uses_existing_counters(self):
        created = self.owner.post("/api/datasets", data={"demo": True}).json()
        with sqlite3.connect(Path(self.root) / "studio.sqlite3") as db:
            legacy = dict(created["summary"])
            legacy["pending"] = legacy.pop("pending_total")
            db.execute("UPDATE datasets SET summary=? WHERE id=?", (json.dumps(legacy), created["id"]))
        with patch("studio.api.get_dataset", side_effect=AssertionError("Must not load old payload")):
            response = self.owner.get("/api/datasets")
        self.assertTrue(response.is_success, response.text)
        self.assertEqual(response.json()[0]["summary"]["pending"], 4)
        self.assertEqual(response.json()[0]["summary"]["pending_total"], 6)

    def test_sessions_and_roles(self):
        self.assertEqual(self.client().get("/api/datasets").status_code, 401)
        self.assertEqual(TestClient(self.app).post("/api/logout").status_code, 403)
        self.assertEqual(
            self.owner.post("/api/logout", headers={"Origin": "https://other.invalid"}).status_code, 403
        )
        code = self.owner.post("/api/invite/reviewer").json()["code"]
        reviewer = self.client()
        self.join(reviewer, "editor", code)
        self.assertEqual(
            self.client()
            .post(
                "/api/auth/join",
                json=dict(name="Other", login="Other", password="ForTestOnly123", invite=code),
            )
            .status_code,
            403,
        )
        self.assertEqual(reviewer.post("/api/datasets", data={"demo": True}).status_code, 403)
        self.assertEqual(reviewer.post("/api/invite/engineer").status_code, 403)
        mid = reviewer.get("/api/session").json()["user"]["id"]
        self.owner.post("/api/team/" + mid + "/toggle")
        self.assertEqual(reviewer.get("/api/datasets").status_code, 401)
        other = TestClient(create_app(self.root))
        self.assertFalse(other.get("/api/session").json()["initial"])

    def test_file_import_answers_and_conflicts(self):
        questions = "question_id;soru;year\nq1;2 + 3?;2023\nq2;4 + 2?;2024"
        answers = "question_id;cevap;çözüm\nq2;6;4+2=6\nq1;5;2+3=5"
        data = dict(subject="Matematik", topic="Toplama", rights="true")

        def upload(a):
            return self.owner.post(
                "/api/datasets",
                data=data,
                files=dict(file=("q.csv", questions.encode()), answer_key=("k.csv", a.encode())),
            )

        self.assertEqual(upload(answers.replace("q2", "q1")).status_code, 422)
        self.assertEqual(self.owner.get("/api/datasets").json(), [])
        created = upload(answers)
        self.assertEqual(created.status_code, 200, created.text)
        path = "/api/datasets/" + created.json()["id"]
        detail = self.owner.get(path).json()
        self.assertEqual(len(detail["sources"]), 2)
        self.assertEqual(detail["summary"]["issues"], 0)
        self.assertEqual(detail["rows"][0]["data"]["correct_answer"], "5")
        self.assertEqual(detail["rows"][1]["data"]["exam_year"], "2024")
        self.assertEqual(
            self.owner.post(
                "/api/datasets",
                files={"file": ("q.csv", questions.encode())},
                data=dict(did=detail["id"], revision=1),
            ).status_code,
            409,
        )
        self.assertIn("2 + 3?", self.owner.get(path + "/sheet").text)

    def test_independent_approval_zip_and_immutability(self):
        reviewer, engineer = self.member("reviewer"), self.member("engineer")
        result = self.owner.post("/api/datasets", data={"demo": True}).json()
        self.assertEqual(result["summary"]["issues"], 2)
        path = "/api/datasets/" + result["id"]
        d = self.owner.get(path).json()
        self.assertEqual(engineer.get(path).status_code, 403)
        self.assertEqual(engineer.get("/api/source/" + d["sources"][0]["id"]).status_code, 403)
        keys = [r["id"] for r in d["rows"]]
        decision = dict(ids=keys[:4], checked=True, revision=1, decision="approved")
        self.assertEqual(self.owner.post(path + "/review", json=decision).status_code, 403)
        self.assertEqual(self.owner.post(path + "/release", json={"revision": 1}).status_code, 422)
        self.assertEqual(reviewer.post(path + "/review", json=dict(decision, ids=keys)).status_code, 400)
        self.assertEqual(
            reviewer.post(path + "/review", json=dict(decision, checked=False)).status_code, 400
        )
        self.assertTrue(reviewer.post(path + "/review", json=decision).is_success)
        self.assertEqual(reviewer.post(path + "/review", json=decision).status_code, 409)
        reject = dict(revision=2, ids=keys[4:], decision="rejected")
        self.assertEqual(reviewer.post(path + "/review", json=reject).status_code, 400)
        self.assertTrue(
            reviewer.post(path + "/review", json=dict(reject, note="Eksik veya hatalı")).is_success
        )
        parquet = self.owner.get("/api/session").json()["parquet"]
        params = dict(revision=3, parquet=parquet)
        release = self.owner.post(path + "/release", json=params)
        self.assertEqual(release.status_code, 200, release.text)
        self.assertEqual(self.owner.post(path + "/release", json=params).status_code, 409)
        rid = release.json()["id"]
        url = "/api/releases/" + rid
        self.assertEqual(reviewer.get(url + "/zip").status_code, 403)
        archive = engineer.get(url + "/zip").content
        digest = engineer.get("/api/releases").json()[0]["digest"]
        m = verify(archive, digest)
        excel = engineer.get(url + "/xlsx")
        self.assertTrue(excel.is_success, excel.text)
        self.assertEqual(reviewer.get(url + "/xlsx").status_code, 403)
        from openpyxl import load_workbook
        book = load_workbook(io.BytesIO(excel.content), read_only=True)
        data = list(book.active.values)
        self.assertEqual(len(data), 5)
        self.assertTrue(all(row[data[0].index("review_state")] == "approved" for row in data[1:]))
        self.assertEqual(set(row[data[0].index("split")] for row in data[1:]), {
            split for split, n in m["counts"].items() if n
        })
        book.close()
        self.assertEqual(m["records"], 4)
        self.assertEqual(m["formats"], ["sft", "grpo"])
        self.assertEqual(any(p.endswith(".parquet") for p in m["files"]), parquet)
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            for split in ("train", "validation", "test"):
                for line in z.read(f"sft/{split}.jsonl").splitlines():
                    self.assertEqual(set(json.loads(line)), {"prompt", "completion"})
                    self.assertNotIn("18 + 9?", line.decode())
        with self.assertRaises(ValueError):
            verify(archive + b"bad", digest)
        with (
            patch("kaggle_publish.subprocess.run") as run,
            patch("kaggle_publish.shutil.which", return_value="kaggle"),
        ):
            f = Path(self.root) / "test.zip"
            f.write_bytes(archive)
            args = [str(f), "--sha256", digest]
            kaggle_main(args)
            run.assert_not_called()
            kaggle_main(
                args + ["--dataset", "demo/lesson-v1", "--license", "other", "--publish-private"]
            )
            run.assert_called_once()
            self.assertNotIn("--public", run.call_args.args[0])
        self.assertTrue(
            engineer.post(
                url + "/experiment", json=dict(model="demo", strategy="SFT", platform="Kaggle")
            ).is_success
        )
        self.assertEqual(engineer.get("/api/experiments").json()[0]["release_id"], rid)
        # Editing an approved record always re-opens it and cannot change an old export.
        edit = dict(revision=3, rights=True, data=d["rows"][0]["data"], split="test")
        self.assertTrue(self.owner.post(path + "/edit/" + keys[0], json=edit).is_success)
        edited = self.owner.get(path).json()["rows"][0]
        self.assertEqual(edited["state"], "pending")
        self.assertTrue(any("sızıntı" in error for error in edited["errors"]))
        self.assertEqual(engineer.get(url + "/zip").content, archive)
        self.assertTrue(self.owner.get("/api/audit").json())

    def test_published_row_stays_locked_across_edits_and_legacy_upgrade(self):
        reviewer = self.member("reviewer")
        src = b"soru,cevap,cozum,split\nBir?,A1,Bir,test\nIki?,A2,Iki,train\n"
        created = self.owner.post(
            "/api/datasets",
            data={"subject": "Ders", "topic": "Konu", "rights": True},
            files={"file": ("q.csv", src)},
        )
        path = "/api/datasets/" + created.json()["id"]
        first, second = self.owner.get(path).json()["rows"]

        def approve(rev, *ids):
            return reviewer.post(
                path + "/review",
                json={"ids": ids, "revision": rev, "decision": "approved", "checked": True},
            )

        def release(rev):
            return self.owner.post(path + "/release", json={"revision": rev})

        def edit(rev, text, split):
            payload = {
                "revision": rev,
                "data": dict(first["data"], question_text=text),
                "rights": True,
                "split": split,
            }
            result = self.owner.post(path + "/edit/" + first["id"], json=payload)
            self.assertTrue(result.is_success, result.text)
            return self.owner.get(path).json()["rows"][0]

        self.assertTrue(approve(1, first["id"], second["id"]).is_success)
        v1 = release(2).json()["id"]
        url = "/api/releases/" + v1 + "/zip"
        original = self.owner.get(url).content
        # Recreate a pre-upgrade payload without rewriting its immutable release.
        with sqlite3.connect(Path(self.root) / "studio.sqlite3") as db:
            old = json.loads(db.execute("SELECT payload FROM datasets").fetchone()[0])
            old.pop("lock_version")
            old["locks"] = {k: v for k, v in old["locks"].items() if not k.startswith("row:")}
            db.execute("UPDATE datasets SET payload=?", (json.dumps(old),))
        self.assertTrue(edit(2, "Yeni soru?", "train")["errors"])
        self.assertFalse(approve(3, first["id"]).is_success)
        self.assertEqual(release(3).status_code, 422)
        self.assertEqual(edit(3, "Başka metin?", "")["split"], "test")
        self.assertTrue(approve(4, first["id"]).is_success)
        v2 = release(5)
        self.assertTrue(v2.is_success, v2.text)
        self.assertEqual(self.owner.get(url).content, original)
        self.assertTrue(edit(5, "Üçüncü metin?", "validation")["errors"])
        self.assertEqual(release(6).status_code, 422)
        self.assertEqual(len(self.owner.get("/api/releases").json()), 2)

    def test_multiline_import_edit_ai_storage_and_jsonl(self):
        reviewer = self.member("reviewer")
        code = "\nif x:\r\n    print('a  b')  \r\n\t# 𝑥² − π\r\n"
        source = json.dumps({"question_text": code, "correct_answer": "a  b"})
        created = self.owner.post(
            "/api/datasets",
            data={"subject": "Kod", "topic": "Python", "rights": True},
            files={"file": ("x.jsonl", source.encode())},
        )
        path = "/api/datasets/" + created.json()["id"]
        row = self.owner.get(path).json()["rows"][0]
        self.assertEqual(row["data"]["question_text"], code)
        changed = "    # çıktı\n" + code
        edit = {"revision": 1, "rights": True, "data": dict(row["data"], question_text=changed)}
        self.assertTrue(self.owner.post(path + "/edit/" + row["id"], json=edit).is_success)
        with patch.dict(os.environ, STUDIO_AI_URL="http://localhost:1234/v1", STUDIO_AI_MODEL="mock"):
            ai = TestClient(
                create_app(self.root), headers={"X-Studio": "1"}, cookies=self.owner.cookies
            )
            with patch("studio.assistance.httpx.Client") as http:
                post = http.return_value.__enter__.return_value.post
                response = {"choices": [{"message": {"content": json.dumps({"solution": code})}}]}
                post.return_value.json.return_value = response
                suggested = ai.post(path + "/suggest/" + row["id"], json={"revision": 2}).json()[
                    "values"
                ]
            self.assertEqual(suggested["solution"], code)
            filled = ai.post(path + "/fill", json={"revision": 2, "changes": {row["id"]: suggested}})
            self.assertTrue(filled.is_success, filled.text)
        stored = self.owner.get(path).json()["rows"][0]["data"]
        self.assertEqual(stored["question_text"], changed)
        self.assertEqual(stored["solution"], code)
        reviewed = reviewer.post(
            path + "/review",
            json={"ids": [row["id"]], "revision": 3, "decision": "approved", "checked": True},
        )
        self.assertTrue(reviewed.is_success, reviewed.text)
        rid = self.owner.post(path + "/release", json={"revision": 4}).json()["id"]
        with zipfile.ZipFile(
            io.BytesIO(self.owner.get("/api/releases/" + rid + "/zip").content)
        ) as archive:
            self.assertEqual(json.loads(archive.read("canonical/train.jsonl"))["solution"], code)
            sft = json.loads(archive.read("sft/train.jsonl"))
            self.assertEqual(sft, {"prompt": changed, "completion": code + "\nSonuç: a  b"})

    def test_scan_needs_original_confirmation(self):
        from subprocess import CompletedProcess

        from PIL import Image

        f = io.BytesIO()
        Image.new("RGB", (72, 36), "white").save(f, format="PNG")
        with (
            patch.dict(os.environ, TESSERACT_CMD="tesseract"),
            patch("studio.ingest.subprocess.run", return_value=CompletedProcess([], 0, b"Sample", b"")),
        ):
            response = self.owner.post(
                "/api/datasets",
                data=dict(kind="text", rights=True, subject="Test", topic="OCR"),
                files={"file": ("sample.png", f.getvalue())},
            )
        path = "/api/datasets/" + response.json()["id"]
        reviewer = self.member("reviewer")
        item = reviewer.get(path).json()
        src = "/api/source/" + item["sources"][0]["id"] + "/preview/1"
        self.assertEqual(reviewer.get(src).headers["content-type"], "image/png")
        self.assertEqual(self.client().get(src).status_code, 401)
        req = dict(decision="approved", checked=True, ids=[item["rows"][0]["id"]], revision=1)
        self.assertEqual(reviewer.post(path + "/review", json=req).status_code, 400)
        self.assertTrue(
            reviewer.post(path + "/review", json=dict(req, original_checked=True)).is_success
        )

    def test_bulk_changes_only_fill_empty_draft_fields(self):
        with patch.dict(os.environ, STUDIO_AI_URL="http://localhost:1234/v1", STUDIO_AI_MODEL="example"):
            c = TestClient(create_app(self.root), headers={"X-Studio": "1"}, cookies=self.owner.cookies)
            path = "/api/datasets/" + c.post("/api/datasets", data=dict(demo=True)).json()["id"]
            rid = c.get(path).json()["rows"][-1]["id"]
            data = dict(solution="İkiye böl.", correct_answer="99")
            payload = dict(revision=1, changes={rid: data})
            self.assertEqual(c.post(path + "/fill", json=payload).status_code, 400)
            self.assertEqual(c.get(path).json()["rows"][-1]["data"]["solution"], "")
            data.clear()
            data["solution"] = "İki tarafı 3 ile bölün."
            self.assertTrue(c.post(path + "/fill", json=payload).is_success)
            row = c.get(path).json()["rows"][-1]
            self.assertEqual(row["state"], "pending")
            self.assertEqual(row["ai"]["model"], "example")
            self.assertEqual(row["data"]["correct_answer"], "7")
            self.assertEqual(row["errors"], [])

    def test_untrusted_review_flags_ignored(self):
        row = {
            "prompt": "Selam",
            "chosen": "Merhaba",
            "rejected": "xxx",
            "subject": "Türkçe",
            "topic": "Selam",
            "review_status": "APPROVED",
            "rights_status": "VERIFIED",
        }
        path = "/api/datasets"
        response = self.owner.post(
            path, data={"kind": "preference"}, files={"file": ("x.jsonl", json.dumps(row).encode())}
        )
        self.assertEqual(response.json()["summary"]["pending"], 0)
        self.assertEqual(response.json()["summary"]["pending_total"], 1)
        self.assertEqual(response.json()["summary"]["issues"], 1)
        self.assertEqual(self.owner.post(path, files={"file": ("x.jsonl", b"{")}).status_code, 422)
        self.assertEqual(self.owner.post(path, files={"file": ("x.exe", b"test")}).status_code, 422)


class ProcessingTests(unittest.TestCase):
    def rows(self, body, kind="question", ext="txt"):
        rows = ingest.parse(
            "sample." + ext,
            body if isinstance(body, bytes) else body.encode(),
            kind,
            dict(subject="Matematik", topic="Sayılar", source_ref="demo"),
        )
        for r in rows:
            r.update(rights=True, source_sha="test")
        return quality.inspect(dict(rows=rows, kind=kind))

    def test_quality_flags(self):
        rows = self.rows(
            json.dumps(
                [
                    {"text": "Bir örnek", "family": "ortak", "split": "test"},
                    {"text": "Başka bir örnek", "family": "ortak", "split": "train"},
                    {"text": "Adres mail@example.org"},
                    {"text": "Bir örnek"},
                    {"text": "Bozuk �"},
                ]
            ),
            "text",
            "json",
        )
        self.assertTrue(all(r["errors"] for r in rows))
        self.assertTrue(any("sızıntı" in msg for msg in rows[0]["errors"]))
        self.assertTrue(any("kişisel" in msg for msg in rows[2]["errors"]))
        self.assertIn("Bozuk karakter", rows[-1]["errors"])
        self.assertEqual(package.csv_safe(" =1+2"), "' =1+2")

    def test_groups_and_near_duplicates(self):
        a = "Bir tren aynı hızla saatte otuz kilometre ilerlerse iki saat sonunda kaç kilometre gider?"
        rows = self.rows(
            json.dumps([{"text": s, "family": "x"} for s in (a, a.replace("iki", "üç"))]), "text", "json"
        )
        self.assertEqual(rows[0]["split"], rows[1]["split"])
        self.assertTrue(rows[1]["warnings"])

    def test_question_and_math(self):
        a, b = self.rows(
            "Soru 1: 9 ÷ 2?\nCevap: 4,5\nÇözüm: 9/2 = 4,5\nSoru 2: Görsel?\nA) X B) Y\nCevap: C\nÇözüm: Örnek."
        )
        self.assertFalse(a["errors"])
        self.assertTrue(b["errors"])
        self.assertEqual(b["data"]["options"], "A) X B) Y")
        self.assertTrue(self.rows("Soru: 5 + 1?\nCevap: 7\nÇözüm: 5 ve 1")[0]["errors"])

    def test_curriculum_chat_and_modes(self):
        first, second = self.rows("MAT.9.1.1. Bir örnek çıktı\nMAT.9.1.2. İkinci örnek", "curriculum")
        self.assertEqual(first["data"]["outcome_code"], "MAT.9.1.1")
        self.assertIn("Sınıf eksik", second["errors"])
        self.assertEqual(package.training(first, "curriculum", "rag")["text"], "Bir örnek çıktı")
        chat = self.rows(
            '{"messages":[{"role":"user","content":"Soru"},{"role":"assistant","content":"Yanıt"}]}',
            "instruction",
            "jsonl",
        )[0]
        self.assertEqual(
            package.training(chat, "instruction", "sft"), {"prompt": "Soru", "completion": "Yanıt"}
        )
        p = self.rows("Talimat: Bir örnek?\nTercih edilen: A\nReddedilen: B", "preference")[0]
        self.assertEqual(package.training(p, "preference", "dpo")["chosen"], "A")
        t = self.rows("Bilgi", "text")[0]
        self.assertEqual(package.training(t, "text", "cpt"), {"text": "Bilgi"})

    def test_row_limits_and_split_balance(self):
        body = "text\n" + "".join(f"Örnek {i}\n" for i in range(3000))
        stats = quality.overview(self.rows(body, "text", "csv"))
        self.assertEqual((stats["train"], stats["validation"], stats["test"]), (2400, 300, 300))
        with self.assertRaises(ValueError):
            self.rows(body + "Bir fazla\n", "text", "csv")

    def test_numbered_word_headings_and_mixed_topics(self):
        from docx import Document

        questions = [
            ("3x + 7 = 25 olduğuna göre x kaçtır?", "Birinci dereceden denklemler"),
            ("240 TL olan kitabın fiyatına %15 indirim uygulanıyor.", "Yüzde problemleri"),
            ("Kız öğrencilerin erkek öğrencilere oranı 3/5’tir.", "Oran ve orantı"),
            ("f(x) = 2x − 3 fonksiyonu için f(5) kaçtır?", "Fonksiyonlar"),
            ("Bir araç 180 km yolu sabit 60 km/saat hızla gidiyor.", "Hareket problemleri"),
            ("5, 7 ve 9 sayılarının aritmetik ortalaması kaçtır?", "Aritmetik ortalama"),
            ("Rastgele çekilen bilyenin mavi olma olasılığı nedir?", "Olasılık"),
            ("Kenarları 8 cm ve 5 cm olan dikdörtgenin çevresi kaçtır?", "Geometri · Dikdörtgen"),
        ]
        doc = Document()
        doc.add_paragraph("TYT Matematik")
        doc.add_paragraph("Çözümlü çalışma kâğıdı | Temel kavramlar ve problemler")
        doc.add_paragraph("Kaynak: TTC-SENTETIK-MAT-001")
        for i, (question, _) in enumerate(questions, 1):
            if i == 5:
                doc.add_paragraph("Çözümlü çalışma kâğıdı – devam")
            doc.add_paragraph(f"Soru {i}. {question}")
            doc.add_paragraph("A) 1 B) 2")
            doc.add_paragraph("Cevap: A) 1")
            doc.add_paragraph("Çözüm: Örnek çözüm.")
        f = io.BytesIO()
        doc.save(f)
        rows = ingest.parse("ham.docx", f.getvalue(), "question", {"subject": "Matematik"})
        self.assertEqual(len(rows), 8)
        self.assertEqual([r["data"]["topic"] for r in rows], [topic for _, topic in questions])
        self.assertTrue(all(r["data"]["options"].startswith("A)") for r in rows))
        self.assertTrue(all(r["data"]["correct_answer"] == "A) 1" for r in rows))
        self.assertNotIn("çalışma kâğıdı", rows[3]["data"]["solution"].lower())
        self.assertEqual(rows[0]["data"]["question_text"], questions[0][0])
        explicit = ingest.parse("ham.txt", "Soru: Dikdörtgenin çevresi?".encode(),
                                "question", {"subject": "Matematik", "topic": "Geometri"})[0]
        self.assertEqual(explicit["data"]["topic"], "Geometri")
        self.assertFalse(explicit["inferred_fields"])

    def test_mixed_test_preamble_and_per_question_metadata(self):
        samples = [
            ("f(x) = 2x + 5 fonksiyonunun türevi nedir?", "Matematik", "Türev"),
            ("Üçgenin iç açılarının toplamı kaçtır?", "Matematik", "Geometri · Üçgenler"),
            ("Birinci cümlede yazım yanlışı var mı?", "Türkçe", "Yazım kuralları"),
            ("Homozigot bireyin genotipi hangisidir?", "Biyoloji", "Kalıtım"),
            ("Sabit ivme ile ilerleyen aracın son sürati nedir?", "Fizik", "Kuvvet ve hareket"),
            ("Asitler suda hangi iyonu verir?", "Kimya", "Asitler ve bazlar"),
            ("Hangi bölgede Akdeniz iklimi görülür?", "Coğrafya", "İklim"),
            ("Erzurum Kongresi hangi tarihte yapıldı?", "Tarih", "Millî Mücadele"),
            ("Bu paragrafta üçgenin hangi özelliği anlatılıyor?", "", ""),
            ("Yukarıdaki bilgilere göre hangisi doğrudur?", "", ""),
        ]
        for n in (8, 100):
            title = "TYT / AYT Karma Deneme Sınavı - 3"
            lines = [title, "Sayfa 1 / 4"]
            for i in range(n):
                lines += [f"{i+1}. {samples[i % 10][0]}", "A) İlk B) Son", "Cevap: A", "Çözüm: Örnek."]
            rows = ingest.parse("quiz.txt", "\n".join(lines).encode(), "question", {})
            self.assertEqual(len(rows), n)
            self.assertIn(title, rows[0]["raw"])
            for i, row in enumerate(rows):
                data = row["data"]
                self.assertEqual((data["question_text"], data["subject"], data["topic"]), samples[i % 10])
                self.assertEqual(data["correct_answer"], "A")
                self.assertEqual(data["options"], "A) İlk B) Son")
                self.assertFalse(any(data[k] for k in ("grade", "difficulty", "exam_year", "outcome_code")))
        text = "Karma Test 1\nDers: Matematik\nKonu: Özel konu\n1. Bir üçgen?\n2. Bir integral?"
        rows = ingest.parse("test.txt", text.encode(), "question", {})
        self.assertEqual(rows[0]["data"]["topic"], "Özel konu")
        self.assertEqual(rows[0]["data"]["question_text"], "Bir üçgen?")
        self.assertEqual(rows[1]["data"]["topic"], "İntegral")
        raw = "İlk soru bir test mi?\nCevap: Hayır\n2. İkinci soru?"
        self.assertEqual(len(ingest.parse("test.txt", raw.encode(), "question", {})), 2)

    def test_quadratics_are_not_linear_terms_or_numeric_exponents(self):
        for question, topic in (
            ("x² - 5x + 6 = 0 denkleminin kökleri nelerdir?", "İkinci dereceden denklemler"),
            ("2x^2 + 5x − 3 = 0 ise x kaçtır?", "İkinci dereceden denklemler"),
            ("x³ + 3x = 0 denkleminin kökleri nelerdir?", None),
            ("f(x) = x² + 5x ise f(1) nedir?", "Fonksiyonlar"),
            ("2³ kaçtır?", "Üslü ifadeler"),
            ("2x + 4 = 0 ise x kaçtır?", "Birinci dereceden denklemler"),
        ):
            with self.subTest(question=question):
                result = ingest.infer_question_metadata({"question_text": question})
                self.assertEqual(result.get("topic"), topic)

    def test_mixed_labels_do_not_mask_subject_topic_or_alias(self):
        raw = ("TYT Karma Testi\r\nDers: KARMA\r\nKonu: Otomatik\r\n"
               "Soru 1: Bir üçgenin iç açıları toplamı nedir?\r\n"
               "Soru 2: Hangi cümlede yazım yanlışı var?\r\n"
               "Soru 3: Hangisi doğrudur?")
        rows = ingest.parse("test.txt", raw.encode(), "question", {})
        self.assertEqual([(r["data"]["subject"], r["data"]["topic"]) for r in rows], [
            ("Matematik", "Geometri · Üçgenler"), ("Türkçe", "Yazım kuralları"), ("", "")])
        self.assertIn("Ders: KARMA", rows[0]["raw"])
        text = "soru;subject;ders;topic;konu\nBir üçgen?;Karma;Matematik;otomatik;Özel konu"
        record = ingest.parse("test.csv", text.encode(), "question", {})[0]
        self.assertEqual(record["data"]["topic"], "Özel konu")
        self.assertEqual(record["inferred_fields"], [])

    def test_title_variants_require_a_question_boundary(self):
        for heading in ("Fonksiyonlar", "## Üslü Sayılar", "1. Deneme Sınavı", "Karma Test (8 Soru)"):
            with self.subTest(heading=heading):
                raw = heading + "\n1. Bir soru?\n2. İkinci soru?"
                rows = ingest.parse("test.txt", raw.encode(), "question", {})
                self.assertEqual(len(rows), 2)
                self.assertIn(heading, rows[0]["raw"])
                self.assertEqual(rows[0]["data"]["question_text"], "Bir soru?")
        for first in ("Fonksiyonlar?", "1. Deneme sınavı", "Anlaşılmayan metin"):
            raw = first + "\n2. İkinci soru?"
            self.assertEqual(len(ingest.parse("test.txt", raw.encode(), "question", {})), 2)

    def test_blank_template_has_actionable_error(self):
        with self.assertRaisesRegex(ValueError, "Boş şablon"):
            ingest.parse("empty.csv", b"soru;cevap;konu\n", "question", {})

    def test_windows_question_headers(self):
        raw = ("TYT Matematik\r\nKaynak: Sentetik\r\n"
               "Soru 1. Dikdörtgenin çevresi kaçtır?\r\nCevap: 26\r\n"
               "Çözüm: 2 × (8 + 5) = 26\r\nSayfa 2\r\n"
               "Soru 2. Bir üçgenin çevresi kaçtır?\r\nCevap: 15\r\nÇözüm: 3 + 5 + 7 = 15")
        rows = ingest.parse("windows.txt", raw.encode(), "question", {"subject": "Matematik"})
        self.assertEqual(len(rows), 2)
        self.assertNotIn("Sayfa 2", rows[0]["data"]["solution"])
        self.assertEqual(rows[0]["data"]["question_text"], "Dikdörtgenin çevresi kaçtır?")
        self.assertEqual(rows[0]["data"]["topic"], "Geometri · Dikdörtgen")

    def test_office(self):
        from docx import Document
        from openpyxl import Workbook

        doc = Document()
        doc.add_paragraph("Soru: 7 + 4?\nCevap: 11\nÇözüm: 7+4=11")
        f = io.BytesIO()
        doc.save(f)
        self.assertFalse(self.rows(f.getvalue(), ext="docx")[0]["errors"])
        excel = Workbook()
        excel.active.append(["Soru", "Cevap", "Çözüm", "Sınıf"])
        excel.active.append(["0 + 0?", 0, "0 + 0 = 0", 8])
        f = io.BytesIO()
        excel.save(f)
        row = self.rows(f.getvalue(), ext="xlsx")[0]
        self.assertEqual(row["data"]["correct_answer"], "0")
        self.assertFalse(row["errors"])

    def test_image_ocr_and_bad_input(self):
        from subprocess import CompletedProcess

        from PIL import Image

        f = io.BytesIO()
        Image.new("RGB", (64, 64), "white").save(f, format="PNG")
        with (
            patch.dict(os.environ, TESSERACT_CMD="tesseract"),
            patch("studio.ingest.subprocess.run", return_value=CompletedProcess([], 0, b"Sample", b"")),
        ):
            r = self.rows(f.getvalue(), "text", "png")[0]
            self.assertTrue(r["warnings"])
        for bad, ext in [
            (b"binary", "png"),
            (b"broken", "docx"),
            (b"", "csv"),
            (b"xx", "pdf"),
            (b"a,a\nb,c", "csv"),
        ]:
            with self.assertRaises(ValueError):
                self.rows(bad, ext=ext)

    def test_ai_suggestion_does_not_apply_or_approve(self):
        r = self.rows("Soru: 20+2?")[0]
        with (
            patch.dict(os.environ, STUDIO_AI_URL="http://127.0.0.1:1234/v1", STUDIO_AI_MODEL="sample"),
            patch("studio.assistance.httpx.Client") as client,
        ):
            post = client.return_value.__enter__.return_value.post
            post.return_value.json.return_value = {
                "choices": [{"message": {"content": '{"correct_answer":"22","rights":true}'}}]
            }
            self.assertEqual(assistance.propose("question", r)["values"], {"correct_answer": "22"})
            self.assertEqual(r["data"]["correct_answer"], "")
            self.assertEqual(r["state"], "pending")
            r["raw"] = "mail@example.org"
            with self.assertRaises(ValueError):
                assistance.propose("question", r)
            post.assert_called_once()
