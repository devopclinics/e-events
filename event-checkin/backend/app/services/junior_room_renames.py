"""Atomic, reviewed classroom renames. Attendance and sent communications are history."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import uuid
from fastapi import HTTPException
from sqlalchemy import select
from ..models import EventTeamGroup, EventTeamGroupMember
from ..junior_models import (JuniorAudit, JuniorChild, JuniorVolunteerProfile, JuniorVolunteerShift,
    JuniorVolunteerNotice, JuniorVolunteerHandover, JuniorInventory, JuniorInventoryEntry,
    JuniorScheduleState, JuniorVolunteerMessage)
from .junior_rooms import support_rooms


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()


def canonical_rows(event, rows):
    aliases=(event.setup_preferences or {}).get('junior_classroom_aliases',{})
    return [{**r,'classroom':aliases.get(str(r.get('classroom') or '').strip(),str(r.get('classroom') or '').strip())} for r in rows]


def validate_new_names(event,names):
    aliases=(event.setup_preferences or {}).get('junior_classroom_aliases',{})
    if any(name in aliases for name in names):
        raise HTTPException(409,'This name was renamed earlier. Use the current classroom name, or Rename classroom to change it back.')


def mapped_rooms(values, mapping):
    return list(dict.fromkeys(mapping.get(v,v) for v in (values or [])))


def current_refs(value, mapping):
    """Change structured room fields only; never free text or historical snapshots."""
    if isinstance(value,list):return [current_refs(v,mapping) for v in value]
    if not isinstance(value,dict):return value
    out={}
    for key,item in value.items():
        if key in ('classroom','handover_classroom') and isinstance(item,str):out[key]=mapping.get(item,item)
        elif key=='classrooms' and isinstance(item,list):out[key]=mapped_rooms(item,mapping)
        elif key=='handover_classrooms' and isinstance(item,dict):out[key]={k:mapping.get(v,v) for k,v in item.items()}
        else:out[key]=current_refs(item,mapping)
    return out


def serial(row):return {c.key:getattr(row,c.key) for c in row.__table__.columns}


async def plan(event,cfg,db,changes):
    before=list(cfg.classrooms or []) if cfg else []
    mapping={}
    merges=set()
    for change in changes:
        source=change['source'];target=change['target'].strip()
        if source not in before:raise HTTPException(409,'Choose an existing classroom. Reload saved classrooms first.')
        if not target or len(target)>100 or source==target:raise HTTPException(400,'Enter a different classroom name of 1–100 characters')
        if source in mapping:raise HTTPException(400,'Select each original classroom once')
        mapping[source]=target
        if change.get('merge_empty'):merges.add(source)
    if not mapping:raise HTTPException(400,'Choose at least one classroom to rename')
    if set(mapping)&set(mapping.values()):raise HTTPException(400,'Use a temporary classroom name when swapping two identical names, then rename again')
    if len({t.casefold() for t in mapping.values()})!=len(mapping):raise HTTPException(400,'Choose distinct new classroom names')
    if {t.casefold() for t in mapping.values()}&{v.casefold() for v in support_rooms(event)}:raise HTTPException(409,'A classroom cannot use a support room name')
    after=mapped_rooms(before,mapping)
    if len({v.casefold() for v in after})!=len(after):raise HTTPException(409,'Another classroom already uses this name; use its exact name to merge an empty duplicate')
    models=[JuniorChild,JuniorVolunteerProfile,JuniorVolunteerShift,JuniorVolunteerNotice,JuniorVolunteerHandover,JuniorInventory,EventTeamGroup,EventTeamGroupMember,JuniorVolunteerMessage]
    loaded={}
    for model in models:
        statement=select(model).where(model.event_id==event.id)
        if model is JuniorChild:statement=statement.where(model.retired_at.is_(None))
        if model is EventTeamGroup:statement=statement.where(model.domain=='junior',model.kind=='classroom',model.archived.is_(False))
        if model is EventTeamGroupMember:statement=statement.where(model.domain=='junior',model.kind=='classroom')
        loaded[model]=list((await db.scalars(statement.with_for_update().execution_options(populate_existing=True))).all())
    state=await db.scalar(select(JuniorScheduleState).where(JuniorScheduleState.event_id==event.id).with_for_update().execution_options(populate_existing=True))
    inventory_ids=[i.id for i in loaded[JuniorInventory]]
    entries=list((await db.scalars(select(JuniorInventoryEntry).where(JuniorInventoryEntry.item_id.in_(inventory_ids)).with_for_update())).all()) if inventory_ids else []
    now=datetime.utcnow()
    children=[c for c in loaded[JuniorChild] if c.classroom in mapping]
    profiles=[p for p in loaded[JuniorVolunteerProfile] if set(p.classrooms or [])&set(mapping)]
    shifts=[s for s in loaded[JuniorVolunteerShift] if (s.plan or {}).get('classroom') in mapping and s.ends_at>now and not s.checked_in_at]
    shift_ids={s.id for s in shifts}
    notices=[n for n in loaded[JuniorVolunteerNotice] if n.shift_id in shift_ids]
    blockers=[]
    if any(c.location not in ('not_arrived','released') for c in children):blockers.append('Finish child pickup before renaming an occupied classroom.')
    if any(s.checked_in_at and not s.checked_out_at and (s.plan or {}).get('classroom') in mapping for s in loaded[JuniorVolunteerShift]):blockers.append('Finish staff checkout and handover before renaming this classroom.')
    if any(h.classroom in mapping and h.status=='pending' for h in loaded[JuniorVolunteerHandover]):blockers.append('Complete pending handovers before renaming this classroom.')
    if any(n.status=='sending' for n in notices):blockers.append('A shift reminder is being sent. Wait for it to finish before renaming.')
    if any(m.status in ('queued','sending','paused','setup_required') and any(room in m.body for room in mapping) for m in loaded[JuniorVolunteerMessage]):blockers.append('A staff message still contains this room name. Finish or cancel the queued message first.')
    from .junior_inventory import allocations
    for item in loaded[JuniorInventory]:
        outstanding,_=allocations(item,[e for e in entries if e.item_id==item.id])
        if any(a['classroom'] in mapping and a['outstanding']>0 for a in outstanding):blockers.append('Return outstanding classroom stock before renaming. Inventory history is retained.')
    prefs=deepcopy(event.setup_preferences or {})
    programme=prefs.get('junior_programme',{})
    groups=programme.get('groups',[])
    for source,target in mapping.items():
        if target not in before:continue
        if source not in merges:raise HTTPException(409,'This name already exists. Confirm that the destination is an empty duplicate to merge it.')
        occupied=any(c.classroom==target for c in loaded[JuniorChild]) or any(target in (p.classrooms or []) for p in loaded[JuniorVolunteerProfile]) or any((s.plan or {}).get('classroom')==target and s.ends_at>now for s in loaded[JuniorVolunteerShift]) or any(i.storage_location==target for i in loaded[JuniorInventory]) or any(target in (g.definition or {}).get('classrooms',[]) for g in loaded[EventTeamGroup]) or any(target in (m.baseline or {}).get('classrooms',[]) or target in (m.applied or {}).get('classrooms',[]) for m in loaded[EventTeamGroupMember])
        occupied=occupied or any(r.get('classroom')==target for key in ('source_rows','draft_rows','rows') for r in ((state.data or {}).get(key,[]) if state else []))
        for item in loaded[JuniorInventory]:
            allocations_for_item,_=allocations(item,[e for e in entries if e.item_id==item.id])
            occupied=occupied or any(a['classroom']==target and a['outstanding']>0 for a in allocations_for_item)
        if occupied:raise HTTPException(409,'The destination classroom is in use. Choose a new name instead of merging assignments.')
        if any(target in g.get('classrooms',[]) and source not in g.get('classrooms',[]) for g in groups):raise HTTPException(409,'The destination belongs to another programme group. Review that mapping first.')
    counts={'children':len(children),'staff_profiles':len(profiles),'future_shifts':len(shifts),'team_groups':sum(current_refs(g.definition,mapping)!=g.definition or g.name in mapping for g in loaded[EventTeamGroup]),'team_memberships':sum(current_refs(m.baseline,mapping)!=m.baseline or current_refs(m.applied,mapping)!=m.applied for m in loaded[EventTeamGroupMember]),'inventory_locations':sum(i.storage_location in mapping for i in loaded[JuniorInventory])}
    fingerprint=digest({'changes':changes,'selected_shifts':sorted(shift_ids),'blockers':blockers,'classrooms':before,'preferences':prefs,'records':{m.__name__:sorted([serial(r) for r in rows],key=lambda v:str(v.get('id',v.get('event_user_id')))) for m,rows in loaded.items()},'schedule':state.data if state else None,'inventory_entries':[serial(e) for e in entries]})
    report={'fingerprint':fingerprint,'before':before,'classrooms':after,'changes':[{'source':s,'target':t} for s,t in mapping.items()],'counts':counts,'blockers':list(dict.fromkeys(blockers))}
    return report,(mapping,loaded,state,children,profiles,shifts,notices,prefs)


async def apply(event,cfg,db,actor,changes,fingerprint,request_id):
    audit_id=str(uuid.uuid5(uuid.NAMESPACE_URL,f'junior-room-rename:{event.id}:{request_id}'))
    prior=await db.get(JuniorAudit,audit_id)
    signature=digest(changes)
    if prior:
        if prior.detail.get('signature')!=signature:raise HTTPException(409,'This request was already used for a different rename')
        return prior.detail['result']
    report,data=await plan(event,cfg,db,changes)
    if report['fingerprint']!=fingerprint:raise HTTPException(409,'Assignments changed after the preview. Preview the rename again.')
    if report['blockers']:raise HTTPException(409,' '.join(report['blockers']))
    mapping,loaded,state,children,profiles,shifts,notices,prefs=data
    now=datetime.utcnow()
    cfg.classrooms=report['classrooms']
    for c in children:c.classroom=mapping[c.classroom];c.version+=1;c.updated_at=now
    for p in profiles:p.classrooms=mapped_rooms(p.classrooms,mapping);p.version+=1;p.updated_at=now
    old_versions={s.id:s.version for s in shifts}
    for s in shifts:s.plan={**s.plan,'classroom':mapping[s.plan['classroom']]};s.version+=1;s.updated_by=actor.id
    for n in notices:
        if n.generation==old_versions[n.shift_id] and n.status in ('scheduled','paused','setup_required') and not n.attempted_at:
            n.generation+=1;n.body=None
    for g in loaded[EventTeamGroup]:
        value=current_refs(g.definition,mapping)
        if value!=g.definition or g.name in mapping:
            g.definition=value;g.name=mapping.get(g.name,g.name);g.version+=1;g.last_preview_token=None;g.updated_at=now
    for m in loaded[EventTeamGroupMember]:m.baseline=current_refs(m.baseline,mapping);m.applied=current_refs(m.applied,mapping)
    for i in loaded[JuniorInventory]:
        if i.storage_location in mapping:i.storage_location=mapping[i.storage_location];i.version+=1
    programme=prefs.get('junior_programme')
    if isinstance(programme,dict):
        value=current_refs(programme,mapping)
        if value!=programme:value['revision']=programme.get('revision',0)+1;prefs['junior_programme']=value
    if 'junior_outing_teams' in prefs:
        prefs['junior_outing_teams']=current_refs(prefs['junior_outing_teams'],mapping)
        prefs['junior_outing_teams']['version']=prefs['junior_outing_teams'].get('version',0)+1
    aliases={old:mapping.get(target,target) for old,target in prefs.get('junior_classroom_aliases',{}).items()}
    aliases.update(mapping)
    prefs['junior_classroom_aliases']={old:target for old,target in aliases.items() if old not in cfg.classrooms and target in cfg.classrooms}
    event.setup_preferences=prefs
    if state:
        value=deepcopy(state.data or {})
        for key in ('source_rows','draft_rows','rows','outing_teams'):
            if key in value:value[key]=current_refs(value[key],mapping)
        for entry in value.get('applied',{}).values():
            if entry.get('id') in old_versions:entry['version']=old_versions[entry['id']]+1
        value['draft_revision']=value.get('draft_revision',0)+1
        value['draft_updated_at']=now.isoformat()+'Z'
        value['last_applied_fingerprint']=None
        value['source_fingerprint']=None
        state.data=value
    result={**report,'request_id':request_id}
    db.add(JuniorAudit(id=audit_id,event_id=event.id,actor_id=actor.id,action='classrooms_renamed',detail={'signature':signature,'result':result}))
    await db.flush()
    return result
