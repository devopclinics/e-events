"""Consent-gated parent contacts for adult invitees; no guest creation or auto-send."""
import hashlib,re
from datetime import datetime
from sqlalchemy import select
from ..models import Guest,GuestParentContact as Contact,GuestParentContactAudit as Audit
from .phone_lists import parse

COLUMNS=['parent_name','parent_phone','parent_sms_permission','invitee_agrees_to_parent_contact']
DEFAULT_BODY='As-salaamu Alaikum {{parent_name}}. Registration is still pending for {{child_name}} for {{event_name}}. Please encourage them to complete their personal invitation. Thank you.'

def yes(value):return str(value or '').strip().lower() in ('yes','true','1')
def number(value):
    if str(value or '').startswith("'+"):value=str(value)[1:]
    if not str(value or '').strip() or len(str(value))>80 or '\n' in str(value) or '\r' in str(value):return None
    raw=str(value).strip()
    if not re.fullmatch(r'[0-9+(). -]+',raw) or raw.count('+')>1 or '+' in raw and not raw.startswith('+'):return None
    targets,issues,_=parse(raw)
    return next(iter(targets.values()))['phone'] if len(targets)==1 and not issues else None

def state(contact):return {k:getattr(contact,k) for k in ('name','phone','sms_permission','invitee_permission')}

async def update(db,event_id,guest_id,values,*,source,actor_id=None):
    contact=await db.get(Contact,guest_id)
    before=state(contact) if contact else {}
    if before==values or not contact and not any(values.values()):return False
    if not contact:contact=Contact(event_id=event_id,guest_id=guest_id);db.add(contact)
    else:contact.version+=1
    for key,value in values.items():setattr(contact,key,value)
    contact.source=source;contact.updated_by=actor_id;contact.updated_at=datetime.utcnow()
    db.add(Audit(event_id=event_id,guest_id=guest_id,actor_id=actor_id,source=source,before=before,after=values))
    return True

async def sync_rows(db,event_id,rows):
    """Only rows already linked by the guest importer; absent columns do nothing.
    Present blank/No permission cells revoke consent. Absent permission columns
    retain a Festio confirmation only for the same normalized parent number.
    """
    changed=invalid=0
    for guest,row in rows:
        if not any(c in row for c in COLUMNS):continue
        contact=await db.get(Contact,guest.id)
        raw=(row.get('parent_phone') or '').strip()
        phone=number(raw) if 'parent_phone' in row else contact.phone if contact else None
        if raw and not phone:invalid+=1
        same_phone=bool(contact and contact.phone==phone and phone)
        name=(row.get('parent_name') or '').strip()[:255] if 'parent_name' in row else contact.name if same_phone else ''
        sms=yes(row.get('parent_sms_permission')) if 'parent_sms_permission' in row else contact.sms_permission if same_phone else False
        agreement=yes(row.get('invitee_agrees_to_parent_contact')) if 'invitee_agrees_to_parent_contact' in row else contact.invitee_permission if same_phone else False
        changed+=bool(await update(db,event_id,guest.id,{'name':name,'phone':phone,'sms_permission':sms and bool(phone),'invitee_permission':agreement and bool(phone)},source='sheet'))
    return {'parent_contacts_updated':changed,'invalid_parent_phones':invalid}

async def audience(event,db):
    pairs=(await db.execute(select(Contact,Guest).join(Guest,Guest.id==Contact.guest_id).where(Contact.event_id==event.id,Guest.event_id==event.id).order_by(Guest.id))).all()
    targets={};issues=[]
    for contact,guest in pairs:
        name=' '.join(filter(None,[guest.first_name,guest.last_name])) or 'Invitee'
        reason=('Test invitee' if guest.is_test else 'Invitee is already registered' if guest.rsvp_status=='confirmed' else
                'Invitee is not awaiting registration' if guest.rsvp_status!='invited' else
                'Parent phone missing or invalid' if not contact.phone else
                'Parent SMS permission not recorded' if not contact.sms_permission else
                'Invitee permission to share registration status not recorded' if not contact.invitee_permission else None)
        if reason:
            issues.append({'target_id':guest.id,'name':name,'reason':reason});continue
        key=hashlib.sha256(contact.phone.encode()).hexdigest()[:32]
        target=targets.setdefault(key,{'id':key,'name':contact.name or 'Parent','phone':contact.phone,'email':None,'children':[],'sms':True,'whatsapp':False,'verified':True,'notify':True,'contact_ids':[]})
        target['children'].append(name);target['contact_ids'].append(guest.id)
        if target['name']!= (contact.name or 'Parent'):target['name']='Parent'
    if len(targets)>1000:
        from fastapi import HTTPException
        raise HTTPException(422,'This parent audience exceeds 1,000 numbers. Split the contact list before sending.')
    for target in targets.values():
        target['children']=sorted(set(target['children']));target['contact_ids']=sorted(target['contact_ids'])
    return targets,issues
