import hashlib,time
from fastapi import APIRouter,Request,BackgroundTasks,HTTPException
from pydantic import BaseModel,EmailStr,ConfigDict
from .. import ratelimit
from ..services import auth_recovery_email as service
router=APIRouter()
class Reset(BaseModel):
 model_config=ConfigDict(extra='forbid')
 email:EmailStr
@router.post('/password-reset')
async def reset(body:Reset,request:Request,tasks:BackgroundTasks):
 email=str(body.email).strip().lower();now=int(time.time());identity=hashlib.sha256(email.encode()).hexdigest();ip=request.headers.get('cf-connecting-ip') or (request.client.host if request.client else 'unknown');ip=hashlib.sha256(ip.encode()).hexdigest()
 for key,limit,window in [(identity,1,60),(identity,5,3600),('ip:'+ip,300,3600)]:
  if not await ratelimit._hit(f'rl:password-reset:{key}:{window}:{now//window}',limit,window,fail_closed=True):raise HTTPException(429,'A reset was recently requested. Wait a minute before trying again.')
 # Account lookup and delivery happen after the same neutral response, preventing enumeration.
 tasks.add_task(service.request,email)
 return {'accepted':True}
