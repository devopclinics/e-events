"""Reviewed, event-scoped staff schedule imports. Never imports child support notes."""
import csv,io,json,hashlib,re,uuid
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Event,EventUser,User
from ..junior_models import JuniorVolunteerProfile as Profile,JuniorVolunteerShift as Shift,JuniorScheduleState
HEADERS=['row_id','date','start','end','timezone','task','classroom','staff']
LIMIT=1500

async def load_state(event,db):
    record=await db.get(JuniorScheduleState,event.id)
    event._schedule_record=record or JuniorScheduleState(event_id=event.id,data={})
    event._schedule_db=db
def state(event):return dict(event._schedule_record.data or {})
def store(event,value):
    event._schedule_record.data=dict(value)
    event._schedule_db.add(event._schedule_record)
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()
def normal(value):
    value=re.sub(r'\([^)]*\)|\b(?:sis|bro|dr|ft|pt|past v)\b\.?',' ',str(value).lower())
    return re.sub(r'[^a-z0-9@]+',' ',value).strip()

def parse_grid(grid,tz):
    if len(grid)>2000 or any(len(r)>40 for r in grid):raise HTTPException(400,'Use at most 2,000 rows and 40 columns')
    first=next((i for i,r in enumerate(grid) if r and str(r[0]).strip().lower()=='row_id'),None)
    if first is not None:
        headers=[str(x or '').strip().lower() for x in grid[first]]
        if not set(HEADERS).issubset(headers):raise HTTPException(400,'Use the downloadable schedule template columns')
        def cell(header,value):
            if header=='date' and hasattr(value,'isoformat'):return value.strftime('%Y-%m-%d')
            if header in ('start','end') and hasattr(value,'strftime'):return value.strftime('%H:%M')
            return str(value or '').strip()
        return [{h:cell(h,r[i]) if i<len(r) else '' for i,h in enumerate(headers) if h in HEADERS} for r in grid[first+1:] if any(str(x or '').strip() for x in r)]
    # The Master Copy layout: day heading, classroom header, hourly staff cells.
    day=None;rooms={};rows=[];gala=False
    for index,line in enumerate(grid):
        a=str(line[0] or '') if line else ''
        match=re.search(r'December\s+(\d+),\s*(\d{4})',a,re.I)
        if match:day=f'{match[2]}-12-{int(match[1]):02d}';gala='gala' in a.lower();rooms={};continue
        if not day:continue
        if any('Group A' in str(v) for v in line[1:7]) or len(line)>1 and str(line[1])=='All Groups':
            rooms={i:str(v or '').strip() for i,v in enumerate(line[1:7],1) if v};continue
        times=re.fullmatch(r'\s*(\d{1,2}:\d{2}\s*[ap]m)\s*[-–]\s*(\d{1,2}:\d{2}\s*[ap]m)\s*',a,re.I)
        if not times:continue
        for col,room in rooms.items():
            value=str(line[col] or '') if col<len(line) else ''
            for slot,entry in enumerate(value.splitlines()):
                person=re.match(r'\s*-?\s*(Teacher\s*\d*|Volunteer\s*\d*|Special Needs Teacher\s*\d*)\s*:\s*(.+?)\s*$',entry,re.I)
                if not person:continue
                rows.append({'row_id':f'master-{day}-{index+1}-{col}-{slot}','date':day,'start':times[1],'end':times[2],'timezone':tz,'task':'Gala childcare' if gala else 'Additional support' if 'special' in person[1].lower() else 'Classroom coverage','classroom':'' if gala else room,'staff':person[2]})
    if not rows:raise HTTPException(400,'No schedule rows found. Use the template or the Master Copy timetable layout.')
    grouped={}
    for row in rows:
        key=(row['date'],row['start'],row['end'],row['task'],row['classroom'])
        if key in grouped:grouped[key]['staff']+=';'+row['staff']
        else:
            row['row_id']='master-'+digest((row['row_id'].rsplit('-',1)[0],row['task']))[:24];grouped[key]=row
    return list(grouped.values())

def local_time(day,value,tz):
    for fmt in ['%Y-%m-%d %H:%M','%Y-%m-%d %I:%M%p']:
        try:
            naive=datetime.strptime(day+' '+value.replace(' ','').upper(),fmt)
            zone=ZoneInfo(tz);aware=naive.replace(tzinfo=zone)
            if aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)!=naive:raise ValueError('Time does not exist in this timezone')
            if naive.replace(tzinfo=zone,fold=0).utcoffset()!=naive.replace(tzinfo=zone,fold=1).utcoffset():raise ValueError('Ambiguous clock-change time; use another time')
            return aware.astimezone(timezone.utc)
        except ValueError:continue
    raise ValueError('Use a valid date and time, such as 2026-12-25 and 08:00')

async def preview(event,cfg,db,rows):
    if not rows or len(rows)>LIMIT:raise HTTPException(400,f'Use 1–{LIMIT} schedule rows')
    staff=(await db.execute(select(EventUser,User).join(User,User.id==EventUser.user_id).where(EventUser.event_id==event.id))).all()
    profiles={p.event_user_id:p for p in (await db.scalars(select(Profile).where(Profile.event_id==event.id))).all()}
    options=[]
    for eu,user in staff:
        if user.is_active and (user.id in (cfg.staff or {}) or eu.event_role=='manager' and not eu.guest_service_scoped):
            p=profiles.get(eu.id);options.append({'id':eu.id,'name':p.name if p else user.name,'email':user.email,'rooms':p.classrooms if p else []})
    lookup={}
    for p in options:
        for key in (p['id'],normal(p['name']),p['email'].lower()):lookup.setdefault(key,[]).append(p)
    existing=list((await db.scalars(select(Shift).where(Shift.event_id==event.id))).all());linked=state(event).get('applied',{})
    result=[];errors=[];seen=set();assignments=[]
    for index,source in enumerate(rows):
        row={key:str(source.get(key) or '').strip() for key in HEADERS};rid=row['row_id'];issues=[]
        if not rid or len(rid)>120:issues.append('A stable row_id of 1–120 characters is required')
        if rid in seen:issues.append('Duplicate row_id')
        seen.add(rid)
        if not row['task'] or len(row['task'])>120:issues.append('Task must contain 1–120 characters')
        room=row['classroom']
        if room and room not in (cfg.classrooms or []):issues.append('Classroom is not configured: '+room)
        try:
            start=local_time(row['date'],row['start'],row['timezone'] or event.timezone or 'UTC');end=local_time(row['date'],row['end'],row['timezone'] or event.timezone or 'UTC')
            if end<=start:end+=timedelta(days=1)
            if end-start>timedelta(hours=16):raise ValueError('A shift cannot exceed 16 hours')
        except Exception as exc:issues.append(str(exc));start=end=None
        members=[]
        for token in re.split(r'[;\n]',row['staff']):
            token=token.strip()
            if not token:continue
            matches=lookup.get(token) or lookup.get(token.lower()) or lookup.get(normal(token)) or []
            matches=list({p['id']:p for p in matches}.values())
            if len(matches)!=1:issues.append(('Ambiguous staff name: ' if matches else 'Staff not found: ')+token);continue
            person=matches[0]
            if person['id'] in members:continue
            members.append(person['id'])
            if room and room not in person['rooms']:issues.append(person['name']+' is not assigned to '+room)
        if not members:issues.append('Select at least one active team member')
        changes=[]
        for person in members:
            key=rid+':'+person;old=next((s for s in existing if s.id==linked.get(key,{}).get('id')),None)
            desired={'event_user_id':person,'station':row['task'],'classroom':room or None,'starts_at':start.isoformat() if start else '', 'ends_at':end.isoformat() if end else ''}
            changed=not old or old.station!=row['task'] or old.starts_at.replace(tzinfo=timezone.utc)!=start or old.ends_at.replace(tzinfo=timezone.utc)!=end or old.plan.get('classroom')!=(room or None)
            if old and changed and old.checked_in_at:issues.append('An attended shift cannot be changed')
            if old and changed and old.version!=linked[key].get('version'):issues.append('Shift was edited in Festio; review the conflict before replacing it')
            if start:
                for s in existing:
                    if s.event_user_id==person and s.enabled and s.id!=(old.id if old else None) and s.starts_at.replace(tzinfo=timezone.utc)<end and s.ends_at.replace(tzinfo=timezone.utc)>start:issues.append('Overlaps an existing shift for '+next(p['name'] for p in options if p['id']==person));break
                assignments.append((index,person,start,end))
            changes.append({'key':key,'shift_id':old.id if old else None,'version':old.version if old else None,'action':'update' if old and changed else 'unchanged' if old else 'create','desired':desired})
        result.append({'row':row,'issues':issues,'assignments':changes})
    for n,(i,person,start,end) in enumerate(assignments):
        for j,other,s,e in assignments[n+1:]:
            if i!=j and person==other and start<e and end>s:
                for row in (result[i],result[j]):
                    if 'Staff member is assigned to overlapping imported shifts' not in row['issues']:row['issues'].append('Staff member is assigned to overlapping imported shifts')
    # Source omissions are visible and never interpreted as deletions.
    keys={a['key'] for r in result for a in r['assignments']}
    omitted=sum(key not in keys for key in linked)
    return {'rows':result,'issues':sum(bool(r['issues']) for r in result),'omitted_assignments':omitted,'staff':options,'fingerprint':digest(rows)}

async def apply(event,cfg,db,actor,rows,expected):
    from ..routers.junior_volunteers import ShiftIn,save_shift
    from .junior_team import operation_id
    report=await preview(event,cfg,db,rows)
    if expected!=report['fingerprint']:raise HTTPException(409,'Schedule changed. Preview it again.')
    if report['issues']:raise HTTPException(409,'Resolve every flagged schedule row before applying')
    current=state(event);applied=dict(current.get('applied',{}));count=0
    for row in report['rows']:
        for item in row['assignments']:
            if item['action']=='unchanged':continue
            body=ShiftIn(request_id=operation_id(event.id,'schedule',item['key']+':'+digest(item['desired'])),**item['desired'],version=item['version'],channels=['email'],minutes_before=[],reminders_enabled=False,enabled=True)
            saved=await save_shift(event.id,body,db,actor,item['shift_id'],commit=False)
            applied[item['key']]={'id':saved['id'],'version':saved['version']};count+=1
    current.update(applied=applied,rows=rows,last_applied_at=datetime.now(timezone.utc).isoformat(),last_applied_fingerprint=digest(rows));store(event,current)
    return {'saved':count,'unchanged':sum(a['action']=='unchanged' for r in report['rows'] for a in r['assignments']),'omitted_assignments':report['omitted_assignments']}
