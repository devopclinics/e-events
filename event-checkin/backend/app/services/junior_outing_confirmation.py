"""Targeted administrator payment reviews; source history and custody stay separate."""
from datetime import datetime,timezone,timedelta
from fastapi import HTTPException
from sqlalchemy import select
from ..junior_models import JuniorChild,JuniorOuting,JuniorOutingMember
from . import junior_outing_source as source_service


def reviewed_payment(data,child,row):
    saved=(data.get('payment_confirmations') or {}).get(child.id)
    if not isinstance(saved,dict):return None
    binding={'reference':child.reference,'guest_id':child.guest_id,'name':source_service.identity(child.name),'source_url':data.get('url'),'outing_id':data.get('outing_id'),'source_payment_status':source_service.normal(row['payment_status'])}
    return saved if all(saved.get(k)==v for k,v in binding.items()) else None


async def review(event,source,child_id,db):
    if not source or not source.data.get('url'):raise HTTPException(409,'Connect an outing source first')
    data=source.data
    child=await db.get(JuniorChild,child_id)
    if not child or child.event_id!=event.id or child.retired_at:raise HTTPException(404,'Active child not found in this event')
    report=await source_service.preview(event,source,db)
    matches=[r for r in report['items'] if r.get('child_id')==child_id]
    item=matches[0] if len(matches)==1 else None
    outing=await db.get(JuniorOuting,data.get('outing_id')) if data.get('outing_id') else None
    if outing and outing.event_id!=event.id:outing=None
    member=await db.get(JuniorOutingMember,(outing.id,child_id)) if outing else None
    try:
        checked=datetime.fromisoformat(data.get('last_checked_at') or '')
        if checked.tzinfo:checked=checked.astimezone(timezone.utc).replace(tzinfo=None)
    except (ValueError,TypeError):checked=datetime.min
    reason=None
    if not data.get('enabled') or not data.get('paid_authorizes'):reason='Resume the confirmed payment-authorizes-outing source first'
    elif data.get('last_error') or checked<datetime.utcnow()-timedelta(seconds=180):reason='Refresh the outing source before confirming payment'
    elif not outing or outing.closed:reason='Select an open linked outing first'
    elif member and (member.departed_at or member.returned_at):reason='Departure history already exists; use the outing reconciliation workflow'
    elif not item:reason='This child has no unique entry in the outing source'
    elif item['kind'] not in ('eligible','pending','review'):reason=item['reason'] or 'Resolve identity and age-group matching first'
    fingerprint=source_service.digest({'child':(child.id,child.guest_id,child.name,child.reference,child.age_group,child.retired_at),'source':(data.get('url'),data.get('allowed_groups'),data.get('enabled'),data.get('paid_authorizes')),'item':item,'outing':(outing.id,outing.name,outing.outing_date,outing.closed) if outing else None,'member':(member.source_managed,member.source_authorized,member.source_reference,member.departed_at,member.returned_at) if member else None,'review':(data.get('payment_confirmations') or {}).get(child_id)})
    return {'child_id':child.id,'name':child.name,'reference':child.reference,'outing_id':outing.id if outing else None,'outing_name':outing.name if outing else None,'outing_date':outing.outing_date if outing else None,'source_payment_status':item['payment_status'] if item else None,'can_confirm':reason is None,'blocked_reason':reason,'fingerprint':fingerprint,'sheet_unchanged':True},child,outing,item,member
