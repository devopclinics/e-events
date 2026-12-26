"""Durable guardian notices. Uncertain sends require review, never blind retry."""
import logging
import asyncio
from datetime import datetime, timedelta
from html import escape
from sqlalchemy import select, case
from ..database import AsyncSessionLocal
from ..config import settings
from ..models import Event, EmailDeliveryEvent, MessageCreditLedger
from ..junior_models import JuniorConfig, JuniorContact, JuniorNotification, JuniorAttentionRequest
from ..entitlements import reserve_message_credit, last_credit_ledger_id, can_use_paid_channels
from .public_event_policy import event_communications_blocked
from .junior_practice import is_practice
from services import messaging
from services.email_service import send_simple_email
from services.outbound_safety import recipient_allowed
from . import junior_guests as shared
from ..junior_models import JuniorChild, JuniorMovement
from .junior_notification_policy import guardian_actions, guardian_channels, guardian_sms_footer

logger=logging.getLogger(__name__)


async def transport(row):
    if row.channel=='email':
        ok=await send_simple_email(row.recipient,getattr(row,'_attention_subject','Please come to the Junior Platform') if row.attention_request_id else 'Festio Juniors update',f'<p>{escape(row.body)}</p>',
            event_id=row.event_id,message_kind='junior:'+row.id)
        return {'accepted':bool(ok)}
    context=messaging._event_context.set(row.event_id)
    try:
        if row.channel=='whatsapp':
            result=await messaging.send_custom_template_whatsapp(phone=row.recipient,template_ref=row._attention_template_ref,
                params=row._attention_params,var_keys=row._attention_keys)
        else:result=await messaging.send_custom_sms(phone=row.recipient,body=row.body,include_footer=getattr(row,"_sms_include_footer",True))
    finally:
        messaging._event_context.reset(context)
    if not isinstance(result,dict):return {'accepted':False}
    status=str(result.get('status') or '').lower()
    return {'accepted':bool(result.get('provider_message_id')) and status not in ('failed','undelivered','error','rejected'),
        'provider_id':result.get('provider_message_id'),'provider':result.get('provider')}


async def deliver(notification_id, sessions=None, sender=None):
    sessions=sessions or AsyncSessionLocal
    sender=sender or transport
    async with sessions() as db:
        initial=await db.get(JuniorNotification,notification_id)
        if not initial:return
        event=await db.scalar(select(Event).where(Event.id==initial.event_id).with_for_update())
        row=await db.scalar(select(JuniorNotification).where(JuniorNotification.id==notification_id).with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if not row or row.status!='queued':return
        earlier=await db.scalar(select(JuniorNotification.id).where(
            JuniorNotification.event_id==row.event_id,JuniorNotification.contact_id==row.contact_id,
            JuniorNotification.channel==row.channel,JuniorNotification.status.in_(['queued','sending']),
            JuniorNotification.created_at<row.created_at).limit(1))
        if earlier and not row.attention_request_id:return
        config=await db.get(JuniorConfig,row.event_id)
        contact=await db.get(JuniorContact,row.contact_id) if row.contact_id else None
        child=await db.get(JuniorChild,contact.child_id) if contact else None
        if event and contact and child:
            await shared.refresh_contact(event,child,contact,db)
        reason=None
        request=await db.get(JuniorAttentionRequest,row.attention_request_id) if row.attention_request_id else None
        if request:row._attention_subject=request.template_values.get('message_subject','Please come to the Junior Platform')
        if row.attention_request_id:
            from . import junior_attention as attention
            if not event or not contact or not child:reason='Guardian or child record is no longer available'
            elif is_practice(event):reason='Practice events never send guardian messages'
            else:
                reason=await attention.delivery_blocker(event,child,contact,row,request,db,providers=sender is transport)
                if not reason and row.channel=='whatsapp':
                    approved=await attention.template(event,request.whatsapp_template_ref,request.include_reason,db)
                    row._attention_template_ref=request.whatsapp_template_ref
                    row._attention_keys=list(approved.variables)
                    row._attention_params=[request.template_values[key] for key in approved.variables]
        else:
            movement=await db.get(JuniorMovement,row.movement_id) if row.movement_id else None
            if not movement or movement.action not in guardian_actions(event):
                row.status='paused';row.error='Staff-only update retained in history; guardian delivery disabled'
                await db.commit();return
            if row.channel not in guardian_channels(event):reason='Channel disabled by guardian movement policy'
            elif is_practice(event):reason='Practice events never send guardian messages'
            elif not event or not event.junior_program_enabled or not config or not config.notifications_enabled:
                reason='Junior Programme sending is paused'
            elif await event_communications_blocked(event,db):reason='Event communications are blocked'
            elif row.created_at < datetime.utcnow()-timedelta(hours=24):reason='Historical update expired; review instead of sending'
            elif not contact or not contact.notify:reason='Guardian notifications no longer authorized'
            elif row.recipient!=getattr(contact,'email' if row.channel=='email' else 'phone'):reason='Guardian contact changed; review recipient'
            elif not row.recipient:reason='Missing guardian contact'
            elif row.channel in (event.blocked_messaging_channels or []):reason='Channel blocked'
            elif not recipient_allowed(row.channel,row.recipient):reason='Recipient blocked by outbound policy'
            elif row.channel=='email' and sender is transport and not (settings.resend_api_key or settings.smtp_host or (settings.bird_email_api_base and settings.bird_access_key and settings.bird_workspace_id)):
                reason='Email provider setup required'
            elif row.channel=='sms' and not contact.sms_consent:reason='Guardian SMS permission not recorded'
            elif row.channel=='sms' and not messaging._channel_ready('sms',row.recipient):reason='SMS provider setup required'
            elif row.channel=='sms' and not can_use_paid_channels(event):reason='Paid messaging is not available'
        if reason:
            row.status='setup_required';row.error=reason
            await db.commit();return
        if not await reserve_message_credit(event,row.channel,db=db,reason='junior_parent_attention' if row.attention_request_id else 'junior_update',provider_message_id='junior:'+row.id):
            row.status='setup_required';row.error='Message credits required'
            await db.commit();return
        row._sms_include_footer=guardian_sms_footer(event)
        row.ledger_id=last_credit_ledger_id(event)
        row.status='sending';row.attempted_at=datetime.utcnow()
        await db.commit()
    # A crash or timeout may mean provider acceptance: retain uncertainty.
    try:
        result=await sender(row)
        status='accepted' if result.get('accepted') else 'review_required'
        error=None if status=='accepted' else 'Provider outcome unconfirmed; reconcile before resending'
    except Exception:
        logger.exception('Junior notification outcome uncertain id=%s',notification_id)
        result={};status='review_required';error='Provider outcome unconfirmed; reconcile before resending'
    async with sessions() as db:
        saved=await db.get(JuniorNotification,notification_id)
        saved.status=status;saved.error=error;saved.provider_id=result.get('provider_id')
        if saved.ledger_id:
            ledger=await db.get(MessageCreditLedger,saved.ledger_id)
            if ledger and saved.provider_id:
                ledger.provider=result.get('provider');ledger.provider_message_id=saved.provider_id;ledger.status='queued'
        await db.commit()


async def receipts(db):
    rows=(await db.scalars(select(JuniorNotification).where(JuniorNotification.status.in_(['accepted','sending'])).order_by(JuniorNotification.receipt_checked_at.asc().nullsfirst(),JuniorNotification.created_at).limit(200))).all()
    for row in rows:
        row.receipt_checked_at=datetime.utcnow()
        if row.status=='sending':
            if row.attempted_at and row.attempted_at<datetime.utcnow()-timedelta(minutes=5):
                row.status='review_required';row.error='Interrupted send; reconcile provider outcome before resending'
            continue
        if row.channel=='email':
            receipt=await db.scalar(select(EmailDeliveryEvent).where(EmailDeliveryEvent.event_id==row.event_id,
                EmailDeliveryEvent.message_kind.in_(['junior:'+row.id,'junior-'+row.id])).order_by(EmailDeliveryEvent.occurred_at.desc()).limit(1))
            if receipt and receipt.provider_email_id:row.provider_id=receipt.provider_email_id
            if receipt and receipt.status in ('delivered','bounced','failed','complained'):
                row.status='delivered' if receipt.status=='delivered' else 'failed'
                row.error=None if row.status=='delivered' else 'Provider reported '+receipt.status
        elif row.ledger_id:
            ledger=await db.get(MessageCreditLedger,row.ledger_id)
            if ledger and ledger.status=='delivered':row.status='delivered'
            elif ledger and ledger.status in ('refunded','failed','undelivered','rejected'):
                row.status='failed';row.error='Provider reported delivery failure; review before retrying'
    await db.commit()


async def tick():
    async with AsyncSessionLocal() as db:
        await receipts(db)
        ids=(await db.scalars(select(JuniorNotification.id).where(JuniorNotification.status=='queued').order_by(case((JuniorNotification.attention_request_id.is_not(None),0),else_=1),JuniorNotification.created_at).limit(20))).all()
    semaphore=asyncio.Semaphore(4)
    async def one(row_id):
        async with semaphore:
            try:await deliver(row_id)
            except Exception:logger.exception('Junior notification claim failed id=%s',row_id)
    await asyncio.gather(*(one(row_id) for row_id in ids))
    from .junior_volunteers import tick as volunteer_tick
    await volunteer_tick()
    from .junior_broadcasts import tick as broadcast_tick
    await broadcast_tick()


async def run():
    while True:
        try:
            await tick()
        except Exception:
            logger.exception('Junior notification worker tick failed')
        await asyncio.sleep(10)


async def dispatch_movement_sms(movement_id,sessions=None,sender=None):
    """Best-effort immediate dispatch after commit; durable worker remains fallback."""
    sessions=sessions or AsyncSessionLocal
    try:
        async with sessions() as db:
            ids=list(await db.scalars(select(JuniorNotification.id).where(JuniorNotification.movement_id==movement_id,JuniorNotification.channel=='sms',JuniorNotification.status=='queued').order_by(JuniorNotification.created_at)))
        for notice_id in ids:
            await deliver(notice_id,sessions=sessions,sender=sender)
    except Exception:
        logger.exception('Immediate JP SMS dispatch deferred to durable worker movement=%s',movement_id)
