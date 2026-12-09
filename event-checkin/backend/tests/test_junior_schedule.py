import uuid
from datetime import datetime,timezone,timedelta
import pytest
from sqlalchemy import select,func
from conftest import _Session
from test_junior_team import add,person
from test_junior_programme import setup
from app.models import Event
from app.junior_models import JuniorVolunteerShift as Shift,JuniorVolunteerMessage as Message,JuniorVolunteerNotice as Notice
from app.services.junior_schedule import parse_grid

def row(staff,**kw):return {'row_id':'slot-1','date':'2026-12-25','start':'08:00','end':'10:00','timezone':'America/Chicago','task':'Reception','classroom':'','staff':staff,**kw}

@pytest.mark.asyncio
async def test_multi_people_task_import_review_apply_idempotency_and_no_sends(ctx):
 root=await setup(ctx);team,_=await add(ctx,root,[person('one@example.com'),person('two@example.com',name='Second person')],notify_email=False)
 rows=[row('one@example.com;two@example.com'),row('one@example.com',row_id='slot-2',start='10:00',end='11:00',task='Outing support')]
 p=await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows});assert p.status_code==200,p.text
 assert p.json()['issues']==0
 body={'rows':rows,'fingerprint':p.json()['fingerprint']}
 first=await ctx.client.post(root+'/team/schedule/apply',json=body);assert first.status_code==200,first.text;assert first.json()['saved']==3
 repeat=await ctx.client.post(root+'/team/schedule/apply',json=body);assert repeat.json()['saved']==0;assert repeat.json()['unchanged']==3
 async with _Session() as db:
  assert await db.scalar(select(func.count(Shift.id)))==3
  assert await db.scalar(select(func.count(Message.id)))==0
  assert await db.scalar(select(func.count(Notice.id)))==0
  event=await db.get(Event,ctx.ids['event_a']);assert 'junior_staff_schedule' not in (event.setup_preferences or {})
 # Adding an assignee to an existing template retains the original assignments.
 rows[1]['staff']+=';two@example.com'
 p=await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows});assert p.json()['issues']==0
 applied=await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p.json()['fingerprint']});assert applied.json()['saved']==1

@pytest.mark.asyncio
async def test_import_overlap_scope_classrooms_and_attendance_conflicts(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 rows=[row('one@example.com'),row('one@example.com',row_id='overlap',start='09:00')]
 preview=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json();assert preview['issues']==2
 assert (await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':preview['fingerprint']})).status_code==409
 rows=[row('one@example.com',classroom='Unknown')]
 assert (await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json()['issues']==1
 rows=[row('one@example.com')];p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json()
 await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p['fingerprint']})
 async with _Session() as db:
  shift=await db.scalar(select(Shift));shift.checked_in_at=datetime.utcnow();await db.commit()
 rows[0]['start']='08:30';p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json();assert p['issues']==1
 assert any('attended' in v for v in p['rows'][0]['issues'])
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/team/schedule')).status_code==404

@pytest.mark.asyncio
async def test_private_sheet_connection_secure_push_review_auto_and_pause(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 conn={'spreadsheet_url':'https://docs.google.com/spreadsheets/d/abc123/edit','sheet_name':'Master Copy','layout':'template','authority':'review','enabled':True}
 assert (await ctx.client.post(root+'/team/schedule/connection',json=conn)).status_code==200
 script=(await ctx.client.post(root+'/team/schedule/connection/script',json={})).json()['script']
 import json,re
 config=json.loads(re.search(r'const FESTIO = (.+);',script)[1]);token=config['token']
 push={'spreadsheet_id':'abc123','sheet_name':'Master Copy','grid':[list(row('').keys()),list(row('one@example.com').values())]}
 assert (await ctx.client.post(root+'/team/schedule/source',json=push)).status_code==401
 # Public push authenticated by event-specific secret, not a user session.
 ctx.client.cookies.clear()
 response=await ctx.client.post(root+'/team/schedule/source',json=push,headers={'Authorization':'Bearer '+token});assert response.status_code==200,response.text
 assert response.json()['status']=='ready'
 async with _Session() as db:assert await db.scalar(select(func.count(Shift.id)))==0
 ctx.login(ctx.ids['user_a']);conn['authority']='sheet';await ctx.client.post(root+'/team/schedule/connection',json=conn)
 response=await ctx.client.post(root+'/team/schedule/source',json=push,headers={'Authorization':'Bearer '+token});assert response.status_code==200,response.text
 async with _Session() as db:assert await db.scalar(select(func.count(Shift.id)))==1
 state=(await ctx.client.get(root+'/team/schedule')).json();assert 'token_hash' not in state
 conn['enabled']=False;await ctx.client.post(root+'/team/schedule/connection',json=conn)
 assert (await ctx.client.post(root+'/team/schedule/source',json=push,headers={'Authorization':'Bearer '+token})).status_code==409


def test_master_copy_parser_discards_child_notes_and_blank_positions():
 grid=[['Scheduling notes PRIVATE CHILD'],['JP Day 1 (Friday December 25, 2026)'],['','Group A, Ages 2 (Congress II)'],['8:00am-9:00am','- Teacher 1: Sis. Example Person FT\n- Teacher 2:\n- Volunteer 1:'],['JP Day 2 - Gala Night (Saturday December 26, 2026)'],['','All Groups'],['7:00pm-12:00am','- Teacher 1: Example Person']]
 rows=parse_grid(grid,'America/Chicago');assert len(rows)==2;assert 'PRIVATE' not in str(rows);assert rows[1]['classroom']=='';assert rows[1]['task']=='Gala childcare'

@pytest.mark.asyncio
async def test_prepare_missing_classrooms_is_explicit_and_preserves_other_assignments(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 rows=[row('one@example.com',classroom='Council')]
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json();assert p['issues']==1
 response=await ctx.client.post(root+'/team/schedule/prepare-classrooms',json={'rows':rows});assert response.status_code==200,response.text
 assert response.json()=={'classrooms_added':1,'staff_assignments_added':1}
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json();assert p['issues']==0
 r=await ctx.client.post(root+'/team/schedule/prepare-classrooms',json={'rows':rows});assert r.json()=={'classrooms_added':0,'staff_assignments_added':0}
 async with _Session() as db:
  from app.junior_models import JuniorConfig,JuniorVolunteerProfile
  config=await db.get(JuniorConfig,ctx.ids['event_a']);assert config.classrooms==['Group A','Group B','Council']
  profile=await db.scalar(select(JuniorVolunteerProfile));assert profile.classrooms==['Group A','Council']
  assert await db.scalar(select(func.count(Shift.id)))==0

@pytest.mark.asyncio
async def test_festio_authority_and_source_omissions_never_cancel_shifts(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 rows=[row('one@example.com')]
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json()
 assert (await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':'stale'})).status_code==409
 await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p['fingerprint']})
 other=[row('one@example.com',row_id='other',start='10:00',end='12:00')]
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':other})).json();assert p['omitted_assignments']==1
 await ctx.client.post(root+'/team/schedule/apply',json={'rows':other,'fingerprint':p['fingerprint']})
 async with _Session() as db:assert await db.scalar(select(func.count(Shift.id)).where(Shift.enabled.is_(True)))==2
 conn={'spreadsheet_url':'https://docs.google.com/spreadsheets/d/abc123/edit','sheet_name':'Schedule','layout':'template','authority':'festio','enabled':True}
 await ctx.client.post(root+'/team/schedule/connection',json=conn)
 import re,json
 script=(await ctx.client.post(root+'/team/schedule/connection/script',json={})).json()['script'];token=json.loads(re.search(r'const FESTIO = (.+);',script)[1])['token']
 new=row('one@example.com',row_id='new',start='12:00',end='13:00')
 push={'spreadsheet_id':'abc123','sheet_name':'Schedule','grid':[list(new.keys()),list(new.values())]}
 assert (await ctx.client.post(root+'/team/schedule/source',json=push,headers={'Authorization':'Bearer '+token})).json()['status']=='festio_controls'
 async with _Session() as db:assert await db.scalar(select(func.count(Shift.id)))==2

@pytest.mark.asyncio
async def test_csv_upload_roundtrip_has_stable_rows(ctx):
 import csv,io
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 value=row('one@example.com');out=io.StringIO();writer=csv.writer(out);writer.writerow(value);writer.writerow(value.values())
 response=await ctx.client.post(root+'/team/schedule/import',json={'filename':'schedule.csv','content':out.getvalue()})
 assert response.status_code==200,response.text;assert response.json()['rows']==[value]
 assert response.json()['preview']['issues']==0

@pytest.mark.asyncio
async def test_xlsx_native_date_and_time_cells_import(ctx):
 import openpyxl,base64,io
 from datetime import date,time
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 value=row('one@example.com');value.update(date=date(2026,12,25),start=time(8,0),end=time(10,0))
 book=openpyxl.Workbook();sheet=book.active;sheet.append(list(value));sheet.append(list(value.values()));out=io.BytesIO();book.save(out)
 response=await ctx.client.post(root+'/team/schedule/import',json={'filename':'schedule.xlsx','content':base64.b64encode(out.getvalue()).decode()});assert response.status_code==200,response.text
 assert response.json()['rows'][0]['date']=='2026-12-25';assert response.json()['preview']['issues']==0


def test_schedule_router_can_import_independently_for_background_tools():
 import subprocess,sys,os,tempfile
 from pathlib import Path
 env={**os.environ,'PYTHONPATH':str(Path(__file__).resolve().parents[1])}
 with tempfile.TemporaryDirectory() as cwd:
  result=subprocess.run([sys.executable,'-c','import app.routers.junior_schedule'],env=env,cwd=cwd,capture_output=True,text=True)
 assert result.returncode==0,result.stderr

@pytest.mark.asyncio
async def test_calendar_draft_save_is_versioned_and_has_no_live_side_effects(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 rows=[row('one@example.com',required_staff='2')]
 r=await ctx.client.put(root+'/team/schedule/draft',json={'rows':rows,'expected_revision':0});assert r.status_code==200,r.text;assert r.json()['revision']==1
 assert (await ctx.client.put(root+'/team/schedule/draft',json={'rows':rows,'expected_revision':0})).status_code==409
 state=(await ctx.client.get(root+'/team/schedule')).json();assert state['draft_rows']==rows
 async with _Session() as db:
  assert await db.scalar(select(func.count(Shift.id)))==0
  assert await db.scalar(select(func.count(Message.id)))==0
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.put(root+'/team/schedule/draft',json={'rows':rows,'expected_revision':1})).status_code==404

@pytest.mark.asyncio
async def test_explicit_assignment_move_cancels_old_duty_atomically_without_deleting_history(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 rows=[row('one@example.com',required_staff='1')]
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json();await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p['fingerprint']})
 moved=[row('',required_staff='1'),row('one@example.com',row_id='slot-2',task='Outing support',required_staff='1')]
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':moved})).json();assert p['issues']==1
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':moved,'cancel_removed':True})).json();assert p['issues']==0;assert p['vacancies']==1
 response=await ctx.client.post(root+'/team/schedule/apply',json={'rows':moved,'fingerprint':p['fingerprint'],'cancel_removed':True});assert response.status_code==200,response.text;assert response.json()['cancelled']==1
 async with _Session() as db:
  saved=list((await db.scalars(select(Shift))).all());assert len(saved)==2;assert sum(s.enabled for s in saved)==1
 # Moving back creates an active duty; a retired request key cannot resurrect the wrong row.
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows,'cancel_removed':True})).json()
 r=await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p['fingerprint'],'cancel_removed':True});assert r.status_code==200,r.text
 async with _Session() as db:assert await db.scalar(select(func.count(Shift.id)).where(Shift.enabled.is_(True)))==1

@pytest.mark.asyncio
async def test_recorded_attendance_cannot_be_removed_by_calendar_move(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 rows=[row('one@example.com')];p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json();await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p['fingerprint']})
 async with _Session() as db:
  s=await db.scalar(select(Shift));s.checked_in_at=datetime.utcnow();await db.commit()
 moved=[row('one@example.com',row_id='other',start='11:00',end='12:00')]
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':moved,'cancel_removed':True})).json();assert p['issues']>0
 assert (await ctx.client.post(root+'/team/schedule/apply',json={'rows':moved,'fingerprint':p['fingerprint'],'cancel_removed':True})).status_code==409
 async with _Session() as db:
  assert await db.scalar(select(func.count(Shift.id)))==1
  assert (await db.scalar(select(Shift))).enabled

def test_master_blank_slots_preserve_explicit_staffing_capacity():
 grid=[['JP Day 1 (Friday December 25, 2026)'],['','Group A, Ages 2 (Congress II)'],['8:00am-9:00am','- Teacher 1: Example One\n- Teacher 2:\n- Volunteer 1:\n- Volunteer 2:'],['9:00am-10:00am','- Teacher 1:\n- Teacher 2:\n- Volunteer 1:\n- Volunteer 2:']]
 parsed=parse_grid(grid,'America/Indiana/Indianapolis');assert len(parsed)==2;assert parsed[0]['required_staff']=='4';assert parsed[1]['staff']=='';assert parsed[1]['required_staff']=='4'

@pytest.mark.asyncio
async def test_live_schedule_changes_invalidate_an_earlier_calendar_preview(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 rows=[row('one@example.com')]
 first=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json()
 changed=[row('one@example.com',task='Changed by another editor')]
 second=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':changed})).json()
 assert (await ctx.client.post(root+'/team/schedule/apply',json={'rows':changed,'fingerprint':second['fingerprint']})).status_code==200
 response=await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':first['fingerprint']});assert response.status_code==409,response.text
 async with _Session() as db:assert (await db.scalar(select(Shift))).station=='Changed by another editor'

@pytest.mark.asyncio
async def test_explicit_duty_roles_survive_apply_and_role_only_edits(ctx):
 root=await setup(ctx)
 await add(ctx,root,[person('teacher-role@example.com',name='Role Teacher',staff_type='teacher',classrooms=['Group A'])],notify_email=False)
 rows=[row('teacher-role@example.com',classroom='Group A',task='Reading',duty_role='support',required_staff='1',required_leads='0',required_support='1')]
 p=await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows});assert p.status_code==200,p.text;assert p.json()['issues']==0,p.text
 r=await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p.json()['fingerprint']});assert r.status_code==200,r.text
 async with _Session() as db:
  shift=await db.scalar(select(Shift).where(Shift.event_id==ctx.ids['event_a']));assert shift.plan['duty_role']=='support'
 rows[0].update(duty_role='lead',required_leads='1',required_support='0')
 p=await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows});assert p.json()['rows'][0]['assignments'][0]['action']=='update',p.text
 r=await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p.json()['fingerprint']});assert r.status_code==200,r.text
 async with _Session() as db:
  shift=await db.scalar(select(Shift).where(Shift.event_id==ctx.ids['event_a']));assert shift.plan['duty_role']=='lead'
 async with _Session() as db:
  assert await db.scalar(select(func.count()).select_from(Message))==0

@pytest.mark.asyncio
async def test_schedule_role_validation_does_not_allow_classroom_lead_for_non_teacher(ctx):
 root=await setup(ctx);await add(ctx,root,[person('role-volunteer@example.com',classrooms=['Group A'])],notify_email=False)
 for role in ['lead','administrator','task']:
  rows=[row('role-volunteer@example.com',classroom='Group A',duty_role=role)]
  p=await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows});assert p.status_code==200,p.text;assert p.json()['issues']>0,p.text
  r=await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p.json()['fingerprint']});assert r.status_code==409,r.text
 async with _Session() as db:assert await db.scalar(select(func.count()).select_from(Shift))==0

@pytest.mark.asyncio
async def test_deleting_last_card_requires_explicit_cancellation_and_preserves_history(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 rows=[row('one@example.com',required_staff='1')]
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json()
 assert (await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p['fingerprint']})).status_code==200
 draft=await ctx.client.put(root+'/team/schedule/draft',json={'rows':[],'expected_revision':1});assert draft.status_code==200,draft.text
 assert (await ctx.client.get(root+'/team/schedule')).json()['draft_rows']==[]
 p=await ctx.client.post(root+'/team/schedule/preview',json={'rows':[]});assert p.status_code==200,p.text;assert p.json()['omitted_assignments']==1
 r=await ctx.client.post(root+'/team/schedule/apply',json={'rows':[],'fingerprint':p.json()['fingerprint']});assert r.status_code==200,r.text
 async with _Session() as db:assert (await db.scalar(select(Shift))).enabled
 p=await ctx.client.post(root+'/team/schedule/preview',json={'rows':[],'cancel_removed':True});assert p.status_code==200,p.text
 r=await ctx.client.post(root+'/team/schedule/apply',json={'rows':[],'cancel_removed':True,'fingerprint':p.json()['fingerprint']});assert r.status_code==200,r.text;assert r.json()['cancelled']==1
 async with _Session() as db:
  saved=(await db.scalars(select(Shift))).all();assert len(saved)==1 and not saved[0].enabled
  assert await db.scalar(select(func.count()).select_from(Message))==0

@pytest.mark.asyncio
async def test_deleting_last_attended_card_is_blocked(ctx):
 root=await setup(ctx);await add(ctx,root,notify_email=False);rows=[row('one@example.com',required_staff='1')]
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json();await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':p['fingerprint']})
 async with _Session() as db:
  shift=await db.scalar(select(Shift));shift.checked_in_at=datetime.utcnow();await db.commit()
 p=await ctx.client.post(root+'/team/schedule/preview',json={'rows':[],'cancel_removed':True});assert p.status_code==200,p.text;assert p.json()['issues']>0
 r=await ctx.client.post(root+'/team/schedule/apply',json={'rows':[],'cancel_removed':True,'fingerprint':p.json()['fingerprint']});assert r.status_code==409,r.text
 async with _Session() as db:assert (await db.scalar(select(Shift))).enabled
