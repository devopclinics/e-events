"""Main Communications: adult-invitee parent contacts and reviewed SMS reminders."""
import csv,io,hashlib,json
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field
from sqlalchemy import select,func
from ..auth import require_event_member,require_guest_manage_access
from ..database import get_db
from ..models import Guest,GuestParentContact as Contact,Event,EventUser
from ..junior_models import JuniorMessageDelivery as Delivery
from ..services import parent_reminders as service,junior_broadcasts as broadcasts
from .junior_broadcasts import Draft,Send,preview as broadcast_preview,send as broadcast_send
router=APIRouter(prefix='/{event_id}/parent-reminders')

async def access(event_id,actor,db,write=False,contacts=False):
    event,*_=await broadcasts.access(event_id,actor,db,'parent_reminder',write=write)
    if contacts:
        await require_guest_manage_access(event_id=event_id,user=actor,db=db)
        from ..auth import _org_role
        if not actor.is_platform_superadmin and await _org_role(actor,event.org_id,db) not in ('owner','admin'):
            eu=await db.scalar(select(EventUser).where(EventUser.event_id==event_id,EventUser.user_id==actor.id))
            if eu and eu.feature_permissions is not None and eu.feature_permissions.get('guests')!='manage':raise HTTPException(403,'Manage guest access is required to edit parent contacts')

    return event

class ContactEdit(BaseModel):
    name:str=Field(default='',max_length=255)
    phone:str=Field(default='',max_length=50)
    sms_permission:bool=False
    invitee_permission:bool=False
    version:int=Field(default=0,ge=0)

def values(body):
    phone=service.number(body.phone)
    if body.phone.strip() and not phone:raise HTTPException(422,'Use a valid parent phone with country code, such as +18325550123')
    return {'name':body.name.strip(),'phone':phone,'sms_permission':body.sms_permission and bool(phone),'invitee_permission':body.invitee_permission and bool(phone)}

@router.get('')
async def options(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event=await access(event_id,actor,db)
    guests=(await db.scalars(select(Guest).where(Guest.event_id==event_id).order_by(Guest.first_name,Guest.last_name).limit(5000))).all()
    contacts={c.guest_id:c for c in (await db.scalars(select(Contact).where(Contact.event_id==event_id))).all()}
    targets,issues=await service.audience(event,db,check_history=True)
    resend_targets,_=await service.audience(event,db,check_history=True,allow_resend=True)
    phone_history={t['phone']:t for t in targets.values()}
    return {'template':(event.setup_preferences or {}).get('parent_reminder_sms') or service.DEFAULT_BODY,
        'practice_mode':broadcasts.is_practice(event),'eligible_parent_numbers':sum(not t.get('parent_prior_blocker') for t in targets.values()),'eligible_parent_numbers_with_resend':sum(not t.get('parent_prior_blocker') for t in resend_targets.values()),'previously_reminded_parent_numbers':sum(bool(t.get('parent_prior_blocker')) for t in targets.values()),'eligible_invitees':sum(len(t['contact_ids']) for t in targets.values() if not t.get('parent_prior_blocker')),
        'issues':issues,'contacts':[{'guest_id':g.id,'invitee_name':' '.join(filter(None,[g.first_name,g.last_name])),'registration_status':g.rsvp_status,'reminder_blocker':phone_history.get(contacts[g.id].phone,{}).get('parent_prior_blocker') if g.id in contacts else None,
        **(service.state(contacts[g.id])|{'version':contacts[g.id].version,'source':contacts[g.id].source} if g.id in contacts else {'name':'','phone':None,'sms_permission':False,'invitee_permission':False,'version':0,'source':None})} for g in guests]}

@router.put('/contacts/{guest_id}')
async def edit_contact(event_id:str,guest_id:str,body:ContactEdit,db=Depends(get_db),actor=Depends(require_event_member)):
    await access(event_id,actor,db,write=True,contacts=True)
    guest=await db.get(Guest,guest_id)
    if not guest or guest.event_id!=event_id:raise HTTPException(404,'Invitee not found in this event')
    contact=await db.get(Contact,guest_id)
    if (contact.version if contact else 0)!=body.version:raise HTTPException(409,'Parent contact changed. Refresh before editing.')
    changed=await service.update(db,event_id,guest_id,values(body),source='manual',actor_id=actor.id)
    await db.commit();return {'updated':changed,'messages_sent':0}

class Permissions(BaseModel):
    guest_ids:list[str]=Field(min_length=1,max_length=1000)
    sms_permission:bool=False
    invitee_permission:bool=False
    confirmed:bool=False
    preview_token:str|None=None

@router.post('/permissions')
async def permissions(event_id:str,body:Permissions,db=Depends(get_db),actor=Depends(require_event_member)):
    await access(event_id,actor,db,write=True,contacts=True)
    if len(set(body.guest_ids))!=len(body.guest_ids):raise HTTPException(422,'Select each invitee once')
    changes=[]
    for gid in sorted(body.guest_ids):
        guest=await db.get(Guest,gid);contact=await db.get(Contact,gid)
        if not guest or guest.event_id!=event_id or not contact or contact.event_id!=event_id:raise HTTPException(422,'A selected invitee has no parent contact in this event')
        if not contact.phone:raise HTTPException(422,'Add a valid parent phone before confirming permission')
        changes.append({'guest_id':gid,'invitee_name':' '.join(filter(None,[guest.first_name,guest.last_name])),
            'version':contact.version,'before':service.state(contact),'after':{**service.state(contact),'sms_permission':body.sms_permission,'invitee_permission':body.invitee_permission}})
    token=hashlib.sha256(json.dumps(changes,sort_keys=True).encode()).hexdigest()
    if not body.confirmed:return {'preview_token':token,'changes':changes,'messages_sent':0}
    if body.preview_token!=token:raise HTTPException(409,'Parent details changed. Review permission changes again.')
    changed=0
    for row in changes:changed+=bool(await service.update(db,event_id,row['guest_id'],row['after'],source='manual_permissions',actor_id=actor.id))
    await db.commit();return {'updated':changed,'messages_sent':0}

class Template(BaseModel):
    body:str=Field(min_length=1,max_length=1500)
@router.put('/template')
async def save_template(event_id:str,body:Template,db=Depends(get_db),actor=Depends(require_event_member)):
    event=await access(event_id,actor,db,write=True)
    if not body.body.strip():raise HTTPException(422,'Enter a parent reminder message')
    broadcasts.render(body.body,{'event_name':event.name,'parent_name':'Parent','child_name':'Invitee','volunteer_name':''})
    event.setup_preferences={**(event.setup_preferences or {}),'parent_reminder_sms':body.body.strip()}
    await db.commit();return {'saved':True,'messages_sent':0}

def safe(value):
    value=str(value or '')
    return "'"+value if value.lstrip().startswith(('=','+','-','@')) else value

@router.get('/template.csv')
async def contact_template(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    await access(event_id,actor,db,contacts=True)
    rows=(await db.execute(select(Guest,Contact).outerjoin(Contact,Contact.guest_id==Guest.id).where(Guest.event_id==event_id).order_by(Guest.first_name))).all()
    output=io.StringIO();writer=csv.writer(output);writer.writerow(['guest_id','first_name','last_name',*service.COLUMNS])
    for g,c in rows:writer.writerow([g.id,safe(g.first_name),safe(g.last_name),safe(c.name) if c else '',safe(c.phone) if c else '',('Yes' if c.sms_permission else 'No') if c else '',('Yes' if c.invitee_permission else 'No') if c else ''])
    return {'filename':'festio-parent-contacts.csv','csv':'\ufeff'+output.getvalue()}

class Import(BaseModel):
    csv_text:str=Field(min_length=1,max_length=500000)
    confirmed:bool=False
    preview_token:str|None=None
@router.post('/import')
async def import_contacts(event_id:str,body:Import,db=Depends(get_db),actor=Depends(require_event_member)):
    await access(event_id,actor,db,write=True,contacts=True)
    text=body.csv_text.lstrip('\ufeff');reader=csv.DictReader(io.StringIO(text));reader.fieldnames=[reheader(k) for k in (reader.fieldnames or [])]
    if not set(['guest_id',*service.COLUMNS]).issubset(reader.fieldnames):raise HTTPException(422,'Download the parent contact template and keep guest_id plus all four parent columns')
    rows=list(reader)
    if len(rows)>1000:raise HTTPException(422,'Import up to 1,000 parent contacts at once')
    changes=[];seen=set()
    for index,row in enumerate(rows,2):
        gid=(row.get('guest_id') or '').strip()
        if not gid or gid in seen:raise HTTPException(422,f'Row {index}: keep a unique existing guest_id')
        seen.add(gid);guest=await db.get(Guest,gid)
        if not guest or guest.event_id!=event_id:raise HTTPException(422,f'Row {index}: invitee does not belong to this event')
        contact=await db.get(Contact,gid)
        draft=ContactEdit(name=(row.get('parent_name') or '').strip()[:255],phone=(row.get('parent_phone') or '').strip(),sms_permission=service.yes(row.get('parent_sms_permission')),invitee_permission=service.yes(row.get('invitee_agrees_to_parent_contact')))
        after=values(draft);before=service.state(contact) if contact else {}
        changes.append({'guest_id':gid,'invitee_name':' '.join(filter(None,[guest.first_name,guest.last_name])),'version':contact.version if contact else 0,'before':before,'after':after})
    token=hashlib.sha256(json.dumps(changes,sort_keys=True).encode()).hexdigest()
    if not body.confirmed:return {'preview_token':token,'changes':changes,'messages_sent':0,'creates_guests':False}
    if body.preview_token!=token:raise HTTPException(409,'Parent contacts changed. Review the import again.')
    changed=0
    for row in changes:changed+=bool(await service.update(db,event_id,row['guest_id'],row['after'],source='parent_csv',actor_id=actor.id))
    await db.commit();return {'updated':changed,'messages_sent':0,'creates_guests':False}

def reheader(value):return str(value or '').strip().lower().replace(' ','_').replace('-','_')

class ParentDraft(Draft):
    allow_resend:bool=False
    audience:Literal['parent_reminder']='parent_reminder'
    scope:Literal['all']='all'
    channels:list[Literal['sms']]=Field(default_factory=lambda:['sms'],min_length=1,max_length=1)
    subject:str='Parent registration reminder'
    body:str=Field(default=service.DEFAULT_BODY,min_length=1,max_length=1500)
class ParentSend(ParentDraft):
    resend_confirmed:bool=False
    request_id:str=Field(min_length=8,max_length=80)
    preview_token:str=Field(min_length=64,max_length=64)
    confirmed:bool=False
    acknowledge_skips:bool=False
@router.post('/preview')
async def preview(event_id:str,body:ParentDraft,db=Depends(get_db),actor=Depends(require_event_member)):
    return await broadcast_preview(event_id,body,db,actor)
@router.post('/send',status_code=201)
async def send(event_id:str,body:ParentSend,db=Depends(get_db),actor=Depends(require_event_member)):
    if body.allow_resend and not body.resend_confirmed:raise HTTPException(400,'Confirm that you intend to resend previously delivered parent reminders')
    return await broadcast_send(event_id,body,db,actor)

@router.get('/requests/{request_id}')
async def request_status(event_id:str,request_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    from ..junior_models import JuniorAudit
    from ..services.junior_team import operation_id
    await access(event_id,actor,db)
    identity=operation_id(event_id,'junior_broadcast',request_id)
    row=await db.scalar(select(Delivery.id).where(Delivery.event_id==event_id,Delivery.audience=='parent_reminder',Delivery.operation_id==identity))
    audit=await db.get(JuniorAudit,identity) if row else None
    return {'found':bool(audit),'result':audit.detail.get('result') if audit else None}

@router.get('/history')
async def history(event_id:str,operation_id:str|None=Query(None,max_length=36),db=Depends(get_db),actor=Depends(require_event_member)):
    await access(event_id,actor,db)
    filters=[Delivery.event_id==event_id,Delivery.audience=='parent_reminder',*([Delivery.operation_id==operation_id] if operation_id else [])]
    counts=dict((await db.execute(select(Delivery.status,func.count(Delivery.id)).where(*filters).group_by(Delivery.status))).all())
    rows=(await db.scalars(select(Delivery).where(*filters).order_by(Delivery.created_at.desc()).limit(100))).all()
    return {'counts':counts,'total':sum(counts.values()),'operation_id':operation_id,'items':[{'id':r.id,'operation_id':r.operation_id,'recipient':broadcasts.masked(r.recipient),'body':r.body,'status':r.status,'error':r.error,'provider_id':r.provider_id,'created_at':r.created_at} for r in rows], 'scope':'Totals count SMS attempts, including repeat reminders. Latest 100 attempts shown. Accepted does not mean delivered.'}

@router.get('/report')
async def report(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event=await access(event_id,actor,db,write=True)
    rows=(await db.scalars(select(Delivery).where(Delivery.event_id==event.id,Delivery.audience=='parent_reminder').order_by(Delivery.created_at.desc()).limit(5000))).all()
    output=io.StringIO();writer=csv.writer(output);writer.writerow(['Batch','Recipient','Status','Submitted UTC','Provider ID','Error'])
    for r in rows:writer.writerow([r.operation_id,safe(r.recipient),r.status,str(r.created_at),safe(r.provider_id),safe(r.error)])
    return {'filename':'festio-parent-reminder-delivery.csv','csv':'\ufeff'+output.getvalue()}
