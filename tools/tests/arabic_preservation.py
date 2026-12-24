"""Check Arabic catalogue changes against the previous reviewed text."""

from collections import defaultdict
from datetime import datetime
from hashlib import sha256
import json


# Each digest covers the ordered keys and the exact old and new Arabic text.
# A review label alone does not permit a change to published translations.
APPROVED_BATCHES = {
    "User approval of the Arabic terminology review, 23 December 2026":
        "85eea2ce44f88529f8417253d50dd92558a70f53b8d016ff2d88a9c1454580c0",
    "User approval of the 20 legal hold spelling corrections, 23 December 2026":
        "a8a91f55d11abb0d097cd7a71c33dda36b7bb4f9f654cd42ea3a74d5bd3377b9",
}

RETIRED_DRAFTS = {
    "spaces.ui.req_filter",
    "spaces.ui.req_handle_selected",
    "spaces.ui.req_no_common_action",
    "spaces.ui.req_open",
    "spaces.ui.req_optional_deadline",
    "spaces.ui.req_receiving_space",
    "spaces.ui.req_scan_help_receive",
    "spaces.ui.req_scan_help_reshelve",
    "spaces.ui.req_site_days",
    "spaces.ui.req_verify_home",
    "spaces.ui.req_verify_recipient",
}


def assert_arabic_preservation(baseline, artifact, active_keys):
    """Verify approved corrections, draft replacements and retired keys."""
    current = {item["message_key"]: item for item in artifact["items"]}
    batches = defaultdict(list)
    for old in baseline["items"]:
        key = old["message_key"]
        new = current.get(key)
        if new == old:
            continue
        prior = old.get("provenance", {})
        if new is None:
            assert key not in active_keys and not key.startswith("authorization.oversight.")
            # Retired request controls had generated drafts only.
            if old not in artifact.get("deprecated_items", []):
                assert key in RETIRED_DRAFTS
                assert prior["source_origin"] == "generated"
                assert prior["kind"] == "generated_draft" and prior["source_status"] == "draft"
            continue
        provenance = new.get("provenance", {})
        if provenance.get("kind") == "user_approved_correction":
            assert provenance["previous_provenance"] == prior
            assert provenance["previous_translated_text"] == old["translated_text"]
            assert provenance["source_origin"] == "manual"
            assert provenance["source_status"] == "reviewed"
            assert datetime.fromisoformat(provenance["date_reviewed"]).tzinfo
            assert new["quality_flags"] == []
            source = provenance["review_source"]
            if key == "settings.field.search_result_limit.description":
                assert source == "Explicit user approval in the custom-code-generator implementation chat, 27 November 2026"
                assert old["translated_text"] == "الحد الأقصى لعدد النتائج في جميع صفحات البحث الشامل والبحث المتقدم."
                assert new["translated_text"] == "الحد الأقصى لعدد النتائج في جميع صفحات البحث الشامل والبحث المتقدم وعوامل تصفية الملفات أو الوثائق."
            else:
                assert source in APPROVED_BATCHES, key
                batches[source].append((key, old["translated_text"], new["translated_text"]))
            continue
        assert old["translated_text"] in artifact["superseded_translations"][key]
        assert not key.startswith("authorization.oversight.")
        if prior:
            assert prior == provenance and prior["source_origin"] == "generated"
            assert prior["source_status"] == "draft"
            if "needs_human_review" not in new["quality_flags"]:
                # Only these earlier draft corrections kept the original review flags.
                corrected = {
                    "spaces.ui.pack_item": "وضع ملفات في الصندوق",
                    "spaces.ui.req_mixed": "هجين",
                }.get(key, old["translated_text"].replace("واثق", "وثق").replace("وثيق", "وثق"))
                assert new == {**old, "translated_text": corrected}, key
        else:
            assert "provenance" not in new
            assert old["origin"] == new["origin"] == "generated"
            assert old["status"] == new["status"] == "draft"
            assert new["generation_metadata"]["terminology_correction"]["previous_text"] == old["translated_text"]
            assert new["quality_flags"] == ["needs_human_review"]
    for source, changes in batches.items():
        encoded = json.dumps(changes, ensure_ascii=False).encode()
        assert sha256(encoded).hexdigest() == APPROVED_BATCHES[source], source
