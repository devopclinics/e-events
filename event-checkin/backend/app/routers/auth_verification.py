"""A signed-in Firebase identity may request mail only to its own current email."""
import asyncio,hashlib,time
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel,Field,ConfigDict
from .. import auth,ratelimit
from ..services import auth_verification_email as mail

router=APIRouter()
class VerificationRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    return_to:str=Field(default='',max_length=500)

@router.post('/verification-email')
async def verification_email(body:VerificationRequest,request:Request,credentials:HTTPAuthorizationCredentials=Depends(auth.bearer)):
    if not credentials:raise HTTPException(401,'Sign in before requesting a verification email.')
    auth._ensure_firebase()
    try:
        decoded=await asyncio.to_thread(auth.firebase_auth.verify_id_token,credentials.credentials,check_revoked=True)
        user=await asyncio.to_thread(auth.firebase_auth.get_user,decoded['uid'])
    except Exception:raise HTTPException(401,'Your sign-in has expired. Sign in again to request verification.') from None
    if user.disabled or not user.email or (decoded.get('email') or '').casefold()!=user.email.casefold():raise HTTPException(401,'Sign in again using your current email address.')
    if user.email_verified:return {'sent':False,'already_verified':True}
    # Limits are shared by all backend replicas when Redis is configured.
    now=int(time.time());identity=hashlib.sha256(user.uid.encode()).hexdigest()
    for window,limit in ((60,1),(3600,5)):
        if not await ratelimit._hit(f'rl:verification:{identity}:{window}:{now//window}',limit,window,fail_closed=True):raise HTTPException(429,'A verification email was recently requested. Wait a minute before trying again.')
    target=mail.safe_return(body.return_to)
    try:
        generated=await asyncio.to_thread(auth.firebase_auth.generate_email_verification_link,user.email)
        link=mail.verification_link(generated,target)
        sent=await mail.deliver(user.display_name,user.email,link,target.startswith('/juniors/'))
    except Exception:
        # Never log the generated credential or provider response body.
        raise HTTPException(503,'Verification email could not be sent. Please try again in a few minutes.') from None
    if not sent:raise HTTPException(503,'Verification email could not be sent. Please try again in a few minutes.')
    return {'sent':True,'already_verified':False}
