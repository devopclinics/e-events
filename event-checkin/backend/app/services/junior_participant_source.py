"""Review-only sheet checks and explicit, version-checked JP roster updates."""
import csv,io,json,re,hashlib,html,uuid,logging
from datetime import datetime,timedelta
from difflib import SequenceMatcher
from urllib.parse import urlsplit,parse_qs
from fastapi import HTTPException
from sqlalchemy import select
from ..database import AsyncSessionLocal
from ..models import Event,Guest,GuestProfileAudit
from ..junior_models import JuniorParticipantSource as Source,JuniorChild as Child,JuniorContact as Contact,JuniorMovement,JuniorAudit,JuniorOutingMember
from . import junior_guests as shared,junior_days as days
from .guest_demographics import normalize_gender

logger=logging.getLogger('junior_participant_source')
def normal(value):return ' '.join(str(value or '').casefold().split())
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,default=str,ensure_ascii=True).encode()).hexdigest()
def text(value):return html.unescape(re.sub(r'<[^>]*>',' ',str(value or ''))).strip()
def phone(value):
    from ..routers.guests import _normalize_phone
    return _normalize_phone(str(value or '').strip()) if value else None

def canonical_url(url):
    p=urlsplit(url.strip());match=re.fullmatch(r'/spreadsheets/d/([A-Za-z0-9_-]+)(?:/[^\s]*)?',p.path)
    if p.scheme!='https' or p.netloc!='docs.google.com' or not match or p.username:
        raise HTTPException(400,'Use a Google Sheets spreadsheet link')
    gid=(parse_qs(p.query).get('gid') or parse_qs(p.fragment).get('gid') or ['0'])[0]
    if not re.fullmatch(r'\d{1,20}',gid):raise HTTPException(400,'Use a link to a valid sheet tab')
    return f'https://docs.google.com/spreadsheets/d/{match[1]}/edit?gid={gid}'

def parse_csv(content):
    if len(content.encode())>2000000:raise HTTPException(400,'Use a participant file smaller than 2 MB')
    reader=csv.DictReader(io.StringIO(content.lstrip('\ufeff')))
    key=lambda k:re.sub(r'[^a-z0-9]+','_',str(k or '').lower()).strip('_')
    fields={key(k) for k in reader.fieldnames or []}
    if not {'participant_id','first_name','last_name','age_group'}.issubset(fields):
        raise HTTPException(400,'Required columns: Participant ID, First Name, Last Name, Age Group')
    rows=[];seen=set()
    for raw in reader:
        r={key(k):text(v) for k,v in raw.items() if k}
        if not any(r.values()):continue
        ref=r.get('participant_id','').strip()
        if not ref or len(ref)>80:raise HTTPException(400,'Every participant needs an ID of 1–80 characters')
        if normal(ref) in seen:raise HTTPException(400,f'Duplicate Participant ID: {ref}')
        seen.add(normal(ref))
        first=r.get('first_name','');last=r.get('last_name','');name=' '.join(x for x in (first,last) if x)
        if not first or not name or len(first)>100 or len(last)>100:raise HTTPException(400,f'{ref}: enter a valid child name')
        age=r.get('age_group','')
        if not age or len(age)>80:raise HTTPException(400,f'{ref}: enter an age group')
        guardian=r.get('emergency_contact_name') or ' '.join(r.get('emergency_contact_name_'+part,'') for part in ('title','first','middle','last')).strip()
        raw_phone=r.get('phone','');raw_emergency=r.get('emergency_contact_phone','')
        issues=[]
        if raw_phone and not phone(raw_phone):issues.append('Primary phone needs correction')
        if raw_emergency and not phone(raw_emergency):issues.append('Emergency phone needs correction')
        rows.append(dict(reference=ref,first_name=first,last_name=last,name=name,gender=normalize_gender(r.get('gender')),
            age_group=age,phone=phone(raw_phone),guardian_name=guardian,guardian_phone=phone(raw_emergency) or (phone(raw_phone) if not raw_emergency else None),
            allergy_notes=r.get('allergy_information',''),issues=issues))
        if len(rows)>1000:raise HTTPException(400,'Use at most 1,000 participants per source')
    if not rows:raise HTTPException(400,'The sheet is empty. The previous source snapshot has been kept.')
    return rows

async def fetch(url):
    from ..routers.guests import _fetch_sheet_csv,_decode_csv_bytes
    raw,name=await _fetch_sheet_csv(canonical_url(url))
    return parse_csv(_decode_csv_bytes(raw,name))

def allergy(row):
    value=normal(row.get('allergy_notes'))
    if not value:return None,None
    if value in ('none','no','na','n/a','nil','no allergies','no known allergies'):return False,None
    return True,row['allergy_notes']

async def preview(event,cfg,source,db):
    children=list((await db.scalars(select(Child).where(Child.event_id==event.id))).all())
    guests={g.id:g for g in (await db.scalars(select(Guest).where(Guest.event_id==event.id))).all()}
    contacts=list((await db.scalars(select(Contact).join(Child,Child.id==Contact.child_id).where(Child.event_id==event.id))).all())
    current={normal(c.reference):c for c in children if not c.retired_at and c.reference}
    if len(current)!=sum(not c.retired_at and bool(c.reference) for c in children):
        raise HTTPException(409,'Existing participant IDs differ only by spacing or case. Resolve these duplicates before syncing.')
    by_contact={}
    for c in contacts:by_contact.setdefault(c.child_id,[]).append(c)
    room_map={}
    for c in children:
        if not c.retired_at and c.classroom in (cfg.classrooms or []):room_map.setdefault(normal(c.age_group),set()).add(c.classroom)
    items=[];counts=dict(unchanged=0,added=0,updated=0,identity_review=0,missing=0,medical_review=0,details_review=0)
    refs=set();baseline=source.baseline or {};prefs=source.review_preferences or {};kept=set(prefs.get('keep_missing',[]))
    for row in source.snapshot or []:
        ref=row['reference'];refs.add(normal(ref));c=current.get(normal(ref));g=guests.get(c.guest_id) if c else None
        old=baseline.get(ref) or {};changes=[];warnings=list(row.get('issues',[]));kind='added';action='add'
        suggested_rooms=room_map.get(normal(row['age_group']),set());suggested=next(iter(suggested_rooms)) if len(suggested_rooms)==1 else ''
        if c:
            name=shared.person_name(g) if g else c.name
            previous_primary=(g.phone if g and g.phone else old.get('phone'))
            if previous_primary is None:
                known={phone(x.phone) for x in by_contact.get(c.id,[]) if x.phone}
                previous_primary=row['phone'] if row['phone'] in known else None
            if normal(name)!=normal(row['name']):changes.append({'field':'Child name','before':name,'after':row['name']})
            if row['phone'] and phone(previous_primary)!=row['phone']:changes.append({'field':'Registration phone','before':previous_primary or 'Not recorded','after':row['phone']})
            if normal(c.age_group)!=normal(row['age_group']):changes.append({'field':'Age group','before':c.age_group,'after':row['age_group']})
            original_guardian=(old.get('guardian_name'),old.get('guardian_phone')) if old else None
            guardian_changed=bool(original_guardian and (normal(row['guardian_name'])!=normal(original_guardian[0]) or row['guardian_phone']!=original_guardian[1]))
            guardian_matches=any(normal(x.name)==normal(row['guardian_name']) and phone(x.phone)==row['guardian_phone'] for x in by_contact.get(c.id,[]))
            if guardian_changed and not guardian_matches:warnings.append('Guardian changes require verification in the child record; current authorizations are kept')
            value,notes=allergy(row)
            medical_changed = not old or normal(old.get('allergy_notes')) != normal(row.get('allergy_notes'))
            if medical_changed and value is not None and (c.allergy!=value or (notes and normal(notes)!=normal(text(c.allergy_notes)))):
                warnings.append('Allergy information needs staff screening review; existing screening and bands are kept');counts['medical_review']+=1
            ratio=SequenceMatcher(None,normal(name),normal(row['name'])).ratio()
            conflict=bool(normal(name)!=normal(row['name']) and (ratio<.85 or guardian_changed))
            kind='identity_review' if conflict else 'updated' if changes else 'details_review' if warnings else 'unchanged';action='review' if conflict else 'update' if changes else 'keep'
            if c.location not in ('not_arrived','released') and changes:warnings.append('Child is in custody; defer changes until handoff is complete')
            confirmed=(prefs.get('replacements') or {}).get(ref)
            if conflict and confirmed and confirmed.get('child_id')==c.id and confirmed.get('row_hash')==digest(row):action='replace'
        else:
            if any(normal(shared.person_name(guests[x.guest_id]))==normal(row['name']) for x in children if not x.retired_at and x.guest_id in guests):
                warnings.append('Another child has this name; explicitly confirm a different child before adding')
        counts[kind]+=1
        if kind!='unchanged':items.append(dict(key=ref,kind=kind,reference=ref,name=row['name'],previous_name=(shared.person_name(g) if g else c.name) if c else None,
            child_id=c.id if c else None,age_group=row['age_group'],classroom=c.classroom if c else suggested,suggested_classroom=suggested,
            changes=changes,warnings=warnings,default_action=action,source=row))
    for c in children:
        if c.retired_at or not c.reference or normal(c.reference) in refs:continue
        counts['missing']+=1
        items.append(dict(key='missing:'+c.id,kind='missing',reference=c.reference,name=c.name,child_id=c.id,classroom=c.classroom,
            default_action='keep' if c.id in kept else 'review',changes=[],warnings=['Retirement keeps the previous record and all history.']))
    signature={'snapshot':source.snapshot,'baseline':baseline,'preferences':prefs,'rooms':cfg.classrooms,
        'children':[{k:getattr(c,k) for k in ('id','guest_id','name','reference','age_group','classroom','location','version','allergy','accommodation','allergy_notes','screening_wristband_assigned','allergy_cleared','accommodation_cleared','retired_at')} for c in sorted(children,key=lambda c:c.id)],
        'guests':[(g.id,g.first_name,g.last_name,g.phone,g.email,str(g.updated_at)) for g in sorted(guests.values(),key=lambda g:g.id)],
        'contacts':[{col.name:getattr(c,col.name) for col in Contact.__table__.columns} for c in sorted(contacts,key=lambda c:c.id)],'authorizations':event.guardian_authorizations}
    return dict(fingerprint=digest(signature),source_count=len(source.snapshot or []),active_count=sum(not c.retired_at for c in children),counts=counts,items=items,classrooms=cfg.classrooms or [],
        retained=[{'id':c.id,'name':c.name,'reference':c.retired_reference or c.reference,'retired_at':c.retired_at} for c in children if c.retired_at])

async def retire(event,child,actor,db,request_id):
    if child.retired_at:return
    if child.location not in ('not_arrived','released'):raise HTTPException(409,'A child in custody cannot be retired. Complete the handoff first.')
    outstanding=await db.scalar(select(JuniorOutingMember.child_id).where(JuniorOutingMember.child_id==child.id,JuniorOutingMember.departed_at.is_not(None),JuniorOutingMember.returned_at.is_(None)).limit(1))
    if outstanding:raise HTTPException(409,'Resolve the outstanding outing return before retiring this child')
    from ..routers.junior import audit,tick
    child.retired_reference=child.reference;child.reference='retired:'+child.id;child.retired_at=datetime.utcnow();tick(child)
    await audit(db,event,child,actor,'correction',request_id=request_id,notes='Retired from active roster after reviewed participant sync. History retained.')

async def add(event,cfg,row,decision,actor,db):
    from ..routers.junior import ChildIn,create_child
    room=decision.get('classroom','')
    if room and room not in (cfg.classrooms or []):raise HTTPException(400,'Choose a configured classroom or leave the child unassigned')
    active_rows=list((await db.scalars(select(Child).where(Child.event_id==event.id,Child.retired_at.is_(None)))).all())
    child=await create_child(event,cfg,ChildIn(name=row['name'],reference=row['reference'],age_group=row['age_group'],classroom=room,confirm_same_name=True),actor,db,rows=active_rows)
    guest=await db.get(Guest,child.guest_id);guest.phone=row['phone'];guest.gender=row.get('gender');guest.sms_consent=False;guest.whatsapp_consent=False
    value,notes=allergy(row)
    child.registration_profile={'allergy':{'value':value,'details':notes,'recorded_at':datetime.utcnow().isoformat()}} if value is not None else {}
    if row['guardian_name'] and row['guardian_phone']:
        adults=list((await db.scalars(select(Guest).where(Guest.event_id==event.id,Guest.phone==row['guardian_phone']))).all())
        adults=[g for g in adults if not shared.is_junior(event,g) and normal(shared.person_name(g))==normal(row['guardian_name'])]
        if len(adults)>1:raise HTTPException(409,'More than one guardian matches. Review the guardian record before applying.')
        guardian=adults[0] if adults else await shared.new_guest(event,row['guardian_name'],db,phone=row['guardian_phone'],sms_consent=False)
        db.add(Contact(child_id=child.id,guardian_guest_id=guardian.id,name=shared.person_name(guardian),phone=guardian.phone,email=guardian.email,
            relationship='emergency_contact',sms_consent=False,adult_verified=False,pickup_authorized=False,notify=False,verified_by=actor.id))
    return child

async def apply(event,cfg,source,actor,db,fingerprint,decisions,request_id):
    request_hash=digest([fingerprint,decisions])
    if source.last_request_id==request_id:
        if source.last_request_hash!=request_hash:raise HTTPException(409,'This request ID was already used for different choices')
        return source.last_result
    review=await preview(event,cfg,source,db)
    if review['fingerprint']!=fingerprint:raise HTTPException(409,'The sheet, child records or classrooms changed. Refresh and review the latest preview.')
    items={i['key']:i for i in review['items']};unknown=set(decisions)-set(items)
    if unknown:raise HTTPException(400,'The selection contains records outside this preview')
    result=dict(added=0,updated=0,retired=0,replaced=0,kept=0,messages_sent=0)
    next_baseline=dict(source.baseline or {});prefs=dict(source.review_preferences or {});kept=set(prefs.get('keep_missing',[]))
    for key,item in items.items():
        decision=decisions.get(key) or {};action=decision.get('action','review')
        allowed={'missing':{'keep','retire'},'added':{'add','keep'},'updated':{'update','keep'},'identity_review':{'same_child','replace','keep'},'details_review':{'keep'}}[item['kind']]
        if action not in allowed:raise HTTPException(400,'Choose an action for every changed, missing or reused ID before applying')
        row=item.get('source');child=await db.get(Child,item['child_id']) if item.get('child_id') else None
        if action=='keep':
            result['kept']+=1
            if item['kind']=='missing':kept.add(child.id)
            continue
        if child and child.location not in ('not_arrived','released'):raise HTTPException(409,'A selected child is in custody. Defer this record until handoff is complete.')
        if row and row.get('issues'):raise HTTPException(400,'Correct the phone information or keep that row unchanged before applying')
        if action in ('retire','replace'):
            await retire(event,child,actor,db,'participant-retire:'+digest([request_id,child.id])[:48]);result['retired']+=1;kept.discard(child.id)
            await db.flush()
        if action in ('add','replace'):
            created=await add(event,cfg,row,decision,actor,db);result['added']+=1
            if action=='replace':result['replaced']+=1
            next_baseline[row['reference']]=row
        if action in ('update','same_child'):
            from ..routers.junior import audit,tick
            guest=await db.get(Guest,child.guest_id)
            if not guest:raise HTTPException(409,'This child needs a shared Guest List identity before updating')
            before={'first_name':guest.first_name,'last_name':guest.last_name,'phone':guest.phone}
            guest.first_name=row['first_name'] or row['name'];guest.last_name=row['last_name'];child.name=shared.person_name(guest)
            if row['phone']:guest.phone=row['phone']
            if normal(child.age_group)!=normal(row['age_group']):
                if not decision.get('classroom_confirmed'):raise HTTPException(400,'Review the classroom when changing an age group')
                room=decision.get('classroom','')
                if room and room not in (cfg.classrooms or []):raise HTTPException(400,'Choose a configured classroom')
                child.age_group=row['age_group'];child.classroom=room
            tick(child)
            db.add(GuestProfileAudit(event_id=event.id,guest_id=guest.id,actor_user_id=actor.id,before=before,after={'first_name':guest.first_name,'last_name':guest.last_name,'phone':guest.phone,'source':'reviewed_jp_participants'}))
            await audit(db,event,child,actor,'correction',request_id='participant-update:'+digest([request_id,child.id])[:48],notes='Participant details updated from reviewed source. Screening, wristbands and guardian permissions preserved.')
            result['updated']+=1;next_baseline[row['reference']]=row
    for row in source.snapshot or []:
        if row['reference'] not in items:next_baseline[row['reference']]=row
    prefs['keep_missing']=sorted(kept);source.review_preferences=prefs;source.baseline=next_baseline
    source.last_applied_at=datetime.utcnow();source.last_request_id=request_id;source.last_request_hash=request_hash
    result['active_count']=review['active_count']+result['added']-result['retired'];source.last_result=dict(result)
    db.add(JuniorAudit(event_id=event.id,actor_id=actor.id,action='participant_source_applied',detail={**result,'request_id':request_id,'source_hash':digest(source.snapshot)}))
    await db.flush()
    return result

async def refresh(event_id,url):
    try:rows=await fetch(url);error=None
    except Exception as exc:rows=None;error=str(getattr(exc,'detail','Could not read the participant sheet. Previous snapshot kept.'))[:500]
    async with AsyncSessionLocal() as db:
        source=await db.scalar(select(Source).where(Source.event_id==event_id).with_for_update())
        if not source or source.url!=url or not source.enabled:return
        if rows is not None:source.snapshot=rows
        source.last_checked_at=datetime.utcnow();source.last_error=error;await db.commit()

async def tick():
    async with AsyncSessionLocal() as db:
        sources=list((await db.scalars(select(Source).join(Event,Event.id==Source.event_id).where(Source.enabled.is_(True),Source.url.is_not(None),Event.status=='active',Event.junior_program_enabled.is_(True)))).all())
        due=[(s.event_id,s.url) for s in sources if not s.last_checked_at or s.last_checked_at<=datetime.utcnow()-timedelta(seconds=60)]
    for event_id,url in due:
        try:await refresh(event_id,url)
        except Exception:logger.exception('Participant source check failed event=%s',event_id)


async def run():
    import asyncio
    while True:
        try:await tick()
        except Exception:logger.exception('Participant source polling failed')
        await asyncio.sleep(15)
