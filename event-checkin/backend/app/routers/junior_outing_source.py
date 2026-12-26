"""Administrator-reviewed outing payment source; no automatic live roster writes."""
from datetime import date,datetime
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..junior_models import JuniorOutingSource as Source,JuniorOuting,JuniorOutingMember,JuniorAudit
from ..services import junior_outing_source as service
from .junior_participant_source import context
router=APIRouter(prefix='/outing-source')
class Connection(BaseModel):
    url:str=Field(min_length=1,max_length=1000)
    sheet_name:str=Field(default='Outing sync',min_length=1,max_length=100)
    paid_authorizes:bool=False
    enabled:bool=True
    allowed_groups:list[Literal['A','B','C','D','E']]=Field(default_factory=list,max_length=5)
class Settings(BaseModel):enabled:bool
class Apply(BaseModel):
    request_id:str=Field(min_length=8,max_length=80)
    fingerprint:str=Field(min_length=64,max_length=64)
    outing_id:str|None=Field(default=None,max_length=36)
    name:str=Field(default='',max_length=255)
    outing_date:date|None=None
    create_new:bool=False
    reviewed:bool=False
    acknowledge_holds:bool=False

async def locked(event_id,db):return await db.scalar(select(Source).where(Source.event_id==event_id).with_for_update().execution_options(populate_existing=True))

@router.get('')
async def get_source(event_id:str,outing_id:str|None=None,db=Depends(get_db),actor=Depends(require_event_member)):
    event,_=await context(event_id,actor,db)
    return await service.output(event,await db.get(Source,event_id),db,outing_id)

@router.post('/connection')
async def connect(event_id:str,body:Connection,db=Depends(get_db),actor=Depends(require_event_member)):
    await context(event_id,actor,db)
    if not body.paid_authorizes:raise HTTPException(400,'Confirm that Paid authorizes the outing for this event')
    url=service.canonical_url(body.url);rows=await service.fetch(url)
    event,_=await context(event_id,actor,db,True);source=await locked(event_id,db)
    if not source:source=Source(event_id=event_id,data={});db.add(source)
    data=dict(source.data or {})
    if data.get('outing_id') and (data.get('url')!=url or data.get('allowed_groups',[])!=body.allowed_groups):raise HTTPException(409,'Keep the applied source and age-group policy unchanged. Review a new outing connection separately.')
    data.update(url=url,sheet_name=body.sheet_name.strip(),snapshot=rows,paid_authorizes=True,allowed_groups=body.allowed_groups,enabled=body.enabled,last_checked_at=datetime.utcnow().isoformat(),last_error=None)
    source.data=data;db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='outing_source_connected',detail={'url':url,'rows':len(rows),'paid_authorizes':True,'allowed_groups':body.allowed_groups,'review_only':True}))
    await db.commit();return await service.output(event,source,db)

@router.patch('')
async def settings(event_id:str,body:Settings,db=Depends(get_db),actor=Depends(require_event_member)):
    event,_=await context(event_id,actor,db,True);source=await locked(event_id,db)
    if not source:raise HTTPException(409,'Connect an outing sheet first')
    source.data={**source.data,'enabled':body.enabled};await db.commit();return await service.output(event,source,db)

@router.post('/refresh')
async def refresh(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    await context(event_id,actor,db);source=await db.get(Source,event_id)
    if not source:raise HTTPException(409,'Connect an outing sheet first')
    url=source.data['url']
    try:rows=await service.fetch(url)
    except HTTPException as exc:
        event,_=await context(event_id,actor,db,True);source=await locked(event_id,db)
        if source.data.get('url')==url:
            source.data={**source.data,'last_error':str(exc.detail)[:500],'last_checked_at':datetime.utcnow().isoformat()};await db.commit()
        raise
    event,_=await context(event_id,actor,db,True);source=await locked(event_id,db)
    if source.data.get('url')!=url:raise HTTPException(409,'The source changed. Review the current connection.')
    source.data={**source.data,'snapshot':rows,'last_error':None,'last_checked_at':datetime.utcnow().isoformat()};await db.commit()
    return await service.output(event,source,db)

@router.post('/apply')
async def apply(event_id:str,body:Apply,db=Depends(get_db),actor=Depends(require_event_member)):
    if not body.reviewed or not body.acknowledge_holds:raise HTTPException(400,'Review eligible children, held entries and existing manual roster entries before applying')
    event,_=await context(event_id,actor,db);source=await db.get(Source,event_id)
    if not source:raise HTTPException(409,'Connect an outing sheet first')
    request_hash=service.digest(body.model_dump(mode='json'))
    if source.data.get('last_request_id')==body.request_id:
        if source.data.get('last_request_hash')!=request_hash:raise HTTPException(409,'This request ID was used for different changes')
        return source.data['last_result']
    url=source.data['url'];fresh=await service.fetch(url)
    event,_=await context(event_id,actor,db,True);source=await locked(event_id,db);data=dict(source.data)
    if data.get('url')!=url:raise HTTPException(409,'The connection changed. Review again.')
    if data.get('last_request_id')==body.request_id:
        if data.get('last_request_hash')!=request_hash:raise HTTPException(409,'This request ID was used for different changes')
        return data['last_result']
    if not data.get('paid_authorizes') or not data.get('enabled'):raise HTTPException(409,'Resume the confirmed payment-authorizes-outing connection first')
    if service.digest(fresh)!=service.digest(data.get('snapshot')):
        source.data={**data,'snapshot':fresh,'last_error':None,'last_checked_at':datetime.utcnow().isoformat()};await db.commit()
        raise HTTPException(409,'The sheet changed. Refresh and review the latest preview before applying.')
    report=await service.preview(event,source,db,'new' if body.create_new else body.outing_id)
    if report['fingerprint']!=body.fingerprint:raise HTTPException(409,'The source, child identities or outing roster changed. Refresh and review again.')
    eligible=[i for i in report['items'] if i['authorized']]
    target=None if body.create_new else body.outing_id or data.get('outing_id');outing=await db.get(JuniorOuting,target) if target else None
    if data.get('outing_id') and target!=data['outing_id']:
        previous=await db.get(JuniorOuting,data['outing_id'])
        if previous and not previous.closed:raise HTTPException(409,'Close and reconcile the linked outing before using this source for another outing')
    if outing and (outing.event_id!=event_id or outing.closed):raise HTTPException(409,'Select an open outing in this event')
    if not outing:
        if not eligible:raise HTTPException(400,'There are no matched, paid children eligible for a new outing')
        if not body.name.strip() or not body.outing_date:raise HTTPException(400,'Enter an outing name and scheduled date')
        outing=JuniorOuting(event_id=event_id,name=body.name.strip(),outing_date=body.outing_date.isoformat());db.add(outing);await db.flush()
    result={'outing_id':outing.id,'added':0,'authorized':0,'held':0,'messages_sent':0,'movements_recorded':0}
    members={m.child_id:m for m in (await db.scalars(select(JuniorOutingMember).where(JuniorOutingMember.outing_id==outing.id))).all()}
    ids={i['child_id'] for i in eligible}
    for item in eligible:
        member=members.get(item['child_id'])
        if not member:
            member=JuniorOutingMember(outing_id=outing.id,child_id=item['child_id'],permission_verified_by=actor.id);db.add(member);result['added']+=1
        member.source_managed=True;member.source_authorized=True;member.source_reference=item['reference'];member.permission_verified_by=actor.id;result['authorized']+=1
    for member in members.values():
        if member.source_managed and member.child_id not in ids:member.source_authorized=False;result['held']+=1
    data.update(outing_id=outing.id,last_applied_at=datetime.utcnow().isoformat(),last_checked_at=datetime.utcnow().isoformat(),last_error=None,last_request_id=body.request_id,last_request_hash=request_hash,last_result=result)
    source.data=data;db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='outing_source_applied',detail={**result,'source_hash':service.digest(fresh),'request_id':body.request_id,'held_source_rows':len(report['items'])-len(eligible)}))
    await db.commit();return result


class ChildConfirmation(BaseModel):
    child_id:str=Field(min_length=1,max_length=36)
    request_id:str=Field(min_length=8,max_length=80)
    fingerprint:str=Field(min_length=64,max_length=64)
    payment_confirmed:bool=False
    note:str=Field(min_length=1,max_length=500)


@router.get('/children/{child_id}/confirmation')
async def confirmation_preview(event_id:str,child_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    from ..services.junior_outing_confirmation import review
    event,_=await context(event_id,actor,db)
    return (await review(event,await db.get(Source,event_id),child_id,db))[0]


@router.post('/confirm-child')
async def confirm_child(event_id:str,body:ChildConfirmation,db=Depends(get_db),actor=Depends(require_event_member)):
    from ..services.junior_outing_confirmation import review
    from ..services import junior_team
    event,_=await context(event_id,actor,db)
    _,_,previous=await junior_team.prior(db,event,actor,'outing_payment_confirmed',body)
    if previous:return previous
    if not body.payment_confirmed or not body.note.strip():raise HTTPException(400,'Confirm that actual payment was verified and record a review note')
    source=await db.get(Source,event_id)
    if not source or not source.data.get('url'):raise HTTPException(409,'Connect an outing source first')
    url=source.data['url'];fresh=await service.fetch(url)
    event,_=await context(event_id,actor,db,True)
    identity,fingerprint,previous=await junior_team.prior(db,event,actor,'outing_payment_confirmed',body)
    if previous:return previous
    source=await locked(event_id,db)
    if not source or source.data.get('url')!=url:raise HTTPException(409,'The source changed. Review again.')
    source.data={**source.data,'snapshot':fresh,'last_checked_at':datetime.utcnow().isoformat(),'last_error':None}
    view,child,outing,item,member=await review(event,source,body.child_id,db)
    if view['fingerprint']!=body.fingerprint:raise HTTPException(409,'This child, source entry or outing changed. Review the latest details.')
    if not view['can_confirm']:raise HTTPException(409,view['blocked_reason'])
    data=dict(source.data);confirmations=dict(data.get('payment_confirmations') or {})
    confirmations[child.id]={'reference':child.reference,'guest_id':child.guest_id,'name':service.identity(child.name),'source_url':url,'outing_id':outing.id,'source_payment_status':service.normal(item['payment_status']),'actor_id':actor.id,'confirmed_at':datetime.utcnow().isoformat(),'note':body.note.strip()}
    source.data={**data,'payment_confirmations':confirmations}
    if not member:
        member=JuniorOutingMember(outing_id=outing.id,child_id=child.id,permission_verified_by=actor.id);db.add(member)
    member.source_managed=True;member.source_authorized=True;member.source_reference=child.reference;member.permission_verified_by=actor.id
    await db.flush()
    qualification=(await service.child_qualifications(event,db)).get(child.id)
    if not qualification or not qualification['roster_authorized']:raise HTTPException(409,'The updated outing entry could not be authorized. Review again.')
    result={'child_id':child.id,'reference':child.reference,'outing_id':outing.id,'qualification':qualification,'messages_sent':0,'movements_recorded':0,'sheet_unchanged':True}
    junior_team.finish(db,event,actor,'outing_payment_confirmed',identity,fingerprint,result)
    await db.commit();return result
