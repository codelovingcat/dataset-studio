"""Local structural validation/export. No network calls or AI-generated approvals."""
import argparse
import csv
import hashlib
import json
import unicodedata
from pathlib import Path

SPLITS = ("train", "validation", "test")
COMMON = ("id", "subject", "topic", "source_ref", "rights_status",
          "review_status", "prepared_by", "reviewed_by", "split")
FIELDS = {
    "curriculum": ("grade", "curriculum_version", "learning_outcome"),
    "question": ("question_text", "correct_answer", "solution"),
}

def norm(value):
    return " ".join(unicodedata.normalize("NFC", str(value)).split())

def fingerprint(value):
    # Preserve case and math punctuation; this is exact normalized matching only.
    return hashlib.sha256(norm(value).encode("utf-8")).hexdigest()

def load_records(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        if path.suffix.lower() == ".csv":
            yield from csv.DictReader(f)
        elif path.suffix.lower() == ".jsonl":
            for line in f:
                if line.strip():
                    yield json.loads(line)
        else:
            raise ValueError("Expected .csv or .jsonl")

def validate(records, kind):
    errors, accepted = [], []
    ids, content = set(), {}
    for line, raw in enumerate(records, 1):
        if not isinstance(raw, dict):
            errors.append({"record": line, "issues": ["Expected object"]})
            continue
        record = dict(raw)
        required = COMMON + FIELDS[kind]
        issues = []
        for key in required:
            value = record.get(key)
            if value is None or isinstance(value, (dict, list, bool)) or not norm(value):
                issues.append(f"Missing or invalid: {key}")
            elif isinstance(value, str) and key not in ("question_text", "correct_answer", "solution", "learning_outcome"):
                record[key] = norm(value)
        if issues:
            errors.append({"record": line, "issues": issues})
            continue
        rid = str(record["id"])
        if record["rights_status"] != "VERIFIED":
            issues.append("Source rights not marked VERIFIED")
        if record["review_status"] != "APPROVED":
            issues.append("Independent review not marked APPROVED")
        if norm(record["prepared_by"]).casefold() == norm(record["reviewed_by"]).casefold():
            issues.append("Preparer and reviewer must differ")
        if record["split"] not in SPLITS:
            issues.append("Invalid split")
        if kind == "curriculum":
            try:
                grade = int(record["grade"])
                if not 1 <= grade <= 12 or str(grade) != str(record["grade"]):
                    raise ValueError()
                record["grade"] = grade
            except (ValueError, TypeError):
                issues.append("Grade must be an integer from 1 to 12")
        if rid in ids:
            issues.append("Duplicate ID")
        ids.add(rid)
        key = "question_text" if kind == "question" else "learning_outcome"
        scope = "" if kind == "question" else f'{record["grade"]}|{record["subject"]}|{record["curriculum_version"]}|'
        digest = fingerprint(scope + str(record[key]))
        if digest in content:
            issues.append("Duplicate content" if content[digest] == record["split"]
                          else "Exact content leakage across splits")
        else:
            content[digest] = record["split"]
        if issues:
            errors.append({"record": line, "id": rid, "issues": issues})
        else:
            accepted.append(record)
    return accepted, errors

def export(records, kind, output):
    accepted, errors = validate(records, kind)
    if errors or not accepted:
        raise ValueError(json.dumps({"errors": errors or ["Empty dataset"]}, ensure_ascii=False))
    output.mkdir(parents=True, exist_ok=False)
    files = {}
    for split in SPLITS:
        items = [r for r in accepted if r["split"] == split]
        data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"
                       for r in items).encode("utf-8")
        name = split + ".jsonl"
        (output / name).write_bytes(data)
        files[name] = {"count": len(items), "sha256": hashlib.sha256(data).hexdigest()}
    manifest = {"schema_version": "0.1", "kind": kind, "records": len(accepted),
                "files": files, "gate": "structural_only",
                "limitations": ["review and rights flags are self-reported", "no PII or semantic checks",
                                "not trainer-ready: convert to selected training format"]}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--kind", required=True, choices=FIELDS)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    try:
        print(json.dumps(export(load_records(args.input), args.kind, args.output), ensure_ascii=False, indent=2))
    except (ValueError, OSError, TypeError) as e:
        p.exit(1, str(e) + "\n")

if __name__ == "__main__":
    main()
