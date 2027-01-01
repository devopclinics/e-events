from datetime import datetime
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,ExperienceWorkflow,ExperienceStep,EngagementSyncOutbox,ExperienceEvent,Guest

async def seed(ctx):
    ctx.login(ctx.ids['user_a'])
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a']);e.experience_enabled=True;e.live_program_enabled=True;e.event_date=datetime(2027,1,2,15);e.timezone='America/Chicago';e.is_paid=True;e.plan_tier='tier300';e.guest_cap=300
        w=ExperienceWorkflow(event_id=e.id,name='Workshop',status='published',version=1);db.add(w);await db.flush()
        s=ExperienceStep(workflow_id=w.id,key='breakfast',type='custom',title='Breakfast',required=False,enabled=True,blocks_checkin=False,is_segment=True,config={'session':{'date':'2027-01-02','start_time':'08:30','end_time':'09:00','room':'Main hall'},'program':{'category':'meal'}})
        db.add(s);await db.commit();return e.id,w.id,s.id

@pytest.mark.asyncio
async def test_edit_published_item_preserves_identity_guests_and_syncs(ctx):
    eid,wid,sid=await seed(ctx);base=f'/api/events/{eid}/live-programme'
    r=await ctx.client.get(base);assert r.status_code==200,r.text;item=r.json()['items'][0];assert item['starts_at'].endswith('08:30:00-06:00')
    body={'expected_revision':item['revision'],'title':'Breakfast & welcome','starts_at':'2027-01-02T08:20:00-06:00','ends_at':'2027-01-02T09:00:00-06:00','speaker':'Host','description':'Please arrive early.'}
    r=await ctx.client.patch(base+'/'+sid,json=body);assert r.status_code==200,r.text
    edited=r.json();assert edited['id']==sid and edited['starts_at'].endswith('08:20:00-06:00') and edited['room']=='Main hall'
    assert (await ctx.client.patch(base+'/'+sid,json=body)).status_code==409
    async with _Session() as db:
        assert (await db.get(ExperienceWorkflow,wid)).status=='published'
        s=await db.get(ExperienceStep,sid);assert not s.blocks_checkin and not s.required
        g=await db.scalar(select(Guest).where(Guest.event_id==eid));assert not g.admitted
        rows=(await db.scalars(select(EngagementSyncOutbox).where(EngagementSyncOutbox.source_id==sid))).all();assert len(rows)==1 and rows[0].payload['title']=='Breakfast & welcome'
        audit=await db.scalar(select(ExperienceEvent).where(ExperienceEvent.step_id==sid));assert audit.event_type=='programme_item_updated'

@pytest.mark.asyncio
async def test_wrong_event_invalid_times_and_operational_steps_rejected(ctx):
    eid,wid,sid=await seed(ctx);base=f'/api/events/{eid}/live-programme';item=(await ctx.client.get(base)).json()['items'][0]
    body={'expected_revision':item['revision'],'title':'Breakfast','starts_at':'2027-01-02T09:00:00-06:00','ends_at':'2027-01-02T08:30:00-06:00'}
    assert (await ctx.client.patch(base+'/'+sid,json=body)).status_code==422
    body['starts_at']='2027-01-02T08:00:00';assert (await ctx.client.patch(base+'/'+sid,json=body)).status_code==422
    body['starts_at']='2027-01-02T08:00:00-06:00';body['ends_at']='2027-01-02T09:00:00-06:00'
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(base)).status_code in (403,404)
    assert (await ctx.client.patch(base+'/'+sid,json=body)).status_code in (403,404)
    ctx.login(ctx.ids['user_a'])
    async with _Session() as db:
        s=await db.get(ExperienceStep,sid);s.blocks_checkin=True;await db.commit()
    body['starts_at']='2027-01-02T08:00:00-06:00';body['ends_at']='2027-01-02T09:00:00-06:00'
    assert (await ctx.client.patch(base+'/'+sid,json=body)).status_code==409

@pytest.mark.asyncio
async def test_actual_live_editor_payload_is_accepted(ctx):
    import json,subprocess,shutil,os
    from pathlib import Path
    binary=os.getenv('FRONTEND_NODE_BINARY') or shutil.which('node')
    if not binary:pytest.skip('Node is required for the frontend/server contract test')
    eid,wid,sid=await seed(ctx);base=f'/api/events/{eid}/live-programme';item=(await ctx.client.get(base)).json()['items'][0]
    helper=Path(__file__).resolve().parents[2]/'frontend/src/lib/liveProgramme.mjs'
    edit={'revision':item['revision'],'title':'Updated breakfast','start':'2027-01-02T08:25','end':'2027-01-02T09:00','speaker':'Host','description':'Welcome'}
    code=f"import {{programmeEditPayload}} from '{helper.as_uri()}';process.stdout.write(JSON.stringify(programmeEditPayload({json.dumps(edit)},'America/Chicago')))"
    body=json.loads(subprocess.check_output([binary,'--input-type=module','-e',code],text=True))
    response=await ctx.client.patch(base+'/'+sid,json=body);assert response.status_code==200,response.text
    assert response.json()['id']==sid and response.json()['title']=='Updated breakfast'
