"""Verify a downloaded, approved release. Publishing requires an explicit opt-in."""

import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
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


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--sha256", required=True, help="Sürümler ekranındaki ZIP özeti")
    parser.add_argument("--dataset", help="kullanici/yeni-veri-seti-v1")
    parser.add_argument("--license", help="Kaggle lisans kodu")
    parser.add_argument("--publish-private", action="store_true")
    opts = parser.parse_args(args)
    try:
        blob = opts.file.read_bytes()
        m = verify(blob, opts.sha256)
    except (OSError, KeyError, TypeError, ValueError, zipfile.BadZipFile) as e:
        parser.error(str(e))
    print("Doğrulandı", m["kind"], "v" + str(m["version"]), m["counts"])
    if not opts.publish_private:
        print("Yalnızca yerel doğrulama yapıldı.")
        return
    if not re.fullmatch(r"[a-z0-9_-]+/[a-z0-9][a-z0-9-]{5,49}", opts.dataset or "") or not opts.license:
        parser.error("Yeni bir --dataset kullanıcı/slug ve --license seçin.")
    cli = shutil.which("kaggle")
    if not cli:
        parser.error("Kaggle CLI yüklenmeli ve sanal ortam etkin olmalı.")
    metadata = {
        "id": opts.dataset,
        "title": opts.dataset.split("/")[1],
        "licenses": [{"name": opts.license}],
        "description": f"Dataset Studio v{m['version']} | SHA-256 {opts.sha256}",
    }
    with tempfile.TemporaryDirectory() as name:
        dest = Path(name)
        (dest / "dataset-metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        (dest / "release.zip").write_bytes(blob)
        subprocess.run([cli, "datasets", "create", "--path", name, "--keep-tabular"], check=True)


if __name__ == "__main__":
    main()
