"""Stable, event-scoped cursors for the operational history screens."""
from fastapi import HTTPException
from sqlalchemy import select, and_, or_


async def page(db, model, scope, timestamp, *, before_id=None, limit=100):
    query = select(model).where(*scope)
    if before_id:
        previous = await db.scalar(query.where(model.id == before_id))
        if not previous:
            raise HTTPException(404, 'History position not found in this record')
        instant = getattr(previous, timestamp.key)
        query = query.where(or_(timestamp < instant,
                                and_(timestamp == instant, model.id < previous.id)))
    rows = list((await db.scalars(query.order_by(timestamp.desc(), model.id.desc())
                                 .limit(limit + 1))).all())
    return rows[:limit], rows[limit - 1].id if len(rows) > limit else None


def correction_details(notes):
    """Expose real edits separately from import metadata, without leaking source notes."""
    import json
    try:
        value=json.loads(notes) if notes else None
    except (TypeError,ValueError):
        return None,None
    if not isinstance(value,dict):return None,None
    if isinstance(value.get('before'),dict) and isinstance(value.get('after'),dict):
        def fields(item):
            return {key:v for key,v in item.items() if key in ('name','classroom','age_group') and (v is None or isinstance(v,str))}
        return {'before':fields(value['before']),'after':fields(value['after']),'reason':value.get('reason') if isinstance(value.get('reason'),str) else ''},None
    if isinstance(value.get('source'),str) and value.get('participant_id'):
        return None,'roster_import'
    return None,None
