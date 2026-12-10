from datetime import datetime
import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup
from app.junior_models import JuniorInventory as Item,JuniorInventoryEntry as Entry,JuniorAudit

key=lambda:str(uuid.uuid4())
async def add(ctx,root,**kw):
    body={'name':'Tablets','total':10,'request_id':key(),'unit':'devices','storage_location':'Store','minimum_stock':2,**kw}
    r=await ctx.client.post(root+'/inventory',json=body);assert r.status_code==201,r.text
    return r.json()['id'],body
async def act(ctx,root,item,version,action,quantity,**kw):
    body={'request_id':key(),'version':version,'action':action,'quantity':quantity,**kw};r=await ctx.client.post(root+'/inventory/'+item+'/actions',json=body);return r,body

@pytest.mark.asyncio
async def test_receipt_restocks_and_recipient_linked_partial_outcomes(ctx):
    root=await setup(ctx);item,body=await add(ctx,root)
    r=await ctx.client.post(root+'/inventory',json=body);assert r.status_code==201 and r.json()['id']==item
    r=await ctx.client.post(root+'/inventory',json={**body,'total':11});assert r.status_code==409
    r,issue=await act(ctx,root,item,1,'issue',6,responsible='Teacher A',classroom='Group A');assert r.status_code==200,r.text;source=r.json()['entry_id']
    r,ret=await act(ctx,root,item,2,'return',2,source_entry_id=source);assert r.status_code==200,r.text
    assert (await ctx.client.post(root+'/inventory/'+item+'/actions',json=ret)).status_code==200
    assert (await ctx.client.post(root+'/inventory/'+item+'/actions',json={**ret,'quantity':1})).status_code==409
    r,_=await act(ctx,root,item,3,'damaged',1,source_entry_id=source);assert r.status_code==200,r.text
    r,_=await act(ctx,root,item,4,'lost',1,source_entry_id=source);assert r.status_code==200,r.text
    r,_=await act(ctx,root,item,5,'receive',4,responsible='Supplier');assert r.status_code==200,r.text
    ledger=(await ctx.client.get(root+'/inventory/'+item+'/ledger')).json();stock=ledger['item'];assert (stock['total'],stock['issued'],stock['damaged'],stock['lost'],stock['available'])==(14,2,1,1,10)
    outstanding=ledger['outstanding'][0];assert outstanding['responsible']=='Teacher A' and outstanding['outstanding']==2 and outstanding['returned']==2 and outstanding['damaged']==1 and outstanding['lost']==1
    assert outstanding['actor_name'] and stock['created_by_name'] and stock['unit']=='devices'
    assert len(ledger['entries'])==6 and ledger['entries'][-1]['action']=='receive' and ledger['entries'][-1]['actor_id']==ctx.ids['user_a'].id
    r,_=await act(ctx,root,item,6,'return',3,source_entry_id=source);assert r.status_code==409
    r,_=await act(ctx,root,item,5,'issue',1,responsible='Teacher B');assert r.status_code==409
    r,_=await act(ctx,root,item,6,'issue',11,responsible='Teacher B');assert r.status_code==409

@pytest.mark.asyncio
async def test_outcomes_cannot_close_other_recipient_or_event_issue(ctx):
    root=await setup(ctx);item,_=await add(ctx,root);other,_=await add(ctx,root,name='Other')
    r,_=await act(ctx,root,item,1,'issue',2,responsible='A');source=r.json()['entry_id']
    r,_=await act(ctx,root,item,2,'issue',2,responsible='B');source_b=r.json()['entry_id']
    r,_=await act(ctx,root,other,1,'return',1,source_entry_id=source);assert r.status_code==400
    r,_=await act(ctx,root,item,3,'return',3,source_entry_id=source);assert r.status_code==409
    r,_=await act(ctx,root,item,3,'return',1,responsible='Unknown');assert r.status_code==400
    r,_=await act(ctx,root,item,3,'issue',1,responsible='A',classroom='Foreign classroom');assert r.status_code==400
    r,_=await act(ctx,root,item,3,'issue',1,recipient_event_user_id='foreign');assert r.status_code==404
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/inventory/'+item+'/ledger')).status_code==404

@pytest.mark.asyncio
async def test_legacy_balance_remains_unattributed_and_requires_explicit_selection(ctx):
    root=await setup(ctx)
    async with _Session() as db:
        item=Item(event_id=ctx.ids['event_a'],name='Legacy laptops',total=8,issued=5);db.add(item);await db.flush();identity=item.id
        db.add(Entry(item_id=identity,request_id=key(),action='issue',quantity=5,responsible='Old text',actor_id=ctx.ids['user_a'].id));await db.commit()
    ledger=(await ctx.client.get(root+'/inventory/'+identity+'/ledger')).json();assert ledger['legacy_outstanding']==5 and ledger['outstanding'][0]['issue_id']=='legacy';assert ledger['item']['created_by'] is None
    r,_=await act(ctx,root,identity,1,'return',1,responsible='Old text');assert r.status_code==400
    r,_=await act(ctx,root,identity,1,'return',2,source_entry_id='legacy');assert r.status_code==200,r.text
    r,_=await act(ctx,root,identity,2,'issue',2,responsible='New recipient');assert r.status_code==200,r.text
    ledger=(await ctx.client.get(root+'/inventory/'+identity+'/ledger')).json();assert ledger['legacy_outstanding']==3 and len(ledger['outstanding'])==2
    assert next(e for e in ledger['entries'] if e['action']=='return')['legacy_settlement'] is True

@pytest.mark.asyncio
async def test_full_inventory_history_and_reads_are_side_effect_free(ctx):
    root=await setup(ctx);item,_=await add(ctx,root)
    async with _Session() as db:
        for i in range(305):db.add(Entry(item_id=item,request_id='old-'+str(i),action='receive',quantity=1,responsible='Old stock',actor_id=ctx.ids['user_a'].id))
        await db.commit();before=await db.scalar(select(func.count()).select_from(JuniorAudit))
    r=await ctx.client.get(root+'/inventory/'+item+'/ledger');assert r.status_code==200,r.text;assert len(r.json()['entries'])==306
    assert len((await ctx.client.get(root+'/inventory/'+item+'/history')).json())==306
    page=(await ctx.client.get(root+'/inventory/'+item+'/history/page?limit=300')).json();assert len(page['items'])==300 and page['next_cursor']
    async with _Session() as db:assert await db.scalar(select(func.count()).select_from(JuniorAudit))==before

@pytest.mark.asyncio
async def test_consumables_and_metadata_edit_preserve_receipt_replay_and_balances(ctx):
    root=await setup(ctx);item,receipt=await add(ctx,root,name='Wristbands',total=100,unit='bands')
    r,_=await act(ctx,root,item,1,'issue',20,responsible='Class A');source=r.json()['entry_id']
    r,used=await act(ctx,root,item,2,'consume',15,source_entry_id=source);assert r.status_code==200,r.text
    r,_=await act(ctx,root,item,3,'return',5,source_entry_id=source);assert r.status_code==200,r.text
    ledger=(await ctx.client.get(root+'/inventory/'+item+'/ledger')).json();assert ledger['outstanding']==[]
    assert ledger['item']['consumed']==15 and ledger['item']['issued']==0 and ledger['item']['available']==85
    details={'request_id':key(),'version':4,'name':'Standard wristbands','unit':'bands','category':'Screening','storage_location':'Desk','minimum_stock':90}
    r=await ctx.client.put(root+'/inventory/'+item,json=details);assert r.status_code==200,r.text
    assert (await ctx.client.put(root+'/inventory/'+item,json=details)).status_code==200
    assert (await ctx.client.post(root+'/inventory',json=receipt)).json()['id']==item
    itemdata=(await ctx.client.get(root+'/inventory')).json()[0];assert itemdata['name']=='Standard wristbands' and itemdata['low_stock'] and itemdata['consumed']==15
    r,_=await act(ctx,root,item,5,'consume',1,source_entry_id=source);assert r.status_code==409

def test_inventory_additive_columns_support_existing_rows_and_old_writers():
    from app.db_migrate import _column_add_ddl,SCHEMA_PATCHES
    from app.junior_models import JuniorInventory,JuniorInventoryEntry
    for model,names in [(JuniorInventory,['unit','category','storage_location','minimum_stock','consumed']),(JuniorInventoryEntry,['allocation_tracked','legacy_settlement'])]:
        for name in names:
            ddl=_column_add_ddl(model.__table__.columns[name]);assert 'DEFAULT' in ddl and 'NOT NULL' in ddl
    for name in ['request_key','created_by','created_at']:assert 'NOT NULL' not in _column_add_ddl(JuniorInventory.__table__.columns[name])
    assert any('uq_junior_inventory_create' in patch for patch in SCHEMA_PATCHES)
