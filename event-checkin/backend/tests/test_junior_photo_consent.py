import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest
from app.junior_models import JuniorAudit,JuniorChild,JuniorMovement,JuniorNotification,JuniorContact
from test_junior_programme import setup,child,act
from test_junior_permissions import invite
async def prepared(ctx):
 root=await setup(ctx)
 r=await ctx.client.put(root+'/config',json={'enabled':True,'photo_consent_enabled':True});assert r.status_code==200,r.text
 c=await child(ctx,root)
 return root,(await ctx.client.get(root+'/children/'+c['id'])).json()
async def body(ctx,root,c,choice='public'):
 p=(await ctx.client.get(root+'/config')).json()['photo_consent_policy']
 return {'version':c['version'],'request_id':str(uuid.uuid4()),'choice':choice,'contact_id':c['contacts'][0]['id'],'guardian_confirmed':True,'guardian_authority_confirmed':True,'policy_revision':p['revision']}
@pytest.mark.asyncio
async def test_unknown_does_not_grant_permission_or_block_checkin(ctx):
 root,c=await prepared(ctx)
 assert c['photo_consent']['choice']=='not_recorded' and not c['photo_consent']['internal_allowed']
 c=await act(ctx,root,c,'convention_checkin',identity_checked=True)
 assert c['convention_admitted'] and c['photo_consent']['choice']=='not_recorded'
@pytest.mark.asyncio
@pytest.mark.parametrize('choice,internal,public',[('declined',False,False),('internal',True,False),('public',True,True),('yes',True,False),('no',False,False)])
async def test_choices_detail_roster_family_export_without_attendance_or_messages(ctx,choice,internal,public):
 root,c=await prepared(ctx);b=await body(ctx,root,c,choice)
 async with _Session() as db:before=[await db.scalar(select(func.count()).select_from(t)) for t in [JuniorMovement,JuniorNotification]]
 r=await ctx.client.put(root+'/children/'+c['id']+'/photo-consent',json=b);assert r.status_code==200,r.text
 for result in [r.json(),(await ctx.client.get(root+'/children/'+c['id'])).json(),next(x for x in (await ctx.client.get(root+'/children')).json() if x['id']==c['id'])]:
  p=result['photo_consent'];assert p['choice']==choice and p['internal_allowed']==internal and p['public_allowed']==public
 family=(await ctx.client.get(root+'/families/'+c['contacts'][0]['guardian_guest_id'])).json();assert family['children'][0]['photo_consent']['choice']==choice
 report=(await ctx.client.get(root+'/reports/export')).json();s=next(s for s in report['sections'] if s['key']=='photo_consent');assert s['rows'][0]['choice']==('yes' if internal else 'no') and report['summary']['photo_consent']=={('yes' if internal else 'no'):1}
 async with _Session() as db:
  assert before==[await db.scalar(select(func.count()).select_from(t)) for t in [JuniorMovement,JuniorNotification]]
  row=await db.get(JuniorChild,c['id']);assert row.location=='not_arrived' and not (await db.get(Guest,row.guest_id)).admitted
  a=await db.scalar(select(JuniorAudit).where(JuniorAudit.action=='photo_consent'));assert a.detail['guardian_name']=='Maryam Yusuf' and a.detail['wording'] and a.actor_id==ctx.ids['user_a'].id
@pytest.mark.asyncio
async def test_idempotency_withdrawal_and_stale_edits(ctx):
 root,c=await prepared(ctx);url=root+'/children/'+c['id']+'/photo-consent';b=await body(ctx,root,c)
 assert (await ctx.client.put(url,json=b)).status_code==200
 assert (await ctx.client.put(url,json=b)).status_code==200
 assert (await ctx.client.put(url,json={**b,'request_id':str(uuid.uuid4()),'choice':'internal'})).status_code==409
 c=(await ctx.client.get(root+'/children/'+c['id'])).json();assert (await ctx.client.put(url,json=await body(ctx,root,c,'declined'))).status_code==200
 retry=await ctx.client.put(url,json=b);assert retry.status_code==200 and retry.json()['photo_consent']['choice']=='declined'
 assert (await ctx.client.put(url,json={**b,'choice':'internal'})).status_code==409
 async with _Session() as db:assert await db.scalar(select(func.count()).select_from(JuniorAudit).where(JuniorAudit.action=='photo_consent'))==2
@pytest.mark.asyncio
async def test_pause_preserves_permissions_and_allows_withdrawal(ctx):
 root,c=await prepared(ctx);url=root+'/children/'+c['id']+'/photo-consent'
 assert (await ctx.client.put(url,json=await body(ctx,root,c))).status_code==200
 assert (await ctx.client.put(root+'/config',json={'enabled':True,'photo_consent_enabled':False})).status_code==200
 c=(await ctx.client.get(root+'/children/'+c['id'])).json();assert c['photo_consent']['public_allowed']
 assert (await ctx.client.put(url,json=await body(ctx,root,c,'internal'))).status_code==409
 assert (await ctx.client.put(url,json=await body(ctx,root,c,'declined'))).status_code==200
@pytest.mark.asyncio
async def test_guardian_confirmation_authority_and_child_link_required(ctx):
 root,c=await prepared(ctx);url=root+'/children/'+c['id']+'/photo-consent';b=await body(ctx,root,c)
 for bad in [{'guardian_confirmed':False},{'guardian_authority_confirmed':False},{'contact_id':'foreign'},{'choice':'not_recorded'}]:assert (await ctx.client.put(url,json={**b,**bad})).status_code==422
 other=await child(ctx,root,name='Other Child');other=(await ctx.client.get(root+'/children/'+other['id'])).json()
 assert (await ctx.client.put(url,json={**b,'contact_id':other['contacts'][0]['id']})).status_code==422
 async with _Session() as db:
  contact=await db.get(JuniorContact,b['contact_id']);event=await db.get(Event,ctx.ids['event_a']);links=dict(event.guardian_authorizations);links[c['guest_id']]=[{**link,'relationship':'chaperone'} for link in links[c['guest_id']]];event.guardian_authorizations=links;await db.commit()
 assert (await ctx.client.put(url,json=b)).status_code==422
@pytest.mark.asyncio
async def test_event_isolation_and_role_checks(ctx):
 root,c=await prepared(ctx);url=root+'/children/'+c['id']+'/photo-consent';b=await body(ctx,root,c)
 reader,_=await invite(ctx,root,permissions=['roster']);ctx.login(reader);assert (await ctx.client.put(url,json=b)).status_code==403
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.put(url,json=b)).status_code in (403,404)
 ctx.login(ctx.ids['user_a']);scanner,_=await invite(ctx,root,permissions=['checkin']);ctx.login(scanner);assert (await ctx.client.put(url,json=b)).status_code==200
 assert (await ctx.client.get(root+'/reports')).status_code==403
@pytest.mark.asyncio
async def test_wording_revision_and_original_evidence_preserved(ctx):
 root,c=await prepared(ctx);url=root+'/children/'+c['id']+'/photo-consent';b=await body(ctx,root,c);assert (await ctx.client.put(url,json=b)).status_code==200
 assert (await ctx.client.put(root+'/config',json={'enabled':True,'photo_consent_enabled':True,'photo_consent_wording':'Updated uses explained with the parent before recording a new choice.'})).status_code==200
 c=(await ctx.client.get(root+'/children/'+c['id'])).json();assert c['photo_consent']['policy_revision']==b['policy_revision'] and 'Updated uses' not in c['photo_consent']['wording']
 assert (await ctx.client.put(url,json={**b,'request_id':str(uuid.uuid4()),'version':c['version']})).status_code==409
@pytest.mark.asyncio
async def test_unknown_report_and_roster_refresh_cannot_erase_consent(ctx):
 root,c=await prepared(ctx);await child(ctx,root,name='No decision')
 assert (await ctx.client.put(root+'/children/'+c['id']+'/photo-consent',json=await body(ctx,root,c,'internal'))).status_code==200
 async with _Session() as db:
  row=await db.get(JuniorChild,c['id']);row.registration_profile={'allergy':{'value':False}};await db.commit()
 r=(await ctx.client.get(root+'/reports')).json();rows=next(s['rows'] for s in r['sections'] if s['key']=='photo_consent');assert {x['choice'] for x in rows}=={'yes','not_recorded'}
 assert (await ctx.client.get(root+'/children/'+c['id'])).json()['photo_consent']['choice']=='internal'

@pytest.mark.asyncio
async def test_compact_yes_no_inherits_existing_guardian_without_extra_questions(ctx):
 root,c=await prepared(ctx);p=(await ctx.client.get(root+'/config')).json()['photo_consent_policy']
 url=root+'/children/'+c['id']+'/photo-consent'
 r=await ctx.client.put(url,json={'version':c['version'],'request_id':str(uuid.uuid4()),'choice':'yes','policy_revision':p['revision']})
 assert r.status_code==200,r.text
 assert r.json()['photo_consent']['photography_allowed'] and not r.json()['photo_consent']['public_allowed']
 assert r.json()['photo_consent']['guardian_name']=='Maryam Yusuf'
 r=await ctx.client.put(url,json={'version':r.json()['version'],'request_id':str(uuid.uuid4()),'choice':'no','policy_revision':p['revision']})
 assert r.status_code==200 and not r.json()['photo_consent']['photography_allowed']

@pytest.mark.asyncio
async def test_compact_permission_inherits_imported_contact_without_granting_pickup(ctx):
 root,c=await prepared(ctx)
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.guardian_authorizations={}
  contact=await db.get(JuniorContact,c['contacts'][0]['id']);contact.relationship='emergency contact';contact.pickup_authorized=False;contact.adult_verified=False;await db.commit()
 p=(await ctx.client.get(root+'/config')).json()['photo_consent_policy']
 r=await ctx.client.put(root+'/children/'+c['id']+'/photo-consent',json={'version':c['version'],'request_id':str(uuid.uuid4()),'choice':'yes','policy_revision':p['revision']})
 assert r.status_code==200,r.text
 assert r.json()['photo_consent']['guardian_name']=='Maryam Yusuf'
 async with _Session() as db:
  contact=await db.get(JuniorContact,c['contacts'][0]['id']);e=await db.get(Event,ctx.ids['event_a'])
  assert contact.relationship=='emergency contact' and not contact.pickup_authorized and not contact.adult_verified and not e.guardian_authorizations
  a=await db.scalar(select(JuniorAudit).where(JuniorAudit.action=='photo_consent'))
  assert a.detail['registered_contact_inherited'] and not a.detail['guardian_authority_confirmed']
