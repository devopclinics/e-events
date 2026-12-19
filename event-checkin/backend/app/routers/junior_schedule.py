"""Reusable schedule templates and authenticated private Google Sheet pushes."""
from ..services.junior_rooms import support_rooms,staff_rooms
import base64,csv,io,secrets,hashlib,hmac,re
from datetime import datetime,timezone
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Header
from pydantic import BaseModel,Field
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..models import Event,User
from ..junior_models import JuniorAudit
from ..services import junior_schedule as service

async def context(event_id,actor,db,**kwargs):
    from .junior_team import context as team_context
    result=await team_context(event_id,actor,db,**kwargs)
    await service.load_state(result[0],db)
    return result
router=APIRouter(prefix='/schedule')
class Rows(BaseModel):
    cancel_removed:bool=False
    rows:list[dict[str,str]]=Field(min_length=1,max_length=1500)
class ImportIn(BaseModel):
    content:str=Field(max_length=2000000)
    filename:str=Field(max_length=200)
class ReviewRows(Rows):
    rows:list[dict[str,str]]=Field(max_length=1500)
class ApplyIn(ReviewRows):fingerprint:str
class Connection(BaseModel):
    spreadsheet_url:str=Field(max_length=1000)
    sheet_name:str=Field(min_length=1,max_length=100)
    layout:Literal['master','template']='template'
    authority:Literal['review','sheet','festio']='review'
    enabled:bool=True
class Push(BaseModel):
    spreadsheet_id:str=Field(max_length=100)
    sheet_name:str=Field(max_length=100)
    grid:list[list]=Field(max_length=2000)

@router.get('')
async def get_schedule(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,_,_=await context(event_id,actor,db,admin=True,write=False)
    state=service.state(event);state.pop('token_hash',None);state.pop('actor_id',None)
    return {**state,'timezone':event.timezone or 'UTC','classrooms':staff_rooms(event,cfg),'support_rooms':support_rooms(event)}

@router.post('/import')
async def import_schedule(event_id:str,body:ImportIn,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,_,_=await context(event_id,actor,db,admin=True)
    try:
        if body.filename.lower().endswith('.xlsx'):
            import openpyxl
            raw=base64.b64decode(body.content,validate=True)
            from zipfile import ZipFile
            with ZipFile(io.BytesIO(raw)) as archive:
                if sum(f.file_size for f in archive.infolist())>10000000:raise ValueError('Workbook is too large')
            workbook=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
            sheet=workbook['Master Copy'] if 'Master Copy' in workbook.sheetnames else workbook.active
            grid=[list(r) for r in sheet.iter_rows(min_row=1,max_row=min(sheet.max_row,2001),max_col=min(sheet.max_column,41),values_only=True)]
        else:grid=list(csv.reader(io.StringIO(body.content.lstrip('\ufeff'))))
        rows=service.parse_grid(grid,event.timezone or 'UTC')
    except HTTPException:raise
    except Exception:raise HTTPException(400,'Could not read this file. Upload a CSV or XLSX schedule template.')
    return {'rows':rows,'preview':await service.preview(event,cfg,db,rows)}

@router.post('/preview')
async def preview(event_id:str,body:ReviewRows,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,_,_=await context(event_id,actor,db,admin=True)
    return await service.preview(event,cfg,db,body.rows,cancel_removed=body.cancel_removed,allow_empty=True)

@router.post('/apply')
async def apply(event_id:str,body:ApplyIn,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,_,_=await context(event_id,actor,db,admin=True)
    result=await service.apply(event,cfg,db,actor,body.rows,body.fingerprint,cancel_removed=body.cancel_removed,allow_empty=True)
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='staff_schedule_applied',detail=result));await db.commit();return result

@router.post('/template')
async def save_template(event_id:str,body:Rows,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,_,_=await context(event_id,actor,db,admin=True)
    if any(set(row)-set(service.HEADERS) for row in body.rows):raise HTTPException(400,'Use schedule template fields only')
    state=service.state(event);state['template']=body.rows;service.store(event,state);await db.commit();return {'saved':len(body.rows)}

@router.post('/connection')
async def connect(event_id:str,body:Connection,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,_,_=await context(event_id,actor,db,admin=True)
    match=re.fullmatch(r'https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)(?:/[^\s]*)?',body.spreadsheet_url)
    if not match:raise HTTPException(400,'Use a Google Sheets spreadsheet link')
    state=service.state(event);old=state.get('connection',{})
    if state.get('applied') and old.get('spreadsheet_id') and old['spreadsheet_id']!=match[1]:raise HTTPException(409,'This event already has linked shifts from another sheet. Use a separate event or keep the original source.')
    state['connection']={**body.model_dump(exclude={'spreadsheet_url'}),'spreadsheet_id':match[1],'spreadsheet_url':body.spreadsheet_url}
    state['actor_id']=actor.id
    if not state.get('last_received_at'):state['status']='awaiting_connection'
    service.store(event,state);await db.commit();return {'saved':True}

@router.post('/connection/script')
async def connection_script(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,_,_=await context(event_id,actor,db,admin=True);state=service.state(event);connection=state.get('connection')
    if not connection:raise HTTPException(400,'Save a sheet connection first')
    token=secrets.token_urlsafe(40);state['token_hash']=hashlib.sha256(token.encode()).hexdigest();service.store(event,state);await db.commit()
    from ..config import settings
    # Source-specific, private push: the owner authorizes Apps Script. No public sharing needed.
    import json
    endpoint=settings.frontend_url.rstrip('/')+'/api/events/'+event_id+'/junior/team/schedule/source'
    script='''// Paste into Extensions > Apps Script in the connected workbook.
// Run installFestioScheduleSync once and approve your Google permissions.
// This script only reads the selected tab and sends schedule cells to Festio.
const FESTIO = CONFIG;
function syncFestioSchedule() {
  const book = SpreadsheetApp.openById(FESTIO.spreadsheetId);
  const sheet = book.getSheetByName(FESTIO.sheetName);
  if (!sheet) throw new Error('Configured schedule tab was not found');
  const first = FESTIO.layout === 'master' ? 4 : 1;
  const columns = FESTIO.layout === 'master' ? 7 : 11;
  const count = sheet.getLastRow() - first + 1;
  if (count < 1 || count > 2000) throw new Error('Schedule must contain 1 to 2000 rows');
  const grid = sheet.getRange(first, 1, count, columns).getDisplayValues();
  const result = UrlFetchApp.fetch(FESTIO.endpoint, {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: {Authorization: 'Bearer ' + FESTIO.token},
    payload: JSON.stringify({spreadsheet_id: FESTIO.spreadsheetId, sheet_name: FESTIO.sheetName, grid: grid})
  });
  if (result.getResponseCode() >= 300) throw new Error('Festio sync failed: ' + result.getResponseCode());
}
function installFestioScheduleSync() {
  syncFestioSchedule();
  ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === 'syncFestioSchedule').forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('syncFestioSchedule').timeBased().everyMinutes(5).create();
}
function stopFestioScheduleSync() {
  ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === 'syncFestioSchedule').forEach(t => ScriptApp.deleteTrigger(t));
}
'''.replace('CONFIG',json.dumps({'endpoint':endpoint,'token':token,'spreadsheetId':connection['spreadsheet_id'],'sheetName':connection['sheet_name'],'layout':connection['layout']}))
    return {'script':script}

@router.post('/source')
async def source(event_id:str,body:Push,authorization:str=Header(default=''),db=Depends(get_db)):
    event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update())
    if event:await service.load_state(event,db)
    state=service.state(event) if event else {};connection=state.get('connection',{})
    supplied=hashlib.sha256(authorization.removeprefix('Bearer ').encode()).hexdigest()
    if not state.get('token_hash') or not hmac.compare_digest(supplied,state['token_hash']):raise HTTPException(401,'Invalid schedule connection')
    if not connection.get('enabled'):raise HTTPException(409,'Schedule connection is paused')
    if body.spreadsheet_id!=connection.get('spreadsheet_id') or body.sheet_name!=connection.get('sheet_name'):raise HTTPException(403,'Schedule source does not match the connection')
    actor=await db.get(User,state['actor_id'])
    if not actor or not actor.is_active:raise HTTPException(403,'Reconnect with an active administrator')
    _,cfg,_,_=await context(event_id,actor,db,admin=True)
    try:
        rows=service.parse_grid(body.grid,event.timezone or 'UTC');report=await service.preview(event,cfg,db,rows)
        state.update(last_received_at=datetime.now(timezone.utc).isoformat(),status='needs_review' if report['issues'] else 'ready',source_rows=rows,source_fingerprint=service.digest(rows),source_issues=report['issues']);service.store(event,state)
        if connection['authority']=='sheet' and not report['issues']:
            await service.apply(event,cfg,db,actor,rows,report['fingerprint'],update_draft=False);state=service.state(event);state['status']='synced';service.store(event,state)
        elif connection['authority']=='festio':state['status']='festio_controls';service.store(event,state)
        await db.commit();return {'status':state['status'],'issues':report['issues']}
    except HTTPException as exc:
        await db.rollback()
        # Return a useful error without echoing source cells to the external script.
        raise HTTPException(exc.status_code,'Schedule needs attention. Open the Festio schedule workspace.')

@router.post('/prepare-classrooms')
async def prepare_classrooms(event_id:str,body:Rows,db=Depends(get_db),actor=Depends(require_event_member)):
    """Explicitly add missing rooms and extend matched staff assignments. No child moves."""
    from ..junior_models import JuniorVolunteerProfile as Profile
    event,cfg,_,_=await context(event_id,actor,db,admin=True)
    report=await service.preview(event,cfg,db,body.rows)
    rooms=list(dict.fromkeys(str(r.get('classroom') or '').strip() for r in body.rows if r.get('classroom')))
    if len(rooms)>30 or any(len(room)>100 for room in rooms):raise HTTPException(400,'Use up to 30 classrooms with names of at most 100 characters')
    if any(room.casefold() in {r.casefold() for r in support_rooms(event)} and room not in support_rooms(event) for room in rooms):raise HTTPException(400,'Use the exact configured support room name')
    before=list(cfg.classrooms or []);combined=list(dict.fromkeys(before+[room for room in rooms if room not in support_rooms(event)]))
    if len(combined)>30:raise HTTPException(400,'This event can have at most 30 configured classrooms')
    cfg.classrooms=combined;count=0
    from ..services import junior_programme
    junior_programme.sync_classroom_groups(event,combined,db,actor)
    for row in report['rows']:
        room=row['row']['classroom']
        if not room:continue
        for assignment in row['assignments']:
            profile=await db.get(Profile,assignment['desired']['event_user_id'])
            if profile and room not in (profile.classrooms or []):
                profile.classrooms=list(profile.classrooms or [])+[room];profile.version+=1;count+=1
    result={'classrooms_added':len(cfg.classrooms)-len(before),'staff_assignments_added':count}
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='schedule_classrooms_prepared',detail=result))
    await db.commit();return result


class DraftIn(BaseModel):
    rows:list[dict[str,str]]=Field(default_factory=list,max_length=1500)
    expected_revision:int=Field(ge=0)

@router.put('/draft')
async def save_draft(event_id:str,body:DraftIn,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,_,_=await context(event_id,actor,db,admin=True)
    current=service.state(event)
    if current.get('draft_revision',0)!=body.expected_revision:raise HTTPException(409,'Another editor saved this draft. Reload it before replacing their changes.')
    if any(set(row)-set(service.HEADERS) for row in body.rows):raise HTTPException(400,'Use schedule template fields only')
    current.update(draft_rows=body.rows,draft_revision=body.expected_revision+1,draft_updated_at=datetime.now(timezone.utc).isoformat())
    service.store(event,current)
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='staff_schedule_draft_saved',detail={'rows':len(body.rows),'revision':body.expected_revision+1}))
    await db.commit();return {'revision':body.expected_revision+1,'saved':len(body.rows)}
