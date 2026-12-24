import json,uuid
from unittest.mock import AsyncMock
from sqlalchemy import select,func
import pytest
from conftest import _Session
from test_junior_programme import setup
from test_junior_team import add,person
from test_junior_schedule import row
from app.junior_models import JuniorVolunteerMessage as Message,JuniorVolunteerShift as Shift
from app.services import junior_team as team

async def prepared(ctx):
 root=await setup(ctx);people,_=await add(ctx,root,[person('one@example.com',name='First Staff'),person('two@example.com',name='Second Staff'),person('none@example.com',name='No shifts')],notify_email=False)
 rows=[row('one@example.com',task='First only'),row('two@example.com',row_id='second',task='Second only')]
 preview=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json()
 applied=await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':preview['fingerprint']});assert applied.status_code==200,applied.text
 return root,people
@pytest.mark.asyncio
async def test_schedule_preview_and_queue_are_private_live_only_and_idempotent(ctx):
 root,people=await prepared(ctx)
 p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json();assert len(p['recipients'])==2 and p['shift_count']==2
 assert all(len(x['shifts'])==1 for x in p['recipients'])
 request={'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint']}
 first=await ctx.client.post(root+'/team/schedule/email/send',json=request);assert first.status_code==200,first.text
 repeat=await ctx.client.post(root+'/team/schedule/email/send',json=request);assert first.json()==repeat.json()
 async with _Session() as db:
  messages=(await db.scalars(select(Message))).all();assert len(messages)==2
  for msg in messages:
   data=json.loads(msg.body);assert data['email']==msg.recipient and len(data['shifts'])==1
   event=await db.get(__import__('app.models',fromlist=['Event']).Event,ctx.ids['event_a']);html=team.email_html(msg,event)
   assert ('First only' in html)==(msg.recipient=='one@example.com')
   assert ('Second only' in html)==(msg.recipient=='two@example.com')
 status=await ctx.client.get(root+'/team/schedule/email/status',params={'request_id':request['request_id']});assert status.status_code==200
 assert all(m['status']=='queued' for m in status.json()['messages'])
@pytest.mark.asyncio
async def test_stale_preview_foreign_selection_and_nonmember_are_rejected(ctx):
 root,_=await prepared(ctx);p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json()
 async with _Session() as db:
  shift=await db.scalar(select(Shift));shift.version+=1;await db.commit()
 assert (await ctx.client.post(root+'/team/schedule/email/send',json={'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint']})).status_code==409
 assert (await ctx.client.post(root+'/team/schedule/email/preview',json={'event_user_ids':['foreign']})).status_code==404
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.post(root+'/team/schedule/email/preview',json={})).status_code in (403,404)
@pytest.mark.asyncio
async def test_one_person_scope_and_changed_schedule_cancel_before_delivery(ctx):
 root,_=await prepared(ctx);all_people=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json();eid=all_people['recipients'][0]['event_user_id']
 p=(await ctx.client.post(root+'/team/schedule/email/preview',json={'event_user_ids':[eid]})).json();assert len(p['recipients'])==1
 queued=(await ctx.client.post(root+'/team/schedule/email/send',json={'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint'],'event_user_ids':[eid]})).json()
 async with _Session() as db:
  shift=await db.scalar(select(Shift).where(Shift.event_user_id==eid));shift.version+=1;await db.commit()
 sender=AsyncMock(return_value=True);await team.deliver(queued['messages'][0]['id'],sessions=_Session,sender=sender);sender.assert_not_awaited()
 async with _Session() as db:assert (await db.get(Message,queued['messages'][0]['id'])).status=='cancelled'

@pytest.mark.asyncio
async def test_unchanged_reviewed_schedule_is_delivered_by_existing_worker(ctx):
 root,_=await prepared(ctx);p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json()
 queued=(await ctx.client.post(root+'/team/schedule/email/send',json={'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint']})).json()
 sender=AsyncMock(return_value=True)
 await team.deliver(queued['messages'][0]['id'],sessions=_Session,sender=sender)
 sender.assert_awaited_once()
 async with _Session() as db:assert (await db.get(Message,queued['messages'][0]['id'])).status=='accepted'


def render_person(staff_type='teacher', **overrides):
 from app.services.junior_schedule_email import html
 from types import SimpleNamespace
 data={'name':'Alex Morgan','email':'alex@example.com','staff_type':staff_type,
       'timezone':'America/Indiana/Indianapolis','shifts':[
        {'id':'later','start':'2026-12-26T13:00:00+00:00','end':'2026-12-26T21:00:00+00:00',
         'task':'Outing chaperone','role':'task','room':'',
         'handover_note':'Return handover: 3–4 pm, within this shift.','handover_room':'Congress II'},
        {'id':'first','start':'2026-12-25T13:00:00+00:00','end':'2026-12-25T14:30:00+00:00',
         'task':'Classroom coverage','role':'lead','room':'Congress II'}]}
 data.update(overrides)
 return html(data,SimpleNamespace(id='email-event',name='JP & friends',timezone=data['timezone']))


@pytest.mark.parametrize('staff_type,heading',[('teacher','Your teaching schedule.'),('volunteer','Your volunteer schedule.')])
def test_branded_email_is_personal_grouped_chronological_and_event_specific(staff_type,heading,monkeypatch):
 from app.config import settings
 monkeypatch.setattr(settings,'frontend_url','https://festio.events')
 from bs4 import BeautifulSoup
 doc=BeautifulSoup(render_person(staff_type),'html.parser');text=doc.get_text(' ',strip=True)
 assert heading in text and 'Asalamu alaykum, Alex.' in text
 assert '2 days' in text and '2 shifts' in text and '9.5 hours' in text
 assert text.index('FRIDAY, DECEMBER 25')<text.index('SATURDAY, DECEMBER 26')
 assert '8:00 AM – 9:30 AM' in text and 'Eastern Time (Indianapolis)' in text
 assert 'Lead teacher' in text and 'Congress II' in text
 assert text.count('Outing chaperone')==1 and 'No room' not in text
 assert 'Return handover: 3–4 pm, within this shift.' in text and 'Return classroom: Congress II' in text
 link=doc.find('a',string='View My shifts in Festio →')['href']
 from urllib.parse import urlparse,parse_qs
 assert urlparse(link).scheme=='https'
 assert parse_qs(urlparse(link).query)=={'event':['email-event'],'tab':['volunteers'],'team_tab':['mine']}
 assert doc.find('a',string='Open the outing desk guide ↗')['href'].endswith('/outing-desk-guide.pdf')
 assert 'Draft and pending assignments are not included.' in text
 assert 'JP & friends' in text


def test_email_escapes_all_dynamic_fields_and_supports_old_snapshots():
 from app.services.junior_schedule_email import html
 from types import SimpleNamespace
 unsafe='<img src=x onerror=alert(1)>'
 person={'name':unsafe,'timezone':'UTC','shifts':[{'id':'1','start':'2026-12-25T23:00:00+00:00',
  'end':'2026-12-26T01:30:00+00:00','task':unsafe,'room':unsafe,'role':'task',
  'handover_note':unsafe,'handover_room':unsafe}]}
 rendered=html(person,SimpleNamespace(id='event&injected="',name=unsafe,timezone='UTC'))
 assert '<img' not in rendered and '&lt;img' in rendered
 assert 'Your staff schedule.' in rendered and '11:00 PM – 1:30 AM (Dec 26)' in rendered
 assert '>2.5</strong> hours' in rendered and 'All times are event-local · UTC' in rendered
 assert 'event%26injected%3D%22' in rendered


def test_email_duration_uses_elapsed_time_over_daylight_saving_change():
 text=render_person(shifts=[{'id':'clock-change','start':'2026-11-01T05:30:00+00:00',
  'end':'2026-11-01T07:30:00+00:00','task':'Welcome desk','room':'','role':'task'}])
 assert '>2</strong> hours' in text and '1:30 AM – 2:30 AM' in text
 assert '>1</strong> day' in text and '>1</strong> shift' in text
 assert 'No room' not in text


@pytest.mark.asyncio
async def test_snapshot_includes_staff_designation_and_persons_own_handover_only(ctx):
 from app.junior_models import JuniorScheduleState,JuniorVolunteerProfile as Profile
 root,_=await prepared(ctx)
 async with _Session() as db:
  shift=await db.scalar(select(Shift).where(Shift.station=='First only'))
  profile=await db.get(Profile,shift.event_user_id);profile.staff_type='teacher'
  state=await db.get(JuniorScheduleState,ctx.ids['event_a'])
  state.data={**state.data,'outing_teams':{'test-outing':{
   'shift_ids':[shift.id],'handover_note':'Return handover within shift',
   'handover_classrooms':{shift.id:'Group A'},'private_child_note':'DO NOT INCLUDE CHILD DATA'}}}
  await db.commit()
 p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json()
 first=next(x for x in p['recipients'] if x['email']=='one@example.com')
 other=next(x for x in p['recipients'] if x['email']=='two@example.com')
 assert first['staff_type']=='teacher' and first['shifts'][0]['handover_room']=='Group A'
 assert first['shifts'][0]['handover_note']=='Return handover within shift'
 assert 'handover_note' not in other['shifts'][0] and 'DO NOT INCLUDE' not in json.dumps(p)
 queued=(await ctx.client.post(root+'/team/schedule/email/send',json={
  'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint']})).json()
 async with _Session() as db:
  state=await db.get(JuniorScheduleState,ctx.ids['event_a']);data=json.loads(json.dumps(state.data))
  data['outing_teams']['test-outing']['handover_note']='Changed handover';state.data=data;await db.commit()
 sender=AsyncMock(return_value=True)
 mid=next(m['id'] for m in queued['messages'] if m['name']==first['name'])
 await team.deliver(mid,sessions=_Session,sender=sender);sender.assert_not_awaited()


@pytest.mark.asyncio
async def test_existing_queued_snapshot_remains_deliverable_after_template_upgrade(ctx):
 root,_=await prepared(ctx)
 p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json()
 queued=(await ctx.client.post(root+'/team/schedule/email/send',json={
  'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint']})).json()
 mid=queued['messages'][0]['id']
 async with _Session() as db:
  msg=await db.get(Message,mid);old=json.loads(msg.body);old.pop('staff_type');msg.body=json.dumps(old);await db.commit()
 sender=AsyncMock(return_value=True)
 await team.deliver(mid,sessions=_Session,sender=sender);sender.assert_awaited_once()


def test_reviewed_comparison_preserves_all_old_guards_and_new_metadata():
 from copy import deepcopy
 from app.services.junior_schedule_email import matches_reviewed
 current={'name':'Teacher','email':'teacher@example.com','staff_type':'teacher','shifts':[
  {'id':'1','version':1,'start':'s','end':'e','task':'Outing','room':'','role':'task','handover_note':'Return'}]}
 assert matches_reviewed(current,current)
 without_note=deepcopy(current);without_note['shifts'][0].pop('handover_note')
 assert not matches_reviewed(current,without_note)
 changed=deepcopy(current);changed['staff_type']='volunteer';assert not matches_reviewed(changed,current)
 old=deepcopy(current);old.pop('staff_type');old['shifts'][0].pop('handover_note')
 assert matches_reviewed(current,old)
 for field in ('version','start','end','task','room','role'):
  changed=deepcopy(current);changed['shifts'][0][field]='changed';assert not matches_reviewed(changed,old)
 assert not matches_reviewed(None,old)
 assert not matches_reviewed({**current,'shifts':[]},old)


def test_greeting_uses_a_name_rather_than_an_honorific_alone():
 assert 'Asalamu alaykum, Ameerah.' in render_person(name='Sis. Ameerah Suleman')
