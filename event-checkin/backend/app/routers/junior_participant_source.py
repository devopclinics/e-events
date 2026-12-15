"""Admin-reviewed JP participant sources, separate from guest and shift sync."""
import csv,io
from datetime import datetime
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..junior_models import JuniorParticipantSource as Source,JuniorChild,JuniorMovement,JuniorAudit
from ..services import junior_participant_source as service

router=APIRouter(prefix='/participant-source')
class Connection(BaseModel):
    url:str=Field(min_length=1,max_length=1000)
    sheet_name:str=Field(default='Participant list',min_length=1,max_length=100)
    previous_url:str|None=Field(default=None,max_length=1000)
    enabled:bool=True
    confirmed_replacements:list[str]=Field(default_factory=list,max_length=100)
class SourceSettings(BaseModel):enabled:bool
class Upload(BaseModel):
    content:str=Field(max_length=2000000)
    filename:str=Field(default='participants.csv',max_length=100)
class Decision(BaseModel):
    action:str=Field(max_length=30)
    classroom:str=Field(default='',max_length=100)
    classroom_confirmed:bool=False
class Apply(BaseModel):
    fingerprint:str=Field(min_length=64,max_length=64)
    request_id:str=Field(min_length=8,max_length=80)
    decisions:dict[str,Decision]=Field(default_factory=dict,max_length=1500)
    reviewed:bool=False

async def context(event_id,actor,db,write=False):
    from .junior import access
    event,cfg,role,admin=await access(event_id,actor,db,write=write)
    if not admin:raise HTTPException(403,'Only a Junior Platform administrator can manage participant sources')
    if not cfg:raise HTTPException(409,'Complete Junior Platform setup first')
    return event,cfg

async def output(event,cfg,source,db):
    if not source:return {'connected':False,'review_only':True,'classrooms':cfg.classrooms or []}
    return {'connected':bool(source.url),'url':source.url,'sheet_name':source.sheet_name,'enabled':source.enabled,'review_only':True,
        'interval_seconds':60,'last_checked_at':source.last_checked_at,'last_applied_at':source.last_applied_at,'last_error':source.last_error,
        'last_result':source.last_result,'preview':await service.preview(event,cfg,source,db) if source.snapshot else None}

@router.get('')
async def get_source(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg=await context(event_id,actor,db)
    return await output(event,cfg,await db.get(Source,event_id),db)

@router.post('/connection')
async def connect(event_id:str,body:Connection,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg=await context(event_id,actor,db)
    url=service.canonical_url(body.url);rows=await service.fetch(url)
    baseline=await service.fetch(body.previous_url) if body.previous_url else None
    event,cfg=await context(event_id,actor,db,True)
    source=await db.scalar(select(Source).where(Source.event_id==event_id).with_for_update())
    if not source:source=Source(event_id=event_id,baseline={},review_preferences={});db.add(source)
    if source.url and source.url!=url and source.last_applied_at:raise HTTPException(409,'This roster has an applied source. Review changing its source separately before reconnecting.')
    if baseline is not None:
        current={service.normal(c.reference):c for c in (await db.scalars(select(JuniorChild).where(JuniorChild.event_id==event_id,JuniorChild.retired_at.is_(None)))).all()}
        for row in baseline:
            c=current.get(service.normal(row['reference']))
            if c and service.normal(c.name)!=service.normal(row['name']):raise HTTPException(409,'The previous tab does not match the current identities. Review the baseline before connecting.')
        if source.last_applied_at:raise HTTPException(409,'A previous baseline cannot replace an already applied source')
        source.baseline={r['reference']:r for r in baseline}
    source.url=url;source.sheet_name=body.sheet_name.strip();source.enabled=body.enabled;source.snapshot=rows;source.last_checked_at=datetime.utcnow();source.last_error=None
    await db.flush()
    preferences=dict(source.review_preferences or {});replacements=dict(preferences.get('replacements') or {})
    current={c.reference:c for c in (await db.scalars(select(JuniorChild).where(JuniorChild.event_id==event_id,JuniorChild.retired_at.is_(None)))).all()}
    by_ref={r['reference']:r for r in rows}
    for ref in body.confirmed_replacements:
        if ref not in current or ref not in by_ref:raise HTTPException(400,'A confirmed replacement must match both an existing child and the source')
        replacements[ref]={'child_id':current[ref].id,'row_hash':service.digest(by_ref[ref])}
    preferences['replacements']=replacements;source.review_preferences=preferences
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='participant_source_connected',detail={'url':url,'sheet_name':source.sheet_name,'rows':len(rows),'review_only':True,'confirmed_replacements':body.confirmed_replacements}))
    await db.commit();return await output(event,cfg,source,db)

@router.patch('')
async def settings(event_id:str,body:SourceSettings,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg=await context(event_id,actor,db,True);source=await db.get(Source,event_id)
    if not source or not source.url:raise HTTPException(409,'Connect a sheet first')
    source.enabled=body.enabled;await db.commit();return await output(event,cfg,source,db)

@router.delete('/connection')
async def disconnect(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg=await context(event_id,actor,db,True)
    source=await db.get(Source,event_id)
    if source:source.url=None;source.enabled=False;await db.commit()
    return await output(event,cfg,source,db)

@router.post('/refresh')
async def refresh(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg=await context(event_id,actor,db);source=await db.get(Source,event_id)
    if not source or not source.url:raise HTTPException(409,'Connect a sheet first')
    url=source.url;rows=await service.fetch(url)
    event,cfg=await context(event_id,actor,db,True);source=await db.scalar(select(Source).where(Source.event_id==event_id).with_for_update().execution_options(populate_existing=True))
    if source.url!=url:raise HTTPException(409,'The connection changed. Refresh before continuing.')
    source.snapshot=rows;source.last_checked_at=datetime.utcnow();source.last_error=None;await db.commit()
    return await output(event,cfg,source,db)

@router.post('/upload')
async def upload(event_id:str,body:Upload,db=Depends(get_db),actor=Depends(require_event_member)):
    rows=service.parse_csv(body.content);event,cfg=await context(event_id,actor,db,True)
    source=await db.get(Source,event_id)
    if source and source.url:raise HTTPException(409,'Pause and disconnect the current source before switching to file uploads')
    if not source:source=Source(event_id=event_id,baseline={},review_preferences={});db.add(source)
    source.snapshot=rows;source.sheet_name=body.filename;source.enabled=False;source.last_checked_at=datetime.utcnow();source.last_error=None
    await db.commit();return await output(event,cfg,source,db)

@router.post('/apply')
async def apply(event_id:str,body:Apply,db=Depends(get_db),actor=Depends(require_event_member)):
    if not body.reviewed:raise HTTPException(400,'Review the preview and confirm the selected changes first')
    event,cfg=await context(event_id,actor,db);source=await db.get(Source,event_id)
    if not source:raise HTTPException(409,'Connect or upload a participant source first')
    original_url=source.url
    fresh=await service.fetch(original_url) if original_url else source.snapshot
    event,cfg=await context(event_id,actor,db,True)
    source=await db.scalar(select(Source).where(Source.event_id==event_id).with_for_update().execution_options(populate_existing=True))
    if source.url!=original_url:raise HTTPException(409,'The source connection changed. Review again.')
    decisions={key:value.model_dump() for key,value in body.decisions.items()}
    request_hash=service.digest([body.fingerprint,decisions])
    if source.last_request_id==body.request_id:
        if source.last_request_hash!=request_hash:raise HTTPException(409,'This request ID was used with different choices')
        return source.last_result
    if service.digest(fresh)!=service.digest(source.snapshot):
        source.snapshot=fresh;source.last_checked_at=datetime.utcnow();source.last_error=None;await db.commit()
        raise HTTPException(409,'The sheet changed. A fresh preview is ready; review it before applying.')
    result=await service.apply(event,cfg,source,actor,db,body.fingerprint,decisions,body.request_id)
    await db.commit();return result

@router.get('/history/{child_id}')
async def retained_history(event_id:str,child_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    await context(event_id,actor,db)
    child=await db.scalar(select(JuniorChild).where(JuniorChild.event_id==event_id,JuniorChild.id==child_id))
    if not child or not child.retired_at:raise HTTPException(404,'Retained child record not found')
    movements=(await db.scalars(select(JuniorMovement).where(JuniorMovement.event_id==event_id,JuniorMovement.child_id==child_id).order_by(JuniorMovement.occurred_at.desc()).limit(100))).all()
    return {'name':child.name,'reference':child.retired_reference,'retired_at':child.retired_at,'read_only':True,
        'movements':[{'action':m.action,'at':m.occurred_at,'from':m.from_location,'to':m.to_location,'notes':m.notes} for m in movements]}
