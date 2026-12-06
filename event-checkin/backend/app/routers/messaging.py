"""Inbound messaging webhooks.

Twilio POSTs a delivery-status callback here for every outbound SMS/WhatsApp
message as it moves through its lifecycle (queued → sent → delivered, or failed/
undelivered). Configure this endpoint as the **Status Callback URL** on the
Twilio Messaging Service (or phone number) sending the traffic:

    https://festio.events/api/messaging/twilio/status

The handler is intentionally forgiving: it always returns 204 so Twilio doesn't
retry/queue on transient app errors, and signature validation is enforced only
when an auth token is configured.
"""
import logging

from fastapi import APIRouter, Request, Response

from app.config import settings
from services.credit_ledger import reconcile_provider_status

logger = logging.getLogger(__name__)

router = APIRouter()


def _request_url(request: Request) -> str:
    """Rebuild the externally-visible URL Twilio signed against.

    Behind Cloudflare + nginx the app sees http internally, so trust the
    forwarded proto/host headers set by the proxy (see proxy.conf)."""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("host", request.url.netloc)
    return f"{proto}://{host}{request.url.path}"


@router.post("/twilio/status")
async def twilio_status_callback(request: Request) -> Response:
    form = await request.form()
    params = {k: v for k, v in form.items()}

    # Validate the X-Twilio-Signature when we have the auth token to do so.
    signature = request.headers.get("x-twilio-signature", "")
    if settings.twilio_auth_token and signature:
        try:
            from twilio.request_validator import RequestValidator

            validator = RequestValidator(settings.twilio_auth_token)
            if not validator.validate(_request_url(request), params, signature):
                logger.warning("Twilio status callback: invalid signature (sid=%s)", params.get("MessageSid"))
                return Response(status_code=403)
        except Exception:
            logger.exception("Twilio signature validation error")

    status = params.get("MessageStatus") or params.get("SmsStatus")
    error_code = params.get("ErrorCode")
    logger.info(
        "Twilio status: sid=%s to=%s status=%s%s",
        params.get("MessageSid"),
        params.get("To"),
        status,
        f" error={error_code}" if error_code else "",
    )
    try:
        await reconcile_provider_status(
            provider="twilio",
            provider_message_id=params.get("MessageSid"),
            status=status,
            error_code=error_code,
        )
    except Exception:
        logger.exception("Twilio status callback reconciliation failed")

    # 204: acknowledge without a body so Twilio marks the callback delivered.
    return Response(status_code=204)


async def _payload(request: Request) -> dict:
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    form = await request.form()
    return {k: v for k, v in form.items()}


def _signalhouse_extract_status_and_message_id(data: dict) -> tuple[str | None, str | None]:
    """Extract status + message id from Signal House callback payloads.

    Signal House callbacks can arrive in multiple shapes. We support:
    - flat: status/messageStatus + messageId/message_id/id/_id (live delivered callback)
    - nested message object
    - insertedMessages[0].status + insertedMessages[0].statusHistory[-1]._id
    """
    message = data.get("message") if isinstance(data.get("message"), dict) else {}

    status = data.get("status") or data.get("messageStatus") or message.get("status")
    message_id = (
        data.get("messageId") or data.get("message_id") or data.get("id") or data.get("_id")
        or message.get("messageId") or message.get("message_id") or message.get("id") or message.get("_id")
    )

    inserted = data.get("insertedMessages")
    first = inserted[0] if isinstance(inserted, list) and inserted and isinstance(inserted[0], dict) else {}
    history = first.get("statusHistory")
    last = history[-1] if isinstance(history, list) and history and isinstance(history[-1], dict) else {}

    status = status or first.get("status") or last.get("status")
    message_id = (
        message_id
        or first.get("messageId") or first.get("message_id") or first.get("id")
        # first._id is the top-level message document's own Mongo _id — the
        # correct stable identifier for the live insertedMessages shape
        # (confirmed via a real Signal House send+response, 2026-07-25).
        # Deliberately checked BEFORE groupId/subgroupId: a real test proved
        # groupId is constant across unrelated messages on this account
        # (10DLC campaign/brand-level id, not per-message), so an exact-match
        # webhook lookup keyed on it would attribute one guest's delivery
        # status to a different guest's ledger row. last.get("_id") (the
        # statusHistory subdocument id) is the weakest fallback — it changes
        # on every status transition, so an id captured from it at any one
        # point in time won't reliably match a different point in time.
        or first.get("_id")
        or first.get("groupId") or first.get("subgroupId")
        or last.get("messageId") or last.get("message_id") or last.get("id") or last.get("_id")
        or data.get("batchId") or data.get("batch_id")
    )

    return (str(status) if status else None, str(message_id) if message_id else None)


def _bird_status_fields(data: dict) -> tuple[str | None, str | None, str | None]:
    # Channels subscriptions wrap the message lifecycle object in `payload`.
    # Retain support for the older flat/message shapes as well.
    payload = data.get("payload") if isinstance(data.get("payload"), dict) else data
    message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
    status = payload.get("status") or message.get("status") or payload.get("messageStatus")
    message_id = (
        payload.get("id")
        or payload.get("messageId")
        or payload.get("message_id")
        or message.get("id")
        or message.get("messageId")
        or message.get("message_id")
    )
    failure = payload.get("failure") if isinstance(payload.get("failure"), dict) else {}
    error = (
        payload.get("errorCode") or payload.get("error_code") or payload.get("error")
        or failure.get("code") or payload.get("reason")
    )
    return (
        str(status) if status else None,
        str(message_id) if message_id else None,
        str(error) if error else None,
    )


@router.post("/bird/status")
async def bird_status_callback(request: Request) -> Response:
    data = await _payload(request)
    status, message_id, error = _bird_status_fields(data)
    try:
        await reconcile_provider_status(
            provider="bird",
            provider_message_id=message_id,
            status=status,
            error_code=error,
        )
    except Exception:
        logger.exception("Bird status callback reconciliation failed")
    return Response(status_code=204)


@router.post("/clicksend/status")
async def clicksend_status_callback(request: Request) -> Response:
    data = await _payload(request)
    status = data.get("status") or data.get("message_status") or data.get("status_text")
    message_id = data.get("message_id") or data.get("messageid") or data.get("id")
    error = data.get("error_code") or data.get("error") or data.get("status_code")
    try:
        await reconcile_provider_status(
            provider="clicksend",
            provider_message_id=message_id,
            status=status,
            error_code=str(error) if error else None,
        )
    except Exception:
        logger.exception("ClickSend status callback reconciliation failed")
    return Response(status_code=204)


@router.post("/signalhouse/status")
async def signalhouse_status_callback(request: Request) -> Response:
    """Reconcile Signal House SMS/MMS delivery callbacks."""
    data = await _payload(request)
    status, message_id = _signalhouse_extract_status_and_message_id(data)
    error = data.get("errorCode") or data.get("error_code") or data.get("error")
    try:
        matched = await reconcile_provider_status(
            provider="signalhouse",
            provider_message_id=message_id,
            status=status,
            error_code=str(error) if error else None,
        )
        logger.info("Signal House callback matched=%s status=%s message_id=%s", matched, str(status or '')[:40], str(message_id or '')[:80])
        if not matched:
            logger.warning("Unmatched Signal House callback fields=%s", sorted(str(k)[:40] for k in data)[:20])
    except Exception:
        logger.exception("Signal House status callback reconciliation failed")
    return Response(status_code=204)

# One-off phone audiences belong to Communications and require no JP enrolment.
from typing import Literal
from fastapi import Depends,Query
from ..auth import require_event_member
from ..database import get_db
from .junior_broadcasts import Draft as BroadcastDraft,Send as BroadcastSend
from ..services import junior_broadcasts as phone_broadcasts

class PhoneListDraft(BroadcastDraft):
    audience:Literal['phone_list']='phone_list'
    sms_include_footer:bool=True
    sms_include_prefix:bool=True
class PhoneListSend(BroadcastSend):
    audience:Literal['phone_list']='phone_list'
    sms_include_footer:bool=True
    sms_include_prefix:bool=True

@router.get('/events/{event_id}/phone-lists/options')
async def phone_list_options(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,_,_,_=await phone_broadcasts.access(event_id,actor,db,'phone_list')
    if await phone_broadcasts.event_communications_blocked(event,db):
        from fastapi import HTTPException
        raise HTTPException(409,'Event communications are blocked')
    approved=await phone_broadcasts.templates(event,db)
    return {'practice_mode':phone_broadcasts.is_practice(event),'whatsapp_templates':[{'name':t.name,'ref':phone_broadcasts.ref(t),'body':t.body,'variables':t.variables or []} for t in approved]}

@router.post('/events/{event_id}/phone-lists/preview')
async def phone_list_preview(event_id:str,body:PhoneListDraft,db=Depends(get_db),actor=Depends(require_event_member)):
    from .junior_broadcasts import preview
    return await preview(event_id,body,db,actor)

@router.post('/events/{event_id}/phone-lists/send',status_code=201)
async def phone_list_send(event_id:str,body:PhoneListSend,db=Depends(get_db),actor=Depends(require_event_member)):
    from .junior_broadcasts import send
    return await send(event_id,body,db,actor)

async def _phone_list_batches(event_id,db,operation_id=None):
    from sqlalchemy import select,func,or_
    from ..junior_models import JuniorMessageDelivery as Delivery
    scope=[Delivery.event_id==event_id,Delivery.audience=='phone_list']
    latest=select(Delivery.operation_id).where(*scope).group_by(Delivery.operation_id).order_by(func.max(Delivery.created_at).desc()).limit(10)
    condition=Delivery.operation_id.in_(latest)
    if operation_id:condition=or_(condition,Delivery.operation_id==operation_id)
    rows=(await db.execute(select(Delivery.operation_id,Delivery.status,func.count(Delivery.id),func.min(Delivery.created_at)).where(*scope,condition).group_by(Delivery.operation_id,Delivery.status))).all()
    batches={}
    for op,status,count,created in rows:
        batch=batches.setdefault(op,{'operation_id':op,'created_at':created,'total':0,'delivered':0,'pending':0,'attention':0,'paused':0,'statuses':{}})
        batch['created_at']=min(batch['created_at'],created);batch['total']+=count;batch['statuses'][status]=count
        key='delivered' if status=='delivered' else 'pending' if status in ('queued','sending','accepted') else 'paused' if status=='paused' else 'attention'
        batch[key]+=count
    return sorted(batches.values(),key=lambda b:b['created_at'],reverse=True)

@router.get('/events/{event_id}/phone-lists/history')
async def phone_list_history(event_id:str,before_id:str|None=None,limit:int=Query(50,ge=1,le=100),operation_id:str|None=Query(None,max_length=36),delivery_status:Literal['all','delivered','pending','attention']='all',db=Depends(get_db),actor=Depends(require_event_member)):
    from ..junior_models import JuniorMessageDelivery as Delivery
    from ..services.junior_history import page
    await phone_broadcasts.access(event_id,actor,db,'phone_list')
    batches=await _phone_list_batches(event_id,db,operation_id)
    selected=operation_id or (batches[0]['operation_id'] if batches else None)
    filters=[Delivery.event_id==event_id,Delivery.audience=='phone_list',Delivery.operation_id==selected]
    if delivery_status=='delivered':filters.append(Delivery.status=='delivered')
    elif delivery_status=='pending':filters.append(Delivery.status.in_(['queued','sending','accepted']))
    elif delivery_status=='attention':filters.append(Delivery.status.notin_(['queued','sending','accepted','delivered','paused']))
    rows,cursor=await page(db,Delivery,filters,Delivery.created_at,before_id=before_id,limit=limit)
    return {'batches':batches,'operation_id':selected,'items':[{'id':r.id,'operation_id':r.operation_id,'channel':r.channel,'recipient':phone_broadcasts.masked(r.recipient),'body':r.body,'status':r.status,'error':r.error,'provider_id':r.provider_id,'created_at':r.created_at,'attempted_at':r.attempted_at} for r in rows],'next_cursor':cursor}

@router.get('/events/{event_id}/phone-lists/report')
async def phone_list_delivery_report(event_id:str,operation_id:str=Query(...,min_length=1,max_length=36),db=Depends(get_db),actor=Depends(require_event_member)):
    import csv,io
    from sqlalchemy import select
    from fastapi import HTTPException
    from ..junior_models import JuniorMessageDelivery as Delivery
    await phone_broadcasts.access(event_id,actor,db,'phone_list',write=True)
    rows=list(await db.scalars(select(Delivery).where(Delivery.event_id==event_id,Delivery.audience=='phone_list',Delivery.operation_id==operation_id).order_by(Delivery.created_at,Delivery.id)))
    if not rows:raise HTTPException(404,'Delivery batch not found in this event')
    out=io.StringIO();writer=csv.writer(out);writer.writerow(['Recipient','Channel','Status','Submitted (UTC)','Attempted (UTC)','Provider message ID','Error'])
    def safe(value):
        value=str(value or '')
        return "'"+value if value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')) else value
    for r in rows:writer.writerow([safe(r.recipient),r.channel,'Accepted (delivery unconfirmed)' if r.status=='accepted' else r.status,str(r.created_at),str(r.attempted_at or ''),safe(r.provider_id),safe(r.error)])
    return {'filename':'festio-delivery-'+operation_id[:8]+'.csv','csv':'\ufeff'+out.getvalue(),'count':len(rows)}

@router.get('/events/{event_id}/phone-lists/requests/{request_id}')
async def phone_list_submission_status(event_id:str,request_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    from fastapi import HTTPException
    from ..junior_models import JuniorAudit
    from ..services.junior_team import operation_id
    await phone_broadcasts.access(event_id,actor,db,'phone_list')
    if not 8<=len(request_id)<=80:raise HTTPException(422,'Invalid submission reference')
    identity=operation_id(event_id,'junior_broadcast',request_id)
    row=await db.get(JuniorAudit,identity)
    if not row or row.event_id!=event_id:return {'found':False}
    result=(row.detail or {}).get('result') or {}
    from sqlalchemy import select
    from ..junior_models import JuniorMessageDelivery as Delivery
    linked=await db.scalar(select(Delivery.id).where(Delivery.event_id==event_id,Delivery.audience=='phone_list',Delivery.operation_id==identity).limit(1))
    if not linked:return {'found':False}
    return {'found':bool(result.get('operation_id')),'result':result if result.get('operation_id') else None}
