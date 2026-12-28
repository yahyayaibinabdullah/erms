"""Action-internal request/preparation snapshots using actual membership facts.

Approval/routing/finalization gates belong to their action services. These
helpers never approve, remove, destroy or expose a new HTTP operation.
"""
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from ..entity_localization import localized_projection
from . import documents
from .template_engine import invalid
from .template_contract import PHYSICAL_COUNTS

NOT_SPECIFIED='غير محدد / Not specified'


def capture(c,job_id,*,include_boxes=False):
    documents.require_access(c,job_id)
    locations = '''aggregation_effective_assigned_location(a.id) AS assigned_location,
                   aggregation_effective_current_location(a.id) AS current_location'''
    joins = ''
    if include_boxes:
        # Use the source of each effective location. A direct shelf stops box inheritance.
        locations = '''place.assigned_location,place.current_location,
            CASE WHEN place.current_location IS NOT NULL THEN actual.code END AS current_box,
            CASE WHEN place.assigned_location IS NOT NULL THEN home.code END AS assigned_box'''
        joins = '''CROSS JOIN LATERAL physical_location_ids(a.id) loc
          LEFT JOIN aggregations present ON present.id=loc.current_source
          LEFT JOIN aggregations assigned ON assigned.id=loc.assigned_source
          CROSS JOIN LATERAL (SELECT physical_current_address(loc.current_id,present.current_box_id) AS current_location,
                                     physical_visible_address(loc.assigned_id) AS assigned_location) place
          LEFT JOIN physical_boxes actual ON actual.id=present.current_box_id
          LEFT JOIN physical_boxes home ON home.id=assigned.assigned_box_id'''
    roots=c.execute('''SELECT m.root_aggregation_id AS id,e.rule_snapshot FROM disposition_job_memberships m
      CROSS JOIN LATERAL disposition_private.eligibility(m.root_aggregation_id) e
      WHERE m.job_id=%s AND m.membership_state='active' ORDER BY m.root_aggregation_id''',(job_id,)).fetchall()
    aggregations=c.execute(f'''SELECT a.id,a.parent_aggregation_id,a.aggregation_number,a.title,a.medium,disposition_private.physical_item_remaining('aggregations',a.id) AS physical_remaining,
      root.id AS root_id,cl.id AS classification_id,cl.code AS classification_code,cl.title AS classification_title,
      o.name AS owner,{locations},current_user_can_view_aggregation(a.id) AS visible
      FROM disposition_job_memberships m CROSS JOIN LATERAL disposition_private.unit_ids(m.root_aggregation_id) unit(id)
      JOIN aggregations a ON a.id=unit.id JOIN aggregations root ON root.id=m.root_aggregation_id
      JOIN classifications cl ON cl.id=root.classification_id JOIN org_units o ON o.id=a.owning_org_unit_id
      {joins}
      WHERE m.job_id=%s AND m.membership_state='active' ORDER BY a.id''',(job_id,)).fetchall()
    records=c.execute('''SELECT r.id,r.aggregation_id,r.medium,disposition_private.physical_item_remaining('records',r.id) AS physical_remaining,current_user_can_view_record(r.id) AS visible
      FROM disposition_job_memberships m CROSS JOIN LATERAL disposition_private.unit_ids(m.root_aggregation_id) unit(id)
      JOIN records r ON r.aggregation_id=unit.id WHERE m.job_id=%s AND m.membership_state='active' ORDER BY r.id''',(job_id,)).fetchall()
    if not all(x['visible'] for x in aggregations+records):invalid('disposition_resource_access_required',403)
    return {'roots':roots,'aggregations':aggregations,'records':records}


def counts(aggregations,records,roots=0):
    return {'roots':roots,'descendant_aggregations':len(aggregations)-roots,'records':len(records),
      **{medium:sum(x['medium']==medium for x in aggregations+records) for medium in ('physical','digital','mixed')}}


def wording(value,language='bilingual'):
    arabic,english=value.split(' / ',1)
    return value if language=='bilingual' else arabic if language.split('-')[0]=='ar' else english


def unspecified(language='bilingual'):
    return wording(NOT_SPECIFIED,language)


def request_language(c,settings,round_id=None):
    if settings['DISPOSITION_REQUEST_LANGUAGE']=='arabic_first_bilingual':return 'bilingual'
    from ..entity_localization import preferred_language_for_user
    # Keep the persisted manager_preference value for compatibility; use the generating actor.
    user_id=c.execute('SELECT current_user_id() id').fetchone()['id']
    return preferred_language_for_user(c,user_id)


def bilingual(row, field='name', language='bilingual'):
    original=row.get(field) or unspecified(language)
    if language!='bilingual':return localized_projection(row,language,field).get(field) or original
    arabic=localized_projection(row,'ar',field).get(field) or original
    return arabic if arabic==original else arabic+' / '+original


def request_groups(source):
    groups={}
    by_root=defaultdict(list);by_aggregation=defaultdict(list)
    for a in source['aggregations']:by_root[a['root_id']].append(a)
    for r in source['records']:by_aggregation[r['aggregation_id']].append(r)
    for root in source['roots']:
        aggs=by_root[root['id']]
        root_row=next(a for a in aggs if a['id']==root['id']);rule=root['rule_snapshot']
        local=rule['rule_source']=='aggregation'
        key=(root_row['classification_id'],local,rule['current_period_years'],rule['intermediate_period_years'],rule['final_disposition'],rule.get('instructions') or '')
        if key not in groups:
            groups[key]={'group.classification_code':root_row['classification_code'],'group.classification_title':root_row['classification_title'],
              'group.rule_source':'قاعدة حفظ محلية / Local retention override' if local else 'قاعدة التصنيف / Classification retention rule',
              'group.final_disposition':rule['final_disposition'],'group.current_years':rule['current_period_years'],
              'group.intermediate_years':rule['intermediate_period_years'],**{'group.'+k:0 for k in counts([],[])}}
        records=[r for a in aggs for r in by_aggregation[a['id']]]
        for k,v in counts(aggs,records,1).items():groups[key]['group.'+k]+=v
    return [groups[k] for k in sorted(groups)]


def physical_counts(aggregations,records):
    return {**{medium+'_aggregations':sum(a['medium']==medium and a.get('physical_remaining',True) for a in aggregations) for medium in ('physical','mixed')},
      **{medium+'_records':sum(r['medium']==medium and r.get('physical_remaining',True) for r in records) for medium in ('physical','mixed')}}


def physical_rows(source):
    aggs=source['aggregations'];records=source['records'];rows=[]
    # Bottom-up subtree counts, indexed once; no recursion or repeated scans.
    by_id={a['id']:a for a in aggs};children=defaultdict(list)
    detail_by_id={a['id']:{k:0 for k in PHYSICAL_COUNTS} for a in aggs}
    for a in aggs:children[a['parent_aggregation_id']].append(a['id'])
    for r in records:
        if r['medium'] in ('physical','mixed') and r.get('physical_remaining',True):detail_by_id[r['aggregation_id']][r['medium']+'_records']+=1
    pending=[a['id'] for a in aggs if a['parent_aggregation_id'] not in by_id];ordered=[]
    while pending:
        current=pending.pop();ordered.append(current);pending.extend(children[current])
    for current in reversed(ordered):
        a=by_id[current];parent=a['parent_aggregation_id']
        if parent in by_id:
            for k,v in detail_by_id[current].items():detail_by_id[parent][k]+=v
            if a['medium'] in ('physical','mixed') and a.get('physical_remaining',True):detail_by_id[parent][a['medium']+'_aggregations']+=1
    for a in sorted(aggs,key=lambda a:(a['classification_code'],a['classification_id'],a['aggregation_number'],a['id'])):
        if a['medium'] not in ('physical','mixed') or not a.get('physical_remaining',True):continue
        detail=detail_by_id[a['id']]
        rows.append({'aggregation.classification_code':a['classification_code'],'aggregation.classification_title':a['classification_title'],
          'aggregation.identifier':a['aggregation_number'],'aggregation.title':a['title'],'aggregation.owner':a['owner'],
          'aggregation.assigned_location':a['assigned_location'] or NOT_SPECIFIED,
          'aggregation.current_location':a['current_location'] or NOT_SPECIFIED,
          **{'aggregation.descendants.'+k:v for k,v in detail.items()}})
    # Count direct members once; never sum overlapping per-row descendant counts.
    totals=physical_counts(aggs,records);class_totals=[]
    grouped=defaultdict(lambda:{k:0 for k in PHYSICAL_COUNTS});labels={}
    for a in aggs:
        cid=a['classification_id'];labels[cid]=a['classification_code']+' · '+a['classification_title']
        if a['medium'] in ('physical','mixed') and a.get('physical_remaining',True):grouped[cid][a['medium']+'_aggregations']+=1
    for r in records:
        if r['medium'] in ('physical','mixed') and r.get('physical_remaining',True):grouped[by_id[r['aggregation_id']]['classification_id']][r['medium']+'_records']+=1
    for cid in sorted(grouped):
        values=grouped[cid]
        class_totals.append(labels[cid]+': '+'; '.join(PHYSICAL_COUNTS[k][0]+' / '+PHYSICAL_COUNTS[k][1]+': '+str(v) for k,v in values.items()))
    return rows,totals,'; '.join(class_totals) or NOT_SPECIFIED


def job_fields(c,job_id,generated_at,*,bilingual_values=False,language='bilingual'):
    job=c.execute('''SELECT j.*,o.name AS owner,u.name AS officer,o.translations AS owner_translations,u.translations AS officer_translations FROM disposition_jobs j
      JOIN org_units o ON o.id=j.owning_org_unit_id LEFT JOIN users u ON u.id=j.assigned_user_id WHERE j.id=%s''',(job_id,)).fetchone()
    if not job['officer']:invalid('disposition_assignment_required',409)
    return {'job.id':job_id,'job.number':job['job_number'],'job.type':job['job_type'],
      'job.owner':bilingual({'name':job['owner'],'translations':job['owner_translations']},language=language) if bilingual_values else job['owner'],'job.officer':bilingual({'name':job['officer'],'translations':job['officer_translations']},language=language) if bilingual_values else job['officer'],'job.created_at':job['date_created'].isoformat(),'generated_at':generated_at}


def request_aggregation_rows(c,job_id,timezone,language='bilingual'):
    source=capture(c,job_id)
    dates={row['id']:row for row in c.execute("""SELECT r.aggregation_id id,
      min(extract(year FROM r.date_originated AT TIME ZONE %s))::integer from_year,
      max(extract(year FROM r.date_originated AT TIME ZONE %s))::integer to_year,
      count(*)::integer records
      FROM disposition_job_memberships m CROSS JOIN LATERAL disposition_private.unit_ids(m.root_aggregation_id) unit(id)
      JOIN records r ON r.aggregation_id=unit.id WHERE m.job_id=%s AND m.membership_state='active'
      GROUP BY r.aggregation_id""",(timezone,timezone,job_id)).fetchall()}
    by_id={a['id']:a for a in source['aggregations']};children=defaultdict(list)
    totals={a['id']:dict(dates.get(a['id'],{'from_year':None,'to_year':None,'records':0})) for a in source['aggregations']}
    for a in source['aggregations']:children[a['parent_aggregation_id']].append(a['id'])
    pending=[a['id'] for a in source['aggregations'] if a['parent_aggregation_id'] not in by_id];order=[]
    while pending:
        identity=pending.pop();order.append(identity);pending.extend(children[identity])
    for identity in reversed(order):
        parent=by_id[identity]['parent_aggregation_id']
        if parent not in totals:continue
        own=totals[identity];target=totals[parent];target['records']+=own['records']
        for key,aggregate in [('from_year',min),('to_year',max)]:
            values=[v for v in (target[key],own[key]) if v is not None]
            target[key]=aggregate(values) if values else None
    rows=[];root_ids={root['id'] for root in source['roots']}
    for a in sorted((a for a in source['aggregations'] if a['id'] in root_ids),key=lambda a:(a['classification_code'],a['aggregation_number'],a['id'])):
        total=totals[a['id']]
        rows.append({'aggregation.serial_number':len(rows)+1,'aggregation.number':a['aggregation_number'],'aggregation.title':a['title'],
          'aggregation.from_year':total['from_year'] if total['from_year'] is not None else unspecified(language),
          'aggregation.to_year':total['to_year'] if total['to_year'] is not None else unspecified(language),
          'aggregation.classification_code':a['classification_code'],'aggregation.records':total['records'],
          'aggregation.assigned_location':(a['assigned_location'] or unspecified(language)) if a['medium'] in ('physical','mixed') else wording('لا ينطبق / Not applicable',language)})
    return rows


def request_years(c,job_id,timezone,language='bilingual'):
    bounds=c.execute("""SELECT min(extract(year FROM r.date_originated AT TIME ZONE %s))::integer AS from_year,
      max(extract(year FROM r.date_originated AT TIME ZONE %s))::integer AS to_year
      FROM disposition_job_memberships m CROSS JOIN LATERAL disposition_private.unit_ids(m.root_aggregation_id) unit(id)
      JOIN records r ON r.aggregation_id=unit.id WHERE m.job_id=%s AND m.membership_state='active'""",(timezone,timezone,job_id)).fetchone()
    return {'records.from_year':bounds['from_year'] if bounds['from_year'] is not None else unspecified(language),
            'records.to_year':bounds['to_year'] if bounds['to_year'] is not None else unspecified(language)}


def request_organization(c,job_id,settings=None,language='bilingual'):
    if settings is None:
        from ..application_settings import load_snapshot
        settings=load_snapshot(c)
    root=c.execute("""WITH RECURSIVE chain AS (
      SELECT o.id,o.parent_org_unit_id,o.name,o.translations FROM disposition_jobs j JOIN org_units o ON o.id=j.owning_org_unit_id WHERE j.id=%s
      UNION ALL SELECT o.id,o.parent_org_unit_id,o.name,o.translations FROM org_units o JOIN chain child ON child.parent_org_unit_id=o.id)
      SELECT name,translations FROM chain WHERE parent_org_unit_id IS NULL""",(job_id,)).fetchone()
    if not root:invalid('disposition_document_snapshot_invalid')
    return {'organization.name':settings['DISPOSITION_ORGANIZATION_NAME'] or bilingual(root,language=language),
            'organization.email':settings['DISPOSITION_RECORDS_UNIT_EMAIL'] or unspecified(language),
            'organization.phone':settings['DISPOSITION_RECORDS_UNIT_PHONE'] or unspecified(language)}


def certificate_identification(source,rows):
    root_ids={a['aggregation_number']:a['id'] for a in source['aggregations'] if a['id'] in {r['id'] for r in source['roots']}}
    return [{**row,'aggregation.root_id':root_ids[row['aggregation.number']]} for row in rows]


def request_snapshot(c,job_id,*,authority_name,review_summaries,review_round,form_version,generated_at):
    from ..application_settings import load_snapshot
    settings=load_snapshot(c);language=request_language(c,settings)
    source=capture(c,job_id)
    if not source['roots']:invalid('disposition_document_snapshot_invalid')
    rows=request_aggregation_rows(c,job_id,settings['DEFAULT_WORKING_TIMEZONE'],language)
    return {'source':source,'fields':{**job_fields(c,job_id,generated_at,bilingual_values=True,language=language),**request_organization(c,job_id,settings,language),**request_years(c,job_id,settings['DEFAULT_WORKING_TIMEZONE'],language),'authority.name':authority_name,
      **{'counts.'+k:v for k,v in counts(source['aggregations'],source['records'],len(source['roots'])).items()},
      **{'review.'+k:v for k,v in review_summaries.items()},'review.round':review_round,'form.version':form_version,
      'membership.checksum':documents.checksum(source)},'aggregations':rows}


def collection_note(label,value,language):
    """Keep complete Arabic/English phrases together for bilingual line layout."""
    ar,en=label.split(' / ',1)
    if language!='bilingual':return wording(label,language)+': '+value
    ar_value,_,en_value=value.partition(' / ')
    return ar+': '+ar_value+' / '+en+': '+(en_value or ar_value)


def collection_rows(source,language='bilingual',localized=None):
    """Group by current address and box. Keep the original audit counts."""
    rows,totals,classes=physical_rows(source)
    metadata=localized or {}
    by_number={a['aggregation_number']:a for a in source['aggregations']}
    owners={(metadata.get(a['id'],{}).get('owner_id',a['owner']),metadata.get(a['id'],{}).get('owner',a['owner'])) for a in source['aggregations']
            if a['medium'] in ('physical','mixed') and a.get('physical_remaining',True)}
    common_owner=next(iter(owners))[1] if len(owners)==1 else None
    def collection_order(row):
        item=by_number[row['aggregation.identifier']]
        address=item['current_location'] or ''
        box=item.get('current_box') or ''
        return (not address,address.casefold(),address,not box,box,
                row['aggregation.classification_code'],row['aggregation.identifier'])

    rows.sort(key=collection_order)
    for serial,row in enumerate(rows,1):
        a=by_number[row['aggregation.identifier']];translated=metadata.get(a['id'],{})
        current=a['current_location'];assigned=a['assigned_location']
        box=a.get('current_box')
        home=a.get('assigned_box')
        different_home=assigned and (assigned,home)!=(current,box)
        owner=translated.get('owner',a['owner'])
        row.update({
          'aggregation.serial_number':serial,
          'aggregation.title':translated.get('title',a['title']),
          'aggregation.owner':owner,
          'aggregation.collection_group':current or wording('مواقع تحتاج إلى التحقق / Locations to verify',language),
          'aggregation.current_location':current or wording('الموقع الحالي غير مسجّل / Current location not recorded',language),
          'aggregation.current_box':box or '—',
          'aggregation.assigned_box':home or '—',
          'aggregation.medium':wording('مادي / Physical' if a['medium']=='physical' else 'هجين / Mixed',language),
          'aggregation.assigned_note':collection_note('الموقع المعيّن / Assigned location',assigned,language) if different_home else '—',
          'aggregation.owner_note':collection_note('الوحدة التنظيمية المالكة / Owning organizational unit',owner,language) if not common_owner else '—',
        })
    return rows,totals,classes,common_owner


def preparation_snapshot(c,job_id,*,report_version,generated_at,settings=None):
    if settings is None:
        from ..application_settings import load_snapshot
        settings=load_snapshot(c)
    language=request_language(c,settings)
    source=capture(c,job_id,include_boxes=True)
    # One bounded query over the authorized membership already captured above.
    localized={a['id']:{'title':a['title'],'owner_id':a['owner_id'],
      'owner':bilingual({'name':a['owner'],'translations':a['owner_translations']},language=language)}
      for a in c.execute('''SELECT a.id,a.title,o.id owner_id,o.name owner,o.translations owner_translations
        FROM aggregations a JOIN org_units o ON o.id=a.owning_org_unit_id WHERE a.id=ANY(%s)''',
        ([a['id'] for a in source['aggregations']],)).fetchall()}
    rows,totals,classes,owner=collection_rows(source,language,localized)
    organization=request_organization(c,job_id,settings,language)['organization.name']
    at=datetime.fromisoformat(generated_at).astimezone(ZoneInfo(settings['DEFAULT_WORKING_TIMEZONE']))
    n=totals['physical_aggregations']+totals['mixed_aggregations']
    physical=totals['physical_records'];mixed=totals['mixed_records']
    summary=wording(f'المجموع: {n} ملفات للجمع · {physical} وثائق مادية · {mixed} وثائق هجينة / Total: {n} aggregations to collect · {physical} physical records · {mixed} mixed records',language)
    return {'source':source,'fields':{**job_fields(c,job_id,generated_at,bilingual_values=True,language=language),
      'organization.name':organization,'report.language':language,'report.generated_at':at.strftime('%Y-%m-%d %H:%M %Z'),
      'report.owner':collection_note('الوحدة التنظيمية المالكة / Owning organizational unit',owner,language) if owner else
        wording('الوحدات التنظيمية المالكة مبيّنة لكل ملف / Owning organizational units shown per aggregation',language),
      'report.summary':summary,'report.version':report_version,
      'membership.checksum':documents.checksum(source),'classification.totals':classes,
      **{'totals.'+k:v for k,v in totals.items()}},'aggregations':rows}
