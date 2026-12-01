import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,EventUser
from app.junior_models import JuniorNotification,JuniorAttentionRequest,JuniorMovement
from test_junior_programme import setup
from test_junior_permissions import invite
from test_junior_attention import prepare,payload
from app.services.junior_attention import DEFAULT_MESSAGE
from app.services import junior_outbox

def template(**changes):
 return {'id':str(uuid.uuid4()),'audience':'volunteer','title':'Our rotation','subject':'Resume rotation','body':'Asalamu alaykum. Please resume at {{station}} at {{time}}.',**changes}

@pytest.mark.asyncio
async def test_defaults_and_custom_save_are_reusable_idempotent_and_do_not_send(ctx):
 root=await setup(ctx)
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a']);event.setup_preferences={'preserved':'yes'};await db.commit()
 result=(await ctx.client.get(root+'/message-templates')).json()
 assert result['can_save'] and len(result['templates'])==6
 assert next(t for t in result['templates'] if t['id']=='parent-attention')['body']==DEFAULT_MESSAGE
 value=template()
 for _ in range(2):
  response=await ctx.client.post(root+'/message-templates',json=value);assert response.status_code==201,response.text
 listed=(await ctx.client.get(root+'/message-templates')).json()['templates']
 assert sum(t['id']==value['id'] for t in listed)==1
 async with _Session() as db:
  assert (await db.get(Event,ctx.ids['event_a'])).setup_preferences['preserved']=='yes'
  assert await db.scalar(select(func.count(JuniorNotification.id)))==0
 assert (await ctx.client.post(root+'/message-templates',json={**value,'body':'Different'})).status_code==409
 ctx.login(ctx.ids['user_b'])
 assert (await ctx.client.get(root+'/message-templates')).status_code in (403,404)

@pytest.mark.asyncio
@pytest.mark.parametrize('rights,audience', [(['attention'],'parent'),(['messages'],'parent'),(['volunteers'],'volunteer')])
async def test_templates_respect_audience_and_admin_save_permissions(ctx,rights,audience):
 root=await setup(ctx);user,_=await invite(ctx,root,permissions=rights);ctx.login(user)
 response=await ctx.client.get(root+'/message-templates');assert response.status_code==200,response.text
 data=response.json();assert data['audiences']==[audience] and not data['can_save']
 assert all(t['audience']==audience for t in data['templates'])
 assert (await ctx.client.post(root+'/message-templates',json=template())).status_code==403

@pytest.mark.asyncio
async def test_no_messaging_permission_and_readonly_reject_template_writes(ctx):
 root=await setup(ctx);user,eid=await invite(ctx,root,permissions=['checkin']);ctx.login(user)
 assert (await ctx.client.get(root+'/message-templates')).status_code==403
 ctx.login(ctx.ids['user_a']);user,eid=await invite(ctx,root,role='admin')
 async with _Session() as db:
  eu=await db.get(EventUser,eid);eu.access_level='view';await db.commit()
 ctx.login(user)
 assert (await ctx.client.get(root+'/message-templates')).status_code==200
 assert (await ctx.client.post(root+'/message-templates',json=template())).status_code==403

@pytest.mark.asyncio
@pytest.mark.parametrize('changes,code',[
 ({'title':'   '},422),({'subject':'Bad\nsubject'},422),
 ({'body':'Unknown {{medical_details}}'},422),({'body':'Unclosed {{station'},422),
 ({'body':'Volunteer {{ child_name }}'},400),
])
async def test_invalid_template_content_rejected(ctx,changes,code):
 root=await setup(ctx);response=await ctx.client.post(root+'/message-templates',json=template(**changes));assert response.status_code==code,response.text

@pytest.mark.asyncio
async def test_custom_parent_message_keeps_reason_private_and_custody_unchanged(ctx,monkeypatch):
 root,child,contact=await prepare(ctx,monkeypatch,practice=True)
 async with _Session() as db:before=await db.scalar(select(func.count(JuniorMovement.id)))
 body=payload(contact,custom_message='Asalamu alaykum. Please collect {{child_name}} at {{event_name}}.',message_subject='Please collect your child',note='Staff only: needs clothing')
 response=await ctx.client.post(root+'/children/'+child['id']+'/attention',json=body);assert response.status_code==201,response.text
 assert (await ctx.client.post(root+'/children/'+child['id']+'/attention',json=body)).json()['id']==response.json()['id']
 assert child['name'] in response.json()['body'] and 'Staff only' not in response.json()['body']
 assert all(d['status']=='paused' for d in response.json()['deliveries'])
 async with _Session() as db:
  request=await db.get(JuniorAttentionRequest,response.json()['id']);assert request.template_values['message_subject']=='Please collect your child'
  assert await db.scalar(select(func.count(JuniorMovement.id)))==before

@pytest.mark.asyncio
@pytest.mark.parametrize('changes,code',[
 ({'custom_message':'Custom','channels':['whatsapp']},409),
 ({'custom_message':'Unknown {{station}}'},400),
 ({'custom_message':' '},422),
 ({'message_subject':'Invalid\nsubject'},422),
])
async def test_custom_parent_message_cannot_bypass_approved_whatsapp_or_validation(ctx,monkeypatch,changes,code):
 root,child,contact=await prepare(ctx,monkeypatch,practice=True)
 response=await ctx.client.post(root+'/children/'+child['id']+'/attention',json=payload(contact,**changes));assert response.status_code==code,response.text
 async with _Session() as db:assert await db.scalar(select(func.count(JuniorAttentionRequest.id)))==0

@pytest.mark.asyncio
async def test_custom_parent_email_delivers_reviewed_subject_without_private_reason(ctx,monkeypatch):
 root,child,contact=await prepare(ctx,monkeypatch)
 sent=[]
 async def fake_email(recipient,subject,html,**kwargs):
  sent.append((recipient,subject,html));return True
 monkeypatch.setattr(junior_outbox,'send_simple_email',fake_email)
 response=await ctx.client.post(root+'/children/'+child['id']+'/attention',json=payload(contact,channels=['email'],custom_message='Please speak with our team about {{child_name}}.',message_subject='Specific parent subject',note='PRIVATE staff reason'))
 assert response.status_code==201,response.text
 notice_id=response.json()['deliveries'][0]['id']
 await junior_outbox.deliver(notice_id,sessions=_Session)
 assert len(sent)==1 and sent[0][1]=='Specific parent subject' and child['name'] in sent[0][2] and 'PRIVATE' not in sent[0][2]
 async with _Session() as db:assert (await db.get(JuniorNotification,notice_id)).status=='accepted'
