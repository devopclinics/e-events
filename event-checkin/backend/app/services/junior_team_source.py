"""Quiet staff imports: new identities only automatically; existing edits reviewed."""
import asyncio,csv,io,logging,re
from datetime import datetime,timedelta
from pydantic import TypeAdapter,EmailStr
from fastapi import HTTPException
from sqlalchemy import select,func
from ..database import AsyncSessionLocal
from ..models import Event,EventUser,User,Membership
from ..junior_models import JuniorTeamSource as Source,JuniorConfig,JuniorVolunteerProfile as Profile,JuniorAudit
from .junior_participant_source import canonical_url,digest,phone
from . import junior_team as team
from .junior_pending_staff import people as pending_people
logger=logging.getLogger(__name__)
FIELDS=('name','email','phone','staff_type')

def identity(value):
    words=re.sub(r'[^a-z0-9 ]',' ',str(value or '').lower()).split()
    return ' '.join(w for w in words if w not in ('sis','sister','bro','brother','dr'))

def parse_csv(content):
    if len(content.encode())>2000000:raise HTTPException(400,'Use a team file smaller than 2 MB')
    raw=list(csv.reader(io.StringIO(content.lstrip('\ufeff'))))
    if not raw:raise HTTPException(400,'The team sheet is empty. Previous data has been kept.')
    key=lambda s:re.sub(r'[^a-z0-9]+','_',str(s).strip().lower()).strip('_')
    headers=[key(x) for x in raw[0]]
    grouped=len(headers)>2 and headers[1]=='jp_team' and headers[2]=='email'
    if not grouped and not {'name','email'}.issubset(headers):raise HTTPException(400,'Use Name, Email, Phone, Staff type columns, or the grouped JP team template')
    rows=[];section='JP team';seen={}
    for n,values in enumerate(raw[1:],2):
        if grouped:
            v=(values+['']*6)[:6];name,email,mobile,kind=[x.strip() for x in v[1:5]]
            if key(name) in ('full_time_teachers','part_time_teachers','volunteers','jp_team'):
                section=name;continue
            if not any((name,email,mobile,kind)):continue
            extra={'team':section}
        else:
            item=dict(zip(headers,values));name=item.get('name','').strip();email=item.get('email','').strip();mobile=item.get('phone','').strip();kind=item.get('staff_type','').strip();extra={'team':item.get('team','').strip()}
            if not any((name,email,mobile,kind)):continue
        email=email.lower();issues=[]
        if not name:issues.append('Name is missing')
        if any(v.startswith(('#REF!','#N/A','#VALUE!','#ERROR!')) for v in (name,email,mobile)):issues.append('Fix the spreadsheet formula error first')
        if not email:issues.append('Sign-in email is missing; add it before importing')
        else:
            try:TypeAdapter(EmailStr).validate_python(email)
            except ValueError:issues.append('Sign-in email is invalid')
        normalized=phone(mobile) if mobile else None
        if mobile and (not normalized or not re.fullmatch(r'\+[1-9]\d{7,14}',normalized)):issues.append('Phone number is invalid')
        row={'name':name[:255],'email':email,'phone':normalized,'staff_type':'teacher' if 'teacher' in (kind+' '+section if grouped else kind).lower() else 'volunteer',**extra,'line':n,'issues':issues}
        duplicate=(email,identity(name),normalized)
        if duplicate in seen:
            prior=seen[duplicate]
            if row['staff_type']=='teacher':prior['staff_type']='teacher';prior['team']=row['team']
            continue
        row['key']=digest([email,identity(name),normalized])[:24];seen[duplicate]=row;rows.append(row)
    if not rows:raise HTTPException(400,'No team members found. Previous data has been kept.')
    if len(rows)>1500:raise HTTPException(400,'Use at most 1,500 team rows')
    return rows

async def fetch(url):
    from ..routers.guests import _fetch_sheet_csv,_decode_csv_bytes
    raw,name=await _fetch_sheet_csv(canonical_url(url))
    return parse_csv(_decode_csv_bytes(raw,name))

async def preview(event,cfg,source,db):
    data=source.data or {};baseline=data.get('baseline',{});items=[]
    live=(await db.execute(select(EventUser,User,Profile).join(User,User.id==EventUser.user_id).outerjoin(Profile,Profile.event_user_id==EventUser.id).where(EventUser.event_id==event.id))).all()
    by_email={}
    for eu,u,p in live:by_email.setdefault((u.email or '').lower(),[]).append((eu,u,p))
    all_users=(await db.scalars(select(User).where(func.lower(User.email).in_([r['email'] for r in data.get('snapshot',[]) if r['email']])))).all()
    accounts={}
    for u in all_users:accounts.setdefault((u.email or '').lower(),[]).append(u)
    source_emails={}
    for r in data.get('snapshot',[]):source_emails.setdefault(r['email'],[]).append(r)
    privileged=set((await db.scalars(select(Membership.user_id).where(Membership.org_id==event.org_id,Membership.role.in_(['owner','admin'])))).all())
    pending=pending_people(event)
    tracked=set()
    for row in data.get('snapshot',[]):
        item={**row,'status':'new','reason':'New staff member. Basic access only; no invitation sent.','current':None,'changes':[]};matches=by_email.get(row['email'],[]);old=baseline.get(row['email'])
        if row['issues']:item.update(status='blocked',reason='; '.join(row['issues']))
        elif len(matches)>1 or len(accounts.get(row['email'],[]))>1:item.update(status='blocked',reason='Multiple accounts use this email. Review identity first.')
        elif matches:
            eu,u,p=matches[0];tracked.add(eu.id)
            current={'name':p.name if p else u.name,'email':u.email.lower(),'phone':p.phone if p else None,'staff_type':p.staff_type if p else 'volunteer','version':p.version if p else 0,'event_user_id':eu.id}
            item['current']=current
            if not p or u.id not in (cfg.staff or {}):item.update(status='blocked',reason='This account is already in the event, or its Juniors access was removed. Review it in Contact & access.')
            elif not u.is_active:item.update(status='blocked',reason='This account is suspended')
            elif identity(current['name'])!=identity(row['name']):item.update(status='blocked',reason='This email belongs to a different saved name. Review identity; no account will be reassigned.')
            else:
                changes=[f for f in ('name','phone','staff_type') if current[f]!=row[f]]
                # A teacher listed again in the volunteer section must never be downgraded automatically.
                if current['staff_type']=='teacher' and row['staff_type']=='volunteer':changes=[f for f in changes if f!='staff_type']
                item['changes']=changes
                item.update(status='review' if changes else 'unchanged',reason='Saved contact differs. Keep manual edits, or explicitly review using sheet details.' if changes else 'Already matches; access and assignments kept.')
        elif old:item.update(status='blocked',reason='Previously linked staff was removed. Restore manually if appropriate; sync will not recreate them.')
        elif any(identity(p.get('name'))==identity(row['name']) or row['phone'] and p.get('phone')==row['phone'] for p in pending):item.update(status='blocked',reason='This person already has a pending contact record. Complete it under Staff awaiting contact details; sync will not create a second person.')
        elif any(not u.is_active or u.is_platform_superadmin or u.id in privileged for u in accounts.get(row['email'],[])):item.update(status='blocked',reason='This account needs administrator review before adding it as staff')
        elif len(source_emails.get(row['email'],[]))>1:item.update(status='blocked',reason='Different names share this email in the sheet. Give each person a separate sign-in email.')
        elif any(other['email']!=row['email'] and (identity(other['name'])==identity(row['name']) or row['phone'] and other['phone']==row['phone']) for other in data.get('snapshot',[])):item.update(status='blocked',reason='Another source contact shares this name or phone. Review the identities before adding them.')
        elif any(identity(p.name if p else u.name)==identity(row['name']) or row['phone'] and p and p.phone==row['phone'] for eu,u,p in live):item.update(status='blocked',reason='A saved person has the same name or phone. Review before adding; shared phones do not identify a person.')
        items.append(item)
    kept=[{'name':p.name,'event_user_id':eu.id} for eu,u,p in live if p and eu.id not in tracked]
    state={'items':items,'kept':kept}
    return {**state,'counts':{s:sum(i['status']==s for i in items) for s in ('new','review','blocked','unchanged')},'fingerprint':digest([data.get('url'),data.get('snapshot'),state,baseline,pending])}

async def apply(event,cfg,source,db,actor,keys,*,automatic=False):
    review=await preview(event,cfg,source,db);chosen=set(keys);found={i['key']:i for i in review['items']};result={'added':0,'updated':0,'names':[]};data=dict(source.data);baseline=dict(data.get('baseline',{}))
    if chosen-set(found):raise HTTPException(409,'The sheet changed. Review it again.')
    for item in review['items']:
        if item['status']=='unchanged':baseline[item['email']]={'event_user_id':item['current']['event_user_id']}
        if item['key'] not in chosen:continue
        if item['status']=='new':
            eu,u,p=await team.provision(db,event,item['name'],item['email'],item['phone'],'volunteer',[],cfg,permissions=[],staff_type=item['staff_type'])
            baseline[item['email']]={'event_user_id':eu.id};result['added']+=1;result['names'].append(p.name)
        elif item['status']=='review' and not automatic:
            p=await db.get(Profile,item['current']['event_user_id'])
            for field in item['changes']:
                if field=='phone' and p.phone!=item['phone']:p.messaging_permissions={}
                setattr(p,field,item[field])
            p.version+=1;p.updated_at=datetime.utcnow();result['updated']+=1
            baseline[item['email']]={'event_user_id':p.event_user_id}
        else:raise HTTPException(409,'A selected row needs identity review. No changes were applied.')
    data['baseline']=baseline
    if result['added'] or result['updated']:
        data['last_applied_at']=datetime.utcnow().isoformat();data['last_result']=result
        db.add(JuniorAudit(event_id=event.id,actor_id=actor.id,action='team_source_auto_added' if automatic else 'team_source_applied',detail={**result,'source_hash':digest(data.get('snapshot')),'messages_sent':0}))
    source.data=data;await db.flush();return result

async def refresh(event_id,url):
    try:rows=await fetch(url);error=None
    except Exception as exc:rows=None;error=str(getattr(exc,'detail','Could not read the team sheet. Last snapshot kept.'))[:500]
    async with AsyncSessionLocal() as db:
        # Same event-first lock order as interactive staff changes.
        event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update())
        source=await db.scalar(select(Source).where(Source.event_id==event_id).with_for_update())
        if not event or not source or not event.junior_program_enabled or event.status!='active':return
        data=dict(source.data)
        if data.get('url')!=url or not data.get('enabled'):return
        if rows is not None:data['snapshot']=rows
        data.update(last_checked_at=datetime.utcnow().isoformat(),last_error=error);source.data=data
        if rows is not None and data.get('auto_add'):
            actor=await db.get(User,data.get('actor_id'))
            from ..routers.junior_participant_source import context
            try:
                if not actor or not actor.is_active:raise HTTPException(403,'The connection administrator is inactive')
                _,cfg=await context(event_id,actor,db,True)
                p=await preview(event,cfg,source,db)
                keys=[i['key'] for i in p['items'] if i['status']=='new']
                await apply(event,cfg,source,db,actor,keys,automatic=True)
            except HTTPException as exc:
                # Do not commit any partially provisioned batch.
                await db.rollback()
                source=await db.scalar(select(Source).where(Source.event_id==event_id).with_for_update())
                if source and source.data.get('url')==url:
                    source.data={**source.data,'last_checked_at':datetime.utcnow().isoformat(),'last_error':str(exc.detail)[:500]}
        await db.commit()

async def tick():
    async with AsyncSessionLocal() as db:
        rows=(await db.scalars(select(Source).join(Event,Event.id==Source.event_id).where(Event.status=='active',Event.junior_program_enabled.is_(True)))).all()
        due=[(s.event_id,s.data['url']) for s in rows if s.data.get('enabled') and s.data.get('url') and (not s.data.get('last_checked_at') or datetime.fromisoformat(s.data['last_checked_at'])<=datetime.utcnow()-timedelta(seconds=60))]
    for eid,url in due:
        try:await refresh(eid,url)
        except Exception:logger.exception('Team source check failed event=%s',eid)

async def run():
    while True:
        try:await tick()
        except Exception:logger.exception('Team source polling failed')
        await asyncio.sleep(15)
