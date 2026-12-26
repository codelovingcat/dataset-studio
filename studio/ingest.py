"""Read untrusted source bytes into attributed, editable drafts. Never import approvals."""

import csv
import io
import json
import os
import re
import shutil
import subprocess
import uuid
import zipfile
import zlib
from pathlib import Path
from threading import Lock

from validator import norm

from .curriculum_alignment import grade_from_heading

LIMIT = 15 * 1024 * 1024
MAX_UNPACKED = 48_000_000
MAX_MEMBERS = 2000
CHUNK = 64 * 1024
MAX_ROWS = 3000
MAX_CHARS = 2_000_000
PDF_LOCK = Lock()  # PDFium is not thread-safe.
KINDS = {
    "question": "Soru çözümü",
    "curriculum": "Müfredat ve kazanım",
    "instruction": "Talimat ve yanıt",
    "preference": "Tercih karşılaştırması",
    "text": "Bilgi metni",
}
COMMON = (
    "subject",
    "topic",
    "grade",
    "difficulty",
    "program",
    "exam_year",
    "outcome_code",
    "curriculum_version",
    "family",
    "source_ref",
    "language",
    "source_id",
)
SPEC = {
    "question": ("question_text", "options", "correct_answer", "solution", "hint"),
    "curriculum": ("learning_outcome", "unit"),
    "instruction": ("prompt", "input", "completion"),
    "preference": ("prompt", "chosen", "rejected"),
    "text": ("text",),
}
ALIASES = {
    "subject": "ders|brans|course",
    "topic": "konu|alt_konu",
    "grade": "sinif|grade_level",
    "unit": "unite|tema",
    "difficulty": "zorluk|level",
    "program": "sinav|exam",
    "exam_year": "year|yil|sinav_yili",
    "family": "group_id|family_id|grup|soru_ailesi",
    "source_id": "question_id|id|curriculum_id",
    "outcome_code": "kazanim_kodu|official_outcome_code|kod",
    "source_ref": "source|kaynak|url|reference",
    "language": "dil",
    "curriculum_version": "mufredat_surumu|surum|version",
    "learning_outcome": "outcome|kazanim|ogrenme_ciktisi",
    "question_text": "question|soru|soru_metni|problem|prompt|instruction",
    "correct_answer": "answer|dogru_cevap|dogru_yanit|cevap|correct_option|yanit",
    "solution": "solution_steps|cozum|cozum_adimlari|explanation|aciklama|output",
    "options": "secenekler|siklar|choices",
    "hint": "ipucu",
    "prompt": "soru|instruction|talimat|istem|question",
    "completion": "cevap|yanit|output|answer|response",
    "input": "girdi|context",
    "text": "content|metin|icerik",
    "chosen": "tercih_edilen|iyi_yanit",
    "rejected": "reddedilen|kotu_yanit",
}
PII = re.compile(
    r"[\w.+-]{1,100}@[\w.-]{1,255}\.[a-zA-Z]{2,}|(?<!\d)(?:\+?90[ .-]?)?0?5\d{2}[ .-]?\d{3}[ .-]?\d{2}[ .-]?\d{2}(?!\d)|(?<!\d)[1-9]\d{10}(?!\d)|\bTR(?:[ ]?\d){24}\b",
    re.I,
)


def key(v):
    v = str(v).translate(str.maketrans("İıŞşĞğÜüÖöÇç", "iiSsGgUuOoCc")).lower()
    return re.sub(r"[^a-z0-9]+", "_", v).strip("_")


def clean(v, field=None):
    """Only metadata is normalized. Training content is never a fingerprint."""
    if v is None:
        return ""
    if isinstance(v, dict):
        v = "\n".join(f"{a}) {b}" for a, b in v.items())
    if isinstance(v, list):
        v = "\n".join(map(str, v))
    value = str(v)
    if "\x00" in value:
        raise ValueError("Metin geçersiz bir NUL karakteri içeriyor.")
    if field in COMMON:
        return norm(value)
    # A blank cell has no content and should not mask a populated alias/default.
    return value if value.strip() else ""


def record(row, kind, defaults, locator, raw, trigger=""):
    if not isinstance(row, dict):
        raise ValueError(f"{locator} bir nesne olmalı.")
    fields = {key(k): clean(v) for k, v in row.items()}
    if len(fields) != len(row):
        raise ValueError(f"{locator} aynı anlama gelen sütun başlıkları içeriyor.")
    data = {}
    for field in COMMON + SPEC[kind]:
        names = [field, *ALIASES.get(field, "").split("|")]
        candidates = [fields[n] for n in names if fields.get(n)]
        candidates.append(defaults.get(field))
        if kind == "question" and field in ("subject", "topic"):
            # A mixed test can signal automatic classification in a heading,
            # a spreadsheet cell, or the upload defaults. Keep real aliases.
            candidates = [v for v in candidates if v and key(v) not in ("karma", "otomatik")]
        data[field] = clean(candidates[0] if candidates else "", field)
    data["language"] = data["language"] or "tr"
    # Explicit structured grade labels such as "6. sınıf" normalize to 6.
    data["grade"] = grade_from_heading(data["grade"]) if re.fullmatch(r"(?i)(?:1[0-2]|[1-9])\s*\.?\s*s[ıi]n[ıi]f", data["grade"]) else data["grade"]
    if kind == "question" and not data["options"]:
        data["options"] = "\n".join(f"{s.upper()}) {fields[s]}" for s in "abcde" if fields.get(s))
    if kind == "instruction" and isinstance(row.get("messages"), list):
        pair = row["messages"]
        if len(pair) != 2 or [m.get("role") for m in pair] != ["user", "assistant"]:
            raise ValueError("Sohbet verisi her satırda bir kullanıcı ve bir asistan mesajı içermeli.")
        data.update(prompt=clean(pair[0].get("content")), completion=clean(pair[1].get("content")))
    if not data[SPEC[kind][0]] and trigger:
        data[SPEC[kind][0]] = clean(raw)
    if max(map(len, data.values())) > 24000 or len(raw) > 48000:
        raise ValueError(f"{locator} çok uzun. İçeriği daha küçük parçalara bölün.")
    inferred = infer_question_metadata(data) if kind == "question" else {}
    data.update(inferred)
    split = key(fields.get("split", ""))
    return dict(
        id=uuid.uuid4().hex,
        # Preserve canonical lineage separately from the editable external source ID.
        lineage_id=fields.get("id") if re.fullmatch("[0-9a-f]{32}", fields.get("id", "")) else None,
        data=data,
        location=locator,
        raw=raw,
        method=trigger or "Tablo",
        split_hint={"val": "validation", "eval": "validation"}.get(split, split),
        state="pending",
        note="",
        reviewer=None,
        editors=[],
        ai=None,
        inferred_fields=sorted(inferred),
    )


def member_size(info, compressed, budget):
    """Verify the complete stream. ZipExtFile.read() stops at the reported file_size."""
    total = crc = 0
    decoder = (
        zlib.decompressobj(-zlib.MAX_WBITS) if info.compress_type == zipfile.ZIP_DEFLATED else None
    )
    for offset in range(0, len(compressed), CHUNK):
        block = compressed[offset : offset + CHUNK]
        while block:
            if decoder is None:
                data, block = block, b""
            else:
                data = decoder.decompress(block, min(CHUNK, budget - total + 1))
                if decoder.unused_data:
                    raise ValueError("Sıkıştırılmış dosyada beklenmeyen veri var.")
                block = decoder.unconsumed_tail
            total += len(data)
            if total > budget:
                raise ValueError("Belgenin açılmış boyutu çok büyük.")
            crc = zlib.crc32(data, crc)
    if (decoder is not None and not decoder.eof) or total != info.file_size or crc != info.CRC:
        raise ValueError("Belge bütünlüğü doğrulanamadı.")
    return total


def unpack_guard(blob):
    # Bound the central directory before ZipFile allocates objects for all entries.
    if len(blob) > LIMIT or blob.count(zipfile.stringCentralDir) > MAX_MEMBERS:
        raise ValueError("Belge çok büyük veya çok fazla dosya içeriyor.")
    stream = io.BytesIO(blob)
    remaining = MAX_UNPACKED
    try:
        with zipfile.ZipFile(stream) as archive:
            files = archive.infolist()
            if not files or len(files) > MAX_MEMBERS or len({f.filename for f in files}) != len(files):
                raise ValueError("Belgede geçersiz veya yinelenen dosya adı var.")
            for info in files:
                if info.flag_bits & 1:
                    raise ValueError("Parolalı belgeler desteklenmiyor.")
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ValueError("Belgenin sıkıştırma biçimi desteklenmiyor.")
                if info.file_size > remaining:
                    raise ValueError("Belgenin açılmış boyutu çok büyük.")
                # Let zipfile validate the local header, filename and overlap. The
                # caller-owned stream is now positioned at the compressed payload.
                with archive.open(info):
                    start = stream.tell()
                    payload = memoryview(blob)[start : start + info.compress_size]
                    if len(payload) != info.compress_size:
                        raise ValueError("Eksik belge.")
                    remaining -= member_size(info, payload, remaining)
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError) as exc:
        raise ValueError("Belge arşivi doğrulanamadı.") from exc


def check_headers(header):
    names = [key(v or "") for v in header]
    if not names or not all(names) or len(set(names)) != len(names) or len(names) > 120:
        raise ValueError("Sütun başlıkları dolu ve benzersiz olmalı. En fazla 120 sütun kullanın.")
    return names


def rows(stream):
    first = next(stream, None)
    if first is None:
        return
    header = check_headers(first)
    for i, line in enumerate(stream, 2):
        if not any(x is not None and str(x).strip() for x in line):
            continue
        if len(line) != len(header):
            raise ValueError(f"Satır {i} için sütun sayısı başlıkla uyuşmuyor.")
        yield dict(zip(header, line)), f"Satır {i}"


def table(blob, ext):
    if ext == "xlsx":
        from openpyxl import load_workbook

        unpack_guard(blob)
        book = load_workbook(io.BytesIO(blob), read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in book:
                if (sheet.max_column or 0) > 120 or (sheet.max_row or 0) > MAX_ROWS + 1:
                    raise ValueError("Excel sayfası çok büyük. Yalnızca dolu hücreleri aktarın.")
                for row, where in rows(iter(sheet.values)):
                    yield row, f"{sheet.title} · {where}"
        finally:
            book.close()
        return
    source = blob.decode("utf-8-sig")
    if ext in ("csv", "tsv"):
        try:
            sep = csv.Sniffer().sniff(source[:8192], delimiters=",;\t|").delimiter
        except csv.Error:
            sep = max(",;\t|", key=source.splitlines()[0].count)
        yield from rows(csv.reader(io.StringIO(source, newline=""), delimiter=sep, strict=True))
    elif ext == "jsonl":
        for i, line in enumerate(io.StringIO(source, newline=""), 1):
            if line.strip():
                yield json.loads(line), f"Satır {i}"
    else:
        obj = json.loads(source)
        if isinstance(obj, dict):
            obj = obj.get("records", [obj])
        if not isinstance(obj, list):
            raise ValueError("JSON bir kayıt veya kayıt dizisi olmalı.")
        for i, row in enumerate(obj, 1):
            yield row, f"Kayıt {i}"


def ocr(image):
    engine = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")
    if not engine:
        raise ValueError("Tarama için Tesseract gerekli. Türkçe dil paketini kurun veya metin yükleyin.")
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="PNG")
    languages = os.getenv("OCR_LANG", "tur+eng")
    try:
        result = subprocess.run(
            [engine, "stdin", "stdout", "-l", languages],
            input=buf.getvalue(),
            capture_output=True,
            timeout=35,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("OCR başarısız. Tesseract kurulumunu ve dil paketlerini kontrol edin.") from exc
    if b"Failed loading language" in result.stderr:
        raise ValueError("OCR dili eksik. Tesseract dil paketlerini veya OCR_LANG ayarını kontrol edin.")
    return result.stdout.decode("utf-8").strip()


def pages(blob, ext):
    if ext in ("txt", "md"):
        yield blob.decode("utf-8-sig"), "Metin", "Metin"
    elif ext == "docx":
        from docx import Document

        unpack_guard(blob)
        doc = Document(io.BytesIO(blob))
        parts = [p.text for p in doc.paragraphs]
        parts += [" | ".join(c.text for c in r.cells) for t in doc.tables for r in t.rows]
        yield "\n".join(parts), "Belge", "Word"
    elif ext == "pdf":
        import pypdfium2 as pdf
        from pypdf import PdfReader

        source = PdfReader(io.BytesIO(blob))
        if source.is_encrypted or len(source.pages) > 120:
            raise ValueError("Şifresiz ve en fazla 120 sayfalık bir PDF seçin.")
        for i, page in enumerate(source.pages):
            text = page.extract_text() or ""
            method = "PDF"
            if not text.strip():
                with PDF_LOCK:
                    doc = pdf.PdfDocument(blob)
                    try:
                        p = doc[i]
                        image = p.render(scale=min(3, 2600 / max(p.get_size()))).to_pil().copy()
                    finally:
                        doc.close()
                text, method = ocr(image), "OCR"
            if not text.strip():
                raise ValueError(f"Sayfa {i + 1} okunamadı. Boş sayfayı çıkarın veya taramayı düzeltin.")
            yield text, f"Sayfa {i + 1}", method
    elif ext in ("jpeg", "jpg", "png", "webp"):
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(blob)) as img:
            if img.width * img.height > 20000000:
                raise ValueError("Görsel 20 megapikseli geçemez.")
            yield ocr(ImageOps.exif_transpose(img)), "Görsel", "OCR"
    else:
        raise ValueError("Bu dosya uzantısı desteklenmiyor.")


QUESTION = r"(?im)^[ \t]*(?:(?:soru|question)[ \t]*(?:\d+[ \t]*)?[:：.)-]|\d{1,4}[.)](?![ \t]+s[ıi]n[ıi]f\b)[ \t]+)"
LABELED_QUESTION = r"(?im)^[ \t]*soru[ \t]*(?:\d+[ \t]*)?[:：]"
MARK = re.compile(
    r"(?im)^[ \t]*(ders|konu|sınıf|soru(?:[ \t]*\d+)?|cevap|doğru cevap|çözüm|ipucu|kazanım|öğrenme çıktısı|yanıt|talimat|tercih edilen|reddedilen)[ \t]*[:：][ \t]?"
)


def sections(text, kind):
    # Scan line starts once per pattern. Whitespace in a marker cannot span lines.
    pattern = {
        "question": QUESTION,
        "curriculum": r"(?m)^[A-ZÇİĞÖŞÜ]{2,10}\.\d+\.\d+",
        "instruction": r"(?im)^[ \t]*Talimat[ \t]*[:：]",
        "preference": r"(?im)^[ \t]*Talimat[ \t]*[:：]",
    }.get(kind)
    if kind == "question" and re.search(LABELED_QUESTION, text):
        pattern = LABELED_QUESTION
    start = 0
    if pattern and re.search(pattern, text):
        for m in re.finditer(pattern, text):
            # Leading lesson/topic labels belong to the first question.
            if (
                start == 0
                and kind == "question"
                and all(
                    not line.strip() or re.match(r"(?i)^[ \t]*(?:ders|konu|sınıf)[ \t]*[:：]", line)
                    for line in io.StringIO(text[: m.start()])
                )
            ):
                continue
            if m.start() > start:
                yield text[start : m.start()].removesuffix("\n").removesuffix("\r")
            start = m.start()
    else:
        for m in re.finditer(r"\r?\n[ \t]*\r?\n", text):
            yield text[start : m.start()]
            start = m.end()
    yield text[start:]


# Conservative local suggestions: no external model, no invented curriculum codes.
TOPIC_RULES = (
    ("Matematik", "Türev", r"\bt[üu]rev\w*"),
    ("Matematik", "İntegral", r"\bintegral\w*|∫"),
    ("Matematik", "Limit", r"\blimit\w*|\blim\b"),
    ("Matematik", "Logaritma", r"\blog(?:aritma\w*|[₀-₉0-9]+)?\b"),
    ("Matematik", "Trigonometri", r"\b(?:trigonometr\w*|sin|cos|tan|cot|sin[üu]s\w*|kosin[üu]s\w*)\b"),
    ("Matematik", "Polinomlar", r"\bpolinom\w*"),
    ("Matematik", "Diziler", r"\b(?:aritmetik|geometrik)\s+dizi\w*"),
    ("Matematik", "Permütasyon ve kombinasyon", r"\b(?:perm[üu]tasyon|kombinasyon)\w*"),
    ("Matematik", "İkinci dereceden denklemler", r"\b(?:ikinci|2\.)\s+dereceden\s+(?:bir\s+)?denklem\w*|\bdiskriminant\w*"),
    ("Matematik", "Geometri · Dikdörtgen", r"\bdikd[öo]rtgen\w*"),
    ("Matematik", "Geometri · Üçgenler", r"\b[üu][çc]gen\w*"),
    ("Matematik", "Geometri · Çember ve daire", r"\b(?:[çc]ember|daire|yar[ıi][çc]ap)\w*"),
    ("Matematik", "Olasılık", r"\b(?:olas[ıi]l[ıi][kğg]|ihtimal)\w*"),
    ("Matematik", "Aritmetik ortalama", r"\b(?:aritmetik\s+ortalama|ortalamas[ıi])\w*"),
    ("Matematik", "Fonksiyonlar", r"\bfonksiyon\w*|\bf\s*\(\s*x\s*\)"),
    ("Matematik", "Yüzde problemleri", r"%\s*\d|\by[üu]zde\w*|\bindirim\w*"),
    ("Matematik", "Oran ve orantı", r"\b(?:oran[ıi]?|orant[ıi])\b"),
    ("Matematik", "Hareket problemleri", r"\b(?:km/saat|km/sa|h[ıi]zla|yolculuk|sabit\s+h[ıi]z)\b"),
    ("Matematik", "Birinci dereceden denklemler", r"\b(?:birinci|1\.)\s+dereceden\s+(?:bir\s+)?denklem\w*|\b\d+\s*x\s*[+\-−=]"),
    ("Matematik", "Üslü ifadeler", r"\b[üu]sl[üu]\w*|\b[üu]s(?:s[üu])?\b|(?<!\w)\d+(?:[²³]|\^[0-9])"),
    ("Matematik", "Köklü ifadeler", r"\bkarek[öo]k\w*|\bk[öo]kl[üu]\s+ifade|√"),
    ("Matematik", "Kesirler", r"\bkesir\w*|\bpayda\w*"),
    ("Matematik", "Kümeler", r"\bk[üu]me\w*|\bkesi[şs]im\w*"),
    ("Türkçe", "Yazım kuralları", r"\byaz[ıi]m\s+(?:yanl[ıi][şs]|kural|hata)\w*"),
    ("Türkçe", "Noktalama işaretleri", r"\bnoktalama\s+i[şs]aret\w*"),
    ("Türkçe", "Fiilimsi", r"\bfiilimsi\w*"),
    ("Fizik", "Kuvvet ve hareket", r"\b(?:ivme|net\s+kuvvet|s[üu]rt[üu]nme\s+kuvvet)\w*"),
    ("Fizik", "Optik", r"\b(?:mercek|[ıi][şs][ıi][ğg][ıi]n\s+k[ıi]r[ıi]lmas[ıi]|yans[ıi]ma\s+a[çc][ıi]s[ıi])\w*"),
    ("Kimya", "Asitler ve bazlar", r"\b(?:pH|asitler|bazlar|n[öo]tralle[şs]me)\b"),
    ("Biyoloji", "Kalıtım", r"\b(?:genotip|fenotip|heterozigot|homozigot)\w*"),
    ("Biyoloji", "Fotosentez", r"\bfotosentez\w*"),
    ("Coğrafya", "İklim", r"\b(?:iklim|ya[ğg][ıi][şs]\s+rejimi)\w*"),
    ("Tarih", "Millî Mücadele", r"\b(?:Amasya\s+Genelgesi|Erzurum\s+Kongresi|Kurtulu[şs]\s+Sava[şs][ıi])\w*"),
    ("Türkçe", "Sözcükte anlam", r"\b(?:e[şs]\s+anlam|z[ıi]t\s+anlam|mecaz\s+anlam)\w*"),
    ("Türkçe", "Paragraf", r"\b(?:paragraf|ana\s+d[üu][şs][üu]nce)\w*"),
    ("Fizik", "Elektrik", r"\b(?:voltaj|elektrik\s+ak[ıi]m[ıi]|ohm)\w*"),
    ("Kimya", "Atom ve periyodik sistem", r"\b(?:periyodik\s+tablo|atom\s+numaras[ıi]|proton)\w*"),
    ("Biyoloji", "Hücre", r"\b(?:mitokondri|ribozom|h[üu]cre\s+zar[ıi])\w*"),
)
TOPIC_RULES = tuple((s, t, re.compile(p, re.I)) for s, t, p in TOPIC_RULES)


def infer_question_metadata(data):
    """Fill missing metadata only; ambiguous and unknown questions stay pending."""
    subject, topic = data.get("subject", ""), data.get("topic", "")
    if topic:
        if subject:
            return {}
        subjects = {s for s, t, _ in TOPIC_RULES if key(t) == key(topic)}
        return {"subject": subjects.pop()} if len(subjects) == 1 else {}
    question = data.get("question_text", "")
    selected = key(subject)
    hits = [(s, t) for s, t, pattern in TOPIC_RULES
            if (not selected or selected == key(s) or
                (selected == "geometri" and t.startswith("Geometri ·"))) and pattern.search(question)]
    # A linear term in x² - 5x + 6 does not make the equation linear.
    powers = re.findall(r"(?i)(?<![a-z])x[ \t]*(\^[ \t]*\d+|[²³⁴⁵⁶⁷⁸⁹])", question)
    if powers:
        hits = [(s, t) for s, t in hits if t != "Birinci dereceden denklemler"]
        if (not hits and selected in ("", "matematik")
                and all(p == "²" or p[1:].strip() == "2" for p in powers)
                and re.search(r"(?i)\bdenklem\w*|=[ \t]*0\b", question)):
            hits.append(("Matematik", "İkinci dereceden denklemler"))
    # Avoid tagging incidental f(x), powers or linear terms ahead of an explicit calculus topic.
    topics = {t for _, t in hits}
    if topics & {"Türev", "İntegral", "Limit", "Polinomlar", "İkinci dereceden denklemler"}:
        hits = [(s, t) for s, t in hits if t not in {
            "Fonksiyonlar", "Birinci dereceden denklemler", "Üslü ifadeler"}]
    elif "Fonksiyonlar" in topics:
        hits = [(s, t) for s, t in hits if t != "Birinci dereceden denklemler"]
    if len(hits) != 1:
        return {}
    inferred_subject, topic = hits[0]
    return {"topic": topic, **({"subject": inferred_subject} if not subject else {})}


# Recognizable document furniture only. Full original is stored for review.
QUESTION_HEADER = re.compile(
    r"(?im)^[ \t]*(?:(?:TYT|AYT|LGS|DGS|KPSS)[ \t]+(?:Matematik|Türkçe|Fizik|Kimya|Biyoloji)[ \t]*"
    r"|(?:1[0-2]|[1-9])\.?[ \t]+s[ıi]n[ıi]f[ \t]+(?:Matematik|Türkçe|Fizik|Kimya|Biyoloji|Geometri|Fen Bilimleri)"
    r"|(?:Çözümlü[ \t]+)?Çalışma[ \t]+k[âa]ğıdı[^\r\n?]*"
    r"|Kaynak(?:[ \t]+referansı)?[ \t]*:[^\r\n?]*"
    r"|Sayfa[ \t]+\d+(?:[ \t]*/[ \t]*\d+)?)[ \t]*\r?$"
)


# Restrict extra title recognition to the preamble of a marked question.
# The same words can be real content in a question, quote or solution.
TEST_TITLE = re.compile(
    r"(?i)(?:[\w /–—·#-]*\b(?:testi|test|deneme(?:si)?|sınavı|quiz|sorular[ıi]?|soru bankası|başlık)\b"
    r"(?:[ \t]*[-–—:·|#(]?[ \t]*\d{1,4}(?:[ \t]+soru)?\)?)?"
    r"|(?:\d{4}[ \t]+)?(?:TYT|AYT|YKS|LGS|DGS|KPSS|YDT)(?:[ \t]+(?:temel[ \t]+)?"
    r"(?:matematik|geometri|türkçe|fizik|kimya|biyoloji|fen bilimleri|sosyal bilimler))?"
    r"|(?:test|deneme|başlık)(?:[ \t]+\d+)?[ \t]*[:–—-][ \t]*[\w /–—·-]+)"
)


TOPIC_TITLES = {key(t) for _, t, _ in TOPIC_RULES} | {"uslu_sayilar", "koklu_sayilar"}


def question_preamble(text):
    first = re.search(LABELED_QUESTION, text) or re.search(QUESTION, text)
    # A numbered test title is safe to separate when numbering restarts at question 1.
    title = re.match(r"[ \t]*\d{1,3}[.)][ \t]+([^\r\n]{1,160})\r?\n", text)
    if title and TEST_TITLE.fullmatch(title[1].strip()):
        following = re.compile(QUESTION).search(text, title.end())
        if following and re.fullmatch(r"(?i)\s*(?:soru\s*)?1\s*[:：.)-]\s*", following[0]):
            first = following
    if not first or not 0 < first.start() <= 1500:
        return "", {}, text
    prefix = text[:first.start()]
    labels = {}
    for line in prefix.splitlines():
        line = line.strip()
        if not line or QUESTION_HEADER.fullmatch(line):
            continue
        label = re.fullmatch(r"(?i)(ders|konu|sınıf)[ \t]*[:：][ \t]*(.+)", line)
        if label:
            labels[key(label[1])] = label[2]
        else:
            line = line.lstrip("# ").strip()
            if len(line) > 160 or not (
                TEST_TITLE.fullmatch(line)
                or (re.fullmatch(r"[\w ·-]+", line) and key(line) in TOPIC_TITLES)
                or (title and line == title[0].strip() and TEST_TITLE.fullmatch(title[1].strip()))
            ):
                return "", {}, text
    return prefix, labels, text[first.start():]


def blocks(text, kind):
    prefix, labels = "", {}
    if kind == "question":
        prefix, labels, text = question_preamble(text)
    for part in sections(text, kind):
        if not part.strip():
            continue
        if len(part) > 48000:
            raise ValueError("Kayıt çok uzun. İçeriği daha küçük parçalara bölün.")
        original = prefix + part
        if kind == "question":
            cleaned = QUESTION_HEADER.sub("", part)
            if cleaned != part:
                part = cleaned.strip("\r\n")
            if not part.strip():
                continue
        fields = labels
        prefix, labels = "", {}
        if kind == "text":
            fields["text"] = part
        else:
            matches = list(MARK.finditer(part))
            content = (
                part[: matches[0].start()].removesuffix("\n").removesuffix("\r") if matches else part
            )
            if content.strip():
                fields[SPEC[kind][0]] = re.sub(r"^[ \t]*\d+[.)][ \t]+", "", content)
            for i, m in enumerate(matches):
                name = re.sub(r"_?\d+$", "", key(m[1]))
                end = matches[i + 1].start() if i + 1 < len(matches) else None
                value = part[m.end() : end]
                if end is not None:
                    value = value.removesuffix("\n").removesuffix("\r")
                value = re.sub(r"^\r?\n", "", value)
                fields[name] = value
            if kind == "curriculum":
                match = re.match(
                    r"^([A-ZÇİĞÖŞÜ]{2,10}(?:\.\d+){2,})\.?(?:[ \t]+|\r?\n)(.+)", part, re.S
                )
                if match:
                    fields.update(outcome_code=match[1], learning_outcome=match[2])
            if kind == "question":
                field = "soru" if "soru" in fields else "question_text"
                q = fields.get(field, "")
                choices = re.search(r"(?<!\S)A[.)]", q)
                if choices and re.search(r"\sB[.)]", q):
                    fields[field], fields["options"] = (
                        q[: choices.start()].rstrip(),
                        q[choices.start() :],
                    )
        if kind == "question":
            field = "soru" if "soru" in fields else "question_text"
            if field in fields:
                fields[field] = re.sub(r"(?i)^[ \t]*soru[ \t]+\d+[ \t]*[.)-][ \t]*", "", fields[field])
        yield fields, original


def parse(name, blob, kind, defaults):
    ext = Path(name).suffix.lower().lstrip(".")
    if kind not in KINDS or not blob or len(blob) > LIMIT:
        raise ValueError("Türü kontrol edin. Dosya boş olmamalı ve 15 MB sınırını aşmamalı.")
    results, size = [], 0

    def add(row, loc, raw, method="", page_grade=""):
        nonlocal size
        size += len(raw)
        if len(results) >= MAX_ROWS or size > MAX_CHARS:
            raise ValueError("Tek yüklemede en fazla 3.000 kayıt ve 2 milyon karakter işlenebilir.")
        item = record(row, kind, defaults, loc, raw, method)
        if kind == "question" and not item["data"]["grade"]:
            grade = page_grade or grade_from_heading(Path(name).stem.replace("_", " ").replace("-", " "))
            if grade:
                item["data"]["grade"] = grade
                item["inferred_fields"] = sorted(set(item["inferred_fields"]) | {"grade"})
        results.append(item)

    try:
        if ext in ("csv", "tsv", "json", "jsonl", "xlsx"):
            for row, loc in table(blob, ext):
                add(row, loc, json.dumps(row, ensure_ascii=False, default=str))
        else:
            for text, loc, method in pages(blob, ext):
                # Only a recognized explicit heading is a page-wide grade hint.
                first = next((line.strip() for line in text.splitlines() if line.strip()), "")
                page_grade = grade_from_heading(first) if QUESTION_HEADER.fullmatch(first) else ""
                for i, (fields, raw) in enumerate(blocks(text, kind), 1):
                    add(fields, f"{loc} · {i}", raw, method, page_grade)
    except UnicodeDecodeError as exc:
        raise ValueError("Lütfen metni UTF-8 olarak kaydedin.") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON okunamadı. {exc.colno}. sütun yakınındaki biçimi kontrol edin.") from exc
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(
            "Belgeyi okuyamadım. Biçimi, sütunları ve dosya bütünlüğünü kontrol edin."
        ) from exc
    if results and not any(r["data"][SPEC[kind][0]] for r in results):
        label = SPEC[kind][0]
        raise ValueError(
            f"Hiçbir kayıtta {label} bulunamadı. İçerik türünü ve CSV şablonunu kontrol edin."
        )
    if not results:
        if ext in ("csv", "tsv", "xlsx"):
            raise ValueError("Tabloda veri satırı yok. Boş şablon yalnızca sütun adlarını içerir. "
                             "Başlıkların altına kayıt ekleyin veya dolu CSV örneğini inceleyin.")
        raise ValueError("Okunabilir kayıt bulunamadı.")
    return results


def match_answers(rows, name, blob):
    """Attach a supplemental answer table by stable source ID, never by row position."""
    ext = Path(name).suffix.lower().lstrip(".")
    if not blob or ext not in {"csv", "tsv", "xlsx", "json", "jsonl"}:
        raise ValueError("Cevap anahtarı CSV, TSV, XLSX, JSON veya JSONL olmalı.")
    by_id = {r["data"]["source_id"]: r for r in rows}
    if "" in by_id or len(by_id) != len(rows):
        raise ValueError("Eşleme için her soruda benzersiz question_id gerekli.")
    seen = set()
    try:
        for data, where in table(blob, ext):
            raw = json.dumps(data, ensure_ascii=False, default=str)
            row = record(data, "question", {}, where, raw)["data"]
            source_id = row["source_id"]
            if source_id not in by_id or source_id in seen:
                raise ValueError(f"{where} · Cevap anahtarında yinelenen veya tanımsız question_id.")
            if not row["correct_answer"]:
                raise ValueError(f"{where} · Doğru cevap eksik.")
            seen.add(source_id)
            item = by_id[source_id]
            for field in ("correct_answer", "solution", "hint"):
                if row[field]:
                    if item["data"][field] and item["data"][field] != row[field]:
                        raise ValueError(f"{where} · Cevap anahtarı sorudaki bilgiyle çelişiyor.")
                    item["data"][field] = row[field]
            item["raw"] += "\nCevap anahtarı · " + where + "\n" + raw
            item["location"] += " / Anahtar · " + where
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Cevap anahtarı okunamadı.") from exc
    if len(seen) != len(rows):
        raise ValueError("Cevap anahtarında eksik soru var. question_id değerlerini kontrol edin.")


def preview(name, blob, page):
    """Return raster pixels only. Do not embed untrusted PDFs or uploaded active content."""
    from PIL import Image, ImageOps

    ext = Path(name).suffix.lower()
    if ext == ".pdf":
        import pypdfium2 as pdf

        with PDF_LOCK:
            doc = pdf.PdfDocument(blob)
            try:
                if not 1 <= page <= len(doc):
                    raise ValueError("Sayfa bulunamadı.")
                p = doc[page - 1]
                raster = p.render(scale=min(3, 2400 / max(p.get_size()))).to_pil().copy()
            finally:
                doc.close()
    elif ext in {".jpeg", ".jpg", ".png", ".webp"}:
        with Image.open(io.BytesIO(blob)) as source:
            if source.width * source.height > 20_000_000:
                raise ValueError("Görsel çok büyük.")
            raster = ImageOps.exif_transpose(source)
            raster.thumbnail((2400, 2400))
    else:
        raise ValueError("Yalnızca PDF ve görseller için önizleme var.")
    buf = io.BytesIO()
    raster.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()
