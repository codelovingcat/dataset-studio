"""One checksum-pinned interface for local, managed notebook and Hugging Face workflows."""

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path


def verify(blob, expected):
    if hashlib.sha256(blob).hexdigest() != expected.lower():
        raise ValueError("ZIP özeti, Sürümler ekranındaki SHA-256 ile uyuşmuyor.")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if len(z.namelist()) > 40 or sum(e.file_size for e in z.infolist()) > 512_000_000:
            raise ValueError("Arşiv beklenen boyutun üzerinde.")
        manifest = json.loads(z.read("manifest.json"))
        files = manifest["files"]
        if (
            manifest.get("gate") != "independent_review"
            or manifest.get("schema_version") != "1.0"
            or manifest["counts"]["train"] < 1
            or manifest["records"] != sum(manifest["counts"].values())
            or len(files) + 1 != len(z.namelist())
            or set(z.namelist()) != set(files) | {"manifest.json"}
        ):
            raise ValueError("Onaylı Dataset Studio sürümü gerekli.")
        for name, info in files.items():
            if not re.fullmatch(
                r"(records\.csv|load_release\.py|(canonical|sft|grpo|rag|cpt|dpo)/(train|validation|test)\.(jsonl|parquet))",
                name,
            ):
                raise ValueError("Beklenmeyen dosya.")
            data = z.read(name)
            if hashlib.sha256(data).hexdigest() != info["sha256"] or len(data) != info["bytes"]:
                raise ValueError("Paket bütünlüğü bozulmuş.")
        for split, count in manifest["counts"].items():
            for mode in ["canonical", *manifest["formats"]]:
                if len(z.read(f"{mode}/{split}.jsonl").splitlines()) != count:
                    raise ValueError("Kayıt sayıları uyuşmuyor.")
    return manifest


class Release:
    """Accept an exact release ZIP. Never extract or run downloaded Python code."""

    def __init__(self, path, sha256):
        self._bytes = Path(path).read_bytes()
        self.manifest = verify(self._bytes, sha256)
        self.digest = sha256.lower()

    def read(self, kind, split="train"):
        if kind not in ["canonical", *self.manifest["formats"]] or split not in (
            "train",
            "validation",
            "test",
        ):
            raise ValueError("Bu veri biçimi veya bölümü sürümde bulunamadı.")
        with zipfile.ZipFile(io.BytesIO(self._bytes)) as archive:
            return [json.loads(line) for line in archive.read(f"{kind}/{split}.jsonl").splitlines()]

    def huggingface(self, kind):
        """Build an in-memory DatasetDict without uploading anything to the Hub."""
        from datasets import Dataset, DatasetDict

        train = Dataset.from_list(self.read(kind))
        result = DatasetDict(train=train)
        for split in ("validation", "test"):
            rows = self.read(kind, split)
            result[split] = Dataset.from_list(rows) if rows else train.select([])
        return result
