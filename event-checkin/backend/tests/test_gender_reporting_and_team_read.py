import csv,io
import pytest
from sqlalchemy import select
from conftest import _Session
from app.models import Event,Guest,User,Membership,EventUser
from app.routers.guests import _process_csv
from app.services.guest_demographics import normalize_gender

@pytest.mark.parametrize('value,expected',[(' Male ','Male'),('Female ','Female'),('M','Male'),('F','Female'),('',None),('Unknown',None)])
def test_gender_normalization(value,expected):assert normalize_gender(value)==expected

@pytest.mark.asyncio
async def test_sheet_gender_backfills_and_exports_csv_and_xlsx(ctx):
    import openpyxl
    event=ctx.ids['event_a']
    async with _Session() as db:
        db.add(Guest(event_id=event,first_name='Existing',last_name='Woman',phone='+18327941707'))
        await db.commit()
        result=await _process_csv('first_name,last_name,phone,gender\nExisting,Woman,+18327941707,Female \nNew,Man,+18325550000,Male\n',event,db)
        assert result['added']==1
        repeat=await _process_csv('first_name,last_name,phone,gender\nExisting,Woman,+18327941707,Female\nNew,Man,+18325550000,Male\n',event,db)
        assert repeat['added']==0
        g=await db.scalar(select(Guest).where(Guest.event_id==event,Guest.first_name=='Existing'));g.rsvp_status='confirmed';await db.commit()
    ctx.login(ctx.ids['superadmin'])
    response=await ctx.client.get(f'/api/events/{event}/guests/export?fmt=csv&sections=guests')
    assert response.status_code==200,response.text
    rows=list(csv.DictReader(io.StringIO(response.text)))
    values={r['First name']:r['Gender'] for r in rows}
    assert values['Existing']=='Female' and values['New']=='Male' and values['G']=='Not provided'
    response=await ctx.client.get(f'/api/events/{event}/guests/export?fmt=xlsx&sections=guests')
    assert response.status_code==200
    wb=openpyxl.load_workbook(io.BytesIO(response.content));values=list(wb.worksheets[0].values)
    assert 'Gender' in values[0] and 'Female' in values[1:][0]+values[1:][1]+values[1:][2]
    result=await ctx.client.get(f'/api/events/{event}/dashboard/demographics')
    assert result.status_code==200,result.text
    assert result.json()['confirmed']=={'male':0,'female':1,'other':0,'not_provided':0,'total':1}
    assert result.json()['all']=={'male':1,'female':1,'other':0,'not_provided':1,'total':3}

async def limited(ctx,policy):
    async with _Session() as db:
        u=User(name='Test staff',email='newstaff@example.test',role='official');db.add(u);await db.flush()
        db.add(Membership(org_id=ctx.ids['org_a'],user_id=u.id,role='staff'))
        db.add(EventUser(event_id=ctx.ids['event_a'],user_id=u.id,event_role='staff',access_level='edit',feature_permissions=policy,can_view_dashboard=False))
        await db.commit()
    ctx.login(u);return u

@pytest.mark.asyncio
async def test_explicit_staff_team_access_does_not_grant_admin_writes(ctx):
    u=await limited(ctx,{'team':'manage','overview':'manage'})
    e=ctx.ids['event_a']
    read=await ctx.client.get(f'/api/events/{e}/members')
    assert read.status_code==200,read.text
    assert any(r['user']['id']==u.id for r in read.json())
    response=await ctx.client.patch(f'/api/events/{e}/members/{u.id}/permissions',json={'event_role':'manager'})
    assert response.status_code==403,response.text
    # Actual administrative endpoint remains closed even with Team manage.
    response=await ctx.client.post(f'/api/events/{e}/members',json={'user_id':u.id})
    assert response.status_code==403,response.text
    overview=await ctx.client.get(f'/api/events/{e}/dashboard/demographics')
    assert overview.status_code==200,overview.text
    foreign=await ctx.client.get('/api/events/not-my-event/members')
    assert foreign.status_code==404

@pytest.mark.asyncio
async def test_staff_without_team_or_results_grants_stays_denied(ctx):
    await limited(ctx,{'guests':'manage'})
    e=ctx.ids['event_a']
    assert (await ctx.client.get(f'/api/events/{e}/members')).status_code==403
    assert (await ctx.client.get(f'/api/events/{e}/dashboard/demographics')).status_code==403

@pytest.mark.asyncio
async def test_explicit_registration_gender_answer_is_used_in_export_and_report(ctx):
    from app.models import RSVPQuestion,RSVPAnswer
    event=ctx.ids['event_a']
    async with _Session() as db:
        g=await db.scalar(select(Guest).where(Guest.event_id==event));g.gender='Male';g.rsvp_status='confirmed'
        q=RSVPQuestion(event_id=event,question='Gender',question_type='select');db.add(q);await db.flush()
        db.add(RSVPAnswer(guest_id=g.id,question_id=q.id,answer='Female'));await db.commit()
    ctx.login(ctx.ids['superadmin'])
    response=await ctx.client.get(f'/api/events/{event}/guests/export?fmt=csv&sections=guests')
    assert response.status_code==200
    # A custom Gender question may share its header with the canonical column.
    rows=list(csv.reader(io.StringIO(response.text)))
    assert rows[1][rows[0].index('Gender')]=='Female'
    data=(await ctx.client.get(f'/api/events/{event}/dashboard/demographics')).json()
    assert data['confirmed']['female']==1 and data['confirmed']['male']==0
