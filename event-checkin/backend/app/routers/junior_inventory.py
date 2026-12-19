from ..services.junior_rooms import staff_rooms
from datetime import datetime
import uuid
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field,field_validator
from sqlalchemy import select
from ..database import get_db
from ..auth import require_event_member
from ..models import Event,EventUser,User
from ..junior_models import JuniorInventory as Item,JuniorInventoryEntry as Entry,JuniorVolunteerProfile,JuniorAudit
from ..services import junior_inventory as service
from ..services.junior_history import page as history_page

router=APIRouter(prefix='/inventory')

async def allowed(event_id,actor,db,write=False):
    from .junior import access
    return await access(event_id,actor,db,permission='inventory',write=write)

async def get_item(db,event_id,item_id,lock=False):
    q=select(Item).where(Item.id==item_id,Item.event_id==event_id)
    item=await db.scalar(q.with_for_update() if lock else q)
    if not item:raise HTTPException(404,'Item not found in this event')
    return item

class ItemIn(BaseModel):
    request_id:str|None=Field(default=None,min_length=8,max_length=80)
    name:str=Field(min_length=1,max_length=255)
    total:int=Field(ge=1,le=1000000)
    unit:str=Field(default='items',min_length=1,max_length=40)
    category:str=Field(default='',max_length=100)
    storage_location:str=Field(default='',max_length=120)
    minimum_stock:int=Field(default=0,ge=0,le=1000000)
    notes:str|None=Field(default=None,max_length=1000)
    @field_validator('name','unit')
    @classmethod
    def nonblank(cls,v):
        if not v.strip():raise ValueError('Name and unit must not be blank')
        return v.strip()

@router.get('')
async def inventory(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    await allowed(event_id,actor,db)
    items=list((await db.scalars(select(Item).where(Item.event_id==event_id).order_by(Item.name))).all())
    entries=list((await db.scalars(select(Entry).join(Item,Item.id==Entry.item_id).where(Item.event_id==event_id))).all())
    names=await service.actor_names(db,entries,items);grouped={i.id:[] for i in items}
    for e in entries:grouped[e.item_id].append(e)
    return [service.item_out(i,grouped[i.id],names) for i in items]

@router.post('',status_code=201)
async def inventory_add(event_id:str,body:ItemIn,db=Depends(get_db),actor=Depends(require_event_member)):
    await allowed(event_id,actor,db,True)
    # Serialize receipt-key checks with creation for this event.
    await db.scalar(select(Event.id).where(Event.id==event_id).with_for_update())
    if body.request_id:
        previous=await db.scalar(select(Item).where(Item.event_id==event_id,Item.request_key==body.request_id))
        if previous:
            receipt=await db.scalar(select(Entry).where(Entry.item_id==previous.id,Entry.request_id==body.request_id))
            audit=await db.get(JuniorAudit,previous.id)
            if not audit or audit.detail.get('request')!=body.model_dump() or not receipt:raise HTTPException(409,'This receipt request ID was already used for different stock')
            return {'id':previous.id,'version':previous.version}
    item=Item(event_id=event_id,name=body.name,total=body.total,unit=body.unit,category=body.category,storage_location=body.storage_location,minimum_stock=body.minimum_stock,request_key=body.request_id,created_by=actor.id,created_at=datetime.utcnow())
    db.add(item);await db.flush()
    db.add(Entry(item_id=item.id,request_id=body.request_id or item.id,action='receive',quantity=body.total,responsible=actor.name,notes=body.notes,actor_id=actor.id))
    db.add(JuniorAudit(id=item.id,event_id=event_id,actor_id=actor.id,action='inventory_item_received',detail={'item_id':item.id,'quantity':body.total,'request':body.model_dump()}))
    await db.commit();return {'id':item.id,'version':item.version}

class ItemEditIn(BaseModel):
    request_id:str=Field(min_length=8,max_length=80)
    version:int
    name:str=Field(min_length=1,max_length=255)
    unit:str=Field(default='items',min_length=1,max_length=40)
    category:str=Field(default='',max_length=100)
    storage_location:str=Field(default='',max_length=120)
    minimum_stock:int=Field(default=0,ge=0,le=1000000)
    @field_validator('name','unit')
    @classmethod
    def nonblank(cls,v):
        if not v.strip():raise ValueError('Name and unit must not be blank')
        return v.strip()

@router.put('/{item_id}')
async def inventory_edit(event_id:str,item_id:str,body:ItemEditIn,db=Depends(get_db),actor=Depends(require_event_member)):
    await allowed(event_id,actor,db,True);item=await get_item(db,event_id,item_id,True)
    identity=str(uuid.uuid5(uuid.NAMESPACE_URL,'inventory-edit:'+event_id+':'+item_id+':'+body.request_id))
    previous=await db.get(JuniorAudit,identity);payload=body.model_dump(exclude={'version'})
    if previous:
        if previous.detail['request']!=payload:raise HTTPException(409,'This request ID belongs to different item details')
        return {'id':item.id,'version':item.version}
    if item.version!=body.version:raise HTTPException(409,'This record changed. Refresh before continuing.')
    for field in ('name','unit','category','storage_location','minimum_stock'):setattr(item,field,getattr(body,field))
    item.version+=1;db.add(JuniorAudit(id=identity,event_id=event_id,actor_id=actor.id,action='inventory_item_updated',detail={'item_id':item.id,'request':payload}))
    await db.commit();return {'id':item.id,'version':item.version}

class ActionIn(BaseModel):
    request_id:str=Field(min_length=8,max_length=80)
    version:int
    action:Literal['receive','issue','return','damaged','lost','consume']
    quantity:int=Field(ge=1,le=1000000)
    responsible:str=Field(default='',max_length=255)
    notes:str|None=Field(default=None,max_length=1000)
    source_entry_id:str|None=Field(default=None,max_length=36)
    classroom:str|None=Field(default=None,max_length=100)
    recipient_event_user_id:str|None=Field(default=None,max_length=36)

@router.post('/{item_id}/actions')
async def inventory_action(event_id:str,item_id:str,body:ActionIn,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,_,_=await allowed(event_id,actor,db,True);item=await get_item(db,event_id,item_id,True)
    previous=await db.scalar(select(Entry).where(Entry.item_id==item_id,Entry.request_id==body.request_id))
    if previous:
        # Compare submitted intent as well as the server-resolved recipient below.
        audit=await db.scalar(select(JuniorAudit).where(JuniorAudit.event_id==event_id,JuniorAudit.action=='inventory_action',JuniorAudit.id==previous.id))
        if audit and audit.detail.get('request')!=body.model_dump(exclude={'version'}):raise HTTPException(409,'This request ID belongs to a different inventory operation')
        if not audit and any(getattr(previous,k)!=getattr(body,k) for k in ('action','quantity','responsible','notes')):raise HTTPException(409,'This request ID belongs to a different inventory operation')
        return {'ok':True,'entry_id':previous.id,'version':item.version}
    if item.version!=body.version:raise HTTPException(409,'This record changed. Refresh before continuing.')
    entries=await service.entries_for(db,item.id);allocations,legacy=service.allocations(item,entries)
    responsible=body.responsible.strip();room=body.classroom or None;recipient=body.recipient_event_user_id;source=None;legacy_settlement=False
    if room and room not in staff_rooms(event,cfg):raise HTTPException(400,'Choose a configured classroom or support room')
    if body.action in ('receive','issue') and body.source_entry_id:raise HTTPException(400,'Only an issue outcome can reference an issue')
    if body.action=='receive':
        item.total+=body.quantity;responsible=responsible or actor.name
    elif body.action=='issue':
        if recipient:
            pair=(await db.execute(select(EventUser,User).join(User,User.id==EventUser.user_id).where(EventUser.id==recipient,EventUser.event_id==event_id))).first()
            if not pair or not pair[1].is_active:raise HTTPException(404,'Recipient is not an active team member in this event')
            eu,user=pair;p=await db.get(JuniorVolunteerProfile,eu.id);responsible=p.name if p else user.name
        if not responsible:raise HTTPException(400,'Record the person receiving these items')
        if body.quantity>item.total-item.issued-item.damaged-item.lost-item.consumed:raise HTTPException(409,'Not enough available items')
        item.issued+=body.quantity
    else:
        chosen=next((r for r in allocations if r['issue_id']==body.source_entry_id),None)
        if body.source_entry_id=='legacy':
            if body.quantity>legacy:raise HTTPException(409,'Quantity exceeds the legacy issued balance')
            legacy_settlement=True;responsible='Legacy issued stock — recipient not recorded';room=None;recipient=None
        else:
            if not body.source_entry_id:
                # Compatible older clients may close one unambiguous issue to the same recipient.
                matches=[r for r in allocations if r['outstanding']>0 and r['responsible']==responsible]
                if len(matches)==1:chosen=matches[0]
            if not chosen:raise HTTPException(400,'Select the original issue (or the legacy issued balance) before recording its outcome')
            if body.quantity>chosen['outstanding']:raise HTTPException(409,'Quantity exceeds the outstanding amount on this issue')
            source=chosen['issue_id'];responsible=chosen['responsible'];room=chosen['classroom'];recipient=chosen['recipient_event_user_id']
        if body.quantity>item.issued:raise HTTPException(409,'Quantity exceeds issued stock')
        item.issued-=body.quantity
        if body.action!='return':
            counter='consumed' if body.action=='consume' else body.action
            setattr(item,counter,getattr(item,counter)+body.quantity)
    item.version+=1
    entry=Entry(item_id=item.id,request_id=body.request_id,action=body.action,quantity=body.quantity,responsible=responsible,notes=body.notes,actor_id=actor.id,source_entry_id=source,allocation_tracked=body.action=='issue',legacy_settlement=legacy_settlement,classroom=room,recipient_event_user_id=recipient)
    db.add(entry);await db.flush()
    db.add(JuniorAudit(id=entry.id,event_id=event_id,actor_id=actor.id,action='inventory_action',detail={'request':body.model_dump(exclude={'version'}),'item_id':item.id}))
    await db.commit();return {'ok':True,'entry_id':entry.id,'version':item.version}

@router.get('/{item_id}/ledger')
async def inventory_ledger(event_id:str,item_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    await allowed(event_id,actor,db);item=await get_item(db,event_id,item_id)
    return await service.ledger(db,item)

@router.get('/{item_id}/history')
async def inventory_history(event_id:str,item_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    await allowed(event_id,actor,db);await get_item(db,event_id,item_id)
    entries=await service.entries_for(db,item_id);names=await service.actor_names(db,entries)
    return [service.entry_out(e,names) for e in reversed(entries)]

@router.get('/{item_id}/history/page')
async def inventory_history_page(event_id:str,item_id:str,before_id:str|None=None,limit:int=Query(100,ge=1,le=300),db=Depends(get_db),actor=Depends(require_event_member)):
    await allowed(event_id,actor,db);await get_item(db,event_id,item_id)
    rows,cursor=await history_page(db,Entry,[Entry.item_id==item_id],Entry.created_at,before_id=before_id,limit=limit)
    names=await service.actor_names(db,rows)
    return {'items':[service.entry_out(e,names) for e in rows],'next_cursor':cursor}
