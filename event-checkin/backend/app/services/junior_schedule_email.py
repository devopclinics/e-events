"""Recipient-specific, reviewed live schedule snapshots; never shares draft rows."""
import hashlib,json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from html import escape
from sqlalchemy import select
from ..models import EventUser,User
from ..junior_models import JuniorVolunteerShift as Shift,JuniorVolunteerProfile as Profile,JuniorScheduleState
from .junior_volunteers import team_member

def stamp(v):return v.replace(tzinfo=timezone.utc).isoformat()
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest()
async def snapshot(db,event,ids=None):
 shifts=(await db.scalars(select(Shift).where(Shift.event_id==event.id,Shift.enabled.is_(True)).order_by(Shift.starts_at,Shift.id))).all()
 record=await db.get(JuniorScheduleState,event.id)
 handovers={}
 for outing in ((record.data or {}).get('outing_teams',{}) if record else {}).values():
  for sid in outing.get('shift_ids',[]):
   handovers[sid]={key:value for key,value in {
    'handover_note':outing.get('handover_note',''),
    'handover_room':outing.get('handover_classrooms',{}).get(sid,'')
   }.items() if value}
 people=[];skipped=[]
 for eid in sorted({s.event_user_id for s in shifts}):
  if ids is not None and eid not in ids:continue
  eu=await db.get(EventUser,eid);user=await team_member(event,type('Duty',(),{'event_user_id':eid})(),db)
  if not eu or eu.event_id!=event.id or not user:skipped.append({'event_user_id':eid,'reason':'Inactive team access'});continue
  profile=await db.get(Profile,eid)
  if not user.email:skipped.append({'event_user_id':eid,'reason':'Missing email'});continue
  rows=[{'id':s.id,'version':s.version,'start':stamp(s.starts_at),'end':stamp(s.ends_at),'room':s.plan.get('classroom') or '', 'task':s.station,'role':s.plan.get('duty_role',''),**handovers.get(s.id,{})} for s in shifts if s.event_user_id==eid]
  people.append({'event_user_id':eid,'name':profile.name if profile else user.name,'email':user.email,'staff_type':profile.staff_type if profile else 'volunteer','timezone':event.timezone or 'UTC','shifts':rows})
 result={'event_name':event.name,'recipients':people,'skipped':skipped,'shift_count':sum(len(p['shifts']) for p in people)};result['fingerprint']=digest(result);return result

def matches_reviewed(current, reviewed):
 """Keep pre-template queued snapshots valid without hiding assignment changes.

 New metadata is compared for newly reviewed messages. Older messages did not
 record it, so compare all of their original fields exactly as before.
 """
 if not current:
  return False
 candidate={**current,'shifts':[dict(s) for s in current['shifts']]}
 if 'staff_type' not in reviewed:
  candidate.pop('staff_type',None)
  previous={s['id']:s for s in reviewed.get('shifts',[])}
  for shift in candidate['shifts']:
   for field in ('handover_note','handover_room'):
    if field not in previous.get(shift['id'],{}):
     shift.pop(field,None)
 return candidate==reviewed


def html(person,event):
 """Email-safe tables with recipient-only published duties in event-local time."""
 from .junior_team import app_url
 zone=ZoneInfo(person.get('timezone') or event.timezone or 'UTC')
 staff_type=person.get('staff_type','staff')
 role={'teacher':'Teacher','volunteer':'Volunteer'}.get(staff_type,'Staff')
 heading={'teacher':'Your teaching schedule.','volunteer':'Your volunteer schedule.'}.get(staff_type,'Your staff schedule.')
 groups={};seconds=0;dates=[]
 for shift in sorted(person['shifts'],key=lambda s:(datetime.fromisoformat(s['start']),s['id'])):
  start=datetime.fromisoformat(shift['start']);end=datetime.fromisoformat(shift['end'])
  a=start.astimezone(zone);b=end.astimezone(zone)
  groups.setdefault(a.date(),[]).append((a,b,shift))
  dates.extend([a.date(),b.date()])
  seconds+=(end.astimezone(timezone.utc)-start.astimezone(timezone.utc)).total_seconds()
 hours=f'{seconds/3600:.2f}'.rstrip('0').rstrip('.') if seconds else '0'
 date_span=''
 if dates:
  first,last=min(dates),max(dates)
  date_span=first.strftime('%B ')+str(first.day)
  if first!=last:
   date_span+='–'+(str(last.day) if first.month==last.month and first.year==last.year else last.strftime('%B ')+str(last.day))
  date_span+=', '+str(last.year) if first.year==last.year else ', '+str(first.year)+'–'+str(last.year)
 event_line=escape(event.name)+((' · '+escape(date_span)) if date_span else '')
 first_name=(person.get('name') or '').strip().split()
 if len(first_name)>1 and first_name[0].lower().rstrip('.') in ('sis','bro','mr','mrs','ms','dr'):
  first_name=first_name[1:]
 greeting='Asalamu alaykum'+(', '+escape(first_name[0]) if first_name else '')+'.'
 zone_name={'America/Indiana/Indianapolis':'Eastern Time (Indianapolis)','UTC':'UTC'}.get(zone.key,zone.key)
 my_shifts=escape(app_url(event)+'&tab=volunteers&team_tab=mine',quote=True)
 guide=escape('https://festio.events/juniors/guide/2026-12-22-outing-desk/outing-desk-guide.pdf',quote=True)
 days=''
 for day,shifts in groups.items():
  rows=''
  for a,b,shift in shifts:
   time=a.strftime('%I:%M %p').lstrip('0')+' – '+b.strftime('%I:%M %p').lstrip('0')
   if a.date()!=b.date():time+=b.strftime(' (%b ')+str(b.day)+')'
   task=shift.get('task') or 'Assigned duty'
   duty=shift.get('role')
   title='Lead teacher' if duty=='lead' else ('Assistant teacher' if staff_type=='teacher' else 'Classroom support') if duty=='support' else task
   details=[shift['room']] if shift.get('room') else []
   if title!=task and task.lower() not in ('classroom coverage','classroom support'):
    details.insert(0,task)
   location=('<br><span style="color:#786f62">'+escape(' · '.join(details))+'</span>') if details else ''
   notes=[]
   if shift.get('handover_note'):notes.append(shift['handover_note'])
   if shift.get('handover_room'):notes.append('Return classroom: '+shift['handover_room'])
   note=('<br><span style="font-size:12px;color:#52725f">'+escape(' · '.join(notes))+'</span>') if notes else ''
   rows+=f'''<tr><td class="slot" width="35%" valign="top" style="width:35%;padding:16px 12px 16px 0;border-bottom:1px solid #ece8df;font-size:13px;line-height:1.6;color:#43564c;font-weight:600">{escape(time)}</td><td valign="top" style="padding:16px 0;border-bottom:1px solid #ece8df;font-size:14px;line-height:1.6;overflow-wrap:anywhere"><strong style="color:#193e32">{escape(title)}</strong>{location}{note}</td></tr>'''
  label=day.strftime('%A, %B ')+str(day.day)
  days+=f'''<tr><td style="padding:20px 26px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td colspan="2" style="background:#f4efe5;border-radius:6px;padding:10px 12px;font-size:10px;letter-spacing:1.1px;font-weight:bold;color:#77654e">{escape(label.upper())}</td></tr>{rows}</table></td></tr>'''
 if not days:
  days='<tr><td style="padding:20px 26px">No published shifts in this snapshot.</td></tr>'
 return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{role} schedule · {escape(event.name)}</title><style>body{{margin:0}}@media(max-width:480px){{.outer{{padding:10px!important}}.hero{{padding:25px 22px!important}}.headline{{font-size:30px!important}}.slot{{font-size:12px!important;width:37%!important}}}}</style></head><body style="margin:0;background:#f2f0ea;font-family:Arial,Helvetica,sans-serif;color:#213e32"><div style="display:none;max-height:0;overflow:hidden">Your published shifts, rooms and arrival instructions, together.</div><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td class="outer" align="center" style="padding:28px 14px"><table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:#fffefa;border:1px solid #e3ded3;border-radius:16px;overflow:hidden">
 <tr><td class="hero" style="padding:30px 28px;background:#153f32;color:#fff"><table role="presentation" width="100%"><tr><td style="font-size:21px;font-weight:bold;letter-spacing:-.6px;color:#fff">festio<span style="color:#c7dca8">.</span></td><td align="right" style="font-size:10px;letter-spacing:1.5px;color:#cddacb">JUNIOR PLATFORM</td></tr></table><p style="margin:27px 0 12px;font-size:10px;letter-spacing:1.6px;font-weight:bold;color:#cbdca9">YOUR {role.upper()} SCHEDULE</p><h1 class="headline" style="font-size:34px;line-height:1.12;letter-spacing:-1px;margin:0 0 13px;color:white">{heading}</h1><p style="font-size:13px;line-height:1.6;color:#d0dfd3;margin:0">{event_line}</p></td></tr>
 <tr><td style="padding:25px 26px 0"><p style="font-size:17px;color:#233f33;margin:0 0 10px">{greeting}</p><p style="font-size:14px;color:#6e7166;line-height:1.7;margin:0 0 18px">Thank you for being part of our Junior Platform team. Here are your published shifts, so you can arrive prepared and know where you’re needed.</p><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border:1px solid #e3e7db;border-radius:9px;background:#f1f5ed"><tr><td style="padding:13px 15px;font-size:12px;color:#57705d"><strong style="font-size:18px;color:#254c38">{len(groups)}</strong> {'day' if len(groups)==1 else 'days'}</td><td style="padding:13px 10px;font-size:12px;color:#57705d"><strong style="font-size:18px;color:#254c38">{len(person['shifts'])}</strong> {'shift' if len(person['shifts'])==1 else 'shifts'}</td><td style="padding:13px 15px;font-size:12px;color:#57705d"><strong style="font-size:18px;color:#254c38">{hours}</strong> {'hour' if hours=='1' else 'hours'}</td></tr></table><p style="font-size:11px;color:#7e7b70;line-height:1.7;margin:12px 0 0">All times are event-local · {escape(zone_name)}</p></td></tr>
 {days}
 <tr><td style="padding:24px 26px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td bgcolor="#205441" align="center" style="border-radius:8px"><a href="{my_shifts}" style="display:block;padding:16px;color:#fff;font-size:14px;font-weight:bold;text-decoration:none">View My shifts in Festio →</a></td></tr></table><p style="font-size:12px;line-height:1.7;color:#77786d;text-align:center;margin:11px 0 21px">Sign in with the email assigned to your staff account.</p></td></tr>
 <tr><td style="padding:0 26px"><div style="background:#fbf4e5;border-left:3px solid #bd9254;padding:14px 15px;border-radius:0 7px 7px 0"><strong style="font-size:12px;color:#6a512c">A calm, safe start to your shift</strong><p style="font-size:12px;color:#786346;line-height:1.7;margin:6px 0 0">Check in when you are physically at your station. Review the headcount and open movements with the outgoing team. Complete your handover before finishing your shift.</p></div><p style="font-size:12px;line-height:1.8;color:#697568;margin:18px 0 22px">Need a correction or cover? Contact your JP team lead.<br><a href="{guide}" style="color:#245c43;font-weight:bold">Open the outing desk guide ↗</a></p></td></tr>
 <tr><td style="padding:18px 26px;border-top:1px solid #e8e5db;background:#faf9f3"><p style="font-size:11px;line-height:1.7;color:#828477;margin:0">Published shifts only. Draft and pending assignments are not included.<br>Open My shifts for the latest published version; this email is a schedule snapshot.</p><p style="font-size:12px;color:#315d43;font-weight:bold;margin:14px 0 0">Every child. Every safe handoff.</p></td></tr></table><p style="max-width:580px;text-align:center;font-size:10px;color:#96998a;margin:16px 0 0">Festio Juniors · Staff schedule notification</p></td></tr></table></body></html>'''
