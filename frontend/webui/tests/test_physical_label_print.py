"""Check each copy on the label sheet."""
import re

import pytest

from frontend.webui.physical_scan_workbench import label_print_sheet


@pytest.mark.parametrize(("language", "direction"), [("en", "ltr"), ("ar", "rtl")])
def test_four_complete_labels_on_one_sheet(language, direction):
    label = {"qr": "qr.svg", "bars": "bars.svg", "payload": "W1-S-1234"}
    sheet = label_print_sheet(label, "Site", "Archive & Library", ["AW"], language)
    assert f'<html lang="{language}" dir="{direction}">' in sheet
    assert "size: A4 portrait" in sheet
    copies = re.findall(r"<article>(.*?)</article>", sheet, re.DOTALL)
    assert len(copies) == 4
    for copy in copies:
        assert 'src="qr.svg"' in copy and 'src="bars.svg"' in copy
        assert "Archive &amp; Library" in copy and ">AW<" in copy
        assert '<div dir="ltr">W1-S-1234</div>' in copy
