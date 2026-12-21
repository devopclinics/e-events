import csv,io,uuid
from datetime import date
import pytest
from fastapi import HTTPException
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup,child,drop,act
from test_junior_permissions import invite
from app.junior_models import JuniorChild,JuniorOuting,JuniorOutingMember,JuniorMovement,JuniorNotification,JuniorParticipantSource
from app.services import junior_outing_source as service
URL='https://docs.google.com/spreadsheets/d/test123/edit?gid=23'
def csv_rows(rows):
 out=io.StringIO();w=csv.writer(out);w.writerow(['Participant ID','First Name','Last Name','Age Group','Payment Status','Parent Permission']);w.writerows(rows);return out.getvalue()
def row(ref='FD-1234',first='Amina',status='Paid',permission='Confirmed'):return [ref,first,'Yusuf','Group D',status,permission]
async def prepare(ctx,monkeypatch,rows=None):
 root=await setup(ctx);c=await child(ctx,root)
 async with _Session() as db:
  ch=await db.get(JuniorChild,c['id']);ch.reference='FD-1234';ch.age_group='Group D (7 - 8 years)';await db.commit()
 state={'rows':rows or [row()]}
 async def fetch(url):return service.parse_csv(csv_rows(state['rows']))
 monkeypatch.setattr(service,'fetch',fetch);monkeypatch.setattr(service,'AsyncSessionLocal',_Session)
 response=await ctx.client.post(root+'/outing-source/connection',json={'url':URL,'paid_authorizes':True,'allowed_groups':['D','E']});assert response.status_code==200,response.text
 return root,c,state,response.json()
async def apply(ctx,root,data,**kw):
 body={'request_id':str(uuid.uuid4()),'fingerprint':data['preview']['fingerprint'],'name':'Outing test','outing_date':(await ctx.client.get(root+'/config')).json()['today'],'reviewed':True,'acknowledge_holds':True,**kw}
 return await ctx.client.post(root+'/outing-source/apply',json=body),body

def test_parser_rejects_bad_duplicate_and_empty_sources():
 for content in [csv_rows([]),csv_rows([row(),row()]),'Participant ID\nFD-1234',csv_rows([row(first='#REF!')])]:
  with pytest.raises(HTTPException):service.parse_csv(content)
 assert service.parse_csv(csv_rows([row()]))[0]['payment_status']=='Paid'

@pytest.mark.asyncio
async def test_preview_refresh_never_writes_roster_custody_messages_or_other_sync(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch,[row(),row('FD-9999','Unknown')])
 assert data['preview']['counts']['eligible']==1 and data['preview']['counts']['unmatched']==1
 await service.refresh(ctx.ids['event_a'],URL)
 async with _Session() as db:
  assert await db.scalar(select(func.count(JuniorOuting.id)))==0
  assert await db.scalar(select(func.count(JuniorMovement.id)))==1
  assert await db.scalar(select(func.count(JuniorNotification.id)))==0
  assert await db.scalar(select(func.count(JuniorParticipantSource.event_id)))==0

@pytest.mark.asyncio
async def test_conflicts_identity_and_age_groups_are_held(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch)
 for source_row,expected in [(row(status='Pending',permission='Confirmed'),'pending'),(row(status='REVIEW: Paid / Pending'),'review'),(row(first='Different child'),'identity_review')]:
  state['rows']=[source_row];r=await ctx.client.post(root+'/outing-source/refresh');assert r.status_code==200
  assert r.json()['preview']['counts'][expected]==1 and r.json()['preview']['counts']['eligible']==0
 state['rows']=[row()]
 async with _Session() as db:ch=await db.get(JuniorChild,c['id']);ch.age_group='Group A';await db.commit()
 data=(await ctx.client.post(root+'/outing-source/refresh')).json();assert data['preview']['counts']['outside_group']==1

@pytest.mark.asyncio
async def test_apply_paid_roster_idempotent_no_movements_or_notices(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch)
 response,body=await apply(ctx,root,data);assert response.status_code==200,response.text
 result=response.json();assert result['added']==1 and result['authorized']==1 and result['messages_sent']==0
 assert (await ctx.client.post(root+'/outing-source/apply',json=body)).json()==result
 async with _Session() as db:
  m=await db.get(JuniorOutingMember,(result['outing_id'],c['id']));assert m.source_managed and m.source_authorized and not m.departed_at
  assert await db.scalar(select(func.count(JuniorMovement.id)))==1
  assert await db.scalar(select(func.count(JuniorNotification.id)))==0

@pytest.mark.asyncio
async def test_withdrawal_blocks_departure_but_preserves_returns(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch)
 result=(await apply(ctx,root,data))[0].json();trip=result['outing_id']
 c=await drop(ctx,root,c);c=await act(ctx,root,c,'classroom')
 state['rows']=[row(status='Pending')];await ctx.client.post(root+'/outing-source/refresh')
 await act(ctx,root,c,'outing_depart',outing_id=trip,expected=409)
 state['rows']=[row()];await ctx.client.post(root+'/outing-source/refresh')
 c=await act(ctx,root,c,'outing_depart',outing_id=trip)
 state['rows']=[row(status='Pending')];await ctx.client.post(root+'/outing-source/refresh')
 data=(await ctx.client.get(root+'/outing-source')).json()
 response,_=await apply(ctx,root,data,outing_id=trip);assert response.status_code==200,response.text
 assert response.json()['held']==1
 await ctx.client.patch(root+'/outing-source',json={'enabled':False})
 c=await act(ctx,root,c,'outing_return',outing_id=trip);assert c['location']=='reception'
 async with _Session() as db:
  m=await db.get(JuniorOutingMember,(trip,c['id']));assert m.departed_at and m.returned_at and not m.source_authorized

@pytest.mark.asyncio
async def test_changed_sheet_child_and_closed_outing_rejected(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch);state['rows']=[row(status='Pending')]
 assert (await apply(ctx,root,data))[0].status_code==409
 state['rows']=[row()];data=(await ctx.client.post(root+'/outing-source/refresh')).json()
 async with _Session() as db:ch=await db.get(JuniorChild,c['id']);ch.version+=1;await db.commit()
 assert (await apply(ctx,root,data))[0].status_code==409
 data=(await ctx.client.get(root+'/outing-source')).json();result=(await apply(ctx,root,data))[0].json()
 async with _Session() as db:o=await db.get(JuniorOuting,result['outing_id']);o.closed=True;await db.commit()
 data=(await ctx.client.get(root+'/outing-source')).json();assert (await apply(ctx,root,data,outing_id=result['outing_id']))[0].status_code==409

@pytest.mark.asyncio
async def test_admin_scope_explicit_policy_and_failed_refresh(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch)
 assert (await ctx.client.post(root+'/outing-source/connection',json={'url':URL})).status_code==400
 async def failed(url):raise HTTPException(503,'Source unavailable')
 monkeypatch.setattr(service,'fetch',failed);await service.refresh(ctx.ids['event_a'],URL)
 data=(await ctx.client.get(root+'/outing-source')).json();assert data['last_error'] and data['preview']['source_count']==1
 user,_=await invite(ctx,root,permissions=['outings','children']);ctx.login(user)
 assert (await ctx.client.get(root+'/outing-source')).status_code==403
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/outing-source')).status_code==404

@pytest.mark.asyncio
async def test_reuse_requires_previous_outing_closed(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch);result=(await apply(ctx,root,data))[0].json()
 data=(await ctx.client.get(root+'/outing-source?outing_id=new')).json()
 assert (await apply(ctx,root,data,create_new=True))[0].status_code==409
 async with _Session() as db:o=await db.get(JuniorOuting,result['outing_id']);o.closed=True;await db.commit()
 data=(await ctx.client.get(root+'/outing-source?outing_id=new')).json()
 response,_=await apply(ctx,root,data,create_new=True);assert response.status_code==200,response.text
 assert response.json()['outing_id']!=result['outing_id']

@pytest.mark.asyncio
async def test_paused_stale_and_unavailable_source_block_departures(ctx,monkeypatch):
 from datetime import timedelta,datetime
 from app.junior_models import JuniorOutingSource
 root,c,state,data=await prepare(ctx,monkeypatch);trip=(await apply(ctx,root,data))[0].json()['outing_id']
 c=await drop(ctx,root,c);c=await act(ctx,root,c,'classroom')
 await ctx.client.patch(root+'/outing-source',json={'enabled':False})
 await act(ctx,root,c,'outing_depart',outing_id=trip,expected=409)
 await ctx.client.patch(root+'/outing-source',json={'enabled':True})
 async with _Session() as db:
  source=await db.get(JuniorOutingSource,ctx.ids['event_a']);source.data={**source.data,'last_checked_at':(datetime.utcnow()-timedelta(minutes=5)).isoformat()};await db.commit()
 await act(ctx,root,c,'outing_depart',outing_id=trip,expected=409)
 async with _Session() as db:
  source=await db.get(JuniorOutingSource,ctx.ids['event_a']);source.data={**source.data,'last_checked_at':datetime.utcnow().isoformat(),'last_error':'Unavailable'};await db.commit()
 await act(ctx,root,c,'outing_depart',outing_id=trip,expected=409)

@pytest.mark.asyncio
async def test_manual_roster_entries_are_never_deleted(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch);other=await child(ctx,root,name='Another Child')
 response=await ctx.client.post(root+'/outings',json={'name':'Manual trip','outing_date':(await ctx.client.get(root+'/config')).json()['today'],'child_ids':[other['id']],'permission_verified':True});trip=response.json()['id']
 data=(await ctx.client.get(root+'/outing-source?outing_id='+trip)).json();assert data['preview']['manual_members_retained']==1
 response,_=await apply(ctx,root,data,outing_id=trip);assert response.status_code==200,response.text
 async with _Session() as db:
  manual=await db.get(JuniorOutingMember,(trip,other['id']));assert manual and not manual.source_managed and not manual.departed_at

@pytest.mark.asyncio
async def test_child_search_shows_paid_preview_then_actual_roster_authorization(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch)
 async def status():
  listing=(await ctx.client.get(root+'/children')).json();found=next(x for x in listing if x['id']==c['id'])
  detail=(await ctx.client.get(root+'/children/'+c['id'])).json()
  live=(await ctx.client.get(root+'/children/'+c['id']+'/outing-qualification')).json()
  assert found['outing_qualification']==detail['outing_qualification']==live['qualification']
  return found['outing_qualification']
 q=await status();assert q['state']=='paid_ready' and q['paid'] and not q['roster_authorized']
 assert set(q)=={'state','label','reason','paid','roster_authorized','last_checked_at','outing_id','outing_name','outing_date'}
 result=(await apply(ctx,root,data))[0].json();trip=result['outing_id']
 q=await status();assert q['state']=='authorized' and q['roster_authorized'] and q['outing_id']==trip
 state['rows']=[row(status='Pending')];await ctx.client.post(root+'/outing-source/refresh')
 q=await status();assert q['state']=='payment_pending' and not q['roster_authorized'] and not q['paid']
 data=(await ctx.client.get(root+'/outing-source')).json();await apply(ctx,root,data,outing_id=trip)
 state['rows']=[row()];await ctx.client.post(root+'/outing-source/refresh')
 q=await status();assert q['state']=='roster_hold' and q['paid'] and not q['roster_authorized']
 await ctx.client.patch(root+'/outing-source',json={'enabled':False})
 q=await status();assert q['state']=='unavailable' and not q['roster_authorized'] and not q['paid']

@pytest.mark.asyncio
async def test_child_search_keeps_identity_mismatch_private_and_respects_permissions(ctx,monkeypatch):
 root,c,state,data=await prepare(ctx,monkeypatch,[row(first='Different child')])
 scanner,_=await invite(ctx,root,permissions=['checkin']);ctx.login(scanner)
 response=await ctx.client.get(root+'/children/'+c['id']);assert response.status_code==200
 q=response.json()['outing_qualification'];assert q['state']=='identity_review' and not q['paid']
 assert 'Different child' not in str(q) and 'docs.google' not in str(q) and 'snapshot' not in q
 ctx.login(ctx.ids['user_a']);inventory,_=await invite(ctx,root,permissions=['inventory']);ctx.login(inventory)
 assert (await ctx.client.get(root+'/children')).status_code==403
 assert (await ctx.client.get(root+'/children/'+c['id'])).status_code==403
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/children/'+c['id'])).status_code==404

@pytest.mark.asyncio
async def test_child_search_no_source_no_badge_and_no_outing_records_created(ctx,monkeypatch):
 root=await setup(ctx);c=await child(ctx,root)
 assert 'outing_qualification' not in (await ctx.client.get(root+'/children/'+c['id'])).json()
 other=await child(ctx,root,name='Not listed Child')
 async with _Session() as db:ch=await db.get(JuniorChild,c['id']);ch.reference='FD-1234';ch.age_group='Group D';await db.commit()
 async def fetch(url):return service.parse_csv(csv_rows([row()]))
 monkeypatch.setattr(service,'fetch',fetch)
 await ctx.client.post(root+'/outing-source/connection',json={'url':URL,'paid_authorizes':True})
 detail=(await ctx.client.get(root+'/children/'+other['id'])).json();assert detail['outing_qualification']['state']=='not_listed'
 async with _Session() as db:
  assert await db.scalar(select(func.count(JuniorOuting.id)))==0
  assert await db.scalar(select(func.count(JuniorNotification.id)))==0


@pytest.mark.asyncio
async def test_child_status_refresh_handles_missing_outing_and_bad_timestamp_without_writes(ctx,monkeypatch):
 from app.junior_models import JuniorOutingSource
 root,c,state,data=await prepare(ctx,monkeypatch)
 async with _Session() as db:
  source=await db.get(JuniorOutingSource,ctx.ids['event_a']);source.data={**source.data,'outing_id':str(uuid.uuid4()),'last_checked_at':'invalid'};await db.commit()
 response=await ctx.client.get(root+'/children/'+c['id']+'/outing-qualification');assert response.status_code==200,response.text
 assert response.json()['qualification']['state']=='unavailable'
 async with _Session() as db:
  assert await db.scalar(select(func.count(JuniorOuting.id)))==0
  assert await db.scalar(select(func.count(JuniorMovement.id)))==1
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/children/'+c['id']+'/outing-qualification')).status_code==404
