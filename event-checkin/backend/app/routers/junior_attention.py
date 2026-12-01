from datetime import datetime,timedelta
import hashlib,json
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field,field_validator
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..models import User
from ..junior_models import JuniorAttentionRequest,JuniorNotification,JuniorAudit
from ..services import junior_attention as service
from ..services.junior_permissions import can
from ..services.junior_practice import is_practice
from ..services.junior_history import page as history_page

router=APIRouter()

async def context(event_id,child_id,actor,db,write=False):
    from .junior import access,child_for
    event,_,role,_=await access(event_id,actor,db,write=write)
    if not(can(role,'attention') or can(role,'messages')):raise HTTPException(403,'Parent attention permission is required')
    return event,await child_for(event_id,child_id,db,lock=write),role

async def output(event,request,db,role):
    from ..junior_models import JuniorContact
    notices=list((await db.scalars(select(JuniorNotification).where(JuniorNotification.event_id==event.id,JuniorNotification.attention_request_id==request.id).order_by(JuniorNotification.created_at,JuniorNotification.id))).all())
    deliveries=[]
    for notice in notices:
        contact=await db.get(JuniorContact,notice.contact_id) if notice.contact_id else None
        deliveries.append({'id':notice.id,'guardian_name':contact.name if contact else 'Former guardian','channel':notice.channel,
            'recipient':service.masked(notice.recipient),'status':notice.status,'error':notice.error})
    return {'id':request.id,'created_at':request.created_at,'reason':request.reason,'include_reason':request.include_reason,
            'body':request.body,'deliveries':deliveries}


class AttentionIn(BaseModel):
    request_id:str=Field(min_length=8,max_length=80)
    contact_ids:list[str]=Field(min_length=1,max_length=10)
    channels:list[Literal['email','sms','whatsapp']]=Field(default_factory=lambda:['sms','email'],min_length=1,max_length=3)
    reason_key:Literal['general','diaper','comfort','clothing','other']='general'
    note:str|None=Field(default=None,max_length=300)
    include_reason:bool=False
    whatsapp_template_ref:str|None=Field(default=None,max_length=180)
    confirmed:bool=False
    custom_message:str|None=Field(default=None,min_length=1,max_length=1500)
    message_subject:str|None=Field(default=None,min_length=1,max_length=160)

    @field_validator('custom_message','message_subject')
    @classmethod
    def message_text(cls,value):
        if value is not None:
            value=value.strip()
            if not value:raise ValueError('Message cannot be blank')
        return value

    @field_validator('message_subject')
    @classmethod
    def subject_line(cls,value):
        if value and ('\r' in value or '\n' in value):raise ValueError('Use one line for the subject')
        return value

    @field_validator('note')
    @classmethod
    def clean_note(cls,value):
        return (' '.join(value.split()) or None) if value is not None else None


@router.get('/children/{child_id}/attention/options')
async def options(event_id:str,child_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    from ..junior_models import JuniorContact
    event,child,role=await context(event_id,child_id,actor,db)
    contacts=list((await db.scalars(select(JuniorContact).where(JuniorContact.child_id==child.id))).all())
    approved=await service.templates(event,db,approved=True)
    recipients=[]
    for c in contacts:
        from ..services import junior_guests as shared
        guardian=await shared.refresh_contact(event,child,c,db)
        if not guardian or not c.adult_verified or not c.pickup_authorized:continue
        available={}
        for channel in ['sms','email','whatsapp']:
            ref=next((t.bird_project_id+':'+t.bird_channel_template_id for t in approved if t.body==service.GENERIC_TEMPLATE and t.bird_project_id and t.bird_channel_template_id),None)
            available[channel]=await service.blocker(event,child,c,channel,db,whatsapp_ref=ref,check_template=False)
        recipients.append({'id':c.id,'name':c.name,'relationship':c.relationship,'default':bool(c.notify),
                           'email':service.masked(c.email),'phone':service.masked(c.phone),'blockers':available})
    choices=[{'name':t.name,'status':t.status,'includes_reason':t.body==service.REASON_TEMPLATE,'ref':t.bird_project_id+':'+t.bird_channel_template_id if t.bird_project_id and t.bird_channel_template_id else None} for t in await service.templates(event,db)]
    await db.commit()
    return {'child_name':child.name,'event_name':event.name,'default_message':service.DEFAULT_MESSAGE,
            'generic_template':service.GENERIC_TEMPLATE,'reason_template':service.REASON_TEMPLATE,
            'reasons':[{'key':key,'label':label,'text':text} for key,(label,text) in service.REASONS.items()],
            'contacts':recipients,'templates':choices,'practice_mode':is_practice(event),
            'presence_blocker':service.presence_blocker(event,child)}

@router.post('/children/{child_id}/attention',status_code=201)
async def send(event_id:str,child_id:str,body:AttentionIn,db=Depends(get_db),actor=Depends(require_event_member)):
    from ..junior_models import JuniorContact
    event,child,role=await context(event_id,child_id,actor,db,True)
    payload=body.model_dump(exclude={'confirmed'})
    # Keep old request fingerprints stable when new optional fields are absent.
    for key in ('custom_message','message_subject'):
        if payload[key] is None:payload.pop(key)
    payload['contact_ids']=sorted(set(body.contact_ids));payload['channels']=sorted(set(body.channels))
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    previous=await db.scalar(select(JuniorAttentionRequest).where(JuniorAttentionRequest.event_id==event_id,JuniorAttentionRequest.request_id==body.request_id))
    if previous:
        if previous.child_id!=child_id or previous.fingerprint!=digest:raise HTTPException(409,'This request ID belongs to different message details. Refresh and review the previous request.')
        return await output(event,previous,db,role)
    if not body.confirmed:raise HTTPException(400,'Review the message, recipients and channels before confirming.')
    if body.custom_message and 'whatsapp' in payload['channels']:
        raise HTTPException(409,'Custom parent messages use email and SMS. Use the approved default for WhatsApp.')
    if problem:=service.presence_blocker(event,child):raise HTTPException(409,problem)
    if await db.scalar(select(JuniorAttentionRequest.id).where(JuniorAttentionRequest.event_id==event_id,JuniorAttentionRequest.child_id==child_id,JuniorAttentionRequest.created_at>datetime.utcnow()-timedelta(seconds=60)).limit(1)):
        raise HTTPException(409,'A parent attention request was recorded recently. Review its delivery status before sending another.')
    reason=body.note or service.REASONS[body.reason_key][1]
    if not reason:raise HTTPException(400,'Type the reason for the attention request.')
    contacts=list((await db.scalars(select(JuniorContact).where(JuniorContact.child_id==child_id,JuniorContact.id.in_(payload['contact_ids'])))).all())
    if len(contacts)!=len(payload['contact_ids']):raise HTTPException(404,'A selected guardian is not linked to this child.')
    for contact in contacts:
        for channel in payload['channels']:
            problem=await service.blocker(event,child,contact,channel,db,whatsapp_ref=body.whatsapp_template_ref,include_reason=body.include_reason)
            if problem:raise HTTPException(409,contact.name+': '+problem)
    values=service.values(event,child,reason)
    if body.message_subject:values['message_subject']=body.message_subject
    message=service.render_custom(values,body.custom_message,body.include_reason) if body.custom_message else service.render(values,body.include_reason)
    request=JuniorAttentionRequest(event_id=event_id,child_id=child_id,actor_id=actor.id,request_id=body.request_id,fingerprint=digest,
        reason=reason,include_reason=body.include_reason,body=message,template_values=values,
        whatsapp_template_ref=body.whatsapp_template_ref if 'whatsapp' in payload['channels'] else None)
    db.add(request);await db.flush()
    for contact in contacts:
        for channel in payload['channels']:
            db.add(JuniorNotification(event_id=event_id,attention_request_id=request.id,contact_id=contact.id,
                channel=channel,recipient=contact.email if channel=='email' else contact.phone,body=request.body,
                status='paused' if is_practice(event) else 'queued',error='Practice: no parent message sent' if is_practice(event) else None))
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='parent_attention_requested',detail={'request_id':request.id,'child_id':child_id,'channels':payload['channels'],'include_reason':body.include_reason}))
    await db.commit();return await output(event,request,db,role)

@router.get('/children/{child_id}/attention')
async def history(event_id:str,child_id:str,before_id:str|None=None,limit:int=Query(10,ge=1,le=100),db=Depends(get_db),actor=Depends(require_event_member)):
    event,child,role=await context(event_id,child_id,actor,db)
    rows,cursor=await history_page(db,JuniorAttentionRequest,[JuniorAttentionRequest.event_id==event_id,JuniorAttentionRequest.child_id==child_id],JuniorAttentionRequest.created_at,before_id=before_id,limit=limit)
    items=[await output(event,row,db,role) for row in rows];await db.commit()
    return {'items':items,'next_cursor':cursor}
