"""Portable, typed custom-schema compiler into the existing reviewed import formats.

This is a preparation tool, not an approval or publication mechanism. The schema
document and its digest are returned to the user; persistent registry/snapshot
integration is intentionally a separate step.
"""
import hashlib
import json
import math
import re
from decimal import Decimal, InvalidOperation

from .ingest import COMMON, PII, SPEC, clean
from .quality import REQUIRED


FIELD_KEY = re.compile(r"[a-z][a-z0-9_]{0,63}")
TYPES = {"text", "number", "enum", "boolean"}
MAX_FIELDS = 64
MAX_RECORDS = 3000
MAX_CHARS = 2_000_000
CONTEXT_FIELDS = {"input", "prompt", "text"}


def normalized_schema(definition):
    if not isinstance(definition, dict):
        raise ValueError("Şema JSON nesnesi olmalı.")
    if set(definition) != {"id", "version", "label", "kind", "fields", "mapping"}:
        raise ValueError("Şema alanları: id, version, label, kind, fields, mapping.")
    sid, version, label, kind = (definition[k] for k in ("id", "version", "label", "kind"))
    if not isinstance(sid, str) or not FIELD_KEY.fullmatch(sid):
        raise ValueError("Geçersiz şema kimliği.")
    if type(version) is not int or not 1 <= version <= 100000:
        raise ValueError("Şema sürümü pozitif tam sayı olmalı.")
    if not isinstance(label, str) or not label.strip() or len(label) > 140:
        raise ValueError("Şema etiketi gerekli.")
    if not isinstance(kind, str) or kind not in SPEC:
        raise ValueError("Desteklenmeyen kanonik veri türü.")
    fields = definition["fields"]
    if not isinstance(fields, list) or not 1 <= len(fields) <= MAX_FIELDS:
        raise ValueError("1–64 alan tanımlayın.")
    by_key = {}
    normalized = []
    for f in fields:
        if not isinstance(f, dict) or set(f) - {"key", "label", "type", "required", "description", "example", "choices"}:
            raise ValueError("Geçersiz alan tanımı.")
        key, title, kind_type, required = (f.get(k) for k in ("key", "label", "type", "required"))
        if not isinstance(key, str) or not FIELD_KEY.fullmatch(key) or key in by_key:
            raise ValueError("Alan anahtarı geçersiz veya tekrar ediyor.")
        if not isinstance(title, str) or not title.strip() or len(title) > 140:
            raise ValueError("Alan etiketi gerekli.")
        if not isinstance(kind_type, str) or kind_type not in TYPES or type(required) is not bool:
            raise ValueError("Alan tipi veya zorunluluk değeri geçersiz.")
        desc = f.get("description", "")
        if not isinstance(desc, str) or len(desc) > 1000:
            raise ValueError("Alan açıklaması geçersiz.")
        item = dict(key=key, label=title, type=kind_type, required=required, description=desc)
        if kind_type == "enum":
            choices = f.get("choices")
            if (not isinstance(choices, list) or not 1 <= len(choices) <= 50
                    or any(not isinstance(v, str) or not v.strip() or len(v) > 140 for v in choices)
                    or len(set(choices)) != len(choices)):
                raise ValueError("Enum seçenekleri geçersiz.")
            item["choices"] = choices
        elif "choices" in f:
            raise ValueError("Seçenekler yalnız enum tipinde kullanılabilir.")
        if "example" in f:
            # Examples are validated as values, never executed.
            literal(f["example"], item)
            item["example"] = f["example"]
        by_key[key] = item
        normalized.append(item)
    mapping = definition["mapping"]
    if not isinstance(mapping, dict) or set(mapping) - set(COMMON + SPEC[kind]):
        raise ValueError("Eşleme yalnız seçilen kanonik türün alanlarını kullanabilir.")
    required_targets = {"subject", "topic", "language", "source_ref", *REQUIRED[kind]}
    if not required_targets <= set(mapping):
        raise ValueError("Zorunlu kanonik alanlar eşlenmeli: " + ", ".join(sorted(required_targets - set(mapping))))
    used = set()
    for target, sources in mapping.items():
        if isinstance(sources, str):
            names = [sources]
        elif target in CONTEXT_FIELDS and isinstance(sources, list) and 1 <= len(sources) <= MAX_FIELDS:
            names = sources
        else:
            raise ValueError("Çok alanlı eşleme yalnız bağlam/metin alanlarında kullanılabilir.")
        if any(not isinstance(name, str) or name not in by_key for name in names):
            raise ValueError("Eşleme tanımlanmamış alan içeriyor.")
        if len(set(names)) != len(names):
            raise ValueError("Aynı eşleme içinde yinelenen alan.")
        if target in required_targets and not any(by_key[name]["required"] for name in names):
            raise ValueError("Zorunlu kanonik hedefe zorunlu bir kaynak alanı eşleyin: " + target)
        used.update(names)
    if used != set(by_key):
        raise ValueError("Eşlenmemiş alan var: " + ", ".join(sorted(set(by_key) - used)))
    return dict(id=sid, version=version, label=label.strip(), kind=kind,
                fields=normalized, mapping=mapping)


def literal(value, field):
    if value is None or value == "":
        if field["required"]:
            raise ValueError(field["label"] + " zorunlu.")
        return ""
    kind = field["type"]
    if kind == "text":
        if not isinstance(value, str) or field["required"] and not value.strip():
            raise ValueError(field["label"] + " metin olmalı.")
        out = value
    elif kind == "boolean":
        if type(value) is not bool:
            raise ValueError(field["label"] + " true/false olmalı.")
        out = "true" if value else "false"
    elif kind == "number":
        if type(value) not in (int, float) or (isinstance(value, float) and not math.isfinite(value)):
            raise ValueError(field["label"] + " sonlu sayı olmalı.")
        try:
            out = str(Decimal(str(value)))
        except InvalidOperation as exc:
            raise ValueError("Geçersiz sayı.") from exc
    else:
        if not isinstance(value, str) or value not in field["choices"]:
            raise ValueError(field["label"] + " tanımlı seçeneklerden biri olmalı.")
        out = value
    if len(out) > 24000 or "\x00" in out:
        raise ValueError("Alan çok uzun veya geçersiz karakter içeriyor.")
    return out


def compile_records(definition, records):
    schema = normalized_schema(definition)
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_RECORDS:
        raise ValueError("1–3000 kayıt gerekli.")
    fields = {f["key"]: f for f in schema["fields"]}
    result = []
    size = 0
    for index, raw in enumerate(records, 1):
        try:
            if not isinstance(raw, dict) or set(raw) - set(fields):
                raise ValueError("Tanımlanmamış kayıt alanı.")
            values = {k: literal(raw.get(k), f) for k, f in fields.items()}
            if PII.search("\n".join(values.values())):
                raise ValueError("Olası kişisel veri; anonim/sentetik bağlam kullanın.")
            row = dict.fromkeys((*SPEC[schema["kind"]], *COMMON, "split"), "")
            for target, source in schema["mapping"].items():
                if isinstance(source, str):
                    row[target] = clean(values[source], target)
                else:
                    row[target] = "\n".join(fields[k]["label"] + ": " + values[k]
                                           for k in source if values[k])
                if len(row[target]) > 24000:
                    raise ValueError("Birleştirilmiş alan çok uzun.")
            required = {"subject", "topic", "language", "source_ref", *REQUIRED[schema["kind"]]}
            if any(not row[k].strip() for k in required):
                raise ValueError("Kanonik zorunlu alan boş.")
            size += sum(len(v) for v in row.values())
            if size > MAX_CHARS:
                raise ValueError("Toplam karakter sınırı aşıldı.")
            result.append(row)
        except ValueError as exc:
            raise ValueError(f"Kayıt {index}: {exc}") from exc
    digest = hashlib.sha256(json.dumps(schema, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")).encode()).hexdigest()
    return {"schema": schema, "schema_sha256": digest, "kind": schema["kind"],
            "rows": result, "status": "draft"}


def _field(key, label, *, kind="text", required=True, description="", choices=None):
    result = dict(key=key, label=label, type=kind, required=required, description=description)
    if choices is not None:
        result["choices"] = choices
    return result


def presets():
    common = [
        _field("subject", "Ders"), _field("topic", "Konu"), _field("language", "Dil"),
        _field("source_ref", "Gerçek kaynak veya sentetik kaynak etiketi"),
        _field("goal", "Öğrenme hedefi"),
        _field("context", "Anonim öğrenci bağlamı"),
        _field("student_response", "Öğrenci yanıtı / yanılgısı"),
        _field("strategy", "Öğretim stratejisi", kind="enum",
               choices=["hint", "adaptation", "diagnosis", "guided_reasoning"]),
        _field("teacher_task", "Öğretmene verilen talimat"),
    ]
    base = {"subject": "Matematik", "topic": "Kesirler", "language": "tr",
            "source_ref": "Sentetik pedagojik örnek", "goal": "Payda eşitlemeyi anlamak",
            "context": "Anonim, kesir toplama pratiği yapan öğrenci.",
            "student_response": "1/2 + 1/3 = 2/5 olduğunu düşünüyorum.",
            "strategy": "guided_reasoning",
            "teacher_task": "Öğrencinin yanılgısını doğrudan sonuç vermeden ele al."}
    mapping = {key: key for key in ("subject", "topic", "language", "source_ref")}
    context_fields = ["goal", "context", "student_response", "strategy"]
    dialogue = {
        "id": "teacher_intervention", "version": 1, "label": "Öğretici müdahale / tek turlu SFT",
        "kind": "instruction",
        "fields": common + [
            _field("teacher_response", "Doğrulanmış öğretmen yanıtı ve takip adımı"),
        ],
        "mapping": {**mapping, "prompt": "teacher_task", "input": context_fields,
                    "completion": "teacher_response"},
    }
    preference = {
        "id": "teacher_preference", "version": 1, "label": "Pedagojik tercih / DPO",
        "kind": "preference",
        "fields": common + [
            _field("rubric", "Tercih ölçütü"),
            _field("chosen", "İnsan tarafından tercih edilen yanıt"),
            _field("rejected", "İnsan tarafından daha az uygun bulunan yanıt"),
        ],
        "mapping": {**mapping, "prompt": ["teacher_task", *context_fields, "rubric"],
                    "chosen": "chosen", "rejected": "rejected"},
    }
    return [
        {"definition": normalized_schema(dialogue), "records": [{**base,
            "teacher_response": "İki kesri aynı büyüklükte parçalara ayırmayı deneyelim. 2 ve 3 için ortak payda hangisi olabilir? Sonraki adımda kesirleri o paydayla yeniden yaz."}]},
        {"definition": normalized_schema(preference), "records": [{**base,
            "rubric": "Yanılgıyı görünür kıl; öğrencinin kendisi çözüm üretmesini destekle.",
            "chosen": "Yarım ve üçte bir farklı büyüklükte parçalar. İkisini aynı sayıda eşit parçaya nasıl dönüştürebiliriz?",
            "rejected": "Yanlış. Cevap 5/6. Bunu ezberle."}]},
    ]
