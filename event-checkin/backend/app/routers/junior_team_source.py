"""Administrator-only staff source controls, independent of shift/participant imports."""
from datetime import datetime
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..junior_models import JuniorTeamSource as Source,JuniorAudit
from ..services import junior_team_source as service,junior_team as team
from .junior_participant_source import context
router=APIRouter(prefix='/team-source')
class Connection(BaseModel):
    url:str=Field(min_length=1,max_length=1000)
    sheet_name:str=Field(default='Team list',min_length=1,max_length=100)
class Settings(BaseModel):
    enabled:bool
    auto_add:bool=False
class Upload(BaseModel):
    content:str=Field(max_length=2000000)
    filename:str=Field(default='team.csv',max_length=100)
class Apply(BaseModel):
    fingerprint:str=Field(min_length=64,max_length=64)
    request_id:str=Field(min_length=8,max_length=80)
    keys:list[str]=Field(max_length=1500)
    reviewed:bool=False

async def locked(event_id,actor,db):
    event,cfg=await context(event_id,actor,db,True)
    await db.refresh(cfg)
    source=await db.scalar(select(Source).where(Source.event_id==event_id).with_for_update().execution_options(populate_existing=True))
    return event,cfg,source
async def output(event,cfg,source,db):
    if not source:return {'connected':False}
    d=source.data or {}
    return {k:d.get(k) for k in ('url','sheet_name','enabled','auto_add','last_checked_at','last_applied_at','last_error','last_result')}|{'connected':bool(d.get('url')),'interval_seconds':60,'preview':await service.preview(event,cfg,source,db) if d.get('snapshot') else None}
@router.get('')
async def get(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg=await context(event_id,actor,db)
    return await output(event,cfg,await db.get(Source,event_id),db)
@router.post('/connection')
async def connect(event_id:str,body:Connection,db=Depends(get_db),actor=Depends(require_event_member)):
    await context(event_id,actor,db)
    url=service.canonical_url(body.url);rows=await service.fetch(url)
    event,cfg,source=await locked(event_id,actor,db)
    if source and source.data.get('url') and source.data['url']!=url:raise HTTPException(409,'Disconnect the previous team source before connecting another tab')
    if not source:source=Source(event_id=event_id,data={});db.add(source)
    source.data={**(source.data or {}),'url':url,'sheet_name':body.sheet_name.strip(),'snapshot':rows,'enabled':True,'auto_add':False,'actor_id':actor.id,'last_checked_at':datetime.utcnow().isoformat(),'last_error':None}
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='team_source_connected',detail={'url':url,'rows':len(rows),'messages_sent':0}))
    await db.commit();return await output(event,cfg,source,db)
@router.patch('')
async def settings(event_id:str,body:Settings,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,source=await locked(event_id,actor,db)
    if not source or not source.data.get('url'):raise HTTPException(409,'Connect a team sheet first')
    source.data={**source.data,'enabled':body.enabled,'auto_add':body.auto_add,'actor_id':actor.id}
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='team_source_settings',detail=body.model_dump()))
    await db.commit();return await output(event,cfg,source,db)
@router.delete('/connection')
async def disconnect(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,source=await locked(event_id,actor,db)
    if source:
        source.data={**source.data,'url':None,'enabled':False,'auto_add':False}
        db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='team_source_disconnected',detail={}))
        await db.commit()
    return await output(event,cfg,source,db)
@router.post('/refresh')
async def refresh(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    await context(event_id,actor,db)
    source=await db.get(Source,event_id)
    if not source or not source.data.get('url'):raise HTTPException(409,'Connect a team sheet first')
    url=source.data['url'];rows=await service.fetch(url)
    event,cfg,source=await locked(event_id,actor,db)
    if not source or source.data.get('url')!=url:raise HTTPException(409,'The connection changed. Review again.')
    source.data={**source.data,'snapshot':rows,'last_checked_at':datetime.utcnow().isoformat(),'last_error':None}
    await db.commit();return await output(event,cfg,source,db)
@router.post('/upload')
async def upload(event_id:str,body:Upload,db=Depends(get_db),actor=Depends(require_event_member)):
    await context(event_id,actor,db);rows=service.parse_csv(body.content)
    event,cfg,source=await locked(event_id,actor,db)
    if source and source.data.get('url'):raise HTTPException(409,'Disconnect the team sheet before using a file')
    if not source:source=Source(event_id=event_id,data={});db.add(source)
    source.data={**(source.data or {}),'snapshot':rows,'sheet_name':body.filename,'enabled':False,'auto_add':False,'last_checked_at':datetime.utcnow().isoformat(),'last_error':None}
    await db.commit();return await output(event,cfg,source,db)
@router.post('/apply')
async def apply(event_id:str,body:Apply,db=Depends(get_db),actor=Depends(require_event_member)):
    if not body.reviewed:raise HTTPException(400,'Confirm the reviewed rows first')
    event,cfg=await context(event_id,actor,db)
    identity,fingerprint,prior=await team.prior(db,event,actor,'team_source_apply',body)
    if prior:return prior
    source=await db.get(Source,event_id)
    if not source:raise HTTPException(409,'Connect or upload a team source first')
    url=source.data.get('url');rows=await service.fetch(url) if url else source.data.get('snapshot',[])
    event,cfg,source=await locked(event_id,actor,db)
    if not source or source.data.get('url')!=url:raise HTTPException(409,'The connection changed. Review again.')
    source.data={**source.data,'snapshot':rows}
    if (await service.preview(event,cfg,source,db))['fingerprint']!=body.fingerprint:raise HTTPException(409,'The sheet or saved team changed. Check for updates and review again; nothing was applied.')
    # Recheck after acquiring the event lock for concurrent retries.
    identity,fingerprint,prior=await team.prior(db,event,actor,'team_source_apply',body)
    if prior:return prior
    result=await service.apply(event,cfg,source,db,actor,body.keys)
    team.finish(db,event,actor,'team_source_apply',identity,fingerprint,result)
    await db.commit();return result
