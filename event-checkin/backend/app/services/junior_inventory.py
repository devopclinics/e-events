"""Stock custody ledger. Historical aggregate issues remain explicitly unattributed."""
from collections import defaultdict
from datetime import timezone
from fastapi import HTTPException
from sqlalchemy import select
from ..models import User
from ..junior_models import JuniorInventoryEntry as Entry


def iso(value):return value.replace(tzinfo=timezone.utc).isoformat() if value else None

def allocations(item,entries):
    settled=defaultdict(lambda:defaultdict(int))
    for e in entries:
        if e.source_entry_id and e.action in ('return','damaged','lost','consume'):settled[e.source_entry_id][e.action]+=e.quantity
    rows=[]
    for e in entries:
        if e.action!='issue' or not e.allocation_tracked:continue
        totals=settled[e.id];out=e.quantity-sum(totals.values())
        rows.append({'issue_id':e.id,'responsible':e.responsible,'quantity':e.quantity,'outstanding':out,'returned':totals['return'],'damaged':totals['damaged'],'lost':totals['lost'],'consumed':totals['consume'],'created_at':iso(e.created_at),'actor_id':e.actor_id,'classroom':e.classroom,'recipient_event_user_id':e.recipient_event_user_id})
    legacy=item.issued-sum(r['outstanding'] for r in rows)
    if legacy<0:raise HTTPException(409,'Inventory allocations do not match the stock balance. Ask an administrator to reconcile the recorded history.')
    return rows,legacy


async def entries_for(db,item_id):
    return list((await db.scalars(select(Entry).where(Entry.item_id==item_id).order_by(Entry.created_at,Entry.id))).all())


async def actor_names(db,entries,items=()):
    ids={e.actor_id for e in entries}|{i.created_by for i in items if i.created_by}
    return {u.id:u.name for u in (await db.scalars(select(User).where(User.id.in_(ids)))).all()} if ids else {}


def item_out(item,entries,names):
    rows,legacy=allocations(item,entries)
    return {**{k:getattr(item,k) for k in ('id','name','total','issued','damaged','lost','consumed','version','unit','category','storage_location','minimum_stock','created_by','created_at')},'created_at':iso(item.created_at),'available':item.total-item.issued-item.damaged-item.lost-item.consumed,'created_by_name':names.get(item.created_by,'Historical record — recorder not stored') if item.created_by else 'Historical record — recorder not stored','legacy_outstanding':legacy,'outstanding_issue_count':sum(r['outstanding']>0 for r in rows),'low_stock':item.total-item.issued-item.damaged-item.lost-item.consumed<=item.minimum_stock}


def entry_out(e,names):
    return {**{k:getattr(e,k) for k in ('id','request_id','action','quantity','responsible','notes','actor_id','created_at','source_entry_id','allocation_tracked','legacy_settlement','classroom','recipient_event_user_id')},'actor_name':names.get(e.actor_id,'Former staff'),'created_at':iso(e.created_at)}


async def ledger(db,item):
    entries=await entries_for(db,item.id);names=await actor_names(db,entries,[item]);rows,legacy=allocations(item,entries)
    for r in rows:r['actor_name']=names.get(r['actor_id'],'Former staff')
    if legacy:rows.append({'issue_id':'legacy','responsible':'Legacy issued stock — recipient not recorded','quantity':legacy,'outstanding':legacy,'returned':None,'damaged':None,'lost':None,'consumed':None,'created_at':None,'actor_id':None,'actor_name':'Not recorded','classroom':None,'recipient_event_user_id':None})
    return {'item':item_out(item,entries,names),'entries':[entry_out(e,names) for e in reversed(entries)],'outstanding':[r for r in rows if r['outstanding']>0],'legacy_outstanding':legacy}
