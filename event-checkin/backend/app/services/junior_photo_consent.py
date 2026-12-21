"""Guardian photography choices, stored as immutable event-scoped audit records.

No roster import or attendance action grants consent. Missing records fail closed.
"""
import hashlib,json
from sqlalchemy import select
from ..junior_models import JuniorAudit

CHOICES={'declined':'No photos or video','internal':'Internal event records only','public':'Internal records and public sharing','not_recorded':'Not recorded — no photos or video'}
DEFAULT_WORDING='May we photograph or film your child during JP activities? Internal event records are restricted to authorized event staff. Public sharing includes Festio and event organizer websites, social media and promotional materials. Your choice will not affect participation. You can change or withdraw permission with the JP desk.'

def policy(event):
    prefs=event.setup_preferences or {}
    wording=prefs.get('junior_photo_consent_wording') or DEFAULT_WORDING
    return {'enabled':bool(prefs.get('junior_photo_consent_enabled',False)),'wording':wording,'revision':hashlib.sha256(wording.encode()).hexdigest()}

def snapshot(row=None,detail=False):
    d=(row.detail or {}) if row else {};choice=d.get('choice','not_recorded')
    if choice not in CHOICES:choice='not_recorded'
    result={'choice':choice,'label':CHOICES[choice],'internal_allowed':choice in ('internal','public'),'public_allowed':choice=='public','recorded_at':row.created_at.isoformat()+'Z' if row else None}
    if detail and row:
        result.update(guardian_name=d.get('guardian_name'),contact_id=d.get('contact_id'),recorded_by=row.actor_id,wording=d.get('wording'),policy_revision=d.get('policy_revision'))
    return result

async def records(db,event_id):
    rows=(await db.scalars(select(JuniorAudit).where(JuniorAudit.event_id==event_id,JuniorAudit.action=='photo_consent').order_by(JuniorAudit.created_at,JuniorAudit.id))).all()
    return latest(rows)

def latest(rows):
    result={}
    for row in rows:
        if row.action=='photo_consent' and (row.detail or {}).get('child_id'):result[row.detail['child_id']]=row
    return result
