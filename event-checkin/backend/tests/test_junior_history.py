from datetime import datetime
import pytest
from sqlalchemy import select
from conftest import _Session
from app.junior_models import JuniorMovement,JuniorNotification,JuniorInventory,JuniorInventoryEntry
from test_junior_programme import setup,child
from test_junior_permissions import invite

async def pages(ctx,path):
    rows=[];cursor=None
    while True:
        response=await ctx.client.get(path,params={'limit':37,**({'before_id':cursor} if cursor else {})})
        assert response.status_code==200,response.text
        data=response.json();rows+=data['items'];cursor=data['next_cursor']
        if not cursor:return rows

@pytest.mark.asyncio
async def test_child_history_equal_timestamps_complete_and_cursor_scoped(ctx):
    root=await setup(ctx);c=await child(ctx,root);other=await child(ctx,root,name='Another child')
    async with _Session() as db:
        for i in range(205):db.add(JuniorMovement(id=f'page-{i:04}',event_id=ctx.ids['event_a'],child_id=c['id'],request_id=f'page-{i}',action='clear_allergy',from_location='support_desk',to_location='support_desk',actor_id=ctx.ids['user_a'].id,occurred_at=datetime(2020,1,1),notes='PRIVATE CLINICAL DETAIL'))
        await db.commit();expected=set((await db.scalars(select(JuniorMovement.id).where(JuniorMovement.child_id==c['id']))).all())
    detail=(await ctx.client.get(root+'/children/'+c['id'])).json()
    assert len(detail['history'])==100 and detail['history_next_cursor']
    rows=await pages(ctx,root+'/children/'+c['id']+'/history')
    assert len(rows)==len(expected) and {r['id'] for r in rows}==expected
    assert 'PRIVATE CLINICAL DETAIL' not in str(rows)
    assert (await ctx.client.get(root+'/children/'+other['id']+'/history',params={'before_id':rows[0]['id']})).status_code==404
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/children/'+c['id']+'/history')).status_code==404

@pytest.mark.asyncio
async def test_notifications_inventory_older_pages_and_permissions(ctx):
    root=await setup(ctx);c=await child(ctx,root)
    async with _Session() as db:
        movement=await db.scalar(select(JuniorMovement).where(JuniorMovement.child_id==c['id']))
        stock=JuniorInventory(event_id=ctx.ids['event_a'],name='Audit stock',total=500);other=JuniorInventory(event_id=ctx.ids['event_a'],name='Other stock',total=1)
        db.add_all([stock,other]);await db.flush();stock_id=stock.id;other_id=other.id
        for i in range(305):db.add(JuniorNotification(id=f'notice-{i:04}',event_id=ctx.ids['event_a'],movement_id=movement.id,channel='email',recipient='audit@example.com',body='Audit notice',status='paused',created_at=datetime(2020,1,1)))
        for i in range(205):db.add(JuniorInventoryEntry(id=f'stock-{i:04}',item_id=stock_id,request_id=f'stock-{i}',action='issue',quantity=1,responsible='Audit staff',actor_id=ctx.ids['user_a'].id,created_at=datetime(2020,1,1)))
        await db.commit()
    for path in ['/notifications/history','/inventory/'+stock_id+'/history/page']:
        rows=await pages(ctx,root+path)
        assert len(rows)==len({r['id'] for r in rows})
        if path.startswith('/inventory'):assert len(rows)==205
        else:assert {f'notice-{i:04}' for i in range(305)}.issubset({r['id'] for r in rows})
        assert (await ctx.client.get(root+path,params={'limit':301})).status_code==422
    assert (await ctx.client.get(root+'/inventory/'+other_id+'/history/page',params={'before_id':'stock-0001'})).status_code==404
    user,_=await invite(ctx,root,permissions=['checkin']);ctx.login(user)
    assert (await ctx.client.get(root+'/notifications/history')).status_code==403
    assert (await ctx.client.get(root+'/inventory/'+stock_id+'/history/page')).status_code==403
    assert (await ctx.client.get(root+'/children/'+c['id']+'/history')).status_code==200

@pytest.mark.asyncio
async def test_inventory_retry_identical_succeeds_changed_payload_conflicts(ctx):
    root=await setup(ctx);item=(await ctx.client.post(root+'/inventory',json={'name':'Stock','total':2})).json()['id'];url=root+'/inventory/'+item+'/actions'
    body={'request_id':'same-request-key','version':1,'action':'issue','quantity':1,'responsible':'Audit volunteer','notes':None}
    assert (await ctx.client.post(url,json=body)).status_code==200
    assert (await ctx.client.post(url,json=body)).status_code==200
    for change in [{'action':'return'},{'quantity':2},{'responsible':'Other volunteer'},{'notes':'Different notes'}]:assert (await ctx.client.post(url,json={**body,**change})).status_code==409
    stock=(await ctx.client.get(root+'/inventory')).json()[0]
    assert stock['issued']==1 and stock['version']==2
    assert len((await ctx.client.get(root+'/inventory/'+item+'/history')).json())==2

@pytest.mark.asyncio
async def test_child_details_handle_roster_import_and_malformed_history_without_exposing_notes(ctx):
    import json
    root=await setup(ctx);c=await child(ctx,root)
    notes=[('import',json.dumps({'source':'Full JP participant list','participant_id':'TEST-001','allergy_source':'PRIVATE SOURCE DETAIL'})),('edit',json.dumps({'before':{'name':'Old name','private':'PRIVATE EXTRA'},'after':{'name':'New name'},'reason':'Correct spelling'})),('malformed','{not valid JSON'),('array','[]')]
    async with _Session() as db:
        for key,value in notes:db.add(JuniorMovement(id='history-shape-'+key,event_id=ctx.ids['event_a'],child_id=c['id'],request_id='history-shape-'+key,action='correction',from_location='not_arrived',to_location='not_arrived',actor_id=ctx.ids['user_a'].id,notes=value))
        await db.commit()
    response=await ctx.client.get(root+'/children/'+c['id']);assert response.status_code==200,response.text
    entries={m['id']:m for m in response.json()['history']}
    assert entries['history-shape-import']['correction'] is None and entries['history-shape-import']['record_source']=='roster_import'
    assert entries['history-shape-edit']['correction']=={'before':{'name':'Old name'},'after':{'name':'New name'},'reason':'Correct spelling'}
    assert entries['history-shape-malformed']['correction'] is None and entries['history-shape-array']['correction'] is None
    assert 'PRIVATE' not in str(response.json())
    history=await ctx.client.get(root+'/children/'+c['id']+'/history');assert history.status_code==200
    async with _Session() as db:
        stored=await db.get(JuniorMovement,'history-shape-import');assert 'PRIVATE SOURCE DETAIL' in stored.notes
