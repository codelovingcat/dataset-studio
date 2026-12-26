"""Verify a downloaded, approved release. Publishing requires an explicit opt-in."""

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from training_input import verify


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
