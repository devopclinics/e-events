import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,RSVPQuestion,Guest

@pytest.mark.asyncio
async def test_adult_and_conduct_required_but_optional_consents_not_required(ctx):
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a']);e.status='active';e.rsvp_enabled=True;e.notify_email=False;e.notify_sms=False;e.notify_whatsapp=False
        age=RSVPQuestion(event_id=e.id,question='I will be 18+ on January 2',question_type='select',is_required=True,options='["Yes", "No"]');conduct=RSVPQuestion(event_id=e.id,question='I agree to respectful educational participation',question_type='select',is_required=True,options='["Yes", "No"]');photo=RSVPQuestion(event_id=e.id,question='Optional photo consent',question_type='select',options='["Yes", "No"]')
        db.add_all([age,conduct,photo]);await db.flush();age_id,conduct_id,photo_id=age.id,conduct.id,photo.id
        e.setup_preferences={'registration_acknowledgements':[{'question_id':age.id,'accepted_answer':'Yes'},{'question_id':conduct.id,'accepted_answer':'Yes'}]};await db.commit()
    root=f"/api/invite/{ctx.ids['event_a']}/rsvp";body={'first_name':'Demo','last_name':'Adult','email':'adult@example.com','answers':{age_id:'No',conduct_id:'Yes',photo_id:'No'}}
    async with _Session() as db:before=await db.scalar(select(func.count()).select_from(Guest))
    r=await ctx.client.post(root,json=body);assert r.status_code==422,r.text
    body['answers'][age_id]='anything';assert (await ctx.client.post(root,json=body)).status_code==422
    body['answers'][age_id]='Yes';body['answers'][conduct_id]='No';assert (await ctx.client.post(root,json=body)).status_code==422
    async with _Session() as db:assert await db.scalar(select(func.count()).select_from(Guest))==before
    body['answers'][conduct_id]='Yes';r=await ctx.client.post(root,json=body);assert r.status_code==201,r.text

@pytest.mark.asyncio
async def test_requirements_cannot_reference_other_events_questions(ctx):
    from app.services.registration_requirements import require_acknowledgements
    from fastapi import HTTPException
    async with _Session() as db:
        from datetime import datetime
        other=Event(org_id=ctx.ids['org_b'],name='Other event',couples_name='',event_date=datetime(2027,1,2),checkin_base_url='http://test');db.add(other);await db.flush()
        q=RSVPQuestion(event_id=other.id,question='Other event');db.add(q);await db.flush()
        e=await db.get(Event,ctx.ids['event_a']);e.setup_preferences={'registration_acknowledgements':[{'question_id':q.id,'accepted_answer':'Yes'}]};await db.commit()
        with pytest.raises(HTTPException) as error:await require_acknowledgements(e.id,{q.id:'Yes'},db)
        assert error.value.status_code==409

@pytest.mark.asyncio
async def test_public_registration_requirements_explain_age_and_conduct_without_exposing_private_setup(ctx):
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a']);e.status='active';e.setup_preferences={'learning_series':{'registration_question_ids':{'age':'age-q','conduct':'conduct-q'},'private_note':'never public'},'registration_acknowledgements':[{'question_id':'age-q','accepted_answer':'Yes'},{'question_id':'conduct-q','accepted_answer':'Yes'}]};await db.commit()
    response=await ctx.client.get(f"/api/invite/{ctx.ids['event_a']}");assert response.status_code==200,response.text
    data=response.json();rules=data['registration_requirements'];assert len(rules)==2 and '18' in rules[0]['message'] and 'educational' in rules[1]['message'];assert 'never public' not in response.text and 'setup_preferences' not in data
