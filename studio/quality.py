"""Deterministic split assignment, structural checks and review-time hints."""

import hashlib
import re
import unicodedata
from collections import defaultdict
from fractions import Fraction

from validator import SPLITS, norm

from .ingest import PII, SPEC
from .curriculum_alignment import alignment

REQUIRED = {
    "question": ("question_text", "correct_answer", "solution"),
    "curriculum": ("learning_outcome", "grade", "curriculum_version"),
    "instruction": ("prompt", "completion"),
    "preference": ("prompt", "chosen", "rejected"),
    "text": ("text",),
}
LABELS = {
    "subject": "Ders",
    "topic": "Konu",
    "language": "Dil",
    "grade": "Sınıf",
    "outcome_code": "Kazanım kodu",
    "difficulty": "Zorluk",
    "program": "Program",
    "exam_year": "Sınav yılı",
    "family": "Varyant grubu",
    "source_ref": "Kaynak",
    "source_id": "Kaynak kayıt kodu",
    "curriculum_version": "Müfredat sürümü",
    "question_text": "Soru",
    "options": "Seçenekler",
    "correct_answer": "Doğru cevap",
    "solution": "Çözüm",
    "hint": "İpucu",
    "learning_outcome": "Öğrenme çıktısı",
    "unit": "Ünite",
    "input": "Ek bağlam",
    "prompt": "Talimat",
    "completion": "Yanıt",
    "chosen": "Tercih edilen yanıt",
    "rejected": "Diğer yanıt",
    "text": "Metin",
}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def canonical(s):
    # NFC preserves superscripts and case-sensitive math notation.
    return norm(unicodedata.normalize("NFC", s)).strip()


def math_mismatch(data):
    expr = re.fullmatch(
        r"(-?\d{1,10})\s*([+*/×÷−-])\s*(-?\d{1,10})\s*(?:(?:=|kaçtır)\s*)?\??",
        data["question_text"].strip(),
        re.I,
    )
    answer = data["correct_answer"].strip().replace(",", ".")
    if not expr or not re.fullmatch(r"-?\d{1,20}(?:[./]\d{1,12})?", answer):
        return False
    a, b = int(expr[1]), int(expr[3])
    op = expr[2]
    try:
        expected = (
            a + b if op == "+" else a - b if op in "-−" else a * b if op in "*×" else Fraction(a, b)
        )
        return Fraction(answer) != expected
    except ZeroDivisionError:
        return True


def lock_keys(kind, rid, data, lineage_id=None):
    """Keep the old family/content/source keys alongside an immutable Studio ID."""
    text = canonical(data[SPEC[kind][0]] + " " + data.get("input", ""))
    content = "c:" + digest(text)
    family = "f:" + digest(canonical(data["family"])) if data["family"] else content
    keys = [family, content, "row:" + rid]
    if lineage_id:
        keys.append("row:" + lineage_id)
    if source := data.get("source_id"):
        keys.append("id:" + digest(source))
        # Older canonical imports may only have the Studio ID in source_id.
        if not lineage_id and re.fullmatch("[0-9a-f]{32}", source):
            keys.append("row:" + source)
    return keys


def bind_split(history, keys, split):
    if split not in SPLITS or any(history.get(k, split) != split for k in keys):
        raise ValueError("Bölüm kilitleri çelişiyor. Önceki sürümleri kontrol edin.")
    history.update(dict.fromkeys(keys, split))


def inspect(dataset):
    """A rejected record is kept for provenance but never influences active splits."""
    rows = dataset["rows"]
    kind = dataset["kind"]
    exact, ids, families = defaultdict(list), defaultdict(list), defaultdict(list)
    history = dataset.get("locks", {})
    near = defaultdict(list)
    for i, r in enumerate(rows, 1):
        d = r["data"]
        err, warn = [], []
        r.update(number=i, errors=err, warnings=warn, split="", keys=[])
        r["curriculum_alignment"] = alignment(d) if kind == "question" else []
        if r["state"] == "rejected":
            continue
        for k in ("subject", "topic", "language", "source_ref", *REQUIRED[kind]):
            if not canonical(d[k]):
                err.append(f"{LABELS[k]} eksik")
        if d["grade"] and d["grade"] not in {str(n) for n in range(1, 13)}:
            err.append("Sınıf 1–12 aralığında olmalı")
        if d["exam_year"] and not re.fullmatch(r"[12]\d{3}", d["exam_year"]):
            err.append("Sınav yılı dört basamaklı olmalı")
        if not r["rights"]:
            err.append("Kaynak kullanım izni doğrulanmadı")
        if r.get("inferred_fields"):
            warn.append("Otomatik alan önerilerini kontrol edin")
        if PII.search("\n".join(d.values())):
            err.append("Olası kişisel veri")
        if any("�" in v for v in d.values()):
            err.append("Bozuk karakter")
        if r["method"] == "OCR":
            warn.append("OCR metnini aslıyla karşılaştırın")
        if kind == "question":
            if math_mismatch(d):
                err.append("İşlem sonucu uyuşmuyor")
            answer = d["correct_answer"].strip()
            if re.fullmatch("[A-E]", answer):
                if not d["options"].strip():
                    err.append("Şık harfi var, seçenekler eksik")
                elif not re.search(r"(?<!\w)" + answer + r"\s*[\).:-]", d["options"]):
                    err.append("Cevap seçeneklerde bulunamadı")
        if kind == "preference" and canonical(d["chosen"]) == canonical(d["rejected"]):
            err.append("İki yanıt aynı")
        if kind == "curriculum" and not d["outcome_code"]:
            warn.append("Kazanım kodunu kaynaktan kontrol edin")
        if r["split_hint"] and r["split_hint"] not in SPLITS:
            err.append("Geçersiz veri bölümü")
        text = canonical(d[SPEC[kind][0]] + " " + d.get("input", ""))
        r["keys"] = lock_keys(kind, r["id"], d, r.get("lineage_id"))
        family, identity = r["keys"][:2]
        exact[identity].append(r)
        if d["source_id"]:
            ids[d["source_id"]].append(r)
        families[family].append(r)
        if len(text) >= 20:
            words = set(re.findall(r"\w+|[+*/^=−-]", text.casefold()))
            nearby = near[" ".join(re.findall(r"\w+", text.casefold())[:3])]
            for other, tokens in nearby[-40:]:
                if (
                    other["keys"][1] != identity
                    and len(words & tokens) / max(1, len(words | tokens)) >= 0.8
                ):
                    warn.append(f"Benzer metin · #{other['number']}. Varyant grubunu kontrol edin")
                    break
            nearby.append((r, words))

    for values in ids.values():
        if len(values) > 1:
            for r in values:
                r["errors"].append("Kaynak kayıt kodu tekrar ediyor")
    splits = {}
    auto = []
    for family, values in families.items():
        assigned = {r["split_hint"] for r in values if r["split_hint"] in SPLITS}
        assigned.update(history[k] for r in values for k in r["keys"] if k in history)
        if len(assigned) > 1 or not assigned.issubset(SPLITS):
            for r in values:
                r["errors"].append("Bölümler arası sızıntı · grup veya eski sürüm")
            splits[family] = ""
        elif assigned:
            splits[family] = next(iter(assigned))
        else:
            auto.append(family)
    # Fill underrepresented partitions while respecting explicit and previously released groups.
    counts = {k: list(splits.values()).count(k) for k in SPLITS}
    n = len(families)
    hold = max(1, round(n * 0.1)) if n >= 3 else 0
    goals = dict(train=n - 2 * hold, validation=hold, test=hold)
    for family in sorted(auto):
        split = max(SPLITS, key=lambda s: goals[s] - counts[s])
        counts[split] += 1
        splits[family] = split
    for family, values in families.items():
        for r in values:
            r["split"] = splits[family]
    for values in exact.values():
        if len(values) > 1:
            for r in values:
                r["errors"].append(
                    "Aynı içerik birden fazla bölümde"
                    if len({v["split"] for v in values}) > 1
                    else "Yinelenen içerik"
                )
    return rows


def overview(rows):
    active = [r for r in rows if r["state"] != "rejected"]
    return dict(
        total=len(rows),
        rejected=len(rows) - len(active),
        issues=sum(bool(r["errors"]) for r in active),
        warnings=sum(bool(r["warnings"]) for r in active),
        pending=sum(r["state"] == "pending" and not r["errors"] for r in active),
        pending_total=sum(r["state"] == "pending" for r in active),
        approved=sum(r["state"] == "approved" and not r["errors"] for r in active),
        **{k: sum(r["split"] == k for r in active) for k in SPLITS},
    )
