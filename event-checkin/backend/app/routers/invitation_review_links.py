"""Revocable, PIN-protected delegation of invitation review only."""
import secrets,hashlib,base64,re
from datetime import datetime,timedelta
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import APIRouter,Depends,HTTPException,Request,Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel,Field,ConfigDict
from sqlalchemy import select,delete
from ..database import get_db
from ..auth import require_event_member
from ..config import settings
from ..ratelimit import rate_limit
from ..models import InvitationReviewLink as Link,InvitationReviewSession as Session,InvitationReviewAudit as Audit,InvitationRequest as Application,User
from . import invitation_requests as requests
from .guest_sheets import pin_hash,digest
router=APIRouter()
COOKIE='festio_invitation_review'
PATH='/api/invitation-requests/review/'
class Settings(BaseModel):
    enabled:bool=True
    reset_pin:bool=False
class Unlock(BaseModel):
    model_config=ConfigDict(extra='forbid')
    pin:str=Field(pattern=r'^\d{6}$')
    reviewer_name:str=Field(min_length=2,max_length=100)

def public(row):return {'enabled':row.enabled,'url':PATH+row.token,'expires_at':row.expires_at,'expired':row.expires_at<=datetime.utcnow()}
def headers():return {'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex, nofollow','X-Content-Type-Options':'nosniff'}
def browser(request):
    if request.headers.get('x-festio-review')!='1':raise HTTPException(403,'Open the invitation review page and try again')
    origin=request.headers.get('origin')
    expected=urlsplit(settings.public_base_url or settings.frontend_url)
    if origin and urlsplit(origin).netloc not in {request.url.netloc,expected.netloc}:raise HTTPException(403,'Open the invitation review page and try again')

@router.get('/events/{event_id}/review-link')
async def get_link(event_id:str,response:Response,db=Depends(get_db),actor=Depends(require_event_member)):
    response.headers.update(headers())
    await requests.admin(event_id,actor,db)
    row=await db.get(Link,event_id)
    history=(await db.scalars(select(Audit).where(Audit.event_id==event_id).order_by(Audit.created_at.desc()).limit(30))).all()
    return {**(public(row) if row else {'enabled':False,'url':None}),'history':[{'reviewer_name':a.reviewer_name,'decision':a.decision,'request_ids':a.request_ids,'created_at':a.created_at} for a in history]}

@router.put('/events/{event_id}/review-link')
async def configure(event_id:str,body:Settings,response:Response,db=Depends(get_db),actor=Depends(require_event_member)):
    response.headers.update(headers())
    await requests.admin(event_id,actor,db,True)
    row=await db.scalar(select(Link).where(Link.event_id==event_id).with_for_update());pin=None
    if not row:
        pin=f'{secrets.randbelow(1000000):06d}';row=Link(event_id=event_id,token=secrets.token_urlsafe(32),pin_hash=pin_hash(pin),created_by=actor.id,expires_at=datetime.utcnow()+timedelta(days=30),enabled=body.enabled);db.add(row)
    else:
        if row.created_by!=actor.id:row.version+=1
        if body.reset_pin or body.enabled and row.expires_at<=datetime.utcnow():
            pin=f'{secrets.randbelow(1000000):06d}';row.pin_hash=pin_hash(pin);row.version+=1;row.failed_attempts=0;row.attempt_window=None;row.expires_at=datetime.utcnow()+timedelta(days=30)
        if row.enabled!=body.enabled:row.version+=1
        row.enabled=body.enabled;row.created_by=actor.id
    db.add(Audit(event_id=event_id,reviewer_name=actor.name or 'Event administrator',authorized_by=actor.id,decision='pin_reset' if body.reset_pin else 'link_enabled' if body.enabled else 'link_disabled',request_ids=[]))
    await db.commit();return {**public(row),'pin':pin}

async def available(token,db):
    row=await db.scalar(select(Link).where(Link.token==token))
    if not row or not row.enabled or row.expires_at<=datetime.utcnow():raise HTTPException(404,'This review link is unavailable or has expired. Contact the event organizer.')
    actor=await db.get(User,row.created_by)
    if not actor or not actor.is_active:raise HTTPException(403,'Review access is unavailable. Contact the event organizer.')
    event=await requests.admin(row.event_id,actor,db)
    if event.status!='active' or event.invite_mode!='closed' or not event.rsvp_enabled:raise HTTPException(409,'Invitation review is not available for this event')
    return row,actor,event

async def authorized(token,request,db):
    row,actor,event=await available(token,db)
    secret=request.cookies.get(COOKIE,'');session=await db.get(Session,digest(secret)) if secret else None
    if not session or session.event_id!=row.event_id or session.version!=row.version or session.expires_at<=datetime.utcnow():raise HTTPException(401,'Enter the PIN to continue')
    return row,session,actor,event

@router.get('/review/{token}',response_class=HTMLResponse)
async def page(token:str,db=Depends(get_db)):
    # No request data is embedded in the public HTML.
    html=Path(__file__).resolve().parents[1].joinpath('invitation_review.html').read_text()
    hash_block=lambda text: '"sha256-'+base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()+'"'
    scripts=[hash_block(v).replace('"',"'") for v in re.findall(r'<script>(.*?)</script>',html,re.S)]
    styles=[hash_block(v).replace('"',"'") for v in re.findall(r'<style>(.*?)</style>',html,re.S)]
    policy="default-src 'none'; script-src "+' '.join(scripts)+"; style-src "+' '.join(styles)+"; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    return HTMLResponse(html,headers={**headers(),'Content-Security-Policy':policy})

@router.post('/review/{token}/unlock',dependencies=[Depends(rate_limit(limit=10,window=900,scope='invitation-review-unlock',key='client_ip'))])
async def unlock(token:str,body:Unlock,request:Request,response:Response,db=Depends(get_db)):
    browser(request);row,actor,event=await available(token,db)
    await requests.admin(event.id,actor,db,True)
    row=await db.scalar(select(Link).where(Link.event_id==event.id).with_for_update().execution_options(populate_existing=True))
    if not row.enabled or row.expires_at<=datetime.utcnow():raise HTTPException(404,'Review link unavailable')
    now=datetime.utcnow()
    if row.attempt_window and row.attempt_window>now-timedelta(minutes=15) and row.failed_attempts>=10:raise HTTPException(429,'Too many attempts. Try again in 15 minutes or contact the organizer.')
    if not row.attempt_window or row.attempt_window<=now-timedelta(minutes=15):row.attempt_window=now;row.failed_attempts=0
    if not secrets.compare_digest(row.pin_hash,pin_hash(body.pin,row.pin_hash.split(':')[0])):
        row.failed_attempts+=1;await db.commit();raise HTTPException(403,'The PIN is incorrect')
    name=body.reviewer_name.strip()
    if len(name)<2:raise HTTPException(422,'Enter your name for the review history')
    row.failed_attempts=0;secret=secrets.token_urlsafe(32)
    await db.execute(delete(Session).where(Session.expires_at<now))
    db.add(Session(token_hash=digest(secret),event_id=row.event_id,version=row.version,reviewer_name=name,expires_at=min(now+timedelta(hours=8),row.expires_at)))
    await db.commit();response.set_cookie(COOKIE,secret,max_age=8*3600,httponly=True,secure=request.url.scheme=='https' or request.headers.get('x-forwarded-proto')=='https',samesite='strict',path=PATH+token);response.headers.update(headers())
    return {'unlocked':True,'reviewer_name':name}

@router.get('/review/{token}/requests')
async def listing(token:str,request:Request,response:Response,db=Depends(get_db)):
    row,session,actor,event=await authorized(token,request,db);data=await requests.options(event.id,db,actor)
    response.headers.update(headers())
    allowed=('id','first_name','last_name','phone','answers','questions','status','intake_mode','created_at','reviewed_at')
    return {'event_name':event.name,'reviewer_name':session.reviewer_name,'capacity':data['capacity'],'capacity_waitlist_active':data['capacity_waitlist_active'],'requests':[{**{k:r[k] for k in allowed},'delivery_status':r['delivery']['status'] if r.get('delivery') else None} for r in data['requests']]}

@router.post('/review/{token}/decision',dependencies=[Depends(rate_limit(limit=60,window=60,scope='invitation-review-decision',key='client_ip'))])
async def decision(token:str,body:requests.Decision,request:Request,response:Response,db=Depends(get_db)):
    browser(request);row,session,actor,event=await authorized(token,request,db)
    event=await requests.admin(event.id,actor,db,True)
    # Event-first lock serializes decisions with PIN reset, disable and admin review.
    row=await db.scalar(select(Link).where(Link.event_id==event.id).with_for_update().execution_options(populate_existing=True))
    if not row.enabled or row.version!=session.version or row.expires_at<=datetime.utcnow():raise HTTPException(401,'Review access changed. Enter the current PIN to continue.')
    pending=list((await db.scalars(select(Application.id).where(Application.event_id==event.id,Application.id.in_(body.ids),Application.status=='pending'))).all())
    result=await requests.perform_review(event,body,db,actor.id,commit=False)
    if pending:db.add(Audit(event_id=event.id,reviewer_name=session.reviewer_name,authorized_by=actor.id,decision=body.decision,request_ids=sorted(pending)))
    await db.commit();response.headers.update(headers());return {**result,'changed':len(pending)}

@router.post('/review/{token}/logout')
async def logout(token:str,request:Request,response:Response,db=Depends(get_db)):
    browser(request)
    row,session,actor,event=await authorized(token,request,db);await db.delete(session);await db.commit();response.delete_cookie(COOKIE,path=PATH+token);response.headers.update(headers());return {'signed_out':True}
