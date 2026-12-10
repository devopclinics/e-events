"""Explicit parent attention requests; reasons remain internal unless selected."""
from datetime import datetime,timedelta
import re
from sqlalchemy import select,or_
from ..models import Guest,User,WhatsAppTemplateSubmission
from ..junior_models import JuniorAttentionRequest,JuniorChild
from ..config import settings
from ..entitlements import can_use_paid_channels
from .junior_practice import is_practice
from .public_event_policy import event_communications_blocked
from . import junior_guests as shared,junior_days as days
from services import messaging
from services.outbound_safety import recipient_allowed

DEFAULT_MESSAGE='Asalamu alaykum. We kindly request that you make your way to the Junior Platform to check in with us regarding your child. Thank you!'
GENERIC_TEMPLATE='Event: {{event_name}}\nChild: {{child_name}}\n\n'+DEFAULT_MESSAGE
REASON_TEMPLATE=GENERIC_TEMPLATE+'\n\nReason: {{attention_reason}}\n\nJunior Platform Team'
REASONS={'general':('General check-in','Please speak with our team when you arrive.'),
 'diaper':('Diaper change','A diaper change is needed.'),
 'comfort':('Needs comforting / persistent crying','Your child needs your comfort and attention.'),
 'clothing':('Change of clothes','A change of clothes is needed.'),
 'other':('Other — type a reason','')}


def values(event,child,reason):
    return {'event_name':event.name,'child_name':child.name,'attention_reason':reason}


def render(context,include_reason=False):
    source=REASON_TEMPLATE if include_reason else GENERIC_TEMPLATE
    return re.sub(r'{{\s*(\w+)\s*}}',lambda match:context[match.group(1)],source)


def render_custom(context,message,include_reason=False):
    from fastapi import HTTPException
    keys=set(re.findall(r'{{\s*(\w+)\s*}}',message))
    if keys-{'event_name','child_name'} or '{{' in re.sub(r'{{\s*(\w+)\s*}}','',message) or '}}' in re.sub(r'{{\s*(\w+)\s*}}','',message):
        raise HTTPException(400,'Fill in station and time, and check the message placeholders before sending.')
    text=re.sub(r'{{\s*(\w+)\s*}}',lambda match:context[match.group(1)],message)
    text='Event: '+context['event_name']+'\nChild: '+context['child_name']+'\n\n'+text
    if include_reason:text+='\n\nReason: '+context['attention_reason']+'\n\nJunior Platform Team'
    return text


def masked(value):
    if not value:return None
    if '@' in value:
        first,domain=value.split('@',1);return first[:1]+'***@'+domain
    return '***'+value[-4:]


async def templates(event,db,*,approved=False):
    query=select(WhatsAppTemplateSubmission).where(
        or_(WhatsAppTemplateSubmission.org_id==event.org_id,WhatsAppTemplateSubmission.is_shared.is_(True)),
        WhatsAppTemplateSubmission.body.in_([GENERIC_TEMPLATE,REASON_TEMPLATE]))
    if approved:query=query.where(WhatsAppTemplateSubmission.status=='approved')
    return list((await db.scalars(query.order_by(WhatsAppTemplateSubmission.name))).all())


async def template(event,ref,include_reason,db):
    for row in await templates(event,db,approved=True):
        expected=REASON_TEMPLATE if include_reason else GENERIC_TEMPLATE
        if row.body!=expected or not row.bird_project_id or not row.bird_channel_template_id:continue
        if ref==row.bird_project_id+':'+row.bird_channel_template_id:
            expected_keys={'event_name','child_name'}|({'attention_reason'} if include_reason else set())
            if set(row.variables or [])==expected_keys:return row
    return None


def presence_blocker(event,child):
    if child.location not in ('reception','support_desk','classroom'):
        return 'Only request parent attention while the child is present at JP.'
    if days.view(child,event)['prior_day_unresolved']:
        return 'Reconcile the previous-day custody record before requesting parent attention.'
    return None


async def blocker(event,child,contact,channel,db,*,whatsapp_ref=None,include_reason=False,providers=True,check_template=True):
    if not event or not event.junior_program_enabled:return 'Festio Juniors is off for this event.'
    if await event_communications_blocked(event,db):return 'Event communications are blocked.'
    if problem:=presence_blocker(event,child):return problem
    guardian=await shared.refresh_contact(event,child,contact,db)
    if not guardian or not contact.adult_verified or not contact.pickup_authorized:
        return 'This adult is not currently verified and authorized for this child.'
    recipient=contact.email if channel=='email' else contact.phone
    if not recipient:return 'Guardian '+('email address' if channel=='email' else 'phone number')+' is missing.'
    if channel in (event.blocked_messaging_channels or []):return 'This channel is blocked for the event.'
    if not recipient_allowed(channel,recipient):return 'This recipient is blocked by the sending policy.'
    if channel=='sms' and not contact.sms_consent:return 'Guardian SMS permission is not recorded.'
    if channel=='whatsapp' and not guardian.whatsapp_consent:return 'Guardian WhatsApp permission is not recorded.'
    if channel=='whatsapp' and check_template and not await template(event,whatsapp_ref,include_reason,db):
        return 'Choose an approved parent-attention WhatsApp template for this message.'
    if providers and not is_practice(event):
        if channel!='email' and not can_use_paid_channels(event):return 'Paid messaging is not available for this event.'
        if channel=='email':
            if not (settings.resend_api_key or settings.smtp_host or(settings.bird_email_api_base and settings.bird_access_key and settings.bird_workspace_id)):
                return 'Email provider setup is required.'
        elif not messaging._channel_ready(channel,recipient):return channel.upper()+' provider setup is required.'
        if channel=='whatsapp' and messaging._wa_provider()!='bird':return 'Parent-attention templates require the configured Bird WhatsApp channel.'
    return None


async def delivery_blocker(event,child,contact,notice,request,db,*,providers=True):
    if not request or request.event_id!=event.id or request.child_id!=child.id:return 'Parent attention request not found.'
    actor=await db.get(User,request.actor_id)
    if not actor or not actor.is_active:return 'The requesting staff account is no longer active.'
    from fastapi import HTTPException
    from ..routers.junior import access
    from .junior_permissions import can
    try:
        _,_,role,_=await access(event.id,actor,db,write=True)
        if not(can(role,'attention') or can(role,'messages')):return 'Parent attention permission was removed. Review the request.'
    except HTTPException:return 'Parent attention permission changed. Review the request.'
    if datetime.utcnow()-request.created_at>timedelta(minutes=15):return 'Parent attention request expired. Review the current need before creating a new request.'
    if notice.recipient!=(contact.email if notice.channel=='email' else contact.phone):return 'Guardian contact changed. Review the recipient before creating a new request.'
    return await blocker(event,child,contact,notice.channel,db,whatsapp_ref=request.whatsapp_template_ref,
                         include_reason=request.include_reason,providers=providers)
