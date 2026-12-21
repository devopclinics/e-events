"""Reusable invitation applications. Approval never confirms an RSVP."""
import hashlib,json,uuid
from ..services.registration_closure import closed_registration_page
from datetime import datetime
from pathlib import Path
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel,Field,field_validator
from sqlalchemy import select
from ..auth import require_event_member,require_guest_manage_access
from ..database import get_db
from ..models import Event,Guest,InvitationRequest as Application,ScheduledCommunication as Communication,ScheduledCommunicationDelivery as Delivery
from ..ratelimit import rate_limit
from ..services.parent_reminders import number
from ..services.source_invitations import phone_key
from ..services.phone_list_messaging import access as messaging_access
router=APIRouter()

class Question(BaseModel):
    id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,50}$')
    label:str=Field(min_length=1,max_length=240)
    type:Literal['text','textarea','select','yes_no']='text'
    required:bool=False
    options:list[str]=Field(default_factory=list,max_length=15)
    @field_validator('label')
    @classmethod
    def label_nonempty(cls,v):
        if not v.strip():raise ValueError('Question label is required')
        return v.strip()
    @field_validator('options')
    @classmethod
    def choices(cls,v):
        if any(not s.strip() or len(s)>150 for s in v) or len(set(v))!=len(v):raise ValueError('Use unique, nonblank choices under 150 characters')
        return v
class Configuration(BaseModel):
    enabled:bool=False
    waitlist_only:bool=False
    title:str=Field(default='Request an invitation',min_length=1,max_length=120)
    introduction:str=Field(default='Tell us a little about yourself. The event team will review your request before sending an invitation.',max_length=1000)
    require_adult:bool=True
    questions:list[Question]=Field(default_factory=list,max_length=20)
    revision:str=''

def config(event):return (event.setup_preferences or {}).get('invitation_requests') or Configuration().model_dump(exclude={'revision'})
def revision(c):return hashlib.sha256(json.dumps(c,sort_keys=True).encode()).hexdigest()
def public_url(e):return '/api/invitation-requests/public/'+str(e.rsvp_token)+'/form'
async def admin(event_id,actor,db,write=False):
    await require_guest_manage_access(event_id=event_id,user=actor,db=db)
    if write:await messaging_access(event_id,actor,db,write=True)
    e=await db.scalar(select(Event).where(Event.id==event_id).with_for_update().execution_options(populate_existing=True)) if write else await db.get(Event,event_id)
    return e
def registration_closed(e):
    return e.rsvp_deadline is not None and datetime.utcnow() >= e.rsvp_deadline

def requests_closed(e):
    c=config(e)
    return registration_closed(e) and not (c.get('enabled') and c.get('waitlist_only'))

async def public_event(token,db,*,allow_closed=False):
    e=await db.scalar(select(Event).where(Event.rsvp_token==token,Event.status=='active'))
    if e and requests_closed(e):
        if allow_closed:return e
        raise HTTPException(410,'Registration closed. We are no longer accepting registrations or waiting-list requests.')
    if not e or not config(e).get('enabled'):raise HTTPException(404,'Invitation requests are not available')
    return e

@router.get('/events/{event_id}')
async def options(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    e=await admin(event_id,actor,db);c=config(e)
    rows=(await db.scalars(select(Application).where(Application.event_id==event_id).order_by(Application.created_at.desc()).limit(2000))).all()
    deliveries={}
    ids=[r.communication_id for r in rows if r.communication_id]
    if ids:
        deliveries={d.communication_id:{'status':d.status,'error':d.error,'channels':d.channels_sent} for d in (await db.scalars(select(Delivery).where(Delivery.communication_id.in_(ids)))).all()}
    from ..services.capacity_waitlist import full
    waiting=await full(db,e)
    return {'registration_closed':registration_closed(e),'capacity_waitlist_active':waiting,'capacity':e.rsvp_capacity,'configuration':c,'revision':revision(c),'public_url':public_url(e),'requests':[{'id':r.id,'first_name':r.first_name,'last_name':r.last_name,'phone':r.phone,'answers':r.answers,'questions':r.questions,'status':r.status,'intake_mode':r.intake_mode,'created_at':r.created_at,'reviewed_at':r.reviewed_at,'reviewed_by':r.reviewed_by,'guest_id':r.guest_id,'delivery':deliveries.get(r.communication_id)} for r in rows]}

@router.put('/events/{event_id}/configuration')
async def configure(event_id:str,body:Configuration,db=Depends(get_db),actor=Depends(require_event_member)):
    e=await admin(event_id,actor,db,True)
    if body.revision!=revision(config(e)):raise HTTPException(409,'The form changed. Refresh before saving.')
    if len({q.id for q in body.questions})!=len(body.questions) or any(q.type=='select' and len(q.options)<2 for q in body.questions):raise HTTPException(422,'Use distinct question IDs and at least two choices for each choice question')
    if body.enabled and (not e.rsvp_enabled or e.invite_mode!='closed'):raise HTTPException(409,'Enable invitation-only registration before enabling invitation requests')
    e.setup_preferences={**(e.setup_preferences or {}),'invitation_requests':body.model_dump(exclude={'revision'})};await db.commit()
    return {'saved':True}

@router.get('/public/{token}')
async def public_config(token:str,db=Depends(get_db)):
    e=await public_event(token,db);c=config(e)
    from ..services.capacity_waitlist import full
    waiting=c.get('waitlist_only') or await full(db,e)
    if c.get('waitlist_only'):
        return {'event_name':e.name,'configuration':{**c,'title':'Join the waiting list'},'revision':revision(c),'intake_mode':'waiting_list'}
    effective={**c,'title':'Join the waiting list','introduction':f'All {e.rsvp_capacity} places are confirmed. Submit a waiting-list request for the event team to review. If approved, you will receive a personal link to complete your waiting-list registration. A place is not guaranteed.'} if waiting else c
    return {'event_name':e.name,'configuration':effective,'revision':revision(c),'intake_mode':'waiting_list' if waiting else 'invitation'}

@router.get('/public/{token}/form',response_class=HTMLResponse)
async def form(token:str,db=Depends(get_db)):
    e=await public_event(token,db,allow_closed=True)
    if requests_closed(e):
        return HTMLResponse(closed_registration_page(e.name,e.rsvp_token),status_code=410,headers={'Cache-Control':'no-store','X-Robots-Tag':'noindex','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})
    return HTMLResponse((Path(__file__).parent.parent/'invitation_request.html').read_text(),headers={'Cache-Control':'no-store','X-Robots-Tag':'noindex','Content-Security-Policy':"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})

class Submission(BaseModel):
    first_name:str=Field(min_length=1,max_length=100)
    last_name:str=Field(min_length=1,max_length=100)
    phone:str=Field(min_length=7,max_length=50)
    answers:dict[str,str]=Field(default_factory=dict,max_length=20)
    adult_confirmed:bool=False
    sms_permission:bool=False
    revision:str=Field(max_length=64)
    website:str=Field(default='',max_length=200)

@router.post('/public/{token}',dependencies=[Depends(rate_limit(limit=10,window=3600,scope='invitation-request-submit',key='client_ip'))])
async def submit(token:str,body:Submission,db=Depends(get_db)):
    e=await public_event(token,db)
    e=await db.scalar(select(Event).where(Event.id==e.id).with_for_update().execution_options(populate_existing=True))
    if requests_closed(e):raise HTTPException(410,'Registration closed. We are no longer accepting registrations or waiting-list requests.')
    c=config(e)
    if not c.get('enabled'):raise HTTPException(404,'Invitation requests are not available')
    if body.website:return {'received':True}
    if body.revision!=revision(c):raise HTTPException(409,'The form has changed. Refresh and complete the latest questions.')
    phone=number(body.phone)
    if not phone or not body.first_name.strip() or not body.last_name.strip():raise HTTPException(422,'Enter your name and a valid phone number with country code')
    if not body.sms_permission or c.get('require_adult') and not body.adult_confirmed:raise HTTPException(422,'Confirm the age requirement and SMS permission')
    questions=c.get('questions',[]);allowed={q['id'] for q in questions}
    if set(body.answers)-allowed:raise HTTPException(422,'An answer does not belong to this form')
    for q in questions:
        answer=body.answers.get(q['id'],'').strip()
        if q.get('required') and not answer:raise HTTPException(422,'Answer: '+q['label'])
        choices=['Yes','No'] if q['type']=='yes_no' else q.get('options',[]) if q['type']=='select' else None
        if len(answer)>2000 or answer and choices is not None and answer not in choices:raise HTTPException(422,'Check answer: '+q['label'])
    from ..services.capacity_waitlist import full
    intake_mode='waiting_list' if c.get('waitlist_only') or await full(db,e) else 'invitation'
    if c.get('waitlist_only'):
        confirmed_phones=(await db.scalars(select(Guest.phone).where(Guest.event_id==e.id,Guest.rsvp_status=='confirmed'))).all()
        if any(phone_key(value)==phone_key(phone) for value in confirmed_phones):
            return {'received':True,'intake_mode':'waiting_list'}
    existing=await db.scalar(select(Application).where(Application.event_id==e.id,Application.phone==phone))
    if not existing:
        db.add(Application(event_id=e.id,first_name=body.first_name.strip(),last_name=body.last_name.strip(),phone=phone,answers=body.answers,questions=questions,sms_permission=True,adult_confirmed=body.adult_confirmed,intake_mode=intake_mode));await db.commit()
    return {'received':True,'intake_mode':intake_mode}

class Decision(BaseModel):
    ids:list[str]=Field(min_length=1,max_length=200)
    decision:Literal['approve','decline']
    confirmed:bool=False

@router.post('/events/{event_id}/review')
async def review(event_id:str,body:Decision,db=Depends(get_db),actor=Depends(require_event_member)):
    e=await admin(event_id,actor,db,True)
    return await perform_review(e,body,db,actor.id)

async def perform_review(e,body,db,reviewer_id,*,commit=True):
    event_id=e.id
    if not body.confirmed:raise HTTPException(400,'Confirm approval and SMS invitation sending before continuing')
    if body.decision=='approve' and registration_closed(e):raise HTTPException(409,'Registration closed. New invitation approvals are disabled.')
    if e.invite_mode!='closed' or not e.rsvp_enabled or e.status!='active':raise HTTPException(409,'This event must have active invitation-only registration')
    rows=(await db.scalars(select(Application).where(Application.event_id==event_id,Application.id.in_(body.ids)).with_for_update())).all()
    if len(rows)!=len(set(body.ids)):raise HTTPException(404,'A request was not found in this event')
    for r in rows:
        if r.status!='pending':continue
        if body.decision=='approve':
            matches=[g for g in (await db.scalars(select(Guest).where(Guest.event_id==event_id))).all() if phone_key(g.phone)==phone_key(r.phone)]
            if len(matches)>1:raise HTTPException(409,'Multiple guests share '+r.phone+'. Resolve the guest records before approval.')
            if matches and (matches[0].first_name.strip().casefold(),matches[0].last_name.strip().casefold())!=(r.first_name.casefold(),r.last_name.casefold()):raise HTTPException(409,'This phone belongs to a differently named guest. Resolve that guest record before approval.')
            guest=matches[0] if matches else Guest(event_id=event_id,first_name=r.first_name,last_name=r.last_name,phone=r.phone,email=None,rsvp_status='invited',sms_consent=True)
            if not matches:db.add(guest);await db.flush()
            r.guest_id=guest.id
            queued=await db.scalar(select(Communication).join(Delivery,Delivery.communication_id==Communication.id).where(Communication.event_id==event_id,Delivery.guest_id==guest.id,Communication.communication_type=='invitation',Delivery.status.in_(['pending','sending','uncertain','sent'])))
            if not guest.invite_sent_at and guest.rsvp_status=='invited' and not queued:
                com=Communication(id=str(uuid.uuid5(uuid.NAMESPACE_URL,'festio:approved-invitation:'+r.id)),event_id=event_id,name='Approved invitation request',communication_type='invitation',approved_request_invitation=True,trigger_type='absolute',scheduled_for_utc=datetime.utcnow(),timezone=e.timezone or 'UTC',channels=['sms'],audience_type='not_invited',audience_mode='frozen',status='scheduled');db.add(com);await db.flush();db.add(Delivery(communication_id=com.id,guest_id=guest.id,status='pending'));r.communication_id=com.id
            elif queued:r.communication_id=queued.id
        r.status='approved' if body.decision=='approve' else 'declined';r.reviewed_by=reviewer_id;r.reviewed_at=datetime.utcnow()
    if commit:await db.commit()
    return {'reviewed':len(rows),'decision':body.decision}
