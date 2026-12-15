import csv,io,uuid
import pytest
from fastapi import HTTPException
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup,child,drop
from app.models import Guest,Event
from app.junior_models import JuniorChild,JuniorContact,JuniorMovement,JuniorNotification,JuniorParticipantSource
from app.services import junior_participant_source as source

URL='https://docs.google.com/spreadsheets/d/test123/edit?gid=12'
def content(*rows):
    out=io.StringIO();w=csv.writer(out);w.writerow(['Participant ID','First Name','Last Name','Age Group','Phone','Emergency Contact Name','Emergency Contact Phone','Allergy Information']);w.writerows(rows);return out.getvalue()
def row(ref='A1',first='Amina',last='Yusuf',phone='+12025550146',allergy=''):
    return [ref,first,last,'5–6',phone,'Maryam Yusuf','+12025550146',allergy]
async def counts():
    async with _Session() as db:return tuple([await db.scalar(select(func.count(m.id))) for m in [JuniorChild,Guest,JuniorMovement,JuniorNotification]])
async def existing(ctx,root,ref='A1'):
    c=await child(ctx,root)
    async with _Session() as db:
        v=await db.get(JuniorChild,c['id']);v.reference=ref;await db.commit()
    return c
async def upload(ctx,root,raw):
    r=await ctx.client.post(root+'/participant-source/upload',json={'content':raw});assert r.status_code==200,r.text;return r.json()['preview']
async def apply(ctx,root,p,decisions,request=None):
    return await ctx.client.post(root+'/participant-source/apply',json={'fingerprint':p['fingerprint'],'decisions':decisions,'reviewed':True,'request_id':request or str(uuid.uuid4())})

def test_parser_rejects_duplicate_empty_and_wrong_source():
    for raw in [content(),content(row(),row()),'name\nPerson']:
        with pytest.raises(HTTPException):source.parse_csv(raw)
    with pytest.raises(HTTPException):source.canonical_url('https://evil.test/spreadsheets/d/test')
    assert source.canonical_url('https://docs.google.com/spreadsheets/d/test/edit#gid=42').endswith('gid=42')
    parsed=source.parse_csv(content(row(allergy='<p>Peanuts</p>')))[0]
    assert source.allergy(parsed)==(True,'Peanuts')

@pytest.mark.asyncio
async def test_connect_and_poll_only_preview(ctx,monkeypatch):
    root=await setup(ctx);await existing(ctx,root);before=await counts()
    rows=source.parse_csv(content(row(first='Rayna',last='Mustapha')))
    async def fetch(url):return rows
    monkeypatch.setattr(source,'fetch',fetch);monkeypatch.setattr(source,'AsyncSessionLocal',_Session)
    r=await ctx.client.post(root+'/participant-source/connection',json={'url':URL,'confirmed_replacements':['A1']})
    assert r.status_code==200,r.text
    assert r.json()['preview']['items'][0]['default_action']=='replace'
    await source.refresh(ctx.ids['event_a'],URL)
    assert await counts()==before
    r=await ctx.client.get(root+'/participant-source');assert r.json()['review_only'] is True
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/participant-source')).status_code==404

@pytest.mark.asyncio
async def test_update_preserves_screening_contacts_and_notices(ctx):
    root=await setup(ctx);c=await existing(ctx,root)
    async with _Session() as db:
        v=await db.get(JuniorChild,c['id']);v.allergy=True;v.allergy_notes='Staff verified';v.accommodation=True;v.screening_wristband_assigned=True;v.allergy_cleared=True;v.accommodation_cleared=True;await db.commit()
        contact=(await db.scalars(select(JuniorContact).where(JuniorContact.child_id==c['id']))).first();contact_id=contact.id
    before=await counts();p=await upload(ctx,root,content(row(first='Aminah',phone='+12025550199')))
    assert p['counts']['updated']==1
    r=await apply(ctx,root,p,{'A1':{'action':'update'}});assert r.status_code==200,r.text
    after=await counts();assert after[0:2]==before[0:2] and after[3]==before[3]
    async with _Session() as db:
        v=await db.get(JuniorChild,c['id']);g=await db.get(Guest,c['id']);contact=await db.get(JuniorContact,contact_id)
        assert v.allergy and v.accommodation and v.allergy_cleared and v.accommodation_cleared and v.screening_wristband_assigned
        assert v.allergy_notes=='Staff verified' and contact.pickup_authorized and contact.phone=='+12025550146'
        assert g.phone=='+12025550199' and g.first_name=='Aminah'

@pytest.mark.asyncio
async def test_replacement_fresh_identity_retains_old_history_and_idempotence(ctx):
    root=await setup(ctx);c=await existing(ctx,root)
    async with _Session() as db:
        v=await db.get(JuniorChild,c['id']);v.allergy=True;v.allergy_cleared=True;v.screening_wristband_assigned=True;await db.commit()
    p=await upload(ctx,root,content(row(first='Rayna',last='Mustapha',allergy='Peanuts')))
    assert p['counts']['identity_review']==1
    request=str(uuid.uuid4());choices={'A1':{'action':'replace','classroom':'Group A'}}
    r=await apply(ctx,root,p,choices,request);assert r.status_code==200,r.text
    assert (await apply(ctx,root,p,choices,request)).json()==r.json()
    async with _Session() as db:
        old=await db.get(JuniorChild,c['id']);new=await db.scalar(select(JuniorChild).where(JuniorChild.reference=='A1'))
        assert old.retired_at and old.retired_reference=='A1' and old.allergy_cleared
        assert new.id!=old.id and new.allergy is None and not new.screening_wristband_assigned and not new.allergy_cleared
        assert new.registration_profile['allergy']['value'] is True
        assert await db.scalar(select(func.count(JuniorMovement.id)).where(JuniorMovement.child_id==old.id))==2
        contacts=list((await db.scalars(select(JuniorContact).where(JuniorContact.child_id==new.id))).all())
        assert contacts and all(not x.pickup_authorized and not x.notify for x in contacts)
    assert len((await ctx.client.get(root+'/children')).json())==1
    assert (await ctx.client.get(root+'/children/'+c['id'])).status_code==409
    history=await ctx.client.get(root+'/participant-source/history/'+c['id']);assert history.status_code==200 and history.json()['read_only']
    assert (await counts())[3]==0

@pytest.mark.asyncio
async def test_missing_requires_explicit_choice_and_never_retires_in_custody(ctx):
    root=await setup(ctx);c=await existing(ctx,root)
    p=await upload(ctx,root,content(row(ref='B2',first='New')))
    missing='missing:'+c['id'];assert p['counts']['missing']==1
    assert (await apply(ctx,root,p,{'B2':{'action':'add'}})).status_code==400
    assert (await counts())[0]==1  # failed batch rolled back the earlier add
    await drop(ctx,root,c)
    p=(await ctx.client.get(root+'/participant-source')).json()['preview']
    r=await apply(ctx,root,p,{'B2':{'action':'keep'},missing:{'action':'retire'}})
    assert r.status_code==409
    async with _Session() as db:assert not (await db.get(JuniorChild,c['id'])).retired_at

@pytest.mark.asyncio
async def test_stale_preview_and_changed_sheet_do_not_apply(ctx,monkeypatch):
    root=await setup(ctx);c=await existing(ctx,root)
    p=await upload(ctx,root,content(row(first='Aminah')))
    async with _Session() as db:v=await db.get(JuniorChild,c['id']);v.version+=1;await db.commit()
    assert (await apply(ctx,root,p,{'A1':{'action':'update'}})).status_code==409
    async def fetch(url):return source.parse_csv(content(row(first='Aminah')))
    monkeypatch.setattr(source,'fetch',fetch)
    r=await ctx.client.post(root+'/participant-source/connection',json={'url':URL});p=r.json()['preview']
    async def changed(url):return source.parse_csv(content(row(first='Aminah',phone='+12025550188')))
    monkeypatch.setattr(source,'fetch',changed)
    assert (await apply(ctx,root,p,{'A1':{'action':'update'}})).status_code==409
    async with _Session() as db:assert (await db.get(Guest,c['id'])).first_name=='Amina'

@pytest.mark.asyncio
async def test_baseline_primary_phone_and_medical_review(ctx,monkeypatch):
    root=await setup(ctx);await existing(ctx,root)
    old=source.parse_csv(content(row(phone='+12025550188')));new=source.parse_csv(content(row(phone='+12025550188',allergy='Peanuts')))
    async def fetch(url):return old if 'gid=1'==url.split('?')[-1] else new
    monkeypatch.setattr(source,'fetch',fetch)
    r=await ctx.client.post(root+'/participant-source/connection',json={'url':URL,'previous_url':URL.replace('gid=12','gid=1')})
    assert r.status_code==200,r.text
    p=r.json()['preview'];assert p['counts']['updated']==0 and p['counts']['details_review']==1
    assert p['items'][0]['changes']==[] and p['counts']['medical_review']==1

@pytest.mark.asyncio
async def test_age_change_needs_classroom_confirmation_and_disconnect(ctx):
    root=await setup(ctx);await existing(ctx,root);r=row();r[3]='7–8'
    p=await upload(ctx,root,content(r))
    assert (await apply(ctx,root,p,{'A1':{'action':'update','classroom':'Group B'}})).status_code==400
    r=await apply(ctx,root,p,{'A1':{'action':'update','classroom':'Group B','classroom_confirmed':True}});assert r.status_code==200,r.text
    r=await ctx.client.delete(root+'/participant-source/connection');assert r.status_code==200 and not r.json()['enabled']

@pytest.mark.asyncio
async def test_permission_admin_only_and_failed_check_keeps_snapshot(ctx,monkeypatch):
    from test_junior_permissions import invite
    root=await setup(ctx);await existing(ctx,root)
    async def fetch(url):return source.parse_csv(content(row()))
    monkeypatch.setattr(source,'fetch',fetch);monkeypatch.setattr(source,'AsyncSessionLocal',_Session)
    await ctx.client.post(root+'/participant-source/connection',json={'url':URL})
    async def failed(url):raise HTTPException(503,'Source temporarily unavailable')
    monkeypatch.setattr(source,'fetch',failed);before=await counts();await source.refresh(ctx.ids['event_a'],URL)
    r=await ctx.client.get(root+'/participant-source');assert r.json()['last_error'] and r.json()['preview']['source_count']==1
    assert await counts()==before
    user,_=await invite(ctx,root,permissions=['children','volunteers']);ctx.login(user)
    assert (await ctx.client.get(root+'/participant-source')).status_code==403
    assert (await ctx.client.post(root+'/participant-source/upload',json={'content':content(row())})).status_code==403

@pytest.mark.asyncio
async def test_retirement_excluded_from_programme_and_kept_in_reports(ctx):
    root=await setup(ctx);c=await existing(ctx,root);p=await upload(ctx,root,content(row(ref='B2',first='New')))
    r=await apply(ctx,root,p,{'B2':{'action':'add'},'missing:'+c['id']:{'action':'retire'}});assert r.status_code==200,r.text
    programme=await ctx.client.get(root+'/programme');assert programme.status_code==200
    reports=await ctx.client.get(root+'/reports');assert reports.status_code==200,reports.text
    assert 'Historical' in reports.text and 'Amina Yusuf' in reports.text
