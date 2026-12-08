"""Shared projection of published classroom duties and physically confirmed relief."""
import re
from datetime import datetime,timedelta,timezone
from sqlalchemy import select
from ..models import EventUser,User,Membership
from ..junior_models import JuniorConfig,JuniorVolunteerProfile as Profile,JuniorVolunteerShift as Shift
from . import junior_schedule as schedule,junior_team as team,junior_volunteers as volunteers

def iso(v):return v.replace(tzinfo=timezone.utc).isoformat() if v else None
def role(shift,profile):
    explicit=(shift.plan or {}).get('duty_role')
    if explicit=='support' or re.search(r'additional support|special needs',shift.station,re.I):return 'support'
    if (shift.plan or {}).get('classroom'):return 'lead' if profile and profile.staff_type=='teacher' else 'support'
    return 'floater' if explicit=='floater' or re.search(r'\bfloater\b|\brelief\b',shift.station,re.I) else 'task'
def team_key(room):
    m=re.search(r'\bgroup\s*([a-e])\b',room or '',re.I)
    return ('early' if m[1].lower() in 'ab' else 'elementary') if m else None
async def published(event,db):
    profiles={p.event_user_id:p for p in (await db.scalars(select(Profile).where(Profile.event_id==event.id))).all()}
    shifts=(await db.execute(select(Shift,EventUser,User).join(EventUser,EventUser.id==Shift.event_user_id).join(User,User.id==EventUser.user_id).where(Shift.event_id==event.id,EventUser.event_id==event.id,Shift.enabled.is_(True)).order_by(Shift.starts_at))).all()
    cfg=await db.get(JuniorConfig,event.id);members=set((await db.scalars(select(Membership.user_id).where(Membership.org_id==event.org_id))).all())
    result=[]
    for s,eu,u in shifts:
        if not cfg or not u.is_active or (not u.is_platform_superadmin and u.id not in members):continue
        if not (eu.event_role=='manager' and not eu.guest_service_scoped) and not volunteers.principal((cfg.staff or {}).get(u.id)):continue
        p=profiles.get(s.event_user_id)
        result.append({'id':s.id,'event_user_id':s.event_user_id,'user_id':u.id,'name':p.name if p else u.name,'role':role(s,p),'qualified_lead':bool(p and p.staff_type=='teacher'),'classroom':s.plan.get('classroom'),'station':s.station,'starts_at':iso(s.starts_at),'ends_at':iso(s.ends_at),'version':s.version,'checked_in_at':iso(s.checked_in_at),'checked_out_at':iso(s.checked_out_at),'team_keys':list(filter(None,[team_key(x) for x in (p.classrooms if p else [])])),'_shift':s})
    return result

def clean(p):return {k:v for k,v in p.items() if not k.startswith('_')}
def targets(data,room,now,zone='UTC'):
    found=[]
    for row in data.get('rows',[]):
        if row.get('classroom')!=room:continue
        try:
            a=schedule.local_time(row['date'],row['start'],row.get('timezone') or zone);b=schedule.local_time(row['date'],row['end'],row.get('timezone') or zone)
            if b<=a:b+=timedelta(days=1)
            if a<=now.replace(tzinfo=timezone.utc)<b:found.append(row)
        except (ValueError,KeyError):continue
    if not found or any(r.get('required_leads') in (None,'') or r.get('required_support') in (None,'') for r in found):return None
    return {'lead':sum(int(r['required_leads']) for r in found),'support':sum(int(r['required_support']) for r in found)}

def active_reliefs(data):return [dict(r) for r in data.get('reliefs',[]) if r['status'] in ('requested','assigned','on_break')]
async def project(event,cfg,db,own=None,published_people=None):
    await schedule.load_state(event,db);data=schedule.state(event);people=published_people if published_people is not None else await published(event,db);reliefs=active_reliefs(data);now=datetime.utcnow()
    busy={r['incoming_shift_id'] for r in reliefs if r.get('incoming_shift_id')}
    for p in people:
        p['status']='Finished' if p['checked_out_at'] else 'On break' if any(r['outgoing_shift_id']==p['id'] and r['status']=='on_break' for r in reliefs) else 'Checked in' if p['checked_in_at'] else 'Not arrived'
    if own is not None:
        s=own;room=s.plan.get('classroom');a=s.starts_at;b=s.ends_at
        squad=[clean(p) for p in people if p['classroom']==room and (room or p['station']==s.station) and p['_shift'].starts_at<b and p['_shift'].ends_at>a]
        replacements=[p for p in people if p['classroom']==room and (room or p['station']==s.station) and p['_shift'].starts_at>=b and p['_shift'].starts_at<=b+timedelta(hours=2)]
        first=min((p['starts_at'] for p in replacements),default=None)
        return {'members':squad,'next':[clean(p) for p in replacements if p['starts_at']==first],'team':team_key(room),'brief':'Review the current headcount and open movements together. Planned relief still needs an in-person handover.','reliefs':[r for r in reliefs if r['outgoing_shift_id']==s.id or r.get('incoming_shift_id')==s.id]}
    pods=[]
    for room in cfg.classrooms or []:
        snap=await team.snapshot(db,event,room)
        roster=[p for p in people if p['classroom']==room and not p['checked_out_at'] and (p['checked_in_at'] or p['_shift'].starts_at<=now<p['_shift'].ends_at)]
        covers=[{**p,'status':'Checked in','role':r['cover_role'],'temporary_cover':True} for r in reliefs if r['classroom']==room and r['status']=='on_break' for p in people if p['id']==r.get('incoming_shift_id')]
        roster+=covers;counts={k:len({p['event_user_id'] for p in roster if p['role']==k and p['status']=='Checked in'}) for k in ('lead','support')};need=targets(data,room,now,event.timezone or 'UTC')
        gaps={k:max(0,need[k]-counts[k]) for k in counts} if need is not None else None
        pods.append({'classroom':room,'team':team_key(room),'children_present':snap['expected_count'],'members':[clean(p) for p in roster],'required':need,'on_duty':counts,'gaps':gaps,'needs_cover':bool(any(gaps.values())) if gaps else bool(snap['expected_count'] and not sum(counts.values()))})
    floaters=[clean(p) for p in people if p['role']=='floater' and p['status']=='Checked in' and not p['classroom'] and p['id'] not in busy and p['_shift'].starts_at<=now<p['_shift'].ends_at]
    return {'pods':pods,'available_floaters':floaters,'reliefs':reliefs}
