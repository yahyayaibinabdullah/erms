"""Build the version 3 collection guide from the retained version 2 Word file."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from lxml import etree

DIRECTORY = Path(__file__).resolve().parents[1] / 'templates/disposition/destruction'
BASE = 'physical-preparation-report.default.v2.docx'
TARGET = 'physical-preparation-report.default.v3.docx'
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def document_xml(content):
    tree = etree.fromstring(content)
    table = tree.find(W + 'body').findall(W + 'tbl')[-1]
    header, row = table.findall(W + 'tr')
    ar, en = header.findall(W + 'tc')[-1].findall(W + 'p')
    ar.find('.//' + W + 't').text = 'الموقع الحالي والصندوق'
    en.find('.//' + W + 't').text = 'Current location and box'

    for source, text in (
        (ar, 'اجمع الملفات المدرجة فقط للإتلاف. اترك بقية المحتويات في الصندوق.'),
        (en, 'Collect only the listed aggregations for destruction. Leave other items in the box.'),
    ):
        notice = deepcopy(source)
        notice.find('.//' + W + 't').text = text
        notice.find(W + 'pPr/' + W + 'keepNext').set(W + 'val', '1')
        table.addprevious(notice)

    current, assigned, _ = row.findall(W + 'tc')[-1].findall(W + 'p')
    for source, key in ((current, 'current_box'), (assigned, 'assigned_box')):
        line = deepcopy(source)
        line.find('.//' + W + 't').text = '{{aggregation.' + key + '}}'
        if source is current:
            colour = line.find('.//' + W + 'color')
            for tag in ('b', 'bCs'):
                colour.addprevious(etree.Element(W + tag))
        source.addnext(line)
    # Keep the box lines close to their addresses. Let long values wrap.
    for spacing in row.iter(W + 'spacing'):
        spacing.set(W + 'after', '0')
        if spacing.get(W + 'line') == '280':
            spacing.set(W + 'line', '260')
    # Keep the Arabic and English totals together.
    table.getnext().find(W + 'pPr/' + W + 'keepNext').set(W + 'val', '1')
    return etree.tostring(tree, encoding='UTF-8', xml_declaration=True, standalone=True)


def build():
    base = (DIRECTORY / BASE).read_bytes()
    if sha256(base).hexdigest() != json.loads((DIRECTORY / 'defaults.json').read_text())[BASE]:
        raise ValueError('The version 2 template checksum is incorrect.')
    package = BytesIO()
    with ZipFile(BytesIO(base)) as source, ZipFile(package, 'w') as target:
        for name in source.namelist():
            part = source.read(name)
            if name == 'word/document.xml':
                part = document_xml(part)
            target.writestr(ZipInfo(name), part, compress_type=ZIP_DEFLATED)
    return package.getvalue()


if __name__ == '__main__':
    content = build()
    (DIRECTORY / TARGET).write_bytes(content)
    print(TARGET, sha256(content).hexdigest())
