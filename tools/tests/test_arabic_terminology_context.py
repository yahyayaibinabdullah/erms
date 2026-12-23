import json
from hashlib import sha256

import pytest

from frontend.webui.scripts.check_approved_arabic_terminology import EXAMPLE_KEY, REPLY_KEY, is_record_verb
from tools.generate_arabic_ui_drafts import OUTPUT, SOURCE, SPEC, digest, terminology_bytes, validate


@pytest.mark.parametrize('text', [
    'Record external approval', 'Record external rejection',
    'Record external destruction approval',
    'Record the required physical-destruction confirmation before proceeding.',
    'Record the received decision against this request.',
    'Wathiq will issue an identifier and record the change in event history.',
])
def test_imperative_record_is_not_the_glossary_noun(text):
    assert is_record_verb(text)


@pytest.mark.parametrize('text', ['Record', 'Record number', 'Record external identifier', 'Records', 'Create record',
                                  'Select a record and record the change in event history.'])
def test_record_noun_stays_subject_to_approved_terminology(text):
    assert not is_record_verb(text)


def check(source, target, key="example"):
    definition = {"message_key": key, "default_text": source}
    candidate = {"message_key": key, "translated_text": target, "quality_flags": []}
    validate([definition], [candidate])
    assert candidate["translated_text"] == target


@pytest.mark.parametrize(("source", "target"), [
    ("Continue to Wathiq", "المتابعة إلى وثق"),
    ("Parent aggregations", "المِلفّات الحاوية"),
    ("Aggregations", "المِلَفّات"),
    ("Vital record", "وثيقة حيوية"),
    ("{count} vital records", "{count} من الوثائق الحيوية"),
    ("Legal hold", "التعليق القانوني"),
    ("Effective legal holds", "حالات تعليق قانوني سارية"),
])
def test_contextual_arabic_and_marks_are_preserved(source, target):
    check(source, target)


@pytest.mark.parametrize(("source", "target"), [
    ("Wathiq", "وَاثِق"),
    ("Wathiq", "وثيق"),
    ("Parent aggregations", "الملفات"),
    ("Vital record", "الوثائق الحيوية"),
    ("Vital records", "الوثائق الهيوية"),
    ("Vital records", "وثيقة حيوية"),
    ("Legal hold", "التعليق القنوني"),
    ("Edit hold", "تعديل التعليق القنوني"),
    ("{count} vital records", "الوثائق الحيوية"),
])
def test_incorrect_term_number_or_placeholder_fails(source, target):
    with pytest.raises(ValueError):
        check(source, target)


def test_numbering_hint_does_not_exempt_other_application_names():
    hint = "code_generation.creation.chosen_number"
    check("Wathiq", "النظام", hint)
    with pytest.raises(ValueError, match="Wathiq"):
        check("Wathiq", "النظام واثق", hint)
    with pytest.raises(ValueError, match="Wathiq"):
        check("Wathiq", "النظام", "code_generation.creation.other")


@pytest.mark.parametrize("key", ["relationships.ui.aggregation", "relationships.ui.catalogue_help"])
def test_general_relationships_do_not_require_a_parent(key):
    check("Aggregations", "الملفات", key)
    with pytest.raises(ValueError, match="General aggregations"):
        check("Aggregations", "المِلفّات الحاوية", key)


def test_reply_prefix_is_an_exact_exception():
    check("Re:", "Re:", REPLY_KEY)
    with pytest.raises(ValueError, match="Reply prefix"):
        check("Re:", "رد:", REPLY_KEY)
    with pytest.raises(ValueError, match="unchanged English"):
        check("Re:", "Re:")


def test_numbering_examples_preserve_only_the_approved_identifiers():
    source = "Use INV-1, UNT-1 and REG-1."
    arabic = "استخدم INV-1، ثم UNT-1، ثم REG-1."
    check(source, arabic, EXAMPLE_KEY)
    with pytest.raises(ValueError, match="unexplained Latin"):
        check(source, arabic)
    for invalid in [arabic.replace("UNT-1", "INV-1"), arabic.replace("INV-1", "INV-2"),
                    arabic + " other", arabic + " {number}", source]:
        with pytest.raises(ValueError):
            check(source, invalid, EXAMPLE_KEY)


def test_complete_arabic_catalogue_and_glossary_hashes():
    artifact = json.loads(OUTPUT.read_bytes())
    assert artifact["specification_sha256"] == digest(SPEC)
    assert artifact["terminology_sha256"] == sha256(terminology_bytes(SPEC.read_text())).hexdigest()
    assert artifact["catalogue_sha256"] == digest(SOURCE)
    validate(json.loads(SOURCE.read_bytes()), artifact["items"])
