"""One portable release. Keep trainer input separate from provenance and reviewer data."""

import csv
import io
import json
import zipfile

from validator import SPLITS

from .db import now, sha
from .curriculum_alignment import alignment
from .excel import workbook
from .quality import bind_split, lock_keys

FORMATS = {
    "question": ["sft", "grpo"],
    "instruction": ["sft"],
    "preference": ["dpo"],
    "curriculum": ["rag"],
    "text": ["rag", "cpt"],
}


def lines(items):
    return "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in items).encode()


def training(row, kind, mode):
    d = row["data"]
    if kind == "question":
        prompt = "\n".join(filter(None, (d["question_text"], d["options"])))
        if mode == "grpo":
            return {"prompt": prompt, "answer": d["correct_answer"]}
        return {"prompt": prompt, "completion": d["solution"] + "\nSonuç: " + d["correct_answer"]}
    if mode == "sft":
        return {
            "prompt": "\n".join(filter(None, (d["prompt"], d["input"]))),
            "completion": d["completion"],
        }
    if mode == "dpo":
        return {k: d[k] for k in ("prompt", "chosen", "rejected")}
    if mode == "cpt":
        return {"text": d["text"]}
    field = "learning_outcome" if kind == "curriculum" else "text"
    return {
        "id": row["id"],
        "text": d[field],
        "metadata": {k: v for k, v in d.items() if k != field and v},
    }


def csv_safe(value):
    s = str(value or "")
    return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s


def sheet(rows, kind):
    from .ingest import COMMON, SPEC

    buf = io.StringIO(newline="")
    out = csv.writer(buf)
    fields = COMMON + SPEC[kind]
    out.writerow([*fields, "split", "review_state", "issues", "warnings"])
    for r in rows:
        out.writerow(
            [
                *(csv_safe(r["data"].get(k)) for k in fields),
                r.get("split", ""),
                r.get("state", ""),
                " | ".join(r.get("errors", [])),
                " | ".join(r.get("warnings", [])),
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def _xlsx_view(columns, records, title, original_label):
    """Create a safe Excel view without modifying canonical or draft records."""
    import re

    control = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\ufffe\uffff]")
    output = []
    for values in records:
        safe, changed = [], []
        for name, value in zip(columns, values):
            s = "" if value is None else str(value)
            if control.search(s):
                s = control.sub(lambda match: "\\u%04X" % ord(match[0]), s)
                changed.append(name)
            if len(s) > 32767:
                marker = " [Excel sınırı; asıl kaynakta]"
                s = s[:32767 - len(marker)] + marker
                if name not in changed:
                    changed.append(name)
            safe.append(s)
        note = ("Excel görünümü dönüştürüldü: " + ", ".join(changed) +
                ". Asıl değer için " + original_label + " kontrol edin.") if changed else ""
        output.append((*safe, note))
    return workbook((*columns, "xlsx_export_note"), output, title=title)


def review_xlsx(rows, kind):
    from .ingest import COMMON, SPEC

    fields = COMMON + SPEC[kind]
    columns = (*fields, "split", "review_state", "issues", "warnings")
    records = (
        (*[r["data"].get(k, "") for k in fields], r.get("split", ""),
         r.get("state", ""), " | ".join(r.get("errors", [])),
         " | ".join(r.get("warnings", [])))
        for r in rows
    )
    return _xlsx_view(columns, records, "Inceleme - TASLAK", "kaydı veya CSV/JSONL çıktısını")


def release_xlsx(blob, expected_digest):
    """Derive Excel only from checksum-verified immutable canonical records."""
    from training_input import verify
    from .ingest import COMMON, SPEC

    manifest = verify(blob, expected_digest)
    fields = COMMON + SPEC[manifest["kind"]]
    extras = ("id", "source_sha256", "answer_sha256", "location", "method",
              "approval", "original_checked", "ai_model", "prompt_version")
    columns = (*fields, "split", "review_state", *extras)
    records = []
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        for split in SPLITS:
            for line in archive.read(f"canonical/{split}.jsonl").splitlines():
                row = json.loads(line)
                records.append((*[row.get(k, "") for k in fields], split, "approved",
                                *[row.get(k, "") for k in extras]))
    return _xlsx_view(columns, records, "Onayli surum", "onaylı ZIP içindeki kanonik JSONL dosyasını")


LOADER = '''"""Run from the extracted package, a mounted Kaggle input or an Azure ML uri_folder."""
from pathlib import Path
import hashlib
import json

def load_dataset(root, format_name, split="train"):
    path = Path(root)
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    rel = f"{format_name}/{split}.jsonl"
    if rel not in manifest["files"] or split not in ("train","validation","test") or format_name not in manifest["formats"]:
        raise ValueError("Unknown format or split")
    data = (path / rel).read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest["files"][rel]["sha256"]:
        raise ValueError("Checksum mismatch")
    return [json.loads(line) for line in data.splitlines()]

if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    print({f:len(load_dataset(root,f)) for f in manifest["formats"]})
'''


def recover_locks(history, kind, blob):
    """Read only canonical rows of a digest-verified, Studio-created legacy release."""
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            for split in SPLITS:
                with archive.open(f"canonical/{split}.jsonl") as stream:
                    for line in stream:
                        item = json.loads(line)
                        bind_split(history, lock_keys(kind, item["id"], item), split)
    except (zipfile.BadZipFile, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Eski sürümün bölüm kilitleri doğrulanamadı.") from exc


def owner_approval_count(rows):
    return sum(
        r["state"] == "approved" and bool(r["reviewer"])
        and r["reviewer"] == r.get("owner_approved_by") and r["reviewer"] in r["editors"]
        for r in rows
    )


def build(dataset, rows, version, parquet=False):
    if not rows or not any(r["split"] == "train" for r in rows):
        raise ValueError("Eğitim bölümünde en az bir kayıt olmalı.")
    if any(
        (r["method"] == "OCR" and not r.get("original_checked"))
        or r["state"] != "approved"
        or r["errors"]
        or not r["rights"]
        or not r["reviewer"]
        or (r["reviewer"] in r["editors"] and r.get("owner_approved_by") != r["reviewer"])
        for r in rows
    ):
        raise ValueError("Tüm etkin kayıtlar hatasız olmalı ve akademik onay almalı.")
    owner_count = owner_approval_count(rows)
    kind = dataset["kind"]
    modes = FORMATS[kind]
    files = {"records.csv": sheet(rows, kind), "load_release.py": LOADER.encode()}
    counts = {}
    for split in SPLITS:
        group = [r for r in rows if r["split"] == split]
        counts[split] = len(group)
        items = [
            dict(
                r["data"],
                id=r["id"],
                source_sha256=r["source_sha"],
                answer_sha256=r.get("answer_sha", ""),
                location=r["location"],
                method=r["method"],
                approval="owner_self" if r["reviewer"] in r["editors"] else "independent_review",
                original_checked=bool(r.get("original_checked")),
                ai_model=(r.get("ai") or {}).get("model", ""),
                prompt_version=(r.get("ai") or {}).get("prompt", ""),
            )
            for r in group
        ]
        if kind == "question":
            for item in items:
                item["curriculum_alignment"] = alignment(item)
        files[f"canonical/{split}.jsonl"] = lines(items)
        if parquet and items:
            import pyarrow as pa
            import pyarrow.parquet as pq

            binary = io.BytesIO()
            pq.write_table(pa.Table.from_pylist(items), binary)
            files[f"canonical/{split}.parquet"] = binary.getvalue()
        for mode in modes:
            files[f"{mode}/{split}.jsonl"] = lines(training(r, kind, mode) for r in group)
    manifest = dict(
        dataset=dataset["id"],
        kind=kind,
        version=version,
        revision=dataset["revision"],
        created_at=now(),
        records=len(rows),
        counts=counts,
        formats=modes,
        gate="owner_review" if owner_count else "independent_review",
        owner_approvals=owner_count,
        schema_version="1.0",
        files={n: dict(sha256=sha(b), bytes=len(b)) for n, b in files.items()},
    )
    files["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue(), manifest
