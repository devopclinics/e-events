"""Reviewed, event-scoped outing eligibility. No custody or messaging writes."""
import asyncio,csv,io,re,logging
from datetime import datetime,timedelta,timezone
from fastapi import HTTPException
from sqlalchemy import select
from ..database import AsyncSessionLocal
from ..models import Event,Guest
from ..junior_models import JuniorOutingSource as Source,JuniorChild,JuniorOuting,JuniorOutingMember,JuniorAudit
from .junior_participant_source import canonical_url,digest,text,normal
from .junior_guests import is_junior
logger=logging.getLogger(__name__)

def identity(value):return re.sub(r'[^\w]+','',normal(value))
def group(value):
    found=re.search(r'\bgroup\s*([A-Z])\b',str(value or ''),re.I)
    return found[1].upper() if found else None

def parse_csv(content):
    if len(content.encode())>2000000:raise HTTPException(400,'Use an outing sheet smaller than 2 MB')
    reader=csv.DictReader(io.StringIO(content.lstrip('\ufeff')))
    key=lambda s:re.sub(r'[^a-z0-9]+','_',str(s or '').lower()).strip('_')
    if not {'participant_id','first_name','last_name','age_group','payment_status'}.issubset({key(k) for k in reader.fieldnames or []}):
        raise HTTPException(400,'Required columns: Participant ID, First Name, Last Name, Age Group, Payment Status')
    rows=[];seen=set()
    for raw in reader:
        r={key(k):text(v) for k,v in raw.items() if k}
        if not any(r.values()):continue
        if any(v.startswith(('#REF!','#ERROR!','#VALUE!','#N/A','#NAME?')) for v in r.values()):raise HTTPException(400,'Correct the sheet formula error. The previous preview has been kept.')
        ref=r.get('participant_id','').strip().upper()
        if not ref or len(ref)>80:raise HTTPException(400,'Every outing row needs a Participant ID of at most 80 characters')
        if normal(ref) in seen:raise HTTPException(400,'Duplicate Participant ID: '+ref)
        seen.add(normal(ref))
        rows.append({'reference':ref,'name':' '.join(r.get(k,'') for k in ('first_name','last_name')).strip(),'age_group':r.get('age_group',''),
            'payment_status':r.get('payment_status',''),'parent_permission':r.get('parent_permission','')})
        if len(rows)>1000:raise HTTPException(400,'Use at most 1,000 outing participants')
    if not rows:raise HTTPException(400,'The outing sheet is empty. Previous preview kept.')
    return rows

async def fetch(url):
    from ..routers.guests import _fetch_sheet_csv,_decode_csv_bytes
    raw,name=await _fetch_sheet_csv(canonical_url(url))
    return parse_csv(_decode_csv_bytes(raw,name))

async def preview(event,source,db,outing_id=None):
    data=source.data or {};target=None if outing_id=='new' else outing_id or data.get('outing_id')
    children=list((await db.scalars(select(JuniorChild).where(JuniorChild.event_id==event.id))).all())
    guests={g.id:g for g in (await db.scalars(select(Guest).where(Guest.event_id==event.id))).all()}
    outings=list((await db.scalars(select(JuniorOuting).where(JuniorOuting.event_id==event.id))).all())
    if target and target not in {o.id for o in outings}:raise HTTPException(404,'Outing not found in this event')
    members=list((await db.scalars(select(JuniorOutingMember).join(JuniorOuting,JuniorOuting.id==JuniorOutingMember.outing_id).where(JuniorOuting.event_id==event.id))).all())
    by_ref={}
    for child in children:
        if not child.retired_at and child.reference:by_ref.setdefault(normal(child.reference),[]).append(child)
    items=[];counts={'eligible':0,'pending':0,'review':0,'unmatched':0,'identity_review':0,'outside_group':0}
    for row in data.get('snapshot',[]):
        matches=by_ref.get(normal(row['reference']),[]);child=matches[0] if len(matches)==1 else None
        guest=guests.get(child.guest_id) if child else None
        actual=' '.join(x for x in (guest.first_name,guest.last_name) if x) if guest else child.name if child else ''
        from .junior_outing_confirmation import reviewed_payment
        confirmation=reviewed_payment(data,child,row) if child else None
        status='paid' if confirmation else normal(row['payment_status']);reason='';kind='eligible'
        if not child or not guest or not is_junior(event,guest):kind='unmatched';reason='No unique active child matches this Participant ID'
        elif not row['name'] or identity(actual)!=identity(row['name']):kind='identity_review';reason='The name differs from the current child. Review the main participant roster first.'
        elif data.get('allowed_groups') and (group(row['age_group']) not in data['allowed_groups'] or group(child.age_group) not in data['allowed_groups']):kind='outside_group';reason='Outside the configured outing age groups'
        elif status=='pending':kind='pending';reason='Payment pending'
        elif status!='paid':kind='review';reason='Payment needs review: '+(row['payment_status'] or 'not recorded')
        counts[kind]+=1
        items.append({**row,'child_id':child.id if child else None,'current_name':actual,'payment_confirmed_in_jp':bool(confirmation),'kind':kind,'reason':reason,'authorized':kind=='eligible'})
    eligible={i['child_id'] for i in items if i['authorized']}
    target_members=[m for m in members if m.outing_id==target]
    held=[{'child_id':m.child_id,'name':next((c.name for c in children if c.id==m.child_id),'Retained child'),'departed':bool(m.departed_at),'returned':bool(m.returned_at)} for m in target_members if m.source_managed and m.child_id not in eligible]
    fingerprint=digest({'url':data.get('url'),'snapshot':data.get('snapshot'),'paid_authorizes':data.get('paid_authorizes'),'groups':data.get('allowed_groups'),
        'target':target,'binding':data.get('outing_id'),'payment_confirmations':data.get('payment_confirmations',{}),'children':[(c.id,c.guest_id,c.name,c.reference,c.age_group,c.retired_at,c.version) for c in sorted(children,key=lambda c:c.id)],
        'guardian_links':event.guardian_authorizations,'guests':[(g.id,g.first_name,g.last_name,g.is_junior,g.rsvp_guest_type) for g in sorted(guests.values(),key=lambda g:g.id)],
        'outings':[(o.id,o.name,o.outing_date,o.closed) for o in sorted(outings,key=lambda o:o.id)],
        'members':[(m.outing_id,m.child_id,m.source_managed,m.source_authorized,m.source_reference,m.departed_at,m.returned_at) for m in sorted(members,key=lambda m:(m.outing_id,m.child_id))]})
    return {'fingerprint':fingerprint,'source_count':len(items),'counts':counts,'items':items,'outing_id':target,'held':held,
        'manual_members_retained':sum(not m.source_managed and m.child_id not in eligible for m in target_members),
        'outings':[{'id':o.id,'name':o.name,'date':o.outing_date,'closed':o.closed} for o in outings]}

async def output(event,source,db,outing_id=None):
    if not source:return {'connected':False,'review_only':True}
    data=source.data or {}
    return {k:data.get(k) for k in ('url','sheet_name','enabled','paid_authorizes','allowed_groups','last_checked_at','last_error','last_applied_at','last_result','outing_id')}|{
        'connected':bool(data.get('url')),'review_only':True,'interval_seconds':60,'preview':await preview(event,source,db,outing_id)}

async def require_departure(event,child,outing,member,db):
    if not member.source_managed:return
    if not member.source_authorized:raise HTTPException(409,'This child is on hold for this outing. Review payment before departure.')
    source=await db.get(Source,event.id);data=source.data if source else {}
    checked=datetime.fromisoformat(data['last_checked_at']) if data.get('last_checked_at') else datetime.min
    if not data.get('paid_authorizes') or not data.get('enabled') or data.get('last_error') or checked<datetime.utcnow()-timedelta(seconds=180) or data.get('outing_id')!=outing.id:
        raise HTTPException(409,'Refresh and resume the outing source before recording departure. Return recording remains available.')
    report=await preview(event,source,db,outing.id)
    if not any(i['authorized'] and i['child_id']==child.id and normal(i['reference'])==normal(member.source_reference) for i in report['items']):
        raise HTTPException(409,'The latest outing sheet does not authorize this child. Review payment or identity before departure.')

async def refresh(event_id,url):
    try:rows=await fetch(url);error=None
    except Exception as exc:rows=None;error=str(getattr(exc,'detail','Unable to read outing sheet. Previous preview kept.'))[:500]
    async with AsyncSessionLocal() as db:
        source=await db.scalar(select(Source).where(Source.event_id==event_id).with_for_update())
        if not source or source.data.get('url')!=url or not source.data.get('enabled'):return
        data=dict(source.data)
        if rows is not None:data['snapshot']=rows
        data.update(last_checked_at=datetime.utcnow().isoformat(),last_error=error);source.data=data;await db.commit()

async def tick():
    async with AsyncSessionLocal() as db:
        sources=list((await db.scalars(select(Source).join(Event,Event.id==Source.event_id).where(Event.status=='active',Event.junior_program_enabled.is_(True)))).all())
        due=[(s.event_id,s.data['url']) for s in sources if s.data.get('enabled') and s.data.get('url') and (not s.data.get('last_checked_at') or datetime.fromisoformat(s.data['last_checked_at'])<=datetime.utcnow()-timedelta(seconds=60))]
    for event_id,url in due:
        try:await refresh(event_id,url)
        except Exception:logger.exception('Outing source check failed event=%s',event_id)

async def run():
    while True:
        try:await tick()
        except Exception:logger.exception('Outing source polling failed')
        await asyncio.sleep(15)


async def child_qualifications(event,db):
    """Minimal staff-facing status; no source names, URLs, contacts or raw payments."""
    source=await db.get(Source,event.id)
    if not source or not source.data.get('url'):return {}
    data=source.data;report=await preview(event,source,db,'new')
    children=list((await db.scalars(select(JuniorChild).where(JuniorChild.event_id==event.id,JuniorChild.retired_at.is_(None)))).all())
    target=data.get('outing_id');outing=await db.scalar(select(JuniorOuting).where(JuniorOuting.id==target,JuniorOuting.event_id==event.id)) if target else None
    members={m.child_id:m for m in (await db.scalars(select(JuniorOutingMember).where(JuniorOutingMember.outing_id==target))).all()} if outing else {}
    try:checked=datetime.fromisoformat(data['last_checked_at']) if data.get('last_checked_at') else datetime.min
    except (ValueError,TypeError):checked=datetime.min
    if checked.tzinfo:checked=checked.astimezone(timezone.utc).replace(tzinfo=None)
    fresh=bool(data.get('enabled') and data.get('paid_authorizes') and not data.get('last_error') and checked>=datetime.utcnow()-timedelta(seconds=180))
    common={'last_checked_at':data.get('last_checked_at'),'outing_id':outing.id if outing else None,'outing_name':outing.name if outing else None,'outing_date':outing.outing_date if outing else None}
    result={c.id:{**common,'state':'not_listed' if fresh else 'unavailable','label':'Not on outing list' if fresh else 'Outing · refresh needed','reason':'No matching entry in the current outing sheet.' if fresh else 'The outing source is paused, unavailable or out of date. Ask an administrator to refresh it.','paid':False,'roster_authorized':False} for c in children}
    reasons={'pending':('payment_pending','Outing · payment pending','Payment is pending.'),'review':('payment_review','Outing · payment review','Payment information needs review.'),
        'identity_review':('identity_review','Outing · identity review','Participant ID and child name need matching. Ask an administrator to review the participant roster.'),
        'unmatched':('identity_review','Outing · identity review','No unique active child matches this Participant ID.'),
        'outside_group':('outside_group','Outing · age-group review','This child is outside the configured outing age groups.')}
    for item in report['items']:
        child_id=item.get('child_id')
        if child_id not in result:continue
        member=members.get(child_id);paid=item['kind']=='eligible' and fresh
        authorized=bool(paid and fresh and outing and not outing.closed and member and member.source_managed and member.source_authorized and normal(member.source_reference)==normal(item['reference']))
        if not fresh:
            state,label,reason='unavailable','Outing · refresh needed','The outing source is paused, unavailable or out of date. Ask an administrator to refresh it.'
        elif item['kind']!='eligible':state,label,reason=reasons[item['kind']]
        elif outing and outing.closed:state,label,reason='closed','Outing closed','This outing is closed; its history is retained.'
        elif authorized:state,label,reason='authorized','Outing authorized',('Payment confirmed by an administrator in JP and approved on the outing roster.' if item.get('payment_confirmed_in_jp') else 'Paid and approved on the outing roster.')+' Staff must still confirm physical departure and return.'
        elif member and member.source_managed and not member.source_authorized:
            state,label,reason='roster_hold','Paid · hold needs review','Payment now matches. An administrator must apply the reviewed outing roster to release the saved hold.'
        else:state,label,reason='paid_ready','Paid · awaiting roster approval','Paid and matched in the sheet. An administrator must select the outing and apply its reviewed roster.'
        result[child_id]={**common,'state':state,'label':label,'reason':reason,'paid':paid,'roster_authorized':authorized}
    for child_id,member in members.items():
        if child_id in result and member.source_managed and result[child_id]['state']=='not_listed':
            result[child_id].update(state='roster_hold',label='Outing · roster review',reason='This previously imported child is missing from the current outing sheet. Review before departure.')
    return result
