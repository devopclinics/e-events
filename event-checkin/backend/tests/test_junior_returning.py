import uuid
from datetime import datetime
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest
from app.junior_models import JuniorChild,JuniorContact,JuniorMovement,JuniorConfig,JuniorNotification
from app.services import junior_outbox as outbox
from test_junior_daily import clock_setup,release
from test_junior_programme import child,drop,act

async def ready(ctx,monkeypatch,positive=False):
 root,clock=await clock_setup(ctx,monkeypatch);clock[0]=datetime(2026,12,25,15)
 c=await child(ctx,root)
 if positive:
  need='accommodation' if positive=='accommodation' else 'allergy'
  c=await act(ctx,root,c,'dropoff',adult_name='Maryam Yusuf',relationship='parent',identity_checked=True,allergy=need=='allergy',accommodation=need=='accommodation',screening_wristband_assigned=True,**{need+'_handling':'complete_here',need+'_notes':'Reviewed support guidance',need+'_wristband_assigned':True})
 else:c=await drop(ctx,root,c)
 c=await release(ctx,root,c);clock[0]=datetime(2026,12,26,15)
 r=await ctx.client.put(root+'/returning-dropoff',json={'enabled':True,'expected_enabled':False});assert r.status_code==200,r.text
 monkeypatch.setattr(outbox,'AsyncSessionLocal',_Session)
 detail=(await ctx.client.get(root+'/children/'+c['id'])).json();assert detail['returning_dropoff']['available'] is (not bool(positive)),detail['returning_dropoff']
 return root,clock,detail

def body(c,**changes):return {'action':'dropoff','request_id':str(uuid.uuid4()),'version':c['version'],'reuse_previous_screening':True,'returning_dropoff_token':c['returning_dropoff']['token'],'identity_checked':True,'returning_bands_checked':True,**changes}

@pytest.mark.asyncio
async def test_single_confirm_reuses_saved_screening_and_records_fresh_daily_handover(ctx,monkeypatch):
 root,clock,c=await ready(ctx,monkeypatch);request=body(c);path=root+'/children/'+c['id']+'/actions'
 r=await ctx.client.post(path,json=request);assert r.status_code==200,r.text;saved=r.json();assert saved['programme_date']=='2026-12-26' and saved['started_today'] and saved['screening_wristband_assigned'] and saved['allergy'] is False
 assert (await ctx.client.post(path,json=request)).status_code==200
 async with _Session() as db:
  rows=(await db.scalars(select(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='dropoff',JuniorMovement.programme_date=='2026-12-26'))).all();assert len(rows)==1 and rows[0].adult_name=='Maryam Yusuf' and rows[0].contact_id==c['contacts'][0]['id']

@pytest.mark.asyncio
@pytest.mark.parametrize('patch',[{'identity_checked':False},{'returning_bands_checked':False}])
async def test_button_must_confirm_today_identity_and_bands(ctx,monkeypatch,patch):
 root,clock,c=await ready(ctx,monkeypatch);r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=body(c,**patch));assert r.status_code==400
 async with _Session() as db:assert (await db.get(JuniorChild,c['id'])).programme_date=='2026-12-25'

@pytest.mark.asyncio
async def test_changed_guardian_or_stale_token_needs_fresh_review(ctx,monkeypatch):
 root,clock,c=await ready(ctx,monkeypatch)
 async with _Session() as db:
  guardian=await db.get(Guest,c['contacts'][0]['guardian_guest_id']);guardian.phone='+12025550147';await db.commit()
 r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=body(c));assert r.status_code==409
 refreshed=(await ctx.client.get(root+'/children/'+c['id'])).json();assert refreshed['returning_dropoff']['token']!=c['returning_dropoff']['token']

@pytest.mark.asyncio
async def test_incomplete_screening_and_first_day_cannot_reuse(ctx,monkeypatch):
 root,clock,c=await ready(ctx,monkeypatch)
 async with _Session() as db:
  kid=await db.get(JuniorChild,c['id']);kid.screening_wristband_assigned=False;await db.commit()
 detail=(await ctx.client.get(root+'/children/'+c['id'])).json();assert not detail['returning_dropoff']['available']
 fresh=await child(ctx,root,name='First day child');detail=(await ctx.client.get(root+'/children/'+fresh['id'])).json();assert not detail['returning_dropoff']['available']

@pytest.mark.asyncio
async def test_event_setting_is_admin_only_and_guarded(ctx,monkeypatch):
 root,clock,c=await ready(ctx,monkeypatch)
 r=await ctx.client.put(root+'/returning-dropoff',json={'enabled':False,'expected_enabled':False});assert r.status_code==409
 from test_junior_permissions import invite
 user,_=await invite(ctx,root,permissions=['dropoff']);ctx.login(user)
 r=await ctx.client.put(root+'/returning-dropoff',json={'enabled':False,'expected_enabled':True});assert r.status_code==403

@pytest.mark.asyncio
async def test_dropoff_dispatches_sms_after_commit_without_waiting_for_worker(ctx,monkeypatch):
 root,clock,c=await ready(ctx,monkeypatch);sent=[]
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.setup_preferences={**e.setup_preferences,'junior_guardian_delivery':{'channels':['sms'],'actions':['dropoff']}}
  cfg=await db.get(JuniorConfig,e.id);cfg.notifications_enabled=True;await db.commit()
 async def sender(row):sent.append(row.id);return {'accepted':True,'provider_id':'synthetic-immediate-sms','provider':'test'}
 async def credit(*args,**kwargs):return True
 real_dispatch=outbox.dispatch_movement_sms
 async def dispatch(mid):await real_dispatch(mid,sessions=_Session,sender=sender)
 monkeypatch.setattr(outbox,'dispatch_movement_sms',dispatch);monkeypatch.setattr(outbox,'reserve_message_credit',credit);monkeypatch.setattr(outbox,'can_use_paid_channels',lambda e:True);monkeypatch.setattr(outbox,'recipient_allowed',lambda *a:True);monkeypatch.setattr(outbox.messaging,'_channel_ready',lambda *a:True)
 request=body(c);r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=request);assert r.status_code==200,r.text;assert len(sent)==1
 assert (await ctx.client.post(root+'/children/'+c['id']+'/actions',json=request)).status_code==200;assert len(sent)==1
 async with _Session() as db:assert (await db.get(JuniorNotification,sent[0])).status=='accepted'

@pytest.mark.asyncio
async def test_new_registration_screening_requires_full_review(ctx,monkeypatch):
 root,clock,c=await ready(ctx,monkeypatch)
 from test_junior_screening import form_answer
 await form_answer(ctx,root,c,{'allergies':'New peanut allergy'},date=datetime(2026,12,26,14))
 detail=(await ctx.client.get(root+'/children/'+c['id'])).json();assert not detail['returning_dropoff']['available']
 r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=body(c));assert r.status_code==409

@pytest.mark.asyncio
async def test_same_day_reentry_does_not_reuse_previous_day_fast_path(ctx,monkeypatch):
 root,clock,c=await ready(ctx,monkeypatch)
 r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=body(c));assert r.status_code==200
 c=await release(ctx,root,r.json());detail=(await ctx.client.get(root+'/children/'+c['id'])).json();assert not detail['returning_dropoff']['available']

@pytest.mark.asyncio
async def test_historical_presence_without_recorded_bands_is_not_a_completed_screening(ctx,monkeypatch):
 root,clock,c=await ready(ctx,monkeypatch)
 async with _Session() as db:
  moves=(await db.scalars(select(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='dropoff'))).all()
  for movement in moves:movement.wristbands=None
  await db.commit()
 detail=(await ctx.client.get(root+'/children/'+c['id'])).json();assert not detail['returning_dropoff']['available']

@pytest.mark.asyncio
async def test_immediate_dispatch_problem_does_not_fail_saved_dropoff(ctx,monkeypatch):
 root,clock,c=await ready(ctx,monkeypatch)
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.setup_preferences={**e.setup_preferences,'junior_guardian_delivery':{'channels':['sms'],'actions':['dropoff']}}
  cfg=await db.get(JuniorConfig,e.id);cfg.notifications_enabled=True;await db.commit()
 async def fail(*args,**kwargs):raise RuntimeError('Synthetic worker handoff failure')
 monkeypatch.setattr(outbox,'deliver',fail)
 r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=body(c));assert r.status_code==200,r.text
 async with _Session() as db:
  latest=await db.scalar(select(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='dropoff',JuniorMovement.programme_date=='2026-12-26'))
  notice=await db.scalar(select(JuniorNotification).where(JuniorNotification.movement_id==latest.id));assert notice.status=='queued'

@pytest.mark.asyncio
@pytest.mark.parametrize('need',['allergy','accommodation'])
async def test_returning_support_requirements_need_today_confirmation(ctx,monkeypatch,need):
 root,clock,c=await ready(ctx,monkeypatch,positive=need)
 assert not c['returning_dropoff']['available']
 request=body({**c,'returning_dropoff':{'token':'0'*64}})
 r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=request);assert r.status_code==409
 async with _Session() as db:assert (await db.get(JuniorChild,c['id'])).programme_date=='2026-12-25'
 r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json={'action':'dropoff','request_id':str(uuid.uuid4()),'version':c['version'],'identity_checked':True,'contact_id':c['contacts'][0]['id'],'adult_verified':True,'allergy':need=='allergy','accommodation':need=='accommodation','screening_wristband_assigned':True,need+'_handling':'complete_here',need+'_notes':'Confirmed support requirements today',need+'_wristband_assigned':True})
 assert r.status_code==200,r.text
 assert r.json()['programme_date']=='2026-12-26' and r.json()[need+'_cleared']
