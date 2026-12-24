"""Reviewed, event-scoped staff schedule imports. Never imports child support notes."""
from .junior_rooms import staff_rooms
from .junior_room_renames import canonical_rows
import csv,io,json,hashlib,re,uuid
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Event,EventUser,User
from ..junior_models import JuniorVolunteerProfile as Profile,JuniorVolunteerShift as Shift,JuniorScheduleState
HEADERS=['row_id','date','start','end','timezone','task','classroom','staff','required_staff','required_leads','required_support','duty_role']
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

def parse_grid(grid,tz,*,support_room_names=()):
    room_key=lambda value:re.sub(r"\s*/\s*", "/", " ".join(str(value or "").casefold().split()))
    support_names={room_key(name):name for name in support_room_names}
    if len(grid)>2000 or any(len(r)>40 for r in grid):raise HTTPException(400,'Use at most 2,000 rows and 40 columns')
    first=next((i for i,r in enumerate(grid) if r and str(r[0]).strip().lower()=='row_id'),None)
    if first is not None:
        headers=[str(x or '').strip().lower() for x in grid[first]]
        if not set(HEADERS[:8]).issubset(headers):raise HTTPException(400,'Use the downloadable schedule template columns')
        def cell(header,value):
            if header=='date' and hasattr(value,'isoformat'):return value.strftime('%Y-%m-%d')
            if header in ('start','end') and hasattr(value,'strftime'):return value.strftime('%H:%M')
            return str('' if value is None else value).strip()
        return [{h:cell(h,r[i]) if i<len(r) else '' for i,h in enumerate(headers) if h in HEADERS} for r in grid[first+1:] if any(str(x or '').strip() for x in r)]
    # The Master Copy layout: day heading, classroom header, hourly staff cells.
    day=None;rooms={};rows=[];gala=False
    for index,line in enumerate(grid):
        a=str(line[0] or '') if line else ''
        match=re.search(r'December\s+(\d+),\s*(\d{4})',a,re.I)
        if match:day=f'{match[2]}-12-{int(match[1]):02d}';gala='gala' in a.lower();rooms={};continue
        if not day:continue
        if any('Group A' in str(v) for v in line[1:7]) or len(line)>1 and str(line[1])=='All Groups' or any(room_key(v) in support_names for v in line[1:]):
            rooms={i:support_names.get(room_key(v),str(v or '').strip()) for i,v in enumerate(line[1:],1) if v and (i<=6 or room_key(v) in support_names)};continue
        times=re.fullmatch(r'\s*(\d{1,2}:\d{2}\s*[ap]m)\s*[-–]\s*(\d{1,2}:\d{2}\s*[ap]m)\s*',a,re.I)
        if not times:continue
        for col,room in rooms.items():
            support=room_key(room) in support_names
            gala_children=gala and not support
            value=str(line[col] or '') if col<len(line) else ''
            for slot,entry in enumerate(value.splitlines()):
                person=re.match(r'\s*-?\s*(Teacher\s*\d*|Volunteer\s*\d*|Special Needs Teacher\s*\d*)\s*:\s*(.*?)\s*$',entry,re.I)
                if not person:continue
                rows.append({'row_id':f'master-{day}-{index+1}-{col}-{slot}','date':day,'start':times[1],'end':times[2],'timezone':tz,'task':'Support room coverage' if support else 'Gala childcare' if gala else 'Additional support' if 'special' in person[1].lower() else 'Classroom coverage','classroom':'' if gala_children else room,'staff':person[2],'required_staff':'1','required_leads':'1' if not gala and not support and person[1].lower().startswith('teacher') else '0','required_support':'1' if support or (not gala and not person[1].lower().startswith('teacher')) else '0'})
    if not rows:raise HTTPException(400,'No schedule rows found. Use the template or the Master Copy timetable layout.')
    grouped={}
    for row in rows:
        key=(row['date'],row['start'],row['end'],row['task'],row['classroom'])
        if key in grouped:
            grouped[key]['staff']=';'.join(v for v in [grouped[key]['staff'],row['staff']] if v)
            grouped[key]['required_staff']=str(int(grouped[key]['required_staff'])+1)
            for target in ('required_leads','required_support'):grouped[key][target]=str(int(grouped[key][target])+int(row[target]))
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

async def preview(event,cfg,db,rows,*,cancel_removed=False,allow_empty=False):
    rows=canonical_rows(event,rows)
    if not rows and not allow_empty:raise HTTPException(400,'Use at least one schedule row')
    if len(rows)>LIMIT:raise HTTPException(400,f'Use at most {LIMIT} schedule rows')
    staff=(await db.execute(select(EventUser,User).join(User,User.id==EventUser.user_id).where(EventUser.event_id==event.id))).all()
    profiles={p.event_user_id:p for p in (await db.scalars(select(Profile).where(Profile.event_id==event.id))).all()}
    options=[]
    for eu,user in staff:
        if user.is_active and (user.id in (cfg.staff or {}) or eu.event_role=='manager' and not eu.guest_service_scoped):
            p=profiles.get(eu.id);options.append({'id':eu.id,'name':p.name if p else user.name,'email':user.email,'rooms':p.classrooms if p else [],'staff_type':p.staff_type if p else 'volunteer'})
    lookup={}
    for p in options:
        for key in (p['id'],normal(p['name']),p['email'].lower()):lookup.setdefault(key,[]).append(p)
    existing=list((await db.scalars(select(Shift).where(Shift.event_id==event.id))).all());linked=state(event).get('applied',{})
    # Determine removals before overlap checks, so explicitly reviewed moves are atomic.
    desired_keys=set()
    for source in rows:
        for token in re.split(r'[;\n]',str(source.get('staff') or '')):
            matches=lookup.get(token.strip()) or lookup.get(token.strip().lower()) or lookup.get(normal(token)) or []
            matches=list({p['id']:p for p in matches}.values())
            if len(matches)==1:desired_keys.add(str(source.get('row_id') or '')+':'+matches[0]['id'])
    removed=[{'key':key,**value} for key,value in linked.items() if key not in desired_keys]
    removable_ids={x['id'] for x in removed} if cancel_removed else set()
    removal_issues=[]
    if cancel_removed:
        for entry in removed:
            old=next((s for s in existing if s.id==entry['id']),None)
            if old and old.enabled and (old.checked_in_at or old.version!=entry.get('version')):removal_issues.append('A removed assignment has attendance or was edited in Festio. Restore it to this draft before applying removals.')
    result=[];errors=[];seen=set();assignments=[];vacancies=0
    for index,source in enumerate(rows):
        row={key:str(source.get(key) or '').strip() for key in HEADERS};rid=row['row_id'];issues=[]
        if row['duty_role'] not in ('','lead','support','task','floater'):issues.append('Choose Lead, Support, Task or Floater as the duty role')
        if not rid or len(rid)>120:issues.append('A stable row_id of 1–120 characters is required')
        if rid in seen:issues.append('Duplicate row_id')
        seen.add(rid)
        if row['classroom'] and row['duty_role'] in ('task','floater'):issues.append('Choose Lead or Support for a classroom assignment')
        if not row['task'] or len(row['task'])>120:issues.append('Task must contain 1–120 characters')
        required=None
        if row['required_staff']:
            try:
                required=int(row['required_staff'])
                if required<1 or required>100:raise ValueError()
            except ValueError:issues.append('People needed must be a whole number from 1 to 100')
        if row['classroom'] and (row['required_leads'] or row['required_support']):
            try:
                targets=[int(row[k]) for k in ('required_leads','required_support')]
                if any(v<0 or v>100 for v in targets) or (required and sum(targets)!=required):raise ValueError()
            except ValueError:issues.append('Set whole-number Lead and Support targets that add up to People needed')
        planned=[t.strip() for t in re.split(r'[;\n]',row['staff']) if t.strip()]
        if required:vacancies+=max(0,required-len(planned))
        room=row['classroom']
        if room and room not in staff_rooms(event,cfg):issues.append('Classroom is not configured: '+room)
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
        if not members and (planned or not required):issues.append('Select at least one active team member')
        changes=[]
        for person in members:
            key=rid+':'+person;old=next((s for s in existing if s.id==linked.get(key,{}).get('id')),None)
            duty=row['duty_role'] or ('support' if re.search(r'additional support|special needs',row['task'],re.I) else 'lead' if room and next(p['staff_type'] for p in options if p['id']==person)=='teacher' else 'support' if room else 'floater' if re.search(r'floater|relief',row['task'],re.I) else 'task')
            if duty=='lead' and room and next(p['staff_type'] for p in options if p['id']==person)!='teacher':issues.append('Classroom Lead must be a teacher; choose Support or update the staff profile')
            desired={'duty_role':duty,'event_user_id':person,'station':row['task'],'classroom':room or None,'starts_at':start.isoformat() if start else '', 'ends_at':end.isoformat() if end else ''}
            changed=not old or bool(row['duty_role'] and old.plan.get('duty_role')!=duty) or old.station!=row['task'] or old.starts_at.replace(tzinfo=timezone.utc)!=start or old.ends_at.replace(tzinfo=timezone.utc)!=end or old.plan.get('classroom')!=(room or None)
            if old and changed and old.checked_in_at:issues.append('An attended shift cannot be changed')
            if old and changed and old.version!=linked[key].get('version'):issues.append('Shift was edited in Festio; review the conflict before replacing it')
            if start:
                for s in existing:
                    if s.event_user_id==person and s.enabled and s.id not in removable_ids and s.id!=(old.id if old else None) and s.starts_at.replace(tzinfo=timezone.utc)<end and s.ends_at.replace(tzinfo=timezone.utc)>start:issues.append('Overlaps an existing shift for '+next(p['name'] for p in options if p['id']==person));break
                assignments.append((index,person,start,end))
            changes.append({'key':key,'shift_id':old.id if old else None,'version':old.version if old else None,'action':'update' if old and changed else 'unchanged' if old else 'create','desired':desired,'locked':bool(old and old.checked_in_at)})
        result.append({'row':row,'issues':issues,'assignments':changes})
    for n,(i,person,start,end) in enumerate(assignments):
        for j,other,s,e in assignments[n+1:]:
            if i!=j and person==other and start<e and end>s:
                for row in (result[i],result[j]):
                    if 'Staff member is assigned to overlapping imported shifts' not in row['issues']:row['issues'].append('Staff member is assigned to overlapping imported shifts')
    # Source omissions are visible and never interpreted as deletions.
    keys={a['key'] for r in result for a in r['assignments']}
    omitted=sum(key not in keys for key in linked)
    if removal_issues and result:result[0]['issues'].extend(removal_issues)
    return {'rows':result,'issues':sum(bool(r['issues']) for r in result)+(1 if removal_issues and not result else 0),'removal_issues':removal_issues,'omitted_assignments':omitted,'removed':removed,'vacancies':vacancies,'staff':options,'fingerprint':digest({'classrooms':cfg.classrooms,'aliases':(event.setup_preferences or {}).get('junior_classroom_aliases',{}),'rows':rows,'shifts':sorted((s.id,s.version,s.enabled,bool(s.checked_in_at)) for s in existing),'linked':linked})}

async def apply(event,cfg,db,actor,rows,expected,*,cancel_removed=False,update_draft=True,allow_empty=False):
    rows=canonical_rows(event,rows)
    from ..routers.junior_volunteers import ShiftIn,save_shift
    from .junior_team import operation_id
    report=await preview(event,cfg,db,rows,cancel_removed=cancel_removed,allow_empty=allow_empty)
    if expected!=report['fingerprint']:
        already_applied=state(event).get('last_applied_fingerprint')==digest(rows) and not report['issues'] and all(a['action']=='unchanged' for r in report['rows'] for a in r['assignments']) and not (cancel_removed and report['removed'])
        if already_applied:return {'saved':0,'unchanged':sum(len(r['assignments']) for r in report['rows']),'cancelled':0,'omitted_assignments':report['omitted_assignments'],'draft_revision':state(event).get('draft_revision',0)}
        raise HTTPException(409,'Live shifts changed after this preview. Review the schedule again before applying.')
    if report['issues']:raise HTTPException(409,'Resolve every flagged schedule row before applying')
    current=state(event);applied=dict(current.get('applied',{}));count=0;cancelled=0
    if cancel_removed:
        from ..junior_models import JuniorVolunteerNotice,JuniorAudit
        for entry in report['removed']:
            old=await db.get(Shift,entry['id'])
            if old and old.enabled:
                if old.checked_in_at or old.version!=entry.get('version'):raise HTTPException(409,'A removed shift changed. Review it again.')
                notices=list((await db.scalars(select(JuniorVolunteerNotice).where(JuniorVolunteerNotice.shift_id==old.id))).all())
                if any(n.status=='sending' for n in notices):raise HTTPException(409,'A reminder is being sent. Wait for its outcome before removing this assignment.')
                for notice in notices:
                    if notice.status in ('scheduled','paused','setup_required'):notice.status='cancelled';notice.error='Assignment removed in reviewed schedule'
                old.enabled=False;old.version+=1;old.updated_by=actor.id;cancelled+=1
                db.add(JuniorAudit(event_id=event.id,actor_id=actor.id,action='schedule_assignment_cancelled',detail={'shift_id':old.id,'version':old.version}))
            applied.pop(entry['key'],None)
    for row in report['rows']:
        for item in row['assignments']:
            if item['action']=='unchanged':continue
            body=ShiftIn(request_id=operation_id(event.id,'schedule',item['key']+':'+digest(item['desired'])+':'+str(current.get('generation',0)+1)),**item['desired'],version=item['version'],channels=['email'],minutes_before=[],reminders_enabled=False,enabled=True)
            saved=await save_shift(event.id,body,db,actor,item['shift_id'],commit=False)
            applied[item['key']]={'id':saved['id'],'version':saved['version']};count+=1
    if update_draft:current.update(draft_rows=rows,draft_revision=current.get('draft_revision',0)+1,draft_updated_at=datetime.now(timezone.utc).isoformat())
    current.update(generation=current.get('generation',0)+1,applied=applied,rows=rows,last_applied_at=datetime.now(timezone.utc).isoformat(),last_applied_fingerprint=digest(rows));store(event,current)
    return {'saved':count,'unchanged':sum(a['action']=='unchanged' for r in report['rows'] for a in r['assignments']),'omitted_assignments':report['omitted_assignments'],'cancelled':cancelled,'draft_revision':current.get('draft_revision',0)}
