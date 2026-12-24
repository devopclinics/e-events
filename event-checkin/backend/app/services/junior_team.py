from .junior_rooms import support_rooms
"""Canonical Team identities, event duties, durable email and physical handovers."""
import hashlib,json,uuid
from datetime import datetime,timedelta,timezone
from html import escape
from urllib.parse import quote
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..database import AsyncSessionLocal
from ..models import Event,User,EventUser,Membership,Organization,EmailDeliveryEvent,MessageCreditLedger
from ..junior_models import JuniorConfig,JuniorAudit,JuniorChild,JuniorVolunteerProfile as Profile,JuniorVolunteerMessage as Message,JuniorVolunteerShift as Shift
from ..config import settings
from .junior_practice import is_practice
from . import junior_permissions as access_policy
from .junior_days import view,day
from .public_event_policy import event_communications_blocked
from services.email_service import send_simple_email
from services.outbound_safety import recipient_allowed


def app_url(event):return settings.frontend_url.rstrip('/')+'/juniors/?event='+quote(event.id,safe='')


def welcome_url(event):return settings.frontend_url.rstrip('/')+'/juniors/welcome?event='+quote(event.id,safe='')

def operation_id(event_id,kind,key):return str(uuid.uuid5(uuid.NAMESPACE_URL,'juniors:'+event_id+':'+kind+':'+key))


async def prior(db,event,actor,kind,body):
    identity=operation_id(event.id,kind,body.request_id)
    payload=body.model_dump(mode='json')
    for optional in ('allow_resend','resend_confirmed'):
        if payload.get(optional) is False:payload.pop(optional,None)
    if payload.get('reminders_enabled') is True:payload.pop('reminders_enabled',None)
    if kind=='junior_broadcast':
        if payload.get('sms_include_prefix') is True:payload.pop('sms_include_prefix',None)
        if payload.get('sms_include_footer') is True:payload.pop('sms_include_footer',None)
        if not payload.get('recipient_text'):payload.pop('recipient_text',None)
        if not payload.get('phone_permission_confirmed'):payload.pop('phone_permission_confirmed',None)
    if payload.get('staff_type') is None:payload.pop('staff_type',None)
    # Keep existing announcement retry fingerprints stable when no child is selected.
    if kind=='junior_broadcast' and payload.get('child_id') is None:payload.pop('child_id',None)
    # Preserve replay fingerprints for older onboarding requests without custom grants.
    for row in payload.get('rows',[]):
        if row.get('permissions') is None:row.pop('permissions',None)
        if row.get('staff_type')=='volunteer':row.pop('staff_type',None)
    fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    audit=await db.get(JuniorAudit,identity)
    if audit:
        from fastapi import HTTPException
        if audit.detail['fingerprint']!=fingerprint:raise HTTPException(409,'This request ID was used for different data')
        return identity,fingerprint,audit.detail['result']
    return identity,fingerprint,None


def finish(db,event,actor,kind,identity,fingerprint,result):
    db.add(JuniorAudit(id=identity,event_id=event.id,actor_id=actor.id,action=kind,detail={'fingerprint':fingerprint,'result':result}))


async def provision(db,event,name,email,phone,role,classrooms,cfg,permissions=None,staff_type='volunteer'):
    # Savepoints handle concurrent invitations in different events without a partial batch.
    from sqlalchemy import func
    from fastapi import HTTPException
    matches=(await db.scalars(select(User).where(func.lower(User.email)==email))).all()
    if len(matches)>1:raise HTTPException(409,'Multiple accounts use this email. Ask an administrator to resolve them.')
    user=matches[0] if matches else None
    if not user:
        try:
            async with db.begin_nested():
                user=User(name=name,email=email,role='official');db.add(user);await db.flush()
        except IntegrityError:
            user=await db.scalar(select(User).where(User.email==email))
            if not user:raise
    if not user.is_active:raise HTTPException(409,'This account is suspended. Contact an administrator.')
    membership=await db.scalar(select(Membership).where(Membership.org_id==event.org_id,Membership.user_id==user.id))
    if not membership:
        try:
            async with db.begin_nested():db.add(Membership(org_id=event.org_id,user_id=user.id,role='staff'));await db.flush()
        except IntegrityError:
            if not await db.scalar(select(Membership.id).where(Membership.org_id==event.org_id,Membership.user_id==user.id)):raise
    eu=await db.scalar(select(EventUser).where(EventUser.event_id==event.id,EventUser.user_id==user.id))
    if not eu:
        try:
            async with db.begin_nested():
                eu=EventUser(event_id=event.id,user_id=user.id,event_role='staff',access_level='edit',feature_permissions={});db.add(eu);await db.flush()
        except IntegrityError:
            eu=await db.scalar(select(EventUser).where(EventUser.event_id==event.id,EventUser.user_id==user.id))
            if not eu:raise
    inherited=bool(user.is_platform_superadmin or membership and membership.role in ('owner','admin') or eu.event_role=='manager' and not eu.guest_service_scoped)
    if role=='volunteer' and inherited:raise HTTPException(409,'Event owners and managers keep inherited Admin access. Choose Admin for this account.')
    grant=access_policy.entry(role,permissions)
    active=(await db.scalars(select(Shift).where(Shift.event_id==event.id,Shift.event_user_id==eu.id,Shift.checked_in_at.is_not(None),Shift.checked_out_at.is_(None)))).all()
    if active and (access_policy.signature((cfg.staff or {}).get(user.id,role),inherited)!=access_policy.signature(grant,inherited) or any(s.plan.get('classroom') and s.plan['classroom'] not in classrooms for s in active)):raise HTTPException(409,'Complete the active shift handover before changing its role or removing its classroom')
    profile=await db.get(Profile,eu.id)
    from ..routers.team_groups import require_custom
    if (cfg.staff or {}).get(user.id)!=grant:await require_custom(db,event.id,[eu.id],'junior','access')
    if profile and profile.classrooms!=classrooms:await require_custom(db,event.id,[eu.id],'junior','classroom')
    if not profile:profile=Profile(event_user_id=eu.id,event_id=event.id,name=name,phone=phone,classrooms=classrooms);db.add(profile)
    else:
        if profile.phone!=phone:profile.messaging_permissions={}
        profile.name=name;profile.phone=phone;profile.classrooms=classrooms;profile.version+=1;profile.updated_at=datetime.utcnow()
    profile.staff_type=staff_type
    cfg.staff={**(cfg.staff or {}),user.id:grant}
    await db.flush()
    return eu,user,profile


async def queue(db,event,eu,user,kind,key,actor,body=None,subject=None):
    existing=await db.scalar(select(Message).where(Message.event_id==event.id,Message.request_key==key))
    if existing:return existing
    profile=await db.get(Profile,eu.id);cfg=await db.get(JuniorConfig,event.id)
    if body is None:
        grant=access_policy.info((cfg.staff or {}).get(user.id),eu.event_role=='manager' and not eu.guest_service_scoped)
        role=grant['role']
        permission_names=', '.join(access_policy.CATALOG[k] for k in grant['permissions']) or 'Volunteer guide and own shifts'
        designation='Teacher' if profile and profile.staff_type=='teacher' else 'Volunteer'
        body=(f'Asalamu alaykum {profile.name if profile else user.name},\n\n'
              f'You are invited to the Junior Platform team for {event.name}.\n'
              f'Team position: {designation}. Access: {role}.\n'
              f'Your assigned sign-in email: {user.email}\n\n'
              'GET STARTED\n'
              f'1. Open your step-by-step welcome guide: {welcome_url(event)}\n'
              f'2. Already use Festio? Sign in using {user.email}. Otherwise create an account with this exact email.\n'
              '3. Open the verification email and verify your address, then sign in again. Google sign-in is also available using the same assigned email.\n'
              f'4. Open your event workspace: {app_url(event)}&tab=welcome\n'
              '5. Check current classroom assignments, permitted tasks and My shifts in Festio. Assignments may change, especially for part-time teachers. Arrive at your station and record your shift check-in.\n'
              '6. Count children and review open movements together before accepting a handover. Never leave a class unattended.\n'
              '7. Record movements promptly. Final pickup requires an authorized verified adult and the required pickup checks.\n\n'
              f'Your permitted tasks: {permission_names}.\n'
              'If your event or shift is missing, contact your Junior Platform lead. This invitation gives staff access; it does not register you as a guest.')
    paused=is_practice(event)
    row=Message(event_id=event.id,event_user_id=eu.id,user_id=user.id,request_key=key,kind=kind,recipient=user.email,subject=subject or ('Your Junior Platform invitation and getting-started guide' if kind=='invite' else 'Your Festio Juniors assignment'),body=body,status='paused' if paused else 'queued',error='Practice events never send staff email' if paused else None,created_by=actor.id)
    db.add(row);await db.flush();return row


async def queue_first_signin_welcome(event_id,user,db):
    """One durable welcome per assigned staff member/event, never one per request."""
    pair=(await db.execute(select(Profile,EventUser).join(EventUser,EventUser.id==Profile.event_user_id).where(Profile.event_id==event_id,EventUser.event_id==event_id,EventUser.user_id==user.id))).first()
    if not pair:return False
    profile,eu=pair
    # All JP writes take the event lock first. This also serializes concurrent sign-ins.
    event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update().execution_options(populate_existing=True))
    if not event or not event.junior_program_enabled or event.status in ('archived','deleted','cancelled','suspended'):return False
    profile=await db.scalar(select(Profile).where(Profile.event_user_id==eu.id,Profile.event_id==event.id).execution_options(populate_existing=True))
    eu=await db.scalar(select(EventUser).where(EventUser.id==eu.id,EventUser.event_id==event.id,EventUser.user_id==user.id).execution_options(populate_existing=True))
    if not profile or not eu:return False
    org=await db.get(Organization,event.org_id)
    if not org or not org.is_active:return False
    from .junior_volunteers import team_member
    member=await team_member(event,type('Assignment',(),{'event_user_id':eu.id})(),db)
    if not member or member.id!=user.id:return False
    key='first-sign-in:'+eu.id
    if await db.scalar(select(Message.id).where(Message.event_id==event.id,Message.request_key==key)):return False
    designation='Teacher' if profile.staff_type=='teacher' else 'Volunteer'
    body=(f'Asalamu alaykum {profile.name},\n\n'
          f'Welcome to the Junior Platform team for {event.name}. You have successfully signed in to Festio.\n'
          f'Team position: {designation}.\n'
          f'Your assigned sign-in email: {user.email}\n\n'
          f'Keep your step-by-step welcome guide: {welcome_url(event)}\n\n'
          'YOUR NEXT STEPS\n'
          '1. Check current classroom assignments, permitted tasks and My shifts in Festio. Assignments may change, especially for part-time teachers.\n'
          '2. Arrive at your station before recording shift check-in.\n'
          '3. Count the children and review open movements with the outgoing staff member before accepting a handover.\n'
          '4. Record child movements promptly and verify the authorized adult before final pickup.\n'
          '5. Complete a safe handover before finishing your shift.\n\n'
          f'Open your event workspace: {app_url(event)}&tab=welcome\n'
          'If your assignment is missing or incorrect, contact your Junior Platform lead. Keep children supervised while resolving any issue.')
    row=await queue(db,event,eu,user,'first_signin',key,user,body=body,subject='Welcome to Junior Platform — your guide and next steps')
    db.add(JuniorAudit(event_id=event.id,actor_id=user.id,action='staff_first_signin_welcome',detail={'event_user_id':eu.id,'message_id':row.id,'staff_type':profile.staff_type}))
    await db.commit()
    return True


async def snapshot(db,event,classroom=None):
    q=select(JuniorChild).where(JuniorChild.event_id==event.id,JuniorChild.retired_at.is_(None)).execution_options(populate_existing=True)
    if classroom:q=q.where(JuniorChild.classroom==classroom)
    children=(await db.scalars(q.order_by(JuniorChild.id))).all();counts={};away=[];parts=[];unresolved=0
    for child in children:
        state=view(child,event);location=state['location'];counts[location]=counts.get(location,0)+1
        if location in ('clinic','other','outing'):away.append({'id':child.id,'name':child.name,'location':location})
        unresolved+=int(state['prior_day_unresolved']);parts.append([child.id,child.version,location,child.classroom,child.name])
    expected=counts.get('classroom',0) if classroom else sum(counts.get(k,0) for k in ('classroom','reception','support_desk'))
    token=hashlib.sha256(json.dumps([day(event),classroom,parts],sort_keys=True).encode()).hexdigest()
    return {'room_type':'support' if classroom in support_rooms(event) else 'classroom' if classroom else 'programme','programme_date':day(event),'classroom':classroom,'scope':classroom or 'Overall programme','expected_count':expected,'locations':counts,'away':away,'prior_day_unresolved':unresolved,'token':token}


async def reconcile(db):
    rows=(await db.scalars(select(Message).where(Message.status.in_(['accepted','review_required'])))).all()
    for row in rows:
        latest=await db.scalar(select(EmailDeliveryEvent).where(EmailDeliveryEvent.event_id==row.event_id,EmailDeliveryEvent.message_kind.in_(['jp-team:'+row.id,'jp-team-'+row.id])).order_by(EmailDeliveryEvent.occurred_at.desc()).limit(1))
        if latest and latest.provider_email_id:
            row.provider_id=latest.provider_email_id
            if row.ledger_id:
                ledger=await db.get(MessageCreditLedger,row.ledger_id)
                if ledger and ledger.provider_message_id!=latest.provider_email_id:ledger.provider_message_id=latest.provider_email_id;ledger.status='queued'
        receipt=await db.scalar(select(EmailDeliveryEvent).where(EmailDeliveryEvent.event_id==row.event_id,EmailDeliveryEvent.message_kind.in_(['jp-team:'+row.id,'jp-team-'+row.id]),EmailDeliveryEvent.status.in_(['delivered','bounced','failed','complained'])).order_by(EmailDeliveryEvent.occurred_at.desc()).limit(1))
        if receipt:row.status='delivered' if receipt.status=='delivered' else 'failed';row.provider_id=receipt.provider_email_id;row.error=None if row.status=='delivered' else 'Provider reported '+receipt.status
    await db.commit()


def email_html(row,event):
    if row.kind=='schedule':
        from .junior_schedule_email import html
        return html(json.loads(row.body),event)
    """Render the durable message with an email-safe layout and escaped content."""
    import re
    invitation=row.kind in ('invite','first_signin')
    first=row.kind=='first_signin'
    title=('You’re ready to make a difference.' if first else 'Your team is waiting for you.') if invitation else 'Your Junior Platform update'
    lines=row.body.splitlines()
    greeting=next((line for line in lines if line.startswith('Asalamu alaykum ')),'Asalamu alaykum,')
    details=[]
    for line in lines:
        if line.startswith('Team position:'):
            details=[part.strip() for part in re.split(r'\. (?=Access:|Classrooms?:)',line) if not part.strip().startswith(('Classroom:','Classrooms:'))]
        if line.startswith(('Your assigned sign-in email:','Your permitted tasks:')):
            details.append(line)
    steps=[]
    for line in lines:
        match=re.match(r'^\d+\.\s+(.*)',line)
        if match:
            text=match.group(1)
            if text.startswith('Open your step-by-step welcome guide:') or text.startswith('Open your event workspace:'):
                continue
            steps.append(text)
    def esc(value):return escape(value,quote=True)
    guide=esc(welcome_url(event));workspace=esc(app_url(event)+'&tab=welcome')
    if invitation:
        intro='Your sign-in is complete. Here is everything you need for a calm, confident first shift.' if first else 'You have a place on the Junior Platform team. Get connected, find your assignment and prepare for your first shift.'
        metadata=''.join('<tr><td style="padding:8px 16px;border-bottom:1px solid #e0ebe5;font-size:14px;line-height:1.6;word-break:break-word">'+esc(item.rstrip('.'))+'</td></tr>' for item in details)
        content='<p style="font-size:17px;margin:0 0 12px">'+esc(greeting)+'</p><p style="line-height:1.7;color:#536a61;margin:0 0 24px">'+intro+'</p>'
        if metadata:content+='<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f0f6f1;border:1px solid #dce9df;border-radius:12px;margin-bottom:28px">'+metadata+'</table>'
        content+='<p style="font-size:11px;letter-spacing:2px;font-weight:bold;color:#42765d;margin:0 0 16px">'+('YOUR NEXT STEPS' if first else 'GET STARTED')+'</p><table role="presentation" width="100%" cellspacing="0" cellpadding="0">'
        for index,text in enumerate(steps,1):
            content+='<tr><td width="38" valign="top" style="padding:0 10px 18px 0"><div style="background:#e3f1df;color:#175440;border-radius:50%;width:28px;line-height:28px;text-align:center;font-weight:bold">'+str(index)+'</div></td><td valign="top" style="padding:2px 0 18px;font-size:14px;line-height:1.7;color:#344e42">'+esc(text)+'</td></tr>'
        content+='</table>'
    else:
        content=''.join('<p style="margin:0 0 16px;line-height:1.7">'+'<br>'.join(escape(part).splitlines())+'</p>' for part in row.body.split('\n\n'))
    return ('<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1"><meta charset="utf-8"></head>'
        '<body style="margin:0;background:#f2f3ec;font-family:Arial,Helvetica,sans-serif;color:#183e2e">'
        '<div style="display:none;max-height:0;overflow:hidden">Your assignment, welcome guide and next steps with Festio Juniors.</div>'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f2f3ec"><tr><td align="center" style="padding:28px 12px">'
        '<table role="presentation" width="600" cellspacing="0" cellpadding="0" style="width:100%;max-width:600px;background:#fff;border:1px solid #dce6dc;border-radius:20px;overflow:hidden">'
        '<tr><td style="background:#123f2d;padding:34px 28px;color:#fff;border-bottom:5px solid #cbe99d">'
        '<p style="font-size:12px;letter-spacing:2px;font-weight:bold;color:#cbe99d;margin:0 0 28px">FESTIO / JUNIORS</p>'
        '<p style="font-size:11px;letter-spacing:1px;color:#d2e4d9;margin:0 0 10px">'+('WELCOME TO THE TEAM' if invitation else 'TEAM UPDATE')+'</p>'
        '<h1 style="font-size:32px;line-height:1.15;letter-spacing:-1px;margin:0 0 16px;max-width:400px">'+title+'</h1>'
        '<p style="font-size:14px;line-height:1.6;margin:0;color:#d2e4d9">'+esc(event.name)+'</p></td></tr>'
        '<tr><td style="padding:28px">'+content+
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:10px 0 24px"><tr><td align="center" bgcolor="#174f38" style="border-radius:10px">'
        '<a href="'+guide+'" style="display:block;padding:16px 18px;color:#fff;text-decoration:none;font-size:15px;font-weight:bold">Open your step-by-step welcome guide</a></td></tr></table>'
        '<p style="text-align:center;margin:0 0 28px"><a href="'+workspace+'" style="color:#174f38;font-size:14px;font-weight:bold">Open your event workspace →</a></p>'
        '<div style="padding:18px;background:#fff7e6;border-left:3px solid #d4a43b;font-size:13px;line-height:1.7;color:#6d5428"><strong>Your lead is here to help.</strong><br>Missing an assignment, waiting for relief or unsure about a headcount? Contact your Junior Platform lead. Keep children supervised while resolving any issue.</div></td></tr>'
        '<tr><td style="padding:22px 28px;border-top:1px solid #e3ebe3;font-size:12px;color:#60776a;line-height:1.7">'
        '<strong style="color:#214f38">Every child. Every safe handoff.</strong><br>Festio Juniors · Tools for the people who care.</td></tr></table></td></tr></table></body></html>')

async def transport(row,event):
    return bool(await send_simple_email(row.recipient,row.subject,email_html(row,event),event_id=event.id,message_kind='jp-team:'+row.id))

async def deliver(message_id,sessions=None,sender=None):
    sessions=sessions or AsyncSessionLocal;sender=sender or transport
    async with sessions() as db:
        initial=await db.get(Message,message_id)
        if not initial:return
        event=await db.scalar(select(Event).where(Event.id==initial.event_id).with_for_update())
        row=await db.scalar(select(Message).where(Message.id==message_id).with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if not row or row.status!='queued':return
        eu=await db.get(EventUser,row.event_user_id) if row.event_user_id else None
        from .junior_volunteers import team_member
        user=await team_member(event,type('Assignment',(),{'event_user_id':eu.id})(),db) if event and eu else None
        reason=None;status='setup_required'
        if is_practice(event):reason='Practice events never send staff email';status='paused'
        elif not event or not event.junior_program_enabled or not user or user.id!=row.user_id:reason='Volunteer access was removed';status='cancelled'
        elif await event_communications_blocked(event,db):reason='Event communications are blocked'
        elif row.created_at<datetime.utcnow()-timedelta(days=2):reason='This staff update has expired; send a new current update';status='expired'
        elif not recipient_allowed('email',user.email):reason='Recipient blocked by outbound policy'
        if not reason and row.kind=='schedule':
            from .junior_schedule_email import snapshot,matches_reviewed
            current=await snapshot(db,event,{row.event_user_id})
            if not matches_reviewed(current['recipients'][0] if current['recipients'] else None,json.loads(row.body)):reason='Schedule changed after review. Preview and send the current schedule.';status='cancelled'
        if reason:row.status=status;row.error=reason;await db.commit();return
        # Custom staff broadcasts use the existing email credit ledger. Access and duty
        # notifications follow the existing transactional Team invitation policy.
        if row.kind=='message':
            from ..entitlements import reserve_message_credit,last_credit_ledger_id
            if not await reserve_message_credit(event,'email',db=db,reason='jp_staff_message',provider_message_id='jp-team:'+row.id):row.status='setup_required';row.error='Email message credits required';await db.commit();return
            row.ledger_id=last_credit_ledger_id(event)
        row.recipient=user.email;row.status='sending';row.attempted_at=datetime.utcnow();await db.commit()
    try:accepted=await sender(row,event);status='accepted' if accepted else 'review_required'
    except Exception:status='review_required'
    async with sessions() as db:
        row=await db.get(Message,message_id);row.status=status;row.error=None if status=='accepted' else 'Provider outcome uncertain; review delivery before sending again';await db.commit()


async def tick():
    async with AsyncSessionLocal() as db:
        # A crash after submitting an email cannot safely be retried automatically.
        stale=(await db.scalars(select(Message).where(Message.status=='sending',Message.attempted_at<datetime.utcnow()-timedelta(minutes=10)))).all()
        for row in stale:row.status='review_required';row.error='Interrupted send; review provider delivery before sending again'
        await db.commit();await reconcile(db)
        ids=(await db.scalars(select(Message.id).where(Message.status=='queued').order_by(Message.created_at).limit(10))).all()
    for identity in ids:await deliver(identity)
