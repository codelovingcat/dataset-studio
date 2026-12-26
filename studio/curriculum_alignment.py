"""Small source-verified curriculum alignment catalog, not a grade classifier.

A match is a candidate learning outcome, not proof of a question's target grade
or source. The catalog covers only outcomes explicitly checked on MEB pages.
"""
import re

VERSION = "meb-tymm-alignment-v1"
PROGRAM_VERSION = "TYMM 2024"
GRADE = re.compile(r"(?<!\d)(1[0-2]|[1-9])\s*\.?\s*s[ıi]n[ıi]f\b", re.I)

ENTRIES = (
    dict(subject="Matematik", topic="Yüzde problemleri", grade="6",
         theme="Sayılar ve Nicelikler (2)", outcome_code="MAT.6.1.7",
         source_url="https://tymm.meb.gov.tr/ortaokul-matematik-dersi/unite/457"),
    dict(subject="Matematik", topic="Geometri · Dikdörtgen", grade="5",
         theme="Geometrik Nicelikler", outcome_code="MAT.5.4.4",
         source_url="https://tymm.meb.gov.tr/ortaokul-matematik-dersi/unite/451"),
)


def grade_from_heading(value):
    """Only explicitly labelled class numbers, never exam names or question text."""
    hits = set(GRADE.findall(value or ""))
    return hits.pop() if len(hits) == 1 else ""


def alignment(data):
    """Return a narrow curriculum candidate without filling any user fields."""
    from .ingest import key

    subject, topic = key(data.get("subject", "")), key(data.get("topic", ""))
    question = data.get("question_text", "")
    matches = []
    for entry in ENTRIES:
        if topic != key(entry["topic"]) or subject not in (
                key(entry["subject"]), "geometri" if entry["grade"] == "5" else key(entry["subject"])):
            continue
        # A topic label alone is not enough to suggest a specific outcome.
        if entry["grade"] == "6":
            if not (re.search(r"%\s*\d|\by[üu]zde\w*", question, re.I)
                    and re.search(r"\b(?:indirim|zam|fiyat|k[âa]r|zarar|kdv)\w*", question, re.I)):
                continue
        elif not (re.search(r"\bdikd[öo]rtgen\w*", question, re.I)
                  and re.search(r"\b(?:[çc]evre|alan)\w*", question, re.I)):
            continue
        matches.append(dict(entry, catalog_version=VERSION, curriculum_version=PROGRAM_VERSION,
                            status="candidate"))
    return matches
