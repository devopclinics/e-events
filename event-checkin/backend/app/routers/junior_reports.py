from datetime import date
from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy import text
from .. import database
from ..database import get_db
from ..auth import require_event_member
from ..services.junior_permissions import can
from ..services import junior_reports
router=APIRouter(prefix='/reports')

async def permitted(event_id,actor,db):
    from .junior import access
    result=await access(event_id,actor,db,write=False,enabled=False)
    if not can(result[2],'reports'):raise HTTPException(403,'View reports permission is required')
    return result

@router.get('')
async def report(event_id:str,on:date|None=None,db=Depends(get_db),actor=Depends(require_event_member)):
    await permitted(event_id,actor,db)
    async with database.AsyncSessionLocal() as reader:
        if reader.bind.dialect.name=='postgresql':
            await reader.connection(execution_options={'isolation_level':'REPEATABLE READ'})
            await reader.execute(text('SET TRANSACTION READ ONLY'))
        event,cfg,role,_=await permitted(event_id,actor,reader)
        return await junior_reports.build(event,cfg,role,reader,on)

@router.get('/export')
async def export_report(event_id:str,on:date|None=None,db=Depends(get_db),actor=Depends(require_event_member)):
    _,_,role,_=await permitted(event_id,actor,db)
    if not can(role,'export_reports'):raise HTTPException(403,'Download and share reports permission is required')
    return await report(event_id,on,db,actor)
