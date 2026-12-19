"""Recipient-specific, reviewed live schedule snapshots; never shares draft rows."""
import hashlib,json
from datetime import timezone
from zoneinfo import ZoneInfo
from html import escape
from sqlalchemy import select
from ..models import EventUser,User
from ..junior_models import JuniorVolunteerShift as Shift,JuniorVolunteerProfile as Profile
from .junior_volunteers import team_member

def stamp(v):return v.replace(tzinfo=timezone.utc).isoformat()
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest()
async def snapshot(db,event,ids=None):
 shifts=(await db.scalars(select(Shift).where(Shift.event_id==event.id,Shift.enabled.is_(True)).order_by(Shift.starts_at,Shift.id))).all()
 people=[];skipped=[]
 for eid in sorted({s.event_user_id for s in shifts}):
  if ids is not None and eid not in ids:continue
  eu=await db.get(EventUser,eid);user=await team_member(event,type('Duty',(),{'event_user_id':eid})(),db)
  if not eu or eu.event_id!=event.id or not user:skipped.append({'event_user_id':eid,'reason':'Inactive team access'});continue
  profile=await db.get(Profile,eid)
  if not user.email:skipped.append({'event_user_id':eid,'reason':'Missing email'});continue
  rows=[{'id':s.id,'version':s.version,'start':stamp(s.starts_at),'end':stamp(s.ends_at),'room':s.plan.get('classroom') or '', 'task':s.station,'role':s.plan.get('duty_role','')} for s in shifts if s.event_user_id==eid]
  people.append({'event_user_id':eid,'name':profile.name if profile else user.name,'email':user.email,'timezone':event.timezone or 'UTC','shifts':rows})
 result={'event_name':event.name,'recipients':people,'skipped':skipped,'shift_count':sum(len(p['shifts']) for p in people)};result['fingerprint']=digest(result);return result

def html(person,event):
 from datetime import datetime
 zone=ZoneInfo(person['timezone']);groups={}
 for s in person['shifts']:
  a=datetime.fromisoformat(s['start']).astimezone(zone);b=datetime.fromisoformat(s['end']).astimezone(zone)
  day=a.strftime('%a %d %b %Y');hours=a.strftime('%I:%M %p').lstrip('0')+' – '+b.strftime('%I:%M %p').lstrip('0')+(b.strftime(' (%d %b)') if a.date()!=b.date() else '')
  groups.setdefault(day,[]).append((hours,s))
 content=''
 for day,rows in groups.items():
  content+='<h3 style="font-size:15px;background:#f6f0e4;padding:10px">'+escape(day)+'</h3><table width="100%" role="presentation">'
  for hours,s in rows:content+='<tr><td style="padding:10px;border-bottom:1px solid #eee;width:36%;vertical-align:top">'+escape(hours)+'</td><td style="padding:10px;border-bottom:1px solid #eee"><strong>'+escape(s['task'])+'</strong><br>'+escape(s['room'] or 'No room')+'</td></tr>'
  content+='</table>'
 return '<!doctype html><html><body style="background:#faf6ee;font-family:Arial;color:#211a13"><div style="max-width:620px;margin:20px auto;background:#fffdf9;padding:28px;border-radius:14px"><h2 style="color:#173f34">Festio Juniors</h2><h1 style="font-size:23px">Your shifts · '+escape(event.name)+'</h1><p>Hello '+escape(person['name'])+',</p><p>Here are your applied shifts. Event time: '+escape(person['timezone'])+'.</p>'+content+'<p>Check My shifts in Festio for later changes. Contact your team lead if an assignment needs correcting.</p></div></body></html>'
