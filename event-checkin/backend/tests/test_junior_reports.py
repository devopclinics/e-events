from datetime import datetime,timedelta
import json,uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest
from app.junior_models import JuniorChild,JuniorMovement,JuniorNotification,JuniorAudit,JuniorInventory,JuniorInventoryEntry
from test_junior_programme import setup,child,act,drop
from test_junior_permissions import invite

@pytest.mark.asyncio
async def test_classroom_counts_separate_physical_presence_from_assignment_and_old_custody(ctx):
 root=await setup(ctx);a=await child(ctx,root,name='In class');a=await drop(ctx,root,a);a=await act(ctx,root,a,'classroom')
 b=await child(ctx,root,name='At reception');b=await drop(ctx,root,b)
 c=await child(ctx,root,name='In clinic');c=await drop(ctx,root,c);c=await act(ctx,root,c,'classroom');c=await act(ctx,root,c,'clinic',adult_name='Staff')
 d=await child(ctx,root,name='Prior day')
 async with _Session() as db:
  r=await db.get(JuniorChild,d['id']);r.location='classroom';r.programme_date='2020-01-01';await db.commit()
 response=await ctx.client.get(root+'/reports');assert response.status_code==200,response.text;data=response.json();room=next(c for c in data['classes'] if c['classroom']=='Group A')
 assert room['assigned']==4 and room['in_classroom']==1 and room['at_jp']==2 and room['away']==1 and room['previous_day_open']==1
 assert data['summary']['in_classroom']==1 and data['summary']['period_children']==3
 assert next(c for c in data['classes'] if c['classroom']=='Group B')['in_classroom']==0

@pytest.mark.asyncio
async def test_complete_report_has_no_history_cap_and_no_sensitive_notes_or_addresses(ctx):
 root=await setup(ctx);c=await child(ctx,root);c=await drop(ctx,root,c)
 async with _Session() as db:
  item=JuniorInventory(event_id=ctx.ids['event_a'],name='Test stock',total=1000);db.add(item);await db.flush()
  for i in range(325):
   db.add(JuniorMovement(event_id=ctx.ids['event_a'],child_id=c['id'],request_id='report-'+str(i),action='screening',from_location='reception',to_location='reception',actor_id=ctx.ids['user_a'].id,programme_date='2020-01-01',occurred_at=datetime(2020,1,1)+timedelta(seconds=i),notes='PRIVATE MEDICAL NOTE',phone='+12025550146',wristbands={'screening':True}))
   db.add(JuniorInventoryEntry(item_id=item.id,request_id='stock-'+str(i),action='issue',quantity=1,responsible='Volunteer',actor_id=ctx.ids['user_a'].id,notes='PRIVATE MEDICAL NOTE'))
  r=await db.get(JuniorChild,c['id']);r.allergy_notes='PRIVATE MEDICAL NOTE';await db.commit()
 response=await ctx.client.get(root+'/reports');assert response.status_code==200,response.text;data=response.json();sections={s['key']:s for s in data['sections']}
 assert len(sections['movements']['rows'])==327 and len(sections['inventory_log']['rows'])==325
 assert sections['movements']['rows'][0]['time'].startswith('2020-01-01')
 assert 'PRIVATE MEDICAL NOTE' not in response.text and '+12025550146' not in response.text and 'maryam@example.com' not in response.text
 assert {'roster','attendance','movements','wristbands','outings','programme','volunteers','handovers','inventory','inventory_log','messages','audit'}<=set(sections)

@pytest.mark.asyncio
async def test_date_filter_uses_event_local_programme_day_and_keeps_live_counts(ctx):
 root=await setup(ctx);c=await child(ctx,root);c=await drop(ctx,root,c);c=await act(ctx,root,c,'classroom')
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.timezone='America/Chicago'
  db.add(JuniorMovement(event_id=e.id,child_id=c['id'],request_id='local-report-day',action='screening',from_location='reception',to_location='reception',actor_id=ctx.ids['user_a'].id,occurred_at=datetime(2020,1,2,1),programme_date=None));await db.commit()
 r=await ctx.client.get(root+'/reports?on=2020-01-01');assert r.status_code==200,r.text;data=r.json();moves=next(s['rows'] for s in data['sections'] if s['key']=='movements');assert len(moves)==1 and moves[0]['time'].startswith('2020-01-02T01:00') and moves[0]['day']=='2020-01-01';assert data['selected_date']=='2020-01-01'
 assert (await ctx.client.get(root+'/reports?on=invalid')).status_code==422

@pytest.mark.asyncio
async def test_report_requires_admin_or_reconciliation_and_is_event_scoped(ctx):
 root=await setup(ctx);await child(ctx,root)
 vol,_=await invite(ctx,root,permissions=['checkin']);ctx.login(vol);assert (await ctx.client.get(root+'/reports')).status_code==403
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/reports')).status_code in (403,404)
 ctx.login(ctx.ids['user_a']);reader,_=await invite(ctx,root,permissions=['reconcile']);ctx.login(reader);r=await ctx.client.get(root+'/reports');assert r.status_code==200,r.text;keys={s['key'] for s in r.json()['sections']};assert 'roster' in keys and not {'messages','inventory','volunteers','handovers'}&keys

@pytest.mark.asyncio
async def test_getting_report_does_not_change_attendance_or_send_messages(ctx):
 root=await setup(ctx);c=await child(ctx,root)
 async with _Session() as db:
  before=[await db.scalar(select(func.count()).select_from(t)) for t in [JuniorMovement,JuniorNotification,JuniorAudit]]
 for _ in range(2):assert (await ctx.client.get(root+'/reports')).status_code==200
 async with _Session() as db:
  assert [await db.scalar(select(func.count()).select_from(t)) for t in [JuniorMovement,JuniorNotification,JuniorAudit]]==before
  r=await db.get(JuniorChild,c['id']);g=await db.get(Guest,c['guest_id']);assert r.location=='not_arrived' and not g.admitted

@pytest.mark.asyncio
async def test_saved_reports_remain_available_after_juniors_is_turned_off(ctx):
 root=await setup(ctx);await child(ctx,root)
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a']);event.junior_program_enabled=False;await db.commit()
 r=await ctx.client.get(root+'/reports');assert r.status_code==200,r.text;assert r.json()['event']['enabled'] is False and r.json()['summary']['roster']==1

@pytest.mark.asyncio
async def test_date_picker_includes_days_with_outings_or_inventory_without_dropoffs(ctx):
 from app.junior_models import JuniorOuting
 root=await setup(ctx);await child(ctx,root)
 async with _Session() as db:
  db.add(JuniorOuting(event_id=ctx.ids['event_a'],name='Future outing',outing_date='2021-05-02'))
  item=JuniorInventory(event_id=ctx.ids['event_a'],name='Stock',total=5);db.add(item);await db.flush();db.add(JuniorInventoryEntry(item_id=item.id,request_id='past-stock',action='issue',quantity=1,responsible='Volunteer',actor_id=ctx.ids['user_a'].id,created_at=datetime(2022,1,1,12)));await db.commit()
 r=await ctx.client.get(root+'/reports?on=2020-01-01');assert r.status_code==200,r.text;assert {'2021-05-02','2022-01-01'}<=set(r.json()['dates'])

@pytest.mark.asyncio
async def test_report_includes_volunteers_without_shifts_and_live_team_summary(ctx):
 from test_junior_team import add,person,shifts
 from app.junior_models import JuniorVolunteerShift
 root=await setup(ctx)
 people,_=await add(ctx,root,[person('report-volunteer@example.com'),person('report-unscheduled@example.com',name='Unscheduled volunteer')])
 assigned,_=await shifts(ctx,root,[people['event_user_ids'][0]])
 async with _Session() as db:
  shift=await db.get(JuniorVolunteerShift,assigned[0]['id']);shift.checked_in_at=datetime.utcnow();await db.commit()
 r=await ctx.client.get(root+'/reports');assert r.status_code==200,r.text;data=r.json();sections={s['key']:s for s in data['sections']}
 assert any(v['name']=='Unscheduled volunteer' for v in sections['volunteer_roster']['rows'])
 assert data['summary']['volunteers_total']>=2 and data['summary']['volunteers_on_duty']==1
 assert data['summary']['volunteer_upcoming_shifts']==0
 assert 'report-volunteer@example.com' not in r.text

@pytest.mark.asyncio
async def test_inventory_report_tracks_receipts_collector_outstanding_and_consumed_stock(ctx):
 root=await setup(ctx)
 created=await ctx.client.post(root+'/inventory',json={'request_id':str(uuid.uuid4()),'name':'Demo art packs','total':20,'unit':'packs','storage_location':'JP cupboard','minimum_stock':3});assert created.status_code==201,created.text;item_id=created.json()['id']
 issued=await ctx.client.post(root+f'/inventory/{item_id}/actions',json={'request_id':str(uuid.uuid4()),'version':1,'action':'issue','quantity':5,'responsible':'Teacher Amina','classroom':'Group A'});assert issued.status_code==200,issued.text
 consumed=await ctx.client.post(root+f'/inventory/{item_id}/actions',json={'request_id':str(uuid.uuid4()),'version':2,'action':'consume','quantity':2,'responsible':'Teacher Amina','source_entry_id':issued.json()['entry_id']});assert consumed.status_code==200,consumed.text
 response=await ctx.client.get(root+'/reports');assert response.status_code==200,response.text;sections={s['key']:s for s in response.json()['sections']}
 stock=next(row for row in sections['inventory']['rows'] if row['item']=='Demo art packs');assert stock['consumed']==2 and stock['issued']==3 and stock['available']==15;assert stock['created_by'] and stock['created_at']
 outstanding=next(row for row in sections['inventory_outstanding']['rows'] if row['item']=='Demo art packs');assert outstanding['recipient']=='Teacher Amina' and outstanding['outstanding']==3 and outstanding['consumed']==2
 ledger=[row for row in sections['inventory_log']['rows'] if row['item']=='Demo art packs'];assert len(ledger)==3 and all(row['staff'] for row in ledger);assert ledger[-1]['source']==issued.json()['entry_id']
