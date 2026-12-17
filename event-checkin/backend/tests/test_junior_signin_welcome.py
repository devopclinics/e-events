import uuid
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select,func
from app import auth
from app.main import app
from app.models import Event,User,EventUser,Guest
from app.junior_models import JuniorVolunteerMessage as Message,JuniorAudit,JuniorConfig
from app.services import junior_team as service
from conftest import _Session
from test_junior_programme import setup
from test_auth_email_security import _token

async def staff(ctx,monkeypatch,practice=False):
 root=await setup(ctx)
 r=await ctx.client.post(root+'/team/bulk',json={'request_id':str(uuid.uuid4()),'notify_email':False,'rows':[{'name':'Welcome Teacher','email':'welcome-teacher@example.com','role':'volunteer','permissions':['checkin'],'staff_type':'teacher','classrooms':['Group A']}]});assert r.status_code==201,r.text
 async with _Session() as db:
  eu=await db.get(EventUser,r.json()['event_user_ids'][0]);user=await db.get(User,eu.user_id)
  if practice:
   e=await db.get(Event,ctx.ids['event_a']);e.is_test=True;e.setup_preferences={**(e.setup_preferences or {}),'junior_practice_source':'practice-source'};await db.commit()
 app.dependency_overrides.pop(auth.get_current_user,None)
 token=_token(monkeypatch,uid='welcome-teacher-uid',email=user.email,verified=True)
 return root,user,token
async def login(ctx,eid=None):return await ctx.client.get('/api/auth/me'+('?junior_event_id='+eid if eid else ''),headers={'Authorization':'Bearer offline-id-token'})

@pytest.mark.asyncio
async def test_first_verified_staff_signin_queues_once_and_worker_submits_once(ctx,monkeypatch):
 root,user,_=await staff(ctx,monkeypatch);eid=ctx.ids['event_a']
 for _ in range(3):
  r=await login(ctx,eid);assert r.status_code==200,r.text
 async with _Session() as db:
  messages=(await db.scalars(select(Message).where(Message.kind=='first_signin'))).all();assert len(messages)==1;message=messages[0]
  assert message.user_id==user.id and message.event_id==eid and message.status=='queued'
  assert '/juniors/welcome?event='+eid in message.body and 'successfully signed in' in message.body and 'Teacher' in message.body and 'Group A' not in message.body and 'Assignments may change' in message.body
  event=await db.get(Event,eid);assert '/juniors/welcome?event='+eid in service.email_html(message,event)
  assert 'Classroom:' not in service.email_html(message,event)
  assert await db.scalar(select(func.count()).select_from(JuniorAudit).where(JuniorAudit.action=='staff_first_signin_welcome'))==1
  assert not await db.scalar(select(Guest.id).where(Guest.email==user.email))
 sender=AsyncMock(return_value=True)
 await service.deliver(message.id,sessions=_Session,sender=sender);await service.deliver(message.id,sessions=_Session,sender=sender);assert sender.await_count==1
 async with _Session() as db:assert (await db.get(Message,message.id)).status=='accepted'

@pytest.mark.asyncio
async def test_plain_profile_reads_other_event_and_unverified_identity_never_queue(ctx,monkeypatch):
 root,user,token=await staff(ctx,monkeypatch);eid=ctx.ids['event_a']
 assert (await login(ctx)).status_code==200
 assert (await login(ctx,str(uuid.uuid4()))).status_code==200
 token['email_verified']=False
 assert (await login(ctx,eid)).status_code==200
 token['email_verified']=True;token['email']='someone-else@example.com'
 assert (await login(ctx,eid)).status_code==200
 async with _Session() as db:assert not await db.scalar(select(Message.id).where(Message.kind=='first_signin'))

@pytest.mark.asyncio
async def test_practice_signin_welcome_is_recorded_paused_and_never_sent(ctx,monkeypatch):
 _,_,_=await staff(ctx,monkeypatch,practice=True)
 for _ in range(2):assert (await login(ctx,ctx.ids['event_a'])).status_code==200
 async with _Session() as db:
  rows=(await db.scalars(select(Message).where(Message.kind=='first_signin'))).all();assert len(rows)==1 and rows[0].status=='paused'
 sender=AsyncMock(return_value=True);await service.deliver(rows[0].id,sessions=_Session,sender=sender);sender.assert_not_awaited()

@pytest.mark.asyncio
async def test_disabled_or_revoked_juniors_access_does_not_queue_a_welcome(ctx,monkeypatch):
 _,user,_=await staff(ctx,monkeypatch);eid=ctx.ids['event_a']
 async with _Session() as db:
  event=await db.get(Event,eid);event.junior_program_enabled=False;await db.commit()
 assert (await login(ctx,eid)).status_code==200
 async with _Session() as db:
  event=await db.get(Event,eid);event.junior_program_enabled=True;cfg=await db.get(JuniorConfig,eid);cfg.staff={};await db.commit()
 assert (await login(ctx,eid)).status_code==200
 async with _Session() as db:assert not await db.scalar(select(Message.id).where(Message.kind=='first_signin'))


def test_staff_email_escapes_content_and_uses_single_guide_and_workspace_links():
 from types import SimpleNamespace
 event=SimpleNamespace(id='event-id',name='<script>event</script>')
 message=SimpleNamespace(kind='first_signin',body='Asalamu alaykum <img src=x>,\n\nTeam position: Volunteer. Classroom: Congress II.\nYour assigned sign-in email: staff@example.com\n\nYOUR NEXT STEPS\n1. Count <children> before handover.\n2. Verify the authorized adult.')
 html=service.email_html(message,event)
 assert html.startswith('<!doctype html>')
 assert '<script>event</script>' not in html and '&lt;script&gt;event&lt;/script&gt;' in html
 assert '<img src=x>' not in html and '&lt;img src=x&gt;' in html
 assert 'Count &lt;children&gt; before handover.' in html
 assert html.count('href="'+service.welcome_url(event)+'"')==1
 assert html.count('Open your event workspace')==1
 assert 'staff@example.com' in html and 'Congress II' not in html and 'Classroom:' not in html
