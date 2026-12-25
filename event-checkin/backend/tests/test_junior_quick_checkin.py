"""Optional UI availability must never change custody, admission or messaging."""
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest
from app.junior_models import JuniorChild,JuniorContact,JuniorMovement,JuniorNotification,JuniorAudit,JuniorConfig
from test_junior_programme import setup,child,act,drop
from test_junior_permissions import invite

async def snapshot(ctx):
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);c=await db.get(JuniorConfig,e.id)
  return {'preferences':{k:v for k,v in (e.setup_preferences or {}).items() if k!='junior_quick_checkin_enabled'},'module':e.junior_program_enabled,'config':(c.classrooms,c.staff,c.notifications_enabled,c.dropoff_start_date),'counts':[await db.scalar(select(func.count()).select_from(t)) for t in (Guest,JuniorChild,JuniorContact,JuniorMovement,JuniorNotification)]}

@pytest.mark.asyncio
async def test_default_off_and_toggle_preserves_all_operational_state(ctx):
 root=await setup(ctx);await child(ctx,root)
 assert (await ctx.client.get(root+'/config')).json()['quick_checkin_enabled'] is False
 before=await snapshot(ctx)
 for enabled in (True,False):
  r=await ctx.client.put(root+'/quick-checkin',json={'enabled':enabled,'expected_enabled':not enabled});assert r.status_code==200,r.text
  assert r.json()=={'quick_checkin_enabled':enabled}
  assert (await ctx.client.get(root+'/config')).json()['quick_checkin_enabled'] is enabled
  assert before==await snapshot(ctx)
 async with _Session() as db:
  rows=(await db.scalars(select(JuniorAudit).where(JuniorAudit.action=='quick_checkin_setting_updated'))).all()
  assert [r.detail['enabled'] for r in rows]==[True,False]

@pytest.mark.asyncio
async def test_stale_toggle_fails_and_repeat_is_a_noop(ctx):
 root=await setup(ctx)
 b={'enabled':True,'expected_enabled':False}
 assert (await ctx.client.put(root+'/quick-checkin',json=b)).status_code==200
 assert (await ctx.client.put(root+'/quick-checkin',json=b)).status_code==409
 assert (await ctx.client.put(root+'/quick-checkin',json={'enabled':True,'expected_enabled':True})).status_code==200
 async with _Session() as db:assert await db.scalar(select(func.count()).select_from(JuniorAudit).where(JuniorAudit.action=='quick_checkin_setting_updated'))==1

@pytest.mark.asyncio
async def test_only_event_admin_can_toggle_and_other_events_are_isolated(ctx):
 root=await setup(ctx);user,_=await invite(ctx,root,permissions=['dropoff','movements','pickup','support'])
 ctx.login(user);assert (await ctx.client.put(root+'/quick-checkin',json={'enabled':True,'expected_enabled':False})).status_code==403
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.put(root+'/quick-checkin',json={'enabled':True,'expected_enabled':False})).status_code in (403,404)
 ctx.login(ctx.ids['user_a']);assert not (await ctx.client.get(root+'/config')).json()['quick_checkin_enabled']

@pytest.mark.asyncio
async def test_old_config_clients_preserve_optional_setting(ctx):
 root=await setup(ctx)
 assert (await ctx.client.put(root+'/quick-checkin',json={'enabled':True,'expected_enabled':False})).status_code==200
 assert (await ctx.client.put(root+'/config',json={'enabled':True})).json()['quick_checkin_enabled'] is True

@pytest.mark.asyncio
async def test_optional_mode_cannot_bypass_screening_or_authorized_pickup(ctx):
 root=await setup(ctx);c=await child(ctx,root)
 assert (await ctx.client.put(root+'/quick-checkin',json={'enabled':True,'expected_enabled':False})).status_code==200
 c=await act(ctx,root,c,'dropoff',adult_name='Parent',relationship='parent',identity_checked=True,allergy=True,accommodation=False,screening_wristband_assigned=True)
 await act(ctx,root,c,'classroom',expected=409)
 c=await act(ctx,root,c,'clear_allergy',notes='Reviewed in isolated test',wristband_assigned=True)
 c=await act(ctx,root,c,'classroom')
 await act(ctx,root,c,'release',expected=400,contact_id='not-authorized',identity_checked=False)
 await act(ctx,root,c,'release',expected=409,contact_id='not-authorized',identity_checked=True)
 c=await act(ctx,root,c,'clinic',adult_name='Test Volunteer')
 await act(ctx,root,c,'release',expected=409,contact_id='not-authorized',identity_checked=True)
 c=await act(ctx,root,c,'return');assert c['location']=='reception'
 # Switching the optional UI off preserves the standard release path and record.
 assert (await ctx.client.put(root+'/quick-checkin',json={'enabled':False,'expected_enabled':True})).status_code==200
 c=(await ctx.client.get(root+'/children/'+c['id'])).json()
 c=await act(ctx,root,c,'release',contact_id=c['contacts'][0]['id'],identity_checked=True)
 assert c['location']=='released'
