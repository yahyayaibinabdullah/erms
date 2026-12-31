#!/usr/bin/env python3
"""Verify generated Arabic UI drafts against every approved glossary entry."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
ENGLISH = ROOT / "frontend/webui/i18n/messages.en.json"
ARABIC = ROOT / "frontend/webui/i18n/messages.ar.generated.json"
ACTION_ROLES = {"action", "action label", "imperative sentence", "action guidance", "dialog-title action"}
EXAMPLE_KEY = "code_generation.ui.precedence_examples"
REPLY_KEY = "messaging.reply.subject_prefix"
SYSTEM_HINT_KEYS = {
    "code_generation.creation.chosen_number",
    "code_generation.creation.entered_number",
    "code_generation.creation.entered_text",
    "code_generation.creation.number_example",
}
PRESERVED_TEXT = {
    EXAMPLE_KEY: frozenset({"INV-1", "UNT-1", "REG-1"}),
    REPLY_KEY: frozenset({"Re:"}),
    "spaces.ui.mo_paper": frozenset({"A4"}),
}


@dataclass(frozen=True)
class Rule:
    term: str
    source: str
    required: str
    forbidden: str | None = None
    example: str = ""


# Patterns allow ordinary Arabic agreement/definiteness while preserving the
# approved Wathiq domain concept. Context-limited glossary entries are matched
# by their complete English phrase, not by an ambiguous individual word.
RULES = (
    Rule("Wathiq", r"\bWathiq\b", r"\b[وف]?[بل]?وثق\b", r"\b[وف]?[بل]?(?:واثق|وثيق)\b", "وثق"),
    Rule("Parent aggregation", r"\bparent aggregations?\b", r"ملف[^\s]*\s+(?:ال)?حاوي"),
    Rule("Containing aggregation", r"\bcontaining aggregations?\b", r"ملف[^\s]*\s+(?:ال)?حاوي"),
    Rule("Digital component", r"\bdigital components?\b", r"(?:ال)?مكو[ّ]?ن(?:ات)?\s+(?:ال)?رقمي"),
    Rule("Sharjah Archives", r"\bSharjah Archives\b", r"دار الوثائق في إمارة الشارقة"),
    Rule("Audit Trail", r"\baudit trail\b", r"مسار التتبع"),
    Rule("Current period", r"\bcurrent period\b", r"الفترة الجارية"),
    Rule("Intermediate period", r"\bintermediate period\b", r"الفترة الوسيطة"),
    Rule("Legal Hold", r"\blegal holds?\b", r"تعليق(?:ات)?\s+(?:ال)?قانوني(?:ة)?\b", example="التعليق القانوني"),
    Rule("Records Unit", r"\bRecords Unit\b", r"وحدة الوثائق"),
    Rule("Retention Rule", r"\bretention rules?\b", r"(?:قاعدة|قواعد)\s+(?:ال)?حفظ"),
    Rule("Security Level", r"\bsecurity levels?\b", r"درج(?:ة|ات)\s+(?:ال)?سرية", r"مستو(?:ى|يات)\s+(?:ال)?سرية"),
    Rule("Selective Preservation", r"\bselective preservation\b", r"الإنتقاء"),
    Rule("Permanent Preservation", r"\bpermanent preservation\b", r"حفظ الدائم"),
    Rule("Vital record", r"\bvital record\b", r"(?:ال)?وثيقة\s+(?:ال)?حيوية\b", example="وثيقة حيوية"),
    Rule("Vital records", r"\bvital records\b", r"(?:ال)?وثائق\s+(?:ال)?حيوية\b", example="الوثائق الحيوية"),
    Rule("Checksum", r"\bchecksums?\b", r"مجموع التحقق"),
    Rule("System Administrator", r"\bSystem Administrators?\b", r"مسؤول(?:و|ي|ا)?\s+النظام"),
    Rule("Dashboard", r"\bdashboard\b", r"لوحة المعلومات"),
    Rule("Scheme", r"\b(?:classification )?schemes?\b", r"(?:نظام|نظم)\s+(?:ال)?تصنيف"),
    Rule("Classification", r"\bclassifications?\b", r"تصنيف"),
    Rule("Destruction", r"\bdestruction\b", r"إتلاف"),
    Rule("Disposition Job", r"\bdisposition jobs?\b", r"عملي(?:ة|ات)\s+(?:ال)?تصرف"),
    Rule("Destruction Job", r"\bdestruction jobs?\b", r"عملي(?:ة|ات)\s+(?:ال)?إتلاف"),
    Rule("Task", r"^Task$", r"^(?:ال)?مهمة$"),
    Rule("Tasks", r"^Tasks$", r"^(?:ال)?مهام$"),
    Rule("My Tasks", r"^My Tasks$", r"^مهامي$"),
    Rule("Role", r"^Role$", r"^الدور$"),
    Rule("Mixed (record medium)", r"^Mixed$", r"^هجين$"),
    Rule("Physical (record medium)", r"^Physical$", r"^مادي$"),
    Rule("Close (aggregation lifecycle action)", r"^Close aggregation$|^Close$", r"إغلاق"),
    Rule("Inherit", r"^Inherit$", r"يستمد"),
    Rule("Delete", r"^Delete$", r"حذف"),
    Rule("Filter", r"^Filter$", r"التصفية"),
    Rule("Title", r"^Title(?: \*)?$", r"العنوان"),
    Rule("Aggregation", r"\baggregations?\b", r"ملف", r"تجميع", "ملف/ملفات"),
    Rule("Record", r"\brecords?\b", r"وثيق|وثائق", r"سجل", "وثيقة/وثائق"),
)


def is_record_verb(source: str, role: str = "") -> bool:
    """Skip the noun check only when every use of 'record' is a verb."""
    if role in ACTION_ROLES and source.startswith("Record "):
        return not re.search(r"\brecords?\b", source[7:], re.IGNORECASE)
    remainder, verb_count = re.subn(
        r'^Record (?=external (?:approval|rejection|destruction approval)\b|'
        r'the required physical-destruction confirmation\b|the received decision\b)'
        r'|\brecord (?=the change in event history\b)', '', source, flags=re.IGNORECASE)
    return verb_count > 0 and not re.search(r'\brecords?\b', remainder, re.IGNORECASE)


def terminology_errors(definition: dict, text: str, matched: dict[str, int] | None = None) -> list[str]:
    """Check the terms in a copy. Keep the original text for display."""
    source = definition["default_text"]
    key = definition["message_key"]
    role = definition.get("grammatical_role", "")
    # Compose letters with hamza before removing vowel marks.
    target = re.sub(r"[\u0610-\u061a\u064b-\u0652\u0670\u06d6-\u06ed]", "",
                    unicodedata.normalize("NFC", text))
    failures = []
    if "قنوني" in target:
        failures.append("Legal Hold spelling → قانوني")
    if key in {"relationships.ui.aggregation", "relationships.ui.catalogue_help"} and "حاوي" in target:
        failures.append("General aggregations → الملفات")
    if key == REPLY_KEY and (source != "Re:" or text != source):
        failures.append("Reply prefix → Re:")
    if key == EXAMPLE_KEY:
        for code in sorted(PRESERVED_TEXT[key]):
            pattern = rf"(?<![\w-]){re.escape(code)}(?![\w-])"
            if len(re.findall(pattern, source)) != 1 or len(re.findall(pattern, text)) != 1:
                failures.append(f"Numbering example → {code}")
    for rule in RULES:
        if not re.search(rule.source, source, re.IGNORECASE):
            continue
        if rule.term == "Record" and is_record_verb(source, role):
            continue
        if matched is not None:
            matched[rule.term] += 1
        # The initial verb can occur before a document noun in the same instruction.
        value = target
        if rule.term == "Record" and role in ACTION_ROLES and source.startswith("Record "):
            value = target.removeprefix("سجل ")
        # Four approved numbering hints refer to the application as "the system".
        if rule.term == "Wathiq" and key in SYSTEM_HINT_KEYS:
            value = re.sub(r"\bالنظام\b", "وثق", value)
        if not re.search(rule.required, value) or (rule.forbidden and re.search(rule.forbidden, value)):
            failures.append(f"{rule.term} → {rule.example}" if rule.example else rule.term)
    return failures


def main() -> None:
    definitions = json.loads(ENGLISH.read_text(encoding="utf-8"))
    artifact = json.loads(ARABIC.read_text(encoding="utf-8"))
    translations = {item["message_key"]: item["translated_text"] for item in artifact["items"]}
    failures: list[str] = []
    matched = {rule.term: 0 for rule in RULES}
    for definition in definitions:
        source = definition["default_text"]
        target = translations[definition["message_key"]]
        for term in terminology_errors(definition, target, matched):
            failures.append(
                f"{term}: {definition['message_key']}\n"
                f"  English: {source}\n  Arabic: {target}"
            )
    if failures:
        raise SystemExit("Approved Arabic terminology violations:\n" + "\n".join(failures))
    print(
        f"Approved Arabic terminology verified across {sum(matched.values())} contextual uses "
        f"of all {len(RULES)} glossary mappings."
    )


if __name__ == "__main__":
    main()
