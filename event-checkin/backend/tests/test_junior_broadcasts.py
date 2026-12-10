import uuid
from datetime import datetime,timedelta
import pytest
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup,child
from test_junior_permissions import invite
from test_junior_team import add,person
from app.models import Event,Guest,User,WhatsAppTemplateSubmission
from app.junior_models import JuniorContact,JuniorChild,JuniorMessageDelivery as Delivery,JuniorVolunteerProfile,JuniorMovement,JuniorConfig
from app.services import junior_broadcasts as service

async def prepare(ctx,practice=True):
 root=await setup(ctx);c=await child(ctx,root)
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.is_paid=True;e.plan_tier='comp';e.message_credits=50
  if practice:e.is_test=True;e.setup_preferences={'junior_practice_source':'isolated'}
  await db.commit()
 data=(await ctx.client.get(root+'/broadcasts/options?audience=parent')).json()
 return root,c,data['people'][0]

def draft(**kw):
 return {'audience':'parent','scope':'all','recipient_ids':[],'channels':['email','sms'],'subject':'JP update','body':'Asalamu alaykum. Hello {{child_name}}.',**kw}

async def preview(ctx,root,value):
 r=await ctx.client.post(('/api/messaging'+root.removeprefix('/api').removesuffix('/junior')+'/phone-lists/preview') if value.get('audience')=='phone_list' else root+'/broadcasts/preview',json=value);assert r.status_code==200,r.text
 return r.json()

async def send(ctx,root,value,plan,**kw):
 body={**value,'preview_token':plan['preview_token'],'request_id':str(uuid.uuid4()),'confirmed':True,**kw}
 return await ctx.client.post(('/api/messaging'+root.removeprefix('/api').removesuffix('/junior')+'/phone-lists/send') if value.get('audience')=='phone_list' else root+'/broadcasts/send',json=body),body

@pytest.mark.asyncio
async def test_all_parents_groups_siblings_without_custody_or_collector_requirement(ctx):
 root,c,target=await prepare(ctx);sibling=await child(ctx,root,name='Second sibling',guardian=False)
 async with _Session() as db:
  first=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));first.adult_verified=False;first.pickup_authorized=False
  db.add(JuniorContact(child_id=sibling['id'],guardian_guest_id=first.guardian_guest_id,name=first.name,relationship=first.relationship,email=first.email,phone=first.phone,sms_consent=True,adult_verified=False,pickup_authorized=False,notify=True,verified_by=ctx.ids['user_a'].id))
  before=await db.scalar(select(func.count(JuniorMovement.id)));await db.commit()
 plan=await preview(ctx,root,draft());assert plan['people_count']==1 and plan['delivery_count']==2
 assert all(c['name'] in d['body'] and sibling['name'] in d['body'] for d in plan['deliveries'])
 response,payload=await send(ctx,root,draft(),plan);assert response.status_code==201,response.text
 assert response.json()['status']=='paused'
 assert (await ctx.client.post(root+'/broadcasts/send',json=payload)).json()['operation_id']==response.json()['operation_id']
 async with _Session() as db:
  assert await db.scalar(select(func.count(Delivery.id)))==2
  assert await db.scalar(select(func.count(JuniorMovement.id)))==before
  assert (await db.get(JuniorChild,c['id'])).location=='not_arrived'
  assert not (await db.get(JuniorConfig,ctx.ids['event_a'])).notifications_enabled

@pytest.mark.asyncio
async def test_selected_parent_subset_and_unknown_recipient_are_enforced(ctx):
 root,c,target=await prepare(ctx)
 value=draft(scope='selected',recipient_ids=[target['id']],channels=['email'])
 plan=await preview(ctx,root,value);assert plan['people_count']==1 and plan['delivery_count']==1
 assert (await ctx.client.post(root+'/broadcasts/preview',json={**value,'recipient_ids':[str(uuid.uuid4())]})).status_code==409
 assert (await ctx.client.post(root+'/broadcasts/preview',json={**value,'recipient_ids':[]})).status_code==400

@pytest.mark.asyncio
async def test_skips_require_acknowledgement_and_cannot_be_silently_dropped(ctx):
 root,c,target=await prepare(ctx)
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));guardian=await db.get(Guest,contact.guardian_guest_id);guardian.sms_consent=False;await db.commit()
 plan=await preview(ctx,root,draft());assert plan['delivery_count']==1 and len(plan['skipped'])==1 and plan['skipped'][0]['channel']=='sms'
 r,_=await send(ctx,root,draft(),plan);assert r.status_code==409
 r,_=await send(ctx,root,draft(),plan,acknowledge_skips=True);assert r.status_code==201 and r.json()['delivery_count']==1

@pytest.mark.asyncio
async def test_all_audience_change_invalidates_review_without_queueing(ctx):
 root,c,target=await prepare(ctx);plan=await preview(ctx,root,draft())
 await child(ctx,root,name='New child',guardian=False)
 # Adding another linked guardian changes the reviewed audience.
 async with _Session() as db:
  original=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']))
  g=Guest(event_id=ctx.ids['event_a'],first_name='Other',last_name='guardian',email='other@example.com',phone='+12025550199');db.add(g);await db.flush()
  db.add(JuniorContact(child_id=c['id'],guardian_guest_id=g.id,name='Other guardian',relationship='guardian',email=g.email,phone=g.phone,sms_consent=True,adult_verified=True,pickup_authorized=True,notify=True,verified_by=ctx.ids['user_a'].id));await db.commit()
 r,_=await send(ctx,root,draft(),plan);assert r.status_code==409,r.text
 async with _Session() as db:assert await db.scalar(select(func.count(Delivery.id)))==0

@pytest.mark.asyncio
async def test_volunteer_phone_permission_is_explicit_phone_bound_and_revocable(ctx):
 root,c,target=await prepare(ctx)
 batch,_=await add(ctx,root,rows=[person('broadcast@example.com')],notify_email=False);id=batch['event_user_ids'][0]
 value=draft(audience='volunteer',scope='selected',recipient_ids=[id],channels=['sms'],body='Please resume your rotation.')
 plan=await preview(ctx,root,value);assert plan['delivery_count']==0 and plan['skipped']
 permission={'request_id':str(uuid.uuid4()),'phones':{id:'+12025550146'},'channels':['sms'],'confirmed_permission':True}
 assert (await ctx.client.post(root+'/broadcasts/volunteer-permissions',json={**permission,'confirmed_permission':False})).status_code==400
 assert (await ctx.client.post(root+'/broadcasts/volunteer-permissions',json=permission)).status_code==200
 plan=await preview(ctx,root,value);assert plan['delivery_count']==1
 async with _Session() as db:
  p=await db.get(JuniorVolunteerProfile,id);p.phone='+12025550199';await db.commit()
 r,_=await send(ctx,root,value,plan);assert r.status_code==409
 plan=await preview(ctx,root,value);assert plan['delivery_count']==0
 stale={**permission,'request_id':str(uuid.uuid4())}
 assert (await ctx.client.post(root+'/broadcasts/volunteer-permissions',json=stale)).status_code==409

@pytest.mark.asyncio
@pytest.mark.parametrize('rights,allowed,denied',[
 (['volunteers'],'volunteer','parent'),(['messages'],'parent','volunteer')])
async def test_broadcast_audience_permissions_and_tenant_isolation(ctx,rights,allowed,denied):
 root,c,target=await prepare(ctx);user,_=await invite(ctx,root,permissions=rights);ctx.login(user)
 assert (await ctx.client.get(root+'/broadcasts/options?audience='+allowed)).status_code==200
 assert (await ctx.client.get(root+'/broadcasts/options?audience='+denied)).status_code==403
 assert (await ctx.client.get(root+'/broadcasts/history?audience='+denied)).status_code==403
 ctx.login(ctx.ids['user_b'])
 assert (await ctx.client.get(root+'/broadcasts/options?audience=parent')).status_code in (403,404)

@pytest.mark.asyncio
async def test_attention_only_and_readonly_cannot_broadcast(ctx):
 root,c,target=await prepare(ctx);user,_=await invite(ctx,root,permissions=['attention']);ctx.login(user)
 assert (await ctx.client.get(root+'/broadcasts/options?audience=parent')).status_code==403
 ctx.login(ctx.ids['user_a']);user,eid=await invite(ctx,root,role='admin')
 from app.models import EventUser
 async with _Session() as db:eu=await db.get(EventUser,eid);eu.access_level='view';await db.commit()
 ctx.login(user);plan=await preview(ctx,root,draft())
 r,_=await send(ctx,root,draft(),plan);assert r.status_code==403

@pytest.mark.asyncio
async def test_whatsapp_uses_approved_wording_and_separate_per_channel_preview(ctx):
 root,c,target=await prepare(ctx)
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));g=await db.get(Guest,contact.guardian_guest_id);g.whatsapp_consent=True
  db.add(WhatsAppTemplateSubmission(org_id=ctx.ids['org_a'],name='Approved JP update',platform_name='qa_broadcast',category='UTILITY',body='Approved: {{child_name}} / {{event_name}}',variables=['child_name','event_name'],sample_values={},status='approved',bird_project_id='qa',bird_channel_template_id='approved'));await db.commit()
 value=draft(channels=['email','whatsapp'],body='Email-only wording',whatsapp_template_ref='qa:approved')
 plan=await preview(ctx,root,value)
 assert next(d for d in plan['deliveries'] if d['channel']=='email')['body']=='Email-only wording'
 assert next(d for d in plan['deliveries'] if d['channel']=='whatsapp')['body'].startswith('Approved: ')
 assert (await ctx.client.post(root+'/broadcasts/preview',json={**value,'whatsapp_template_ref':'foreign:unknown'})).status_code==409
 response,_=await send(ctx,root,value,plan);assert response.status_code==201

@pytest.mark.asyncio
async def test_delivery_rechecks_consent_before_provider_and_retains_uncertain_outcome(ctx,monkeypatch):
 root,c,target=await prepare(ctx,practice=False)
 monkeypatch.setattr(service.settings,'smtp_host','offline-test')
 monkeypatch.setattr(service.messaging,'_channel_ready',lambda *a:True)
 monkeypatch.setattr(service,'can_use_paid_channels',lambda e:True)
 value=draft(channels=['sms']);plan=await preview(ctx,root,value);r,_=await send(ctx,root,value,plan);assert r.status_code==201,r.text
 calls=[]
 async def sender(row):calls.append(row.id);return {'accepted':True,'provider_id':'offline-accepted'}
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));guardian=await db.get(Guest,contact.guardian_guest_id);guardian.sms_consent=False;await db.commit()
 await service.deliver(r.json()['delivery_ids'][0],sessions=_Session,sender=sender)
 assert not calls
 async with _Session() as db:
  delivery=await db.get(Delivery,r.json()['delivery_ids'][0]);assert delivery.status=='setup_required' and delivery.attempted_at is None
 value=draft(channels=['email']);plan=await preview(ctx,root,value);r,_=await send(ctx,root,value,plan);assert r.status_code==201
 async def uncertain(row):calls.append(row.id);raise TimeoutError()
 id=r.json()['delivery_ids'][0]
 await service.deliver(id,sessions=_Session,sender=uncertain)
 await service.deliver(id,sessions=_Session,sender=uncertain)
 assert calls==[id]
 async with _Session() as db:assert (await db.get(Delivery,id)).status=='review_required'

@pytest.mark.asyncio
async def test_multiple_volunteers_deduplicate_shared_phone_and_everyone_includes_full_roster(ctx):
 root,c,target=await prepare(ctx)
 result,_=await add(ctx,root,rows=[person('first-broadcast@example.com'),person('second-broadcast@example.com')],notify_email=False)
 ids=result['event_user_ids']
 permission={'request_id':str(uuid.uuid4()),'phones':{id:'+12025550146' for id in ids},'channels':['sms'],'confirmed_permission':True}
 assert (await ctx.client.post(root+'/broadcasts/volunteer-permissions',json=permission)).status_code==200
 value=draft(audience='volunteer',scope='selected',recipient_ids=ids,body='Please resume your rotation.')
 plan=await preview(ctx,root,value);assert plan['people_count']==2 and plan['delivery_count']==3
 assert sum(d['channel']=='sms' for d in plan['deliveries'])==1
 options=(await ctx.client.get(root+'/broadcasts/options?audience=volunteer')).json()
 value=draft(audience='volunteer',channels=['email'],body='Rotation update for everyone.')
 plan=await preview(ctx,root,value);assert plan['people_count']==len(options['people']) and plan['delivery_count']==len(options['people'])
 response,payload=await send(ctx,root,value,plan);assert response.status_code==201,response.text
 assert (await ctx.client.post(root+'/broadcasts/send',json={**payload,'body':'Changed wording'})).status_code==409
 history=await ctx.client.get(root+'/broadcasts/history?audience=volunteer');assert len(history.json()['items'])==plan['delivery_count']
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/broadcasts/history?audience=volunteer')).status_code in (403,404)

@pytest.mark.asyncio
async def test_phone_changes_clear_permission_even_when_original_number_is_restored(ctx):
 root,c,target=await prepare(ctx)
 result,_=await add(ctx,root,rows=[person('phone-change@example.com')],notify_email=False)
 id=result['event_user_ids'][0]
 data={'request_id':str(uuid.uuid4()),'phones':{id:'+12025550146'},'channels':['sms','whatsapp'],'confirmed_permission':True}
 assert (await ctx.client.post(root+'/broadcasts/volunteer-permissions',json=data)).status_code==200
 for number in ['+12025550199','+12025550146']:
  await add(ctx,root,rows=[person('phone-change@example.com',phone=number)],notify_email=False)
  async with _Session() as db:assert (await db.get(JuniorVolunteerProfile,id)).messaging_permissions=={}
 plan=await preview(ctx,root,draft(audience='volunteer',scope='selected',recipient_ids=[id],channels=['sms'],body='Please report to reception.'))
 assert plan['delivery_count']==0 and len(plan['skipped'])==1

@pytest.mark.asyncio
async def test_later_receipt_resolves_uncertain_email_without_resending(ctx,monkeypatch):
 from app.models import EmailDeliveryEvent
 root,c,target=await prepare(ctx,practice=False)
 monkeypatch.setattr(service.settings,'smtp_host','offline-test')
 value=draft(channels=['email']);plan=await preview(ctx,root,value);r,_=await send(ctx,root,value,plan);assert r.status_code==201
 id=r.json()['delivery_ids'][0];calls=[]
 async def uncertain(row):calls.append(row.id);raise TimeoutError()
 await service.deliver(id,sessions=_Session,sender=uncertain)
 async with _Session() as db:
  db.add(EmailDeliveryEvent(event_id=ctx.ids['event_a'],provider_email_id='offline-receipt',message_kind='jp-broadcast:'+id,event_type='email.delivered',status='delivered'));await db.commit()
  await service.receipts(db)
  assert (await db.get(Delivery,id)).status=='delivered'
 await service.deliver(id,sessions=_Session,sender=uncertain)
 assert calls==[id]

@pytest.mark.asyncio
async def test_child_scoped_message_uses_only_that_childs_authorized_guardian_link(ctx):
 root,c,target=await prepare(ctx);sibling=await child(ctx,root,name='Sibling opted out',guardian=False)
 async with _Session() as db:
  first=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']))
  db.add(JuniorContact(child_id=sibling['id'],guardian_guest_id=first.guardian_guest_id,name=first.name,relationship=first.relationship,email=first.email,phone=first.phone,sms_consent=True,adult_verified=False,pickup_authorized=False,notify=False,verified_by='test'));await db.commit()
 general=await preview(ctx,root,draft());assert general['delivery_count']==0
 opts=(await ctx.client.get(root+'/broadcasts/options?audience=parent&child_id='+c['id'])).json();assert len(opts['people'])==1 and opts['people'][0]['blockers']['email'] is None
 value=draft(child_id=c['id'],scope='selected',recipient_ids=[target['id']]);plan=await preview(ctx,root,value)
 assert plan['delivery_count']==2 and not plan['skipped'] and all('Sibling opted out' not in d['body'] and c['name'] in d['body'] for d in plan['deliveries'])
 response,body=await send(ctx,root,value,plan);assert response.status_code==201,response.text
 repeat=await ctx.client.post(root+'/broadcasts/send',json=body);assert repeat.status_code==201 and repeat.json()['delivery_ids']==response.json()['delivery_ids']
 async with _Session() as db:
  rows=(await db.scalars(select(Delivery).where(Delivery.event_id==ctx.ids['event_a']))).all();assert len(rows)==2 and all(r.status=='paused' and r.context['child_id']==c['id'] for r in rows)
  assert (await db.get(JuniorChild,c['id'])).location=='not_arrived'
  assert (await db.scalar(select(JuniorContact).where(JuniorContact.child_id==sibling['id']))).notify is False

@pytest.mark.asyncio
async def test_child_scoped_message_does_not_override_its_own_optout_or_phone_permission(ctx):
 root,c,target=await prepare(ctx)
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));contact.notify=False;await db.commit()
 plan=await preview(ctx,root,draft(child_id=c['id']));assert plan['delivery_count']==0 and len(plan['skipped'])==2
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));contact.notify=True;g=await db.get(Guest,contact.guardian_guest_id);g.sms_consent=False;await db.commit()
 plan=await preview(ctx,root,draft(child_id=c['id']));assert plan['delivery_count']==1 and plan['skipped'][0]['channel']=='sms'

@pytest.mark.asyncio
async def test_child_filter_cannot_address_other_events_or_unrelated_parents(ctx):
 root,c,target=await prepare(ctx);other=await child(ctx,root,name='Another child',guardian=False)
 missing=str(uuid.uuid4())
 assert (await ctx.client.get(root+'/broadcasts/options?audience=parent&child_id='+missing)).status_code==404
 async with _Session() as db:
  e=Event(org_id=ctx.ids['org_b'],name='Other event',couples_name='Other',event_date=datetime.utcnow(),checkin_base_url='http://test');db.add(e);await db.flush();row=await db.get(JuniorChild,other['id']);row.event_id=e.id;await db.commit()
 assert (await ctx.client.post(root+'/broadcasts/preview',json=draft(child_id=other['id']))).status_code==404
 assert (await ctx.client.post(root+'/broadcasts/preview',json=draft(child_id=c['id'],recipient_ids=[missing],scope='selected'))).status_code==409
 assert (await ctx.client.post(root+'/broadcasts/preview',json=draft(child_id=c['id'],audience='volunteer'))).status_code==400

@pytest.mark.asyncio
@pytest.mark.parametrize('revoke',[False,True])
async def test_child_scope_is_revalidated_at_delivery_without_inheriting_sibling_preferences(ctx,monkeypatch,revoke):
 root,c,target=await prepare(ctx,practice=False);monkeypatch.setattr(service.settings,'smtp_host','offline-test');sibling=await child(ctx,root,name='Private sibling',guardian=False)
 async with _Session() as db:
  first=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));db.add(JuniorContact(child_id=sibling['id'],guardian_guest_id=first.guardian_guest_id,name=first.name,relationship=first.relationship,email=first.email,phone=first.phone,sms_consent=True,notify=False,verified_by='test'));await db.commit()
 value=draft(child_id=c['id'],channels=['email']);plan=await preview(ctx,root,value);r,_=await send(ctx,root,value,plan);assert r.status_code==201,r.text;id=r.json()['delivery_ids'][0]
 if revoke:
  async with _Session() as db:
   first=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));first.notify=False;await db.commit()
 calls=[]
 async def fake(row):calls.append(row.id);return {'accepted':True,'provider_id':'offline-child-scope'}
 await service.deliver(id,sessions=_Session,sender=fake)
 assert calls==([] if revoke else [id])
 async with _Session() as db:assert (await db.get(Delivery,id)).status==('setup_required' if revoke else 'accepted')

@pytest.mark.asyncio
async def test_unscoped_announcement_retry_fingerprint_matches_previous_schema(ctx):
 import hashlib,json
 from app.routers.junior_broadcasts import Send
 from app.junior_models import JuniorAudit
 root,c,target=await prepare(ctx);value=draft();plan=await preview(ctx,root,value);r,body=await send(ctx,root,value,plan);assert r.status_code==201
 old_payload=Send(**body).model_dump(mode='json',exclude={'child_id','recipient_text','phone_permission_confirmed'})
 legacy=hashlib.sha256(json.dumps(old_payload,sort_keys=True).encode()).hexdigest()
 async with _Session() as db:assert (await db.get(JuniorAudit,r.json()['operation_id'])).detail['fingerprint']==legacy

@pytest.mark.asyncio
async def test_uploaded_phone_list_deduplicates_reviews_and_creates_no_people(ctx):
 root,c,target=await prepare(ctx)
 async with _Session() as db:
  before=[await db.scalar(select(func.count(m.id))) for m in (Guest,JuniorChild,JuniorContact)]
 value=draft(audience='phone_list',scope='selected',recipient_ids=[],channels=['sms'],body='Please join us.',recipient_text='Age Group\tPhone\nD\t(301) 703-6003\nE\t+13017036003\nE\t(773) 956',phone_permission_confirmed=True)
 plan=await preview(ctx,root,value)
 assert plan['people_count']==1 and plan['delivery_count']==1 and plan['duplicates_removed']==1
 assert len(plan['skipped'])==1 and 'invalid' in plan['skipped'][0]['reason']
 r,payload=await send(ctx,root,value,plan,acknowledge_skips=True);assert r.status_code==201,r.text
 assert (await ctx.client.post('/api/messaging'+root.removeprefix('/api').removesuffix('/junior')+'/phone-lists/send',json=payload)).json()==r.json()
 async with _Session() as db:
  assert before==[await db.scalar(select(func.count(m.id))) for m in (Guest,JuniorChild,JuniorContact)]
  row=await db.scalar(select(Delivery).where(Delivery.audience=='phone_list'))
  assert row.status=='paused' and row.recipient=='+13017036003'
  assert row.context['uploaded_target']['phone']==row.recipient
 assert (await ctx.client.post('/api/messaging'+root.removeprefix('/api').removesuffix('/junior')+'/phone-lists/preview',json={**value,'phone_permission_confirmed':False})).status_code==400
 assert (await ctx.client.post('/api/messaging'+root.removeprefix('/api').removesuffix('/junior')+'/phone-lists/preview',json={**value,'channels':['email']})).status_code==400
 assert (await ctx.client.get('/api/messaging'+root.removeprefix('/api').removesuffix('/junior')+'/phone-lists/history')).status_code==200


def test_uploaded_parser_csv_headers_international_and_invalid_numbers():
 from app.services.phone_lists import parse
 targets,issues,duplicates=parse('Name,Phone\n"Person, One",(301) 703-6003\nOther,+442079460123\nBroken,(968) 072-2\nAgain,13017036003')
 assert {p['phone'] for p in targets.values()}=={'+13017036003','+442079460123'}
 assert len(issues)==1 and duplicates==1

@pytest.mark.asyncio
async def test_uploaded_delivery_uses_reviewed_phone_once_and_rechecks_channel_policy(ctx,monkeypatch):
 root,c,target=await prepare(ctx,practice=False)
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a']);event.junior_program_enabled=False;await db.commit()
 monkeypatch.setattr(service.messaging,'_channel_ready',lambda *a:True)
 monkeypatch.setattr(service,'can_use_paid_channels',lambda e:True)
 value=draft(audience='phone_list',channels=['sms'],body='Event announcement',recipient_text='3017036003',phone_permission_confirmed=True)
 plan=await preview(ctx,root,value);assert plan['estimated_credits']>0
 r,_=await send(ctx,root,value,plan);assert r.status_code==201,r.text
 calls=[]
 async def sender(row):calls.append(row.recipient);return {'accepted':True,'provider_id':'offline-upload-test'}
 identity=r.json()['delivery_ids'][0]
 await service.deliver(identity,sessions=_Session,sender=sender)
 await service.deliver(identity,sessions=_Session,sender=sender)
 assert calls==['+13017036003']
 value={**value,'body':'Second announcement'};plan=await preview(ctx,root,value);r,_=await send(ctx,root,value,plan)
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a']);event.blocked_messaging_channels=['sms'];await db.commit()
 await service.deliver(r.json()['delivery_ids'][0],sessions=_Session,sender=sender)
 assert len(calls)==1
 async with _Session() as db:assert (await db.get(Delivery,r.json()['delivery_ids'][0])).status=='setup_required'

@pytest.mark.asyncio
async def test_main_phone_list_access_is_event_scoped_without_juniors(ctx):
 root,c,target=await prepare(ctx)
 url='/api/messaging/events/'+ctx.ids['event_a']+'/phone-lists'
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a']);event.junior_program_enabled=False;await db.commit()
 assert (await ctx.client.get(url+'/options')).status_code==200
 assert (await ctx.client.post(root+'/broadcasts/preview',json=draft(audience='uploaded'))).status_code==422
 value=draft(audience='phone_list',channels=['sms'],body='Hello',recipient_text='3017036003',phone_permission_confirmed=True)
 assert (await ctx.client.post(url+'/preview',json=value)).status_code==200
 ctx.login(ctx.ids['user_b'])
 assert (await ctx.client.get(url+'/options')).status_code in (403,404)
 assert (await ctx.client.post(url+'/preview',json=value)).status_code in (403,404)

@pytest.mark.asyncio
async def test_phone_list_footer_is_per_message_reviewed_and_used_by_transport(ctx,monkeypatch):
 from types import SimpleNamespace
 root,c,target=await prepare(ctx)
 value=draft(audience='phone_list',channels=['sms'],body='JP outing reminder',recipient_text='3017036003',phone_permission_confirmed=True)
 normal=await preview(ctx,root,value)
 assert normal['deliveries'][0]['body'].endswith(service.messaging._SMS_FOOTER)
 without=await preview(ctx,root,{**value,'sms_include_footer':False})
 assert without['deliveries'][0]['body']=='Festio: JP outing reminder'
 assert without['preview_token']!=normal['preview_token']
 r,_=await send(ctx,root,{**value,'sms_include_footer':False},without);assert r.status_code==201,r.text
 async with _Session() as db:
  row=await db.get(Delivery,r.json()['delivery_ids'][0]);assert row.context['sms_include_footer'] is False
  captured=[]
  async def fake_sms(**kw):captured.append(kw);return {'provider_message_id':'offline','status':'accepted'}
  monkeypatch.setattr(service.messaging,'send_custom_sms',fake_sms)
  await service.transport(row)
  assert captured[0]['include_footer'] is False

@pytest.mark.asyncio
async def test_custom_sms_default_footer_and_explicit_omission(monkeypatch):
 captured=[]
 monkeypatch.setattr(service.messaging,'_channel_ready',lambda *a:True)
 async def fake_send(phone,body):captured.append(body);return {}
 monkeypatch.setattr(service.messaging,'_send_sms',fake_send)
 await service.messaging.send_custom_sms(phone='+13017036003',body='Reminder')
 await service.messaging.send_custom_sms(phone='+13017036003',body='Reminder',include_footer=False)
 assert captured==['Festio: Reminder '+service.messaging._SMS_FOOTER,'Festio: Reminder']

@pytest.mark.asyncio
@pytest.mark.parametrize('prefix,footer',[(True,True),(True,False),(False,True),(False,False)])
async def test_phone_list_prefix_and_footer_are_independent_reviewed_options(ctx,monkeypatch,prefix,footer):
 root,c,target=await prepare(ctx)
 body='As-salaamu Alaikum! Junior Platform outing: $33 per child, ages 7 to 9. Register and pay by Dec 13. No on-site payments. https://festio.events/api/s/ncnmo2026'
 value=draft(audience='phone_list',channels=['sms'],body=body,recipient_text='3017036003',phone_permission_confirmed=True,sms_include_prefix=prefix,sms_include_footer=footer)
 plan=await preview(ctx,root,value)
 expected=('Festio: ' if prefix else '')+body+(' '+service.messaging._SMS_FOOTER if footer else '')
 assert plan['deliveries'][0]['body']==expected
 if not prefix and not footer:assert len(expected)==158
 r,_=await send(ctx,root,value,plan);assert r.status_code==201,r.text
 captured=[]
 async def fake_send(phone,body):captured.append(body);return {'provider_message_id':'offline','status':'accepted'}
 monkeypatch.setattr(service.messaging,'_channel_ready',lambda *a:True)
 monkeypatch.setattr(service.messaging,'_send_sms',fake_send)
 async with _Session() as db:
  row=await db.get(Delivery,r.json()['delivery_ids'][0]);assert row.context.get('sms_include_prefix',True)==prefix
  await service.transport(row)
 assert captured==[expected]
 assert service.messaging._brand_sms('Other message').startswith('Festio: ')
 assert service.messaging._brand_sms('Other message').endswith(service.messaging._SMS_FOOTER)

@pytest.mark.asyncio
async def test_phone_batch_report_counts_full_batch_filters_and_exports_all_recipients(ctx):
 import csv,io
 root,c,target=await prepare(ctx)
 value=draft(audience='phone_list',channels=['sms'],body='Delivery report test',recipient_text='\n'.join('+1202555'+str(i).zfill(4) for i in range(111)),phone_permission_confirmed=True)
 plan=await preview(ctx,root,value);r,payload=await send(ctx,root,value,plan);assert r.status_code==201,r.text
 operation=r.json()['operation_id'];url='/api/messaging/events/'+ctx.ids['event_a']+'/phone-lists'
 async with _Session() as db:
  rows=list(await db.scalars(select(Delivery).where(Delivery.operation_id==operation).order_by(Delivery.id)))
  for i,row in enumerate(rows):row.status='delivered' if i<108 else 'accepted' if i<110 else 'failed';row.error='Provider failure' if row.status=='failed' else None
  await db.commit()
 history=(await ctx.client.get(url+'/history')).json();assert len(history['items'])==50
 batch=history['batches'][0];assert (batch['total'],batch['delivered'],batch['pending'],batch['attention'])==(111,108,2,1)
 failed=(await ctx.client.get(url+'/history?operation_id='+operation+'&delivery_status=attention')).json()
 assert len(failed['items'])==1 and failed['items'][0]['status']=='failed'
 report=(await ctx.client.get(url+'/report?operation_id='+operation)).json()
 assert report['count']==111 and len(list(csv.reader(io.StringIO(report['csv'].lstrip('\ufeff')))))==112
 assert 'Accepted (delivery unconfirmed)' in report['csv']
 ack=(await ctx.client.get(url+'/requests/'+payload['request_id'])).json();assert ack['found'] and ack['result']['operation_id']==operation
 assert (await ctx.client.get(url+'/requests/not-a-real-request')).json()=={'found':False}
 ctx.login(ctx.ids['user_b'])
 assert (await ctx.client.get(url+'/report?operation_id='+operation)).status_code in (403,404)
 assert (await ctx.client.get(url+'/history')).status_code in (403,404)
 assert (await ctx.client.get(url+'/requests/'+payload['request_id'])).status_code in (403,404)
