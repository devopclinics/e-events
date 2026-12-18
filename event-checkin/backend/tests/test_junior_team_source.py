import csv,io,uuid
import pytest
from fastapi import HTTPException
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup
from test_junior_permissions import invite
from app.models import EventUser,User
from app.junior_models import JuniorConfig,JuniorTeamSource as Source,JuniorVolunteerProfile as Profile,JuniorVolunteerMessage as Message,JuniorNotification
from app.services import junior_team_source as service
URL='https://docs.google.com/spreadsheets/d/test123/edit?gid=0'
def csv_rows(rows):
 out=io.StringIO();w=csv.writer(out);w.writerow(['Name','Email','Phone','Staff type','Team']);w.writerows(rows);return out.getvalue()
def row(name='New Teacher',email='teacher@example.com',phone='8327941707',kind='Teacher'):return [name,email,phone,kind,'Teachers']
async def prepare(ctx,monkeypatch,rows=None):
 root=await setup(ctx);state={'rows':rows or [row()]}
 async def fetch(url):return service.parse_csv(csv_rows(state['rows']))
 monkeypatch.setattr(service,'fetch',fetch);monkeypatch.setattr(service,'AsyncSessionLocal',_Session)
 r=await ctx.client.post(root+'/team-source/connection',json={'url':URL,'sheet_name':'Team'});assert r.status_code==200,r.text
 return root,state,r.json()
async def apply(ctx,root,data,keys=None):
 body={'request_id':str(uuid.uuid4()),'fingerprint':data['preview']['fingerprint'],'keys':keys if keys is not None else [i['key'] for i in data['preview']['items'] if i['status']=='new'],'reviewed':True}
 return await ctx.client.post(root+'/team-source/apply',json=body),body

def test_grouped_parser_sections_duplicates_and_shared_email():
 text=',JP team,email,phone number,roles,Access granted?\n1,Dr. Rasheedah,one@example.com,8327941707,volunteer,Admin\n,Full-time teachers,email,phone number\n1,Sis. Amina,two@example.com,8565151260,Teacher\n,Volunteers,emails,phone\n1,Amina,TWO@example.com,18565151260,volunteer\n2,Other Person,one@example.com,7132815796,volunteer\n3,,,,,\n'
 rows=service.parse_csv(text);assert len(rows)==3
 amina=next(r for r in rows if r['email']=='two@example.com');assert amina['staff_type']=='teacher' and amina['phone']=='+18565151260'
 assert not any('permissions' in r for r in rows)
 for content in ['', 'Name\nHello','Name,Email\n']:
  with pytest.raises(HTTPException):service.parse_csv(content)

@pytest.mark.asyncio
async def test_connect_apply_idempotent_quiet_and_minimal_access(ctx,monkeypatch):
 root,state,data=await prepare(ctx,monkeypatch)
 assert data['preview']['counts']['new']==1 and data['auto_add'] is False
 async with _Session() as db:assert await db.scalar(select(func.count(Profile.event_user_id)))==0
 r,body=await apply(ctx,root,data);assert r.status_code==200,r.text;assert r.json()['added']==1
 assert (await ctx.client.post(root+'/team-source/apply',json=body)).json()==r.json()
 async with _Session() as db:
  p=await db.scalar(select(Profile));eu=await db.get(EventUser,p.event_user_id);cfg=await db.get(JuniorConfig,ctx.ids['event_a'])
  assert p.staff_type=='teacher' and p.classrooms==[] and p.messaging_permissions=={}
  assert cfg.staff[eu.user_id]=={'role':'volunteer','permissions':[]}
  assert await db.scalar(select(func.count(Message.id)))==0
  assert await db.scalar(select(func.count(JuniorNotification.id)))==0

@pytest.mark.asyncio
async def test_refresh_auto_adds_only_new_preserves_manual_contacts_and_assignments(ctx,monkeypatch):
 root,state,data=await prepare(ctx,monkeypatch)
 r,_=await apply(ctx,root,data);assert r.status_code==200
 async with _Session() as db:
  p=await db.scalar(select(Profile));p.phone='+12025550149';p.classrooms=['Group A'];p.messaging_permissions={'sms':True};p.version+=1
  cfg=await db.get(JuniorConfig,ctx.ids['event_a']);cfg.staff={**cfg.staff,(await db.get(EventUser,p.event_user_id)).user_id:'supervisor'};await db.commit()
 state['rows']+=[row('Second Teacher','second@example.com','3176657816')]
 assert (await ctx.client.patch(root+'/team-source',json={'enabled':True,'auto_add':True})).status_code==200
 await service.refresh(ctx.ids['event_a'],URL);await service.refresh(ctx.ids['event_a'],URL)
 d=(await ctx.client.get(root+'/team-source')).json();assert d['preview']['counts']['review']==1 and d['preview']['counts']['unchanged']==1
 async with _Session() as db:
  ps=(await db.scalars(select(Profile))).all();assert len(ps)==2;p=next(p for p in ps if p.name=='New Teacher')
  assert p.phone=='+12025550149' and p.classrooms==['Group A'] and p.messaging_permissions=={'sms':True}
  cfg=await db.get(JuniorConfig,ctx.ids['event_a']);assert cfg.staff[(await db.get(EventUser,p.event_user_id)).user_id]=='supervisor'
  assert await db.scalar(select(func.count(Message.id)))==0

@pytest.mark.asyncio
async def test_stale_preview_and_identity_conflicts_never_change_people(ctx,monkeypatch):
 root,state,data=await prepare(ctx,monkeypatch);state['rows'][0][0]='Different person'
 r,_=await apply(ctx,root,data);assert r.status_code==409
 async with _Session() as db:assert await db.scalar(select(func.count(Profile.event_user_id)))==0
 state['rows']=[row(),row('Other Identity','teacher@example.com','3176657816'),row('No Email','',''),row('Third Person','third@example.com','8327941707')]
 d=(await ctx.client.post(root+'/team-source/refresh')).json();assert d['preview']['counts']['new']==0 and d['preview']['counts']['blocked']==4
 r,_=await apply(ctx,root,d,[d['preview']['items'][0]['key']]);assert r.status_code==409

@pytest.mark.asyncio
async def test_removed_staff_not_recreated_and_missing_source_people_kept(ctx,monkeypatch):
 root,state,data=await prepare(ctx,monkeypatch);assert (await apply(ctx,root,data))[0].status_code==200
 async with _Session() as db:
  p=await db.scalar(select(Profile));eu=await db.get(EventUser,p.event_user_id);cfg=await db.get(JuniorConfig,ctx.ids['event_a']);cfg.staff={k:v for k,v in cfg.staff.items() if k!=eu.user_id};await db.commit()
 await ctx.client.patch(root+'/team-source',json={'enabled':True,'auto_add':True});await service.refresh(ctx.ids['event_a'],URL)
 d=(await ctx.client.get(root+'/team-source')).json();assert d['preview']['counts']['blocked']==1
 async with _Session() as db:assert await db.scalar(select(func.count(Profile.event_user_id)))==1
 state['rows']=[row('Second Person','second@example.com','3176657816')];await service.refresh(ctx.ids['event_a'],URL)
 d=(await ctx.client.get(root+'/team-source')).json();assert len(d['preview']['kept'])==1

@pytest.mark.asyncio
async def test_failure_retains_snapshot_and_revoked_actor_blocks_auto_add(ctx,monkeypatch):
 root,state,data=await prepare(ctx,monkeypatch);await ctx.client.patch(root+'/team-source',json={'enabled':True,'auto_add':True})
 async def bad(url):raise HTTPException(403,'Cannot read sheet')
 monkeypatch.setattr(service,'fetch',bad);await service.refresh(ctx.ids['event_a'],URL)
 d=(await ctx.client.get(root+'/team-source')).json();assert d['preview']['counts']['new']==1 and d['last_error']=='Cannot read sheet'
 async def fetch(url):return service.parse_csv(csv_rows(state['rows']))
 monkeypatch.setattr(service,'fetch',fetch)
 async with _Session() as db:u=await db.get(User,ctx.ids['user_a'].id);u.is_active=False;await db.commit()
 await service.refresh(ctx.ids['event_a'],URL)
 async with _Session() as db:
  assert await db.scalar(select(func.count(Profile.event_user_id)))==0
  assert 'inactive' in (await db.get(Source,ctx.ids['event_a'])).data['last_error']

@pytest.mark.asyncio
async def test_non_admin_cannot_manage_and_scopes_are_event_specific(ctx,monkeypatch):
 root,state,data=await prepare(ctx,monkeypatch);user,euid=await invite(ctx,root,permissions=['volunteers']);ctx.login(user)
 assert (await ctx.client.get(root+'/team-source')).status_code==403
 assert (await ctx.client.post(root+'/team-source/connection',json={'url':URL})).status_code==403
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/team-source')).status_code in (403,404)

@pytest.mark.asyncio
async def test_fetch_uses_sheet_csv_and_synchronous_decoder(monkeypatch):
 from app.routers import guests
 async def fetch(url):return csv_rows([row()]).encode(),'team.csv'
 monkeypatch.setattr(guests,'_fetch_sheet_csv',fetch)
 assert (await service.fetch(URL))[0]['email']=='teacher@example.com'

@pytest.mark.asyncio
async def test_reviewed_contact_update_preserves_access_and_classes_and_resets_phone_consent(ctx,monkeypatch):
 root,state,data=await prepare(ctx,monkeypatch);assert (await apply(ctx,root,data))[0].status_code==200
 async with _Session() as db:
  p=await db.scalar(select(Profile));p.classrooms=['Group A'];p.messaging_permissions={'sms':True};p.version+=1;await db.commit()
 state['rows'][0][2]='3176657816';d=(await ctx.client.post(root+'/team-source/refresh')).json();assert d['preview']['counts']['review']==1
 assert (await apply(ctx,root,d,[]))[0].status_code==200
 d=(await ctx.client.get(root+'/team-source')).json();i=d['preview']['items'][0]
 r,_=await apply(ctx,root,d,[i['key']]);assert r.status_code==200,r.text;assert r.json()['updated']==1
 async with _Session() as db:
  p=await db.scalar(select(Profile));eu=await db.get(EventUser,p.event_user_id);cfg=await db.get(JuniorConfig,ctx.ids['event_a'])
  assert p.phone=='+13176657816' and p.classrooms==['Group A'] and p.messaging_permissions=={}
  assert cfg.staff[eu.user_id]=={'role':'volunteer','permissions':[]}
  assert await db.scalar(select(func.count(Message.id)))==0

@pytest.mark.asyncio
async def test_new_email_for_pending_person_requires_completion_not_duplicate(ctx,monkeypatch):
 from app.models import Event
 from app.services.junior_pending_staff import create,people
 root=await setup(ctx)
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a']);create(event,'New Teacher',phone='+18327941707');await db.commit();before=people(event)
 root,state,data=await prepare(ctx,monkeypatch)
 assert data['preview']['counts']['new']==0 and data['preview']['counts']['blocked']==1
 await ctx.client.patch(root+'/team-source',json={'enabled':True,'auto_add':True});await service.refresh(ctx.ids['event_a'],URL)
 async with _Session() as db:
  assert await db.scalar(select(func.count(Profile.event_user_id)))==0
  assert people(await db.get(Event,ctx.ids['event_a']))==before
