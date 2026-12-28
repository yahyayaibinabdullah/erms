"""Validate/fill real OOXML and render that exact revision with LibreOffice.

No HTML reconstruction of a Word layout and no font substitution. Conversion
uses the existing API executable/timeout/size settings and a private profile.
"""
from copy import deepcopy
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED

from docx import Document
from docx.text.paragraph import Paragraph
from lxml import etree
from fastapi import HTTPException

from .. import office_pool
from ..document_conversion import _libreoffice_binary
from .template_contract import CONTRACTS, row_fields, group_fields, PHYSICAL_PRESENTATION_FIELDS, PHYSICAL_PRESENTATION_ROWS

MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
FONT_DIRECTORY=Path(__file__).resolve().parents[1]/'messaging/pdf_assets/disposition'
NS = {'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
W = '{'+NS['w']+'}'
TOKEN = re.compile(r'\{\{\s*([#/]?[a-z][a-z0-9_.]*)\s*\}\}')
ARABIC = re.compile(r'[\u0621-\u064a]')
LATIN = re.compile(r'[A-Za-z]')


def invalid(code='disposition_template_invalid', status=422):
    raise HTTPException(status, detail={'code':code})


def parts(content, maximum):
    if not content or len(content)>maximum:invalid('disposition_template_size',413)
    try:
        archive=ZipFile(BytesIO(content))
        entries=archive.infolist()
        names=[p.filename for p in entries]
        if len(names)!=len(set(names)) or len(names)>2048 or sum(p.file_size for p in entries)>maximum:
            invalid('disposition_template_size',413)
        if any(p.flag_bits & 1 or p.filename.startswith('/') or '..' in Path(p.filename).parts for p in entries):invalid()
        values={p.filename:archive.read(p) for p in entries}
        archive.close()
        if not {'word/document.xml','[Content_Types].xml'}<=values.keys():invalid()
        for name,value in values.items():
            if any(s in name.lower() for s in ('vbaproject','embeddings/','activex/','_xmlsignatures/')):invalid()
            if name.endswith(('.xml','.rels')):
                if b'<!DOCTYPE' in value or b'<!ENTITY' in value:invalid()
                tree=etree.fromstring(value,etree.XMLParser(resolve_entities=False,no_network=True))
                if name.endswith('.rels') and any(r.get('TargetMode')=='External' for r in tree):invalid()
                if tree.xpath('//w:altChunk|//w:object|//w:del|//w:ins',namespaces=NS):invalid()
                instructions=tree.xpath('//w:instrText/text()|//w:fldSimple/@w:instr',namespaces=NS)
                if any(i.strip().split()[0].upper() not in ('PAGE','NUMPAGES') for i in instructions if i.strip()):invalid()
        return values
    except (BadZipFile,KeyError,ValueError,etree.XMLSyntaxError,RuntimeError):invalid()


def paragraphs(tree):
    return tree.findall('.//w:p',NS)


def paragraph_text(p):
    return ''.join(p.itertext()) if p.tag==W+'t' else ''.join(p.xpath('.//w:t/text()',namespaces=NS))


def inherited_property(node,styles,property_path,style_path,default=None):
    value=node.find(property_path,NS)
    if value is not None:return value.get(W+'val','1') not in ('0','false','off')
    style=node.find(style_path,NS);style_id=style.get(W+'val') if style is not None else 'Normal';seen=set()
    while style_id and style_id not in seen:
        seen.add(style_id);style=next((s for s in styles.findall('w:style',NS) if s.get(W+'styleId')==style_id),None)
        if style is None:break
        value=style.find(property_path,NS)
        if value is not None:return value.get(W+'val','1') not in ('0','false','off')
        based=style.find('w:basedOn',NS);style_id=based.get(W+'val') if based is not None else None
    return default


def validate(content, kind, maximum):
    if kind not in CONTRACTS:invalid('disposition_document_type_invalid')
    contract=CONTRACTS[kind];values=parts(content,maximum)
    trees={name:etree.fromstring(value) for name,value in values.items()
           if name=='word/document.xml' or re.fullmatch(r'word/(header|footer)\d+\.xml',name)}
    texts=[paragraph_text(p) for tree in trees.values() for p in paragraphs(tree)]
    combined='\n'.join(texts)
    if not ARABIC.search(combined) or not LATIN.search(combined):invalid('disposition_template_bilingual_required')
    first=next((p for p in paragraphs(trees['word/document.xml']) if paragraph_text(p).strip()),None)
    organization_first=kind=='physical_preparation_report' and first is not None and paragraph_text(first).strip()=='{{organization.name}}'
    if first is None or not (ARABIC.match(paragraph_text(first).lstrip()) or organization_first):invalid('disposition_template_bilingual_required')
    groups=group_fields(contract)
    allowed=set(contract.fields)|{key for fields in groups.values() for key in fields}
    markers={prefix+group for group in groups for prefix in ('#','/')}
    tokens=TOKEN.findall(combined)
    if set(tokens)-allowed-markers or '{{' in TOKEN.sub('',combined) or '}}' in TOKEN.sub('',combined):invalid()
    if not (set(contract.fields)-set(contract.optional))<=set(tokens):invalid('disposition_template_fields_missing')
    for group,fields in groups.items():
        rows=[r for tree in trees.values() for r in tree.findall('.//w:tr',NS)
              if '#'+group in TOKEN.findall(paragraph_text(r)) or '/'+group in TOKEN.findall(paragraph_text(r))]
        if len(rows)!=1 or tokens.count('#'+group)!=1 or tokens.count('/'+group)!=1:invalid('disposition_template_repeat_invalid')
        rt=TOKEN.findall(paragraph_text(rows[0]))
        if not (set(fields)-set(contract.optional))<=set(rt) or rt.index('#'+group)>rt.index('/'+group):invalid('disposition_template_repeat_invalid')
        if set(rt)-set(fields)-{'#'+group,'/'+group}:invalid('disposition_template_repeat_invalid')
        outside=[t for tree in trees.values() for p in paragraphs(tree)
                 if rows[0] not in p.iterancestors() for t in TOKEN.findall(paragraph_text(p))]
        if set(fields) & set(outside):invalid('disposition_template_repeat_invalid')
    try:
        doc=Document(BytesIO(content))
        default=doc.styles['Normal'].font.name
        containers=[doc._element]+[part._element for part in doc.part.related_parts.values() if part.partname.endswith('.xml') and hasattr(part,'_element') and part._element.tag in (W+'hdr',W+'ftr')]
        for p in [Paragraph(p,doc) for container in containers for p in container.xpath('.//w:p')]:
            for run in p.runs:
                if not run.text.strip():continue
                style=run.style if run.style and run.style.font.name else p.style
                font=run.font.name
                seen=set()
                while not font and style is not None and style.style_id not in seen:
                    seen.add(style.style_id);font=style.font.name;style=style.base_style
                if (font or default or '').casefold()!='changa':invalid('disposition_template_changa_required')
                fonts=run._r.rPr.rFonts if run._r.rPr is not None else None
                if fonts is not None and any(fonts.get(W+k) not in (None,'Changa') for k in ('ascii','hAnsi','cs','eastAsia')):invalid('disposition_template_changa_required')
    except (ValueError,KeyError):invalid()
    # Resolve standard style inheritance as well as direct Word formatting.
    styles=etree.fromstring(values.get('word/styles.xml',('<w:styles xmlns:w="'+NS['w']+'"/>').encode()))
    default_bidi=styles.find('w:docDefaults/w:pPrDefault/w:pPr/w:bidi',NS)
    default_rtl=default_bidi is not None and default_bidi.get(W+'val','1') not in ('0','false','off')
    for tree in trees.values():
        for table in tree.findall('.//w:tbl',NS):
            if ARABIC.search(paragraph_text(table)) and not inherited_property(table,styles,'w:tblPr/w:bidiVisual','w:tblPr/w:tblStyle',False):invalid('disposition_template_direction_invalid')
        for p in paragraphs(tree):
            value=paragraph_text(p)
            if not value.strip():continue
            is_rtl=inherited_property(p,styles,'w:pPr/w:bidi','w:pPr/w:pStyle',default_rtl)
            if ARABIC.match(value.lstrip()) and not is_rtl:invalid('disposition_template_direction_invalid')
            if TOKEN.search(value) and is_rtl:invalid('disposition_template_direction_invalid')
    return values


def _replace(p, values):
    """Replace split Word runs without flattening surrounding run formatting."""
    nodes=p.findall('.//w:t',NS);original=''.join(n.text or '' for n in nodes)
    for match in reversed(list(TOKEN.finditer(original))):
        key=match.group(1)
        if key not in values:invalid('disposition_template_fields_missing')
        start,end=match.span();offset=0
        for node in nodes:
            text=node.text or '';a,b=offset,offset+len(text);offset=b
            if a<end and b>start:
                left=text[:max(0,start-a)];right=text[max(0,end-a):]
                node.text=left+(values[key] if a<=start<b else '')+right
                node.set('{http://www.w3.org/XML/1998/namespace}space','preserve')


def snapshot_values(kind,snapshot):
    contract=CONTRACTS[kind]
    groups=group_fields(contract)
    expected={'fields',*groups}
    if set(snapshot)-{'source'}!=expected or 'source' in snapshot and not isinstance(snapshot['source'],dict):invalid('disposition_document_snapshot_invalid')
    def clean(row,keys,legacy_missing=()):
        if not isinstance(row,dict) or set(row)-set(keys) or set(keys)-set(row)-set(legacy_missing):invalid('disposition_document_snapshot_invalid')
        result={}
        for key,value in row.items():
            if isinstance(value,bool) or not isinstance(value,(str,int)) or not str(value).strip() or '{{' in str(value) or '}}' in str(value):invalid('disposition_document_snapshot_invalid')
            if (key.startswith(('counts.','totals.')) or key.split('.')[-1] in ('roots','descendant_aggregations','records','physical','digital','mixed','current_years','intermediate_years','physical_aggregations','mixed_aggregations','physical_records','mixed_records')) and (not isinstance(value,int) or value<0):invalid('disposition_document_snapshot_invalid')
            result[key]=str(value)
        return result
    legacy=kind=='physical_preparation_report'
    scalar=clean(snapshot.get('fields'),contract.fields,PHYSICAL_PRESENTATION_FIELDS if legacy else ())
    cleaned={}
    for group,fields in groups.items():
        rows=snapshot.get(group,[])
        if not isinstance(rows,list):invalid('disposition_document_snapshot_invalid')
        cleaned[group]=[clean(row,fields,PHYSICAL_PRESENTATION_ROWS if legacy else ()) for row in rows]
    return scalar,cleaned


def collection_heading(template_row,clone,data,previous_group):
    """A standalone collection-group token becomes a full-width heading row.

    Only the physical report opts in through this documented template token.
    Ordinary/custom v1 layouts remain unchanged. Keep the heading with the first
    aggregation; normal repeating column headers continue across page breaks.
    """
    marker='{{aggregation.collection_group}}'
    optional={'aggregation.assigned_note','aggregation.owner_note','aggregation.current_box','aggregation.assigned_box'}
    for p in paragraphs(clone):
        text=paragraph_text(p).strip()
        token=TOKEN.fullmatch(text)
        if token and token[1] in optional:
            key=token[1]
            if data.get(key)=='—' or (key=='aggregation.assigned_box' and data.get('aggregation.assigned_note')=='—'):
                parent=p.getparent()
                if parent.tag==W+'tc' and len(parent.findall('w:p',NS))==1:
                    _replace(p,{key:''})
                else:
                    parent.remove(p)
        elif text==marker:
            p.getparent().remove(p)
            value=data.get('aggregation.collection_group')
            if value==previous_group:continue
            heading=etree.Element(W+'tr');props=etree.SubElement(heading,W+'trPr')
            etree.SubElement(props,W+'cantSplit')
            cell=etree.SubElement(heading,W+'tc');cp=etree.SubElement(cell,W+'tcPr')
            table=template_row.getparent();grid=table.find('w:tblGrid',NS)
            span=len(grid) if grid is not None else len(template_row.findall('w:tc',NS))
            etree.SubElement(cp,W+'gridSpan').set(W+'val',str(span))
            etree.SubElement(cp,W+'shd').set(W+'fill','F3F7FA')
            heading_p=deepcopy(p);_replace(heading_p,data)
            pp=heading_p.find('w:pPr',NS)
            if pp is None:pp=etree.SubElement(heading_p,W+'pPr')
            etree.SubElement(pp,W+'keepNext')
            cell.append(heading_p);template_row.addprevious(heading)
    return data.get('aggregation.collection_group',previous_group)


def collection_bilingual_lines(tree):
    # Keep Arabic and English wording on their own lines rather than letting
    # Word reorder a long mixed-script value around its slash separator.
    for p in paragraphs(tree):
        text=paragraph_text(p).strip()
        if not ARABIC.match(text) or ' / ' not in text or not LATIN.search(text):continue
        ar,en=text.split(' / ',1);english=deepcopy(p)
        for paragraph,value in ((p,ar),(english,en)):
            nodes=paragraph.findall('.//w:t',NS)
            for i,node in enumerate(nodes):node.text=value if i==0 else ''
        props=english.find('w:pPr',NS)
        if props is not None:
            for tag,val in [('bidi','0'),('jc','left')]:
                node=props.find('w:'+tag,NS)
                if node is None:node=etree.SubElement(props,W+tag)
                node.set(W+'val',val)
        for run in english.findall('w:r',NS):
            for rtl in run.findall('w:rPr/w:rtl',NS):rtl.set(W+'val','0')
        props=p.find('w:pPr',NS)
        if props is None:props=etree.SubElement(p,W+'pPr')
        if props.find('w:keepNext',NS) is None:etree.SubElement(props,W+'keepNext')
        p.addnext(english)


def fill(content,kind,snapshot,maximum):
    values=validate(content,kind,maximum);contract=CONTRACTS[kind]
    scalar,groups=snapshot_values(kind,snapshot)
    for name in list(values):
        if name!='word/document.xml' and not re.fullmatch(r'word/(header|footer)\d+\.xml',name):continue
        tree=etree.fromstring(values[name])
        for group,rows in groups.items():
            for row in tree.findall('.//w:tr',NS):
                if '#'+group not in TOKEN.findall(paragraph_text(row)):continue
                previous_group=None
                for data in rows:
                    clone=deepcopy(row)
                    if kind=='physical_preparation_report':previous_group=collection_heading(row,clone,data,previous_group)
                    for p in paragraphs(clone):
                        text=paragraph_text(p).strip()
                        markers=TOKEN.findall(text)
                        only_markers=bool(markers) and set(markers)<={'#'+group,'/'+group} and not TOKEN.sub('',text).strip()
                        visible=p.xpath('.//w:drawing|.//w:pict|.//w:fldSimple|.//w:br|.//w:tab',namespaces=NS)
                        parent=p.getparent()
                        # Remove control-only paragraphs rather than leaving a
                        # blank line above/below data. Keep Word cells valid.
                        if only_markers and not visible and (parent.tag!=W+'tc' or len(parent.findall('w:p',NS))>1):
                            parent.remove(p)
                            continue
                        _replace(p,{**scalar,**data,'#'+group:'','/'+group:''})
                    row.addprevious(clone)
                row.getparent().remove(row)
        for p in paragraphs(tree):_replace(p,scalar)
        source=snapshot.get('source') or {}
        if (source.get('job_snapshot') or source.get('approved_facts',{}).get('job',{})).get('review_route')=='records_manager_only':
            # The approved Manager Only interpretation changes the assignee's
            # duty label. Keep the controlled placeholder contract unchanged.
            for node in tree.findall('.//w:t',NS):
                if node.text:node.text=node.text.replace('Assigned Records Officer','Assigned Records Manager').replace('مسؤول الوثائق المكلّف','مدير الوثائق المكلّف')
        if kind=='physical_preparation_report' and 'report.summary' in scalar:
            collection_bilingual_lines(tree)
            if scalar.get('report.language','').split('-')[0]=='en':
                for table in tree.findall('.//w:tbl',NS):
                    direction=table.find('w:tblPr/w:bidiVisual',NS)
                    if direction is not None:direction.set(W+'val','0')
        if kind in ('destruction_request','proposal_execution_report','digital_destruction_certificate','physical_preparation_report'):
            # Placeholder paragraphs are LTR during validation. Select the
            # direction of actual Arabic-first values only after filling.
            for paragraph in paragraphs(tree):
                if not ARABIC.match(paragraph_text(paragraph).lstrip()):continue
                props=paragraph.find('w:pPr',NS)
                if props is None:
                    props=etree.Element(W+'pPr');paragraph.insert(0,props)
                for tag in ('bidi','jc'):
                    item=props.find('w:'+tag,NS)
                    if item is None:item=etree.SubElement(props,W+tag)
                    item.set(W+'val','1' if tag=='bidi' else 'start')
        if '{{' in paragraph_text(tree) or '}}' in paragraph_text(tree):invalid('disposition_document_snapshot_invalid')
        values[name]=etree.tostring(tree,xml_declaration=True,encoding='UTF-8',standalone=True)
    stream=BytesIO()
    with ZipFile(stream,'w',ZIP_DEFLATED) as archive:
        for name,value in values.items():
            info=ZipInfo(name,date_time=(1980,1,1,0,0,0));info.compress_type=ZIP_DEFLATED
            archive.writestr(info,value)
    return stream.getvalue()


def verify_pdf(content):
    from pypdf import PdfReader
    try:
        reader=PdfReader(BytesIO(content),strict=True)
        if reader.is_encrypted or not reader.pages:invalid('disposition_document_render_failed',409)
        found=False
        def check_resources(resources,seen):
            nonlocal found
            if not resources:return
            for font in resources.get('/Font',{}).values():
                font=font.get_object()
                for f in font.get('/DescendantFonts',[font]):
                    f=f.get_object();name=str(f.get('/BaseFont',font.get('/BaseFont','')))
                    descriptor=f.get('/FontDescriptor')
                    if 'changa' not in name.casefold() or descriptor is None:invalid('disposition_template_changa_required',409)
                    descriptor=descriptor.get_object()
                    if not any(k in descriptor for k in ('/FontFile','/FontFile2','/FontFile3')):invalid('disposition_template_changa_required',409)
                    found=True
            for x in resources.get('/XObject',{}).values():
                identity=(getattr(x,'idnum',id(x)),getattr(x,'generation',0))
                if identity in seen:continue
                seen.add(identity);check_resources(x.get_object().get('/Resources'),seen)
        for page in reader.pages:check_resources(page.get('/Resources'),set())
        if not found:invalid('disposition_template_changa_required',409)
        return len(reader.pages)
    except HTTPException:raise
    except Exception:invalid('disposition_document_render_failed',409)


def render(content,kind,snapshot,settings):
    filled=fill(content,kind,snapshot,settings['MAX_RENDITION_SIZE_BYTES'])
    return render_filled(filled,settings)


def _standalone_export(root, source, timeout):
    """Use an isolated profile for disposition and for tools without the API launcher."""
    profile = root / "profile"
    (profile / "user").mkdir(parents=True)
    fonts = root / "fonts.conf"
    fonts.write_text(
        "<fontconfig><dir>" + escape(str(FONT_DIRECTORY)) + "</dir><cachedir>"
        + escape(str(root / "font-cache")) + "</cachedir></fontconfig>"
    )
    (profile / "user" / "registrymodifications.xcu").write_text(
        office_pool.PROFILE_SETTINGS
    )
    conversion = subprocess.run(
        [_libreoffice_binary(), "--headless", "--nologo", "--nodefault", "--nolockcheck",
         "--norestore", "-env:UserInstallation=" + profile.as_uri(), "--convert-to",
         "pdf:writer_pdf_Export", "--outdir", str(root), str(source)],
        capture_output=True, timeout=timeout,
        env={**os.environ, "FONTCONFIG_FILE": str(fonts), "SAL_DISABLE_OPENCL": "1"},
    )
    if conversion.returncode:
        invalid("disposition_document_render_failed", 409)


def render_filled(filled, settings, *, use_pool=False, finish=None):
    """Keep each input and output private. Check the PDF before release."""
    address = office_pool.endpoint() if use_pool else None
    timeout = settings["DOCUMENT_CONVERSION_TIMEOUT_SECONDS"]
    with tempfile.TemporaryDirectory(prefix="wathiq-disposition-") as temporary:
        root = Path(temporary)
        source = root / "document.docx"
        source.write_bytes(filled)
        target = root / "document.pdf"
        try:
            if address:
                office_pool.request_export(address, source, root, timeout, writer_pdf=True)
            else:
                _standalone_export(root, source, timeout)
            if not target.is_file():
                invalid("disposition_document_render_failed", 409)
            if target.stat().st_size > settings["MAX_RENDITION_SIZE_BYTES"]:
                invalid("disposition_template_size", 413)
            pdf = target.read_bytes()
        except (RuntimeError, OSError, subprocess.TimeoutExpired):
            invalid("disposition_document_renderer_unavailable", 503)
        if finish:
            try:
                pdf = finish(pdf)
            except Exception as exc:
                raise HTTPException(409, detail={"code": "disposition_document_render_failed"}) from exc
            if len(pdf) > settings["MAX_RENDITION_SIZE_BYTES"]:
                invalid("disposition_template_size", 413)
        return pdf, {
            "renderer": "LibreOffice Writer PDF export",
            "pages": verify_pdf(pdf),
            "filled_docx_sha256": sha256(filled).hexdigest(),
        }
