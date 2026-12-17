"""Reviewed event-local groups. Existing grants are materialized for all legacy readers.

Multiple Juniors memberships combine with conservative scope. No notifications,
organization grants, section changes or shift publication occur here.
"""
import hashlib,json,uuid
from copy import deepcopy
from datetime import datetime
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import BaseModel,Field,field_validator
from sqlalchemy import select
from ..auth import require_event_member,require_event_org_admin,_org_role
from ..database import get_db
from ..models import Event,EventUser,User,EventTeamGroup as Group,EventTeamGroupMember as Member,Task,StaffAccessAudit
from ..junior_models import JuniorConfig,JuniorVolunteerProfile as Profile,JuniorVolunteerShift as Shift,JuniorAudit
from ..services import junior_permissions as jp
from ..staff_permissions import access_profile_patch,access_profiles

router=APIRouter(prefix='/{event_id}/team-groups')
MAIN_FIELDS=['event_role','access_level','feature_permissions','can_view_guests','can_manage_guests','can_view_dashboard','can_manage_menu','can_reassign_seats','can_view_planner','can_manage_planner_tasks','can_manage_planner_budget','can_manage_planner_vendors','can_manage_planner_documents','can_manage_planner_runsheet']

class Definition(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    domain:Literal['junior','event']='junior'
    kind:Literal['access','classroom','task']='access'
    linked_access_group_id:str|None=Field(default=None,max_length=36)
    profile:str|None=None
    permissions:list[jp.Permission]|None=None
    scope:Literal['all','assigned']='all'
    read_only:bool=False
    classrooms:list[str]=Field(default_factory=list,max_length=30)
    tasks:list[str]=Field(default_factory=list,max_length=20)
    @field_validator('name')
    @classmethod
    def name_text(cls,v):
        if not v.strip():raise ValueError('Give this group a name')
        return v.strip()
    @field_validator('tasks')
    @classmethod
    def task_text(cls,v):
        if any(not x.strip() or len(x)>255 for x in v):raise ValueError('Use task titles of 1–255 characters')
        return list(dict.fromkeys(x.strip() for x in v))

class Change(Definition):
    id:str|None=None
    version:int=0
    member_ids:list[str]=Field(default_factory=list,max_length=100)
    archive:bool=False
    preview_token:str|None=None

async def context(event_id,domain,actor,db,request):
    # Serialize only this event's group edits and canonical permission changes.
    event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update())
    if not event:raise HTTPException(404,'Event not found')
    if domain=='junior':
        from .junior_team import context as junior_context
        await junior_context(event_id,actor,db,admin=True,write=True)
    else:await require_event_org_admin(event_id=event_id,db=db,user=actor)
    return event

def group_out(g,members):return {'id':g.id,'name':g.name,'domain':g.domain,'kind':g.kind,'version':g.version,'archived':g.archived,**(g.definition or {}),'member_ids':[m.event_user_id for m in members if m.group_id==g.id]}

async def listed(event_id,domain,db):
    groups=(await db.scalars(select(Group).where(Group.event_id==event_id,Group.domain==domain,Group.archived.is_(False)).order_by(Group.name))).all()
    members=(await db.scalars(select(Member).where(Member.event_id==event_id,Member.domain==domain))).all()
    return [group_out(g,members) for g in groups]

@router.get('')
async def list_groups(event_id:str,request:Request,domain:Literal['junior','event']='junior',actor=Depends(require_event_member),db=Depends(get_db)):
    await context(event_id,domain,actor,db,request)
    return {'groups':await listed(event_id,domain,db),'profiles':jp.profiles() if domain=='junior' else access_profiles()}

async def validate(event,body,cfg):
    if body.domain=='event' and body.kind=='classroom':raise HTTPException(422,'Classroom groups belong in Festio Juniors')
    if body.kind=='classroom':
        if not body.classrooms or not set(body.classrooms).issubset(set(cfg.classrooms or [])):raise HTTPException(422,'Choose configured classrooms')
        return {'classrooms':list(dict.fromkeys(body.classrooms)), 'linked_access_group_id':body.linked_access_group_id}
    if body.kind=='task':
        if not body.tasks:raise HTTPException(422,'Add at least one task')
        return {'tasks':body.tasks}
    if body.domain=='event':
        patch=access_profile_patch(body.profile)
        return {'profile':body.profile,'grant':patch}
    preset=next((p for p in jp.profiles() if p['id']==body.profile),None)
    if not preset:raise HTTPException(422,'Choose a Juniors access role')
    permissions=body.permissions if body.permissions is not None else preset['permissions']
    grant={**jp.entry(preset['role'],permissions),'scope':body.scope,'read_only':body.read_only,'profile':body.profile,'schema':2}
    if grant['role']=='admin' and (body.scope!='all' or body.read_only):raise HTTPException(422,'JP Admin needs all classrooms and editing access')
    if 'export_reports' in permissions and 'reports' not in permissions and grant['role']!='admin':raise HTTPException(422,'Enable report viewing before report downloads')
    if body.scope=='assigned' and set(permissions)-{'roster','checkin','dropoff','pickup','movements','attention','support'}:raise HTTPException(422,'Use all classrooms for event-wide tools')
    return {'profile':body.profile,'permissions':permissions,'scope':body.scope,'read_only':body.read_only,'grant':grant}

def snapshot(domain,kind,eu,cfg,p):
    if kind=='access':return {'grant':deepcopy((cfg.staff or {}).get(eu.user_id))} if domain=='junior' else {k:deepcopy(getattr(eu,k)) for k in MAIN_FIELDS}
    if kind=='classroom':return {'classrooms':list(p.classrooms or []) if p else []}
    return {}

def main_grant(patch):
    policy=patch['feature_permissions'];value={**patch}
    for field,feature in [('can_view_guests','guests'),('can_manage_guests','guests'),('can_view_dashboard','overview'),('can_manage_menu','menu'),('can_reassign_seats','seating'),('can_view_planner','planner')]:
        value[field]=policy.get(feature) in ('view','manage') if field in ('can_view_guests','can_view_dashboard','can_view_planner') else policy.get(feature)=='manage'
    for field in MAIN_FIELDS:
        if field.startswith('can_manage_planner_'):value[field]=policy.get('planner')=='manage'
    return value

def combined_junior_grant(grants):
    """Group-only grants; readonly contributions never authorize operational writes.

    One materialized scope is shared by legacy readers, so assigned scope wins.
    Direct access is restored only after the final group is removed.
    """
    if any(g.get('role')=='admin' for g in grants):
        return {**jp.entry('admin'),'scope':'all','read_only':False,'schema':2,'profile':'combined_groups'}
    writable=[g for g in grants if not g.get('read_only')]
    permissions=set().union(*(set(g.get('permissions',[])) if not g.get('read_only') else set(g.get('permissions',[])) & {'roster','reports'} for g in grants))
    return {**jp.entry('volunteer',sorted(permissions)), 'scope':'assigned' if any(g.get('scope')=='assigned' for g in grants) else 'all', 'read_only':not writable,'schema':2,'profile':'combined_groups'}

async def plan(event,body,db,rooms_override=None):
    group=await db.get(Group,body.id) if body.id else None
    if body.id and (not group or group.event_id!=event.id or group.domain!=body.domain):raise HTTPException(404,'Group not found')
    if group and (group.version!=body.version or group.archived):raise HTTPException(409,'This group changed. Reopen it before saving.')
    if group and group.kind!=body.kind:raise HTTPException(422,'Create a separate group to change its type')
    if body.archive and not group:raise HTTPException(422,'Save a group before archiving it')
    duplicate=await db.scalar(select(Group.id).where(Group.event_id==event.id,Group.domain==body.domain,Group.archived.is_(False),Group.name==body.name))
    if duplicate and (not group or duplicate!=group.id):raise HTTPException(409,'Use a different group name')
    cfg=await db.scalar(select(JuniorConfig).where(JuniorConfig.event_id==event.id).with_for_update()) if body.domain=='junior' else None
    if body.domain=='junior' and not cfg:raise HTTPException(409,'Set up Festio Juniors first')
    definition=await validate(event,body,cfg)
    members=(await db.scalars(select(Member).where(Member.event_id==event.id,Member.domain==body.domain,Member.kind==body.kind))).all()
    old={m.event_user_id:m for m in members if group and m.group_id==group.id}
    desired=set(body.member_ids) if not body.archive else set()
    if len(desired)!=len(body.member_ids) and not body.archive:raise HTTPException(422,'Select each person once')
    ids=sorted(desired|set(old))
    rows=(await db.execute(select(EventUser,User).join(User,User.id==EventUser.user_id).where(EventUser.event_id==event.id,EventUser.id.in_(ids)).with_for_update())).all() if ids else []
    if len(rows)!=len(ids):raise HTTPException(404,'A selected person no longer belongs to this event')
    profiles={p.event_user_id:p for p in (await db.scalars(select(Profile).where(Profile.event_id==event.id,Profile.event_user_id.in_(ids)).with_for_update())).all()} if ids else {}
    group_rows={g.id:g for g in (await db.scalars(select(Group).where(Group.event_id==event.id,Group.domain==body.domain,Group.archived.is_(False)))).all()}
    changes=[];runtime=[]
    for eu,user in rows:
        p=profiles.get(eu.id);membership=old.get(eu.id);current=snapshot(body.domain,body.kind,eu,cfg,p)
        if not user.is_active:raise HTTPException(409,'Remove suspended accounts from the selection')
        if body.domain=='junior' and user.id not in (cfg.staff or {}) and not (eu.event_role=='manager' and not eu.guest_service_scoped):raise HTTPException(409,'Add selected people to the Juniors team first')
        siblings=[m for m in members if m.event_user_id==eu.id and m.group_id in group_rows and (not group or m.group_id!=group.id)]
        other=next(iter(siblings),None)
        if body.domain=='event' and other and eu.id in desired:raise HTTPException(409,f'{user.name} already belongs to another {body.kind} group. Remove that membership first.')
        if any(current!=m.applied for m in ([membership] if membership else [])+siblings) and body.kind!='task':raise HTTPException(409,f'{user.name} has custom changes outside this group. Restore the group settings before changing membership.')
        after=({'grant':definition['grant']} if body.domain=='junior' else main_grant(definition['grant'])) if body.kind=='access' else {'classrooms':definition['classrooms']} if body.kind=='classroom' else {}
        baseline=deepcopy((membership or other).baseline if membership or other else current)
        if eu.id not in desired:after=baseline
        if body.domain=='junior' and body.kind in ('access','classroom'):
            definitions=[group_rows[m.group_id].definition for m in siblings]+([definition] if eu.id in desired else [])
            if definitions:
                if body.kind=='access':
                    grants=[d['grant'] for d in definitions]
                    after={'grant':deepcopy(grants[0]) if len(grants)==1 else combined_junior_grant(grants)}
                else:after={'classrooms':sorted(set(room for d in definitions for room in d.get('classrooms',[])))}

        if body.kind=='access':
            inherited=user.is_platform_superadmin or await _org_role(user,event.org_id,db) in ('owner','admin') or (body.domain=='junior' and eu.event_role=='manager' and not eu.guest_service_scoped)
            if inherited:raise HTTPException(409,f'{user.name} has inherited administrator access. Keep administrators outside access groups.')
            if eu.guest_service_scoped:raise HTTPException(409,'Scoped Guest Services staff keep their separate access controls')
            if body.domain=='event' and event.junior_program_enabled and after.get('event_role')=='manager' and eu.event_role!='manager':raise HTTPException(409,'Manage Juniors access in Festio Juniors before granting manager access')
            if body.domain=='junior' and isinstance(after.get('grant'),dict) and after['grant'].get('scope')=='assigned' and not ((rooms_override or {}).get(eu.id,p.classrooms if p else [])):raise HTTPException(409,f'Assign classrooms to {user.name} before limiting access')
        active=await db.scalar(select(Shift.id).where(Shift.event_id==event.id,Shift.event_user_id==eu.id,Shift.checked_in_at.is_not(None),Shift.checked_out_at.is_(None))) if body.domain=='junior' and body.kind!='task' else None
        if active and current!=after:raise HTTPException(409,'Finish the active shift handover before changing group access or classrooms')
        if body.kind=='classroom' and not after.get('classrooms') and isinstance((cfg.staff or {}).get(user.id),dict) and cfg.staff[user.id].get('scope')=='assigned':raise HTTPException(409,'This person needs an assigned classroom. Update access scope before removing their last classroom.')
        task_state=[]
        for tid in membership.task_ids if membership else []:
            task=await db.scalar(select(Task).where(Task.id==tid).with_for_update())
            if task:task_state.append([tid,task.title,task.assignee_user_id,task.status,str(task.updated_at)])
        item={'event_user_id':eu.id,'name':p.name if p else user.name,'action':'remove' if eu.id not in desired else 'update' if membership else 'add','before':current,'after':after,'baseline':baseline,'coexisting_groups':[{'id':m.group_id,'name':group_rows[m.group_id].name,'version':group_rows[m.group_id].version} for m in siblings],'tasks':definition.get('tasks',[]),'task_state':task_state,'version':p.version if p else 0,'event_version':str(eu.updated_at)}
        changes.append(item);runtime.append((eu,user,p,membership,item))
    changes.sort(key=lambda c:c['event_user_id'])
    payload={'group':body.model_dump(exclude={'preview_token'}),'changes':changes,'definition':definition}
    token=hashlib.sha256(json.dumps(payload,sort_keys=True,default=str).encode()).hexdigest()
    return group,cfg,definition,changes,runtime,token

async def reviewed_plan(event,body,db):
    primary=await plan(event,body,db);linked=None
    if body.linked_access_group_id and not body.archive:
        if body.domain!='junior' or body.kind!='classroom':raise HTTPException(422,'Link access groups from a Juniors classroom group only')
        access=await db.get(Group,body.linked_access_group_id)
        if not access or access.event_id!=event.id or access.domain!='junior' or access.kind!='access' or access.archived:raise HTTPException(422,'Choose an active Juniors access group from this event')
        if not body.archive:
            members=(await db.scalars(select(Member).where(Member.group_id==access.id))).all()
            linked_body=Change(**{**group_out(access,members),'member_ids':sorted(set(body.member_ids)|{m.event_user_id for m in members})})
            projected={item['event_user_id']:item['after']['classrooms'] for item in primary[3]}
            linked=(linked_body,await plan(event,linked_body,db,rooms_override=projected))
    token=hashlib.sha256(json.dumps([primary[-1],linked[1][-1] if linked else None]).encode()).hexdigest()
    return primary,linked,token

@router.post('/preview')
async def preview(event_id:str,body:Change,request:Request,actor=Depends(require_event_member),db=Depends(get_db)):
    event=await context(event_id,body.domain,actor,db,request)
    primary,linked,token=await reviewed_plan(event,body,db)
    return {'preview_token':token,'changes':primary[3],'definition':primary[2],
            'linked_access':{'id':linked[0].id,'name':linked[0].name,'changes':linked[1][3]} if linked else None,
            'messages_sent':0,'note':'Juniors groups combine permissions, classrooms and tasks. Assigned-classroom scope takes priority; read-only groups do not grant operational writes. Removing a group retains other memberships; removing the last restores direct settings. Linked access adds selected people to the access group; removing a classroom membership or changing the link does not remove access membership. Manage access removals in the access group. No shifts or messages are created.'}

@router.post('/save')
async def save(event_id:str,body:Change,request:Request,actor=Depends(require_event_member),db=Depends(get_db)):
    event=await context(event_id,body.domain,actor,db,request)
    if body.preview_token:
        previous=await db.scalar(select(Group).where(Group.event_id==event_id,Group.domain==body.domain,Group.last_preview_token==body.preview_token))
        if previous:
            if previous.last_request!=body.model_dump(exclude={'preview_token'}):raise HTTPException(409,'Review the changed group before saving.')
            return {'id':previous.id,'version':previous.version,'messages_sent':0,'already_saved':True}
    primary,linked,token=await reviewed_plan(event,body,db)
    if not body.preview_token or body.preview_token!=token:raise HTTPException(409,'The group or a member changed. Review the latest changes before saving.')
    result=await apply_group(event,body,actor,db,primary,reviewed_token=token)
    if linked:
        await apply_group(event,linked[0],actor,db,linked[1])
    await db.commit()
    return result

async def apply_group(event,body,actor,db,planned,reviewed_token=None):
    group,cfg,definition,changes,runtime,token=planned
    if not group:
        group=Group(id=str(uuid.uuid4()),event_id=event.id,domain=body.domain,kind=body.kind,name=body.name,definition=definition,version=0);db.add(group)
    group.name=body.name;group.definition=definition;group.last_preview_token=reviewed_token or token;group.last_request=body.model_dump(exclude={'preview_token'});group.version+=1;group.archived=body.archive;group.updated_at=datetime.utcnow()
    await db.flush()
    for eu,user,p,membership,item in runtime:
        remove=item['action']=='remove'
        if not membership:
            membership=Member(event_id=event.id,group_id=group.id,event_user_id=eu.id,domain=body.domain,kind=body.kind,baseline=item['baseline'],applied={},task_ids=[]);db.add(membership)
        if body.kind=='access':
            if body.domain=='junior':
                staff=dict(cfg.staff or {})
                if item['after']['grant'] is None:staff.pop(user.id,None)
                else:staff[user.id]=item['after']['grant']
                cfg.staff=staff
            else:
                before={key:deepcopy(getattr(eu,key)) for key in MAIN_FIELDS}
                for key,value in item['after'].items():setattr(eu,key,value)
                db.add(StaffAccessAudit(event_id=event.id,actor_id=actor.id,subject_id=user.id,scope='event_group',before=before,after=item['after']))
        if body.domain=='junior' and body.kind in ('access','classroom'):
            if not p:p=Profile(event_user_id=eu.id,event_id=event.id,name=user.name,classrooms=[]);db.add(p)
            else:p.version+=1
            p.updated_at=datetime.utcnow()
            if body.kind=='classroom':p.classrooms=item['after']['classrooms']
        if body.kind=='task':
            # One ordinary task per member/responsibility; existing task UI remains canonical.
            existing=[]
            for tid in membership.task_ids or []:
                task=await db.get(Task,tid)
                if task:existing.append(task)
            desired=[] if remove else definition['tasks'];kept=[]
            for task in existing:
                if task.title in desired and task.assignee_user_id==user.id:kept.append(task)
                elif task.status=='open' and task.assignee_user_id==user.id:task.assignee_user_id=None
            for title in desired:
                if not any(t.title==title for t in kept):
                    task=Task(id=str(uuid.uuid4()),event_id=event.id,title=title,notes=f'Assigned through team group: {group.name}',assignee_user_id=user.id,status='open');db.add(task);kept.append(task)
            membership.task_ids=[t.id for t in kept]
        membership.applied=item['after'];eu.updated_at=datetime.utcnow()
        if body.domain=='junior' and body.kind in ('access','classroom'):
            siblings=(await db.scalars(select(Member).where(Member.event_id==event.id,Member.event_user_id==eu.id,Member.domain==body.domain,Member.kind==body.kind,Member.group_id!=group.id))).all()
            for sibling in siblings:sibling.applied=deepcopy(item['after']);sibling.baseline=deepcopy(item['baseline'])

        if remove:await db.delete(membership)
    db.add(JuniorAudit(event_id=event.id,actor_id=actor.id,action='team_group_saved',detail={'group_id':group.id,'domain':body.domain,'version':group.version,'changes':changes,'messages_sent':0}))
    return {'id':group.id,'version':group.version,'updated':len(changes),'messages_sent':0}

async def require_custom(db,event_id,event_user_ids,domain,kind):
    member=await db.scalar(select(Member).where(Member.event_id==event_id,Member.event_user_id.in_(event_user_ids),Member.domain==domain,Member.kind==kind))
    if member:raise HTTPException(409,f'This {kind} assignment is inherited from a group. Edit the group or remove the person from it first.')

@router.get('/mine')
async def my_group_work(event_id:str,actor=Depends(require_event_member),db=Depends(get_db)):
    eu=await db.scalar(select(EventUser).where(EventUser.event_id==event_id,EventUser.user_id==actor.id))
    if not eu:return {'groups':[],'tasks':[]}
    members=(await db.scalars(select(Member).where(Member.event_id==event_id,Member.event_user_id==eu.id))).all()
    groups=[];tasks=[]
    for member in members:
        g=await db.get(Group,member.group_id)
        if not g or g.archived:continue
        groups.append({'id':g.id,'name':g.name,'kind':g.kind,'domain':g.domain})
        for tid in member.task_ids or []:
            t=await db.get(Task,tid)
            if t and t.event_id==event_id and t.assignee_user_id==actor.id:tasks.append({'id':t.id,'title':t.title,'status':t.status,'group':g.name,'updated_at':str(t.updated_at)})
    return {'groups':groups,'tasks':tasks}

class CompleteTask(BaseModel):
    updated_at:str
    status:Literal['open','in_progress','done']

@router.post('/tasks/{task_id}')
async def complete_task(event_id:str,task_id:str,body:CompleteTask,actor=Depends(require_event_member),db=Depends(get_db)):
    eu=await db.scalar(select(EventUser).where(EventUser.event_id==event_id,EventUser.user_id==actor.id))
    task=await db.scalar(select(Task).where(Task.id==task_id,Task.event_id==event_id,Task.assignee_user_id==actor.id).with_for_update())
    members=(await db.scalars(select(Member).where(Member.event_id==event_id,Member.event_user_id==eu.id,Member.kind=='task'))).all() if eu else []
    if not task or not any(task.id in (m.task_ids or []) for m in members):raise HTTPException(404,'Assigned group task not found')
    cfg=await db.get(JuniorConfig,event_id)
    grant=(cfg.staff or {}).get(actor.id) if cfg else None
    if eu.access_level=='view' or isinstance(grant,dict) and grant.get('read_only'):raise HTTPException(403,'Your access is read-only')
    if str(task.updated_at)!=body.updated_at:raise HTTPException(409,'This task changed. Refresh before updating.')
    task.status=body.status;task.completed_at=datetime.utcnow() if body.status=='done' else None;task.updated_at=datetime.utcnow()
    from ..models import TaskActivity
    db.add(TaskActivity(task_id=task.id,user_id=actor.id,kind='status',body=f'Status changed to {body.status}'))
    await db.commit();return {'id':task.id,'status':task.status,'updated_at':str(task.updated_at)}
