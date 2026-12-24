"""Private, read-only timetable polling; incoming snapshots preserve manual drafts."""
import asyncio,json,logging,re,time
from datetime import datetime,timezone
from urllib.parse import quote
from fastapi import HTTPException
from sqlalchemy import select
from ..config import settings
from ..database import AsyncSessionLocal
from ..models import Event,User
from ..junior_models import JuniorScheduleState,JuniorConfig
from . import junior_schedule as schedule
from .junior_rooms import support_rooms
logger=logging.getLogger(__name__)


def reader_email():
    try:return json.loads(settings.firebase_credentials).get('client_email')
    except (ValueError,TypeError):return None


def approved(event,state,connection):
    binding=state.get('private_source_approval') or {}
    return binding.get('event_id')==event.id and binding.get('org_id')==event.org_id and binding.get('spreadsheet_id')==connection.get('spreadsheet_id')


def _fetch_grid(connection):
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request,AuthorizedSession
    try:info=json.loads(settings.firebase_credentials)
    except (ValueError,TypeError):raise HTTPException(409,'Festio Google reader credentials need configuration')
    spreadsheet=connection.get('spreadsheet_id','');tab=connection.get('sheet_name','')
    if not re.fullmatch(r'[A-Za-z0-9_-]+',spreadsheet) or not tab:raise HTTPException(400,'Save a valid spreadsheet and tab first')
    credentials=service_account.Credentials.from_service_account_info(info,scopes=['https://www.googleapis.com/auth/spreadsheets.readonly'])
    transport=Request()
    def request(*args,**kwargs):
        kwargs.setdefault('timeout',20);return transport(*args,**kwargs)
    credentials.refresh(request)
    def read(session,url,params):
        response=session.get(url,params=params,timeout=25,stream=True)
        chunks=[];size=0
        for chunk in response.iter_content(chunk_size=65536):
            size+=len(chunk)
            if size>2000000:raise HTTPException(400,'Schedule source exceeds the 2 MB limit')
            chunks.append(chunk)
        payload=json.loads(b''.join(chunks))
        if response.status_code==403:
            reasons=[d.get('reason') for d in payload.get('error',{}).get('details',[])]
            message='Enable the Google Sheets API in the Festio Google Cloud project' if 'SERVICE_DISABLED' in reasons else 'Share this private workbook with the Festio reader as Viewer'
            raise HTTPException(409,message)
        if response.status_code==404:raise HTTPException(409,'Workbook not found or not shared with the Festio reader')
        if response.status_code==400:raise HTTPException(409,'Check the configured Google Sheet tab name')
        if response.status_code!=200:raise HTTPException(409,'Google Sheets is unavailable; the previous snapshot is preserved')
        return payload
    base='https://sheets.googleapis.com/v4/spreadsheets/'+spreadsheet
    with AuthorizedSession(credentials) as session:
        metadata=read(session,base,{'fields':'sheets(properties(title,gridProperties))'})
        selected=next((item.get('properties',{}) for item in metadata.get('sheets',[]) if item.get('properties',{}).get('title')==tab),None)
        if not selected:raise HTTPException(409,'Check the configured Google Sheet tab name')
        grid=selected.get('gridProperties',{});first=4 if connection.get('layout')=='master' else 1
        last=min(int(grid.get('rowCount',0)),first+1999);columns=min(int(grid.get('columnCount',0)),40)
        if last<first or columns<1:raise HTTPException(409,'The selected schedule tab is empty')
        column=chr(64+columns) if columns<=26 else 'A'+chr(64+columns-26)
        cell_range="'"+tab.replace("'","''")+"'!A"+str(first)+':'+column+str(last)
        values=read(session,base+'/values/'+quote(cell_range,safe=''),{'valueRenderOption':'FORMATTED_VALUE'}).get('values',[])
    if not values or len(values)>2000 or any(not isinstance(row,list) or len(row)>40 for row in values):raise HTTPException(400,'The selected schedule range is empty or exceeds its limits')
    return values


async def fetch_grid(connection):return await asyncio.to_thread(_fetch_grid,connection)


def due(state):
    value=state.get('last_checked_at')
    try:
        last=datetime.fromisoformat(value) if value else None
        if last and last.tzinfo is None:last=last.replace(tzinfo=timezone.utc)
    except (ValueError,TypeError):last=None
    interval=max(1,min(60,state.get('connection',{}).get('interval_minutes',5)))*60
    return not last or (datetime.now(timezone.utc)-last).total_seconds()>=interval


async def refresh(event_id,*,force=False,sessions=None):
    sessions=sessions or AsyncSessionLocal
    async with sessions() as db:
        event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update())
        record=await db.get(JuniorScheduleState,event_id)
        if not event or event.status!='active' or event.cancelled or not event.junior_program_enabled or not record:return {'checked':False}
        state=dict(record.data or {});connection=dict(state.get('connection') or {})
        if connection.get('method','push')!='server' or not connection.get('enabled'):return {'checked':False}
        if state.get('check_lease_until',0)>time.time() or not force and not due(state):return {'checked':False}
        if not approved(event,state,connection):
            state.update(status='connection_error',last_checked_at=datetime.now(timezone.utc).isoformat(),last_error='This private workbook is not approved for this event',check_lease_until=0)
            record.data=state;await db.commit()
            return {'checked':True,'status':'connection_error','error':state['last_error']}
        signature=schedule.digest(connection);actor_id=state.get('actor_id')
        try:
            from ..routers.junior_schedule import context
            actor=await db.get(User,actor_id)
            if not actor or not actor.is_active:raise HTTPException(409,'Connection administrator is inactive')
            await context(event_id,actor,db,admin=True)
        except HTTPException:
            state.update(status='connection_error',last_checked_at=datetime.now(timezone.utc).isoformat(),last_error='Reconnect with an active event administrator',check_lease_until=0)
            record.data=state;await db.commit()
            return {'checked':True,'status':'connection_error','error':state['last_error']}
        state['check_lease_until']=time.time()+90;record.data=state;await db.commit()
    try:grid=await fetch_grid(connection);error=None
    except HTTPException as exc:grid=None;error=str(exc.detail)
    except Exception:grid=None;error='Could not read Google Sheets; the previous snapshot is preserved'
    async with sessions() as db:
        event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update())
        record=await db.get(JuniorScheduleState,event_id)
        state=dict(record.data or {}) if record else {}
        if not event or not record or schedule.digest(state.get('connection',{}))!=signature:return {'checked':False,'connection_changed':True}
        if event.status!='active' or event.cancelled or not event.junior_program_enabled:return {'checked':False}
        if not approved(event,state,connection):
            state.update(status='connection_error',last_checked_at=datetime.now(timezone.utc).isoformat(),last_error='Workbook approval changed. Previous data is preserved.',check_lease_until=0)
            record.data=state;await db.commit();return {'checked':True,'status':'connection_error','error':state['last_error']}
        if grid is not None:
            try:
                from ..routers.junior_schedule import context
                actor=await db.get(User,actor_id)
                if not actor or not actor.is_active:raise HTTPException(409,'Reconnect with an active event administrator')
                event,cfg,_,_=await context(event_id,actor,db,admin=True)
                rows=schedule.canonical_rows(event,schedule.parse_grid(grid,event.timezone or 'UTC',support_room_names=support_rooms(event)))
                report=await schedule.preview(event,cfg,db,rows)
                state.update(source_rows=rows,source_fingerprint=schedule.digest(rows),source_issues=report['issues'],last_received_at=datetime.now(timezone.utc).isoformat(),status='needs_review' if report['issues'] else 'ready')
                schedule.store(event,state)
                if connection.get('authority')=='sheet' and not report['issues']:
                    await schedule.apply(event,cfg,db,actor,rows,report['fingerprint'],update_draft=False)
                    state=schedule.state(event);state['status']='synced'
                elif connection.get('authority')=='festio':state['status']='festio_controls'
            except HTTPException:
                # Roll back partial validation/application and retain the last good snapshot.
                await db.rollback()
                event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update());record=await db.get(JuniorScheduleState,event_id)
                state=dict(record.data or {})
                if schedule.digest(state.get('connection',{}))!=signature:return {'checked':False,'connection_changed':True}
                error='Schedule needs review or its administrator access changed. Previous data is preserved.'
        state.update(last_checked_at=datetime.now(timezone.utc).isoformat(),last_error=error,check_lease_until=0)
        if error:state['status']='connection_error'
        record.data=state;await db.commit()
        return {'checked':True,'status':state['status'],'error':error,'source_rows':len(state.get('source_rows',[]))}


async def tick():
    async with AsyncSessionLocal() as db:
        rows=(await db.scalars(select(JuniorScheduleState).join(Event,Event.id==JuniorScheduleState.event_id).where(Event.status=='active',Event.cancelled.is_(False),Event.junior_program_enabled.is_(True)))).all()
        ids=[r.event_id for r in rows if (r.data or {}).get('connection',{}).get('method')=='server' and (r.data or {}).get('connection',{}).get('enabled') and due(r.data)]
    for event_id in ids:
        try:await refresh(event_id)
        except Exception:logger.exception('Schedule polling failed event=%s',event_id)


async def run():
    while True:
        try:await tick()
        except Exception:logger.exception('Schedule polling tick failed')
        await asyncio.sleep(15)
