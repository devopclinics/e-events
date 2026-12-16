"""Two event-local roles with explicit operational permissions; legacy grants retain their scope."""
from typing import Literal
from pydantic import BaseModel,Field
Permission=Literal['checkin','children','support','outings','inventory','messages','volunteers','reconcile','attention','roster','dropoff','pickup','movements','reports','export_reports']
Role=Literal['admin','volunteer','scanner','intake','support','inventory','supervisor']
CATALOG={'attention':'Request parent attention','checkin':'Check-in, pickup & movements','children':'Add/correct children & guardians','support':'Support desks & restricted notes','outings':'Create & manage outings','inventory':'Manage inventory','messages':'Guardian contacts & notification history','volunteers':'Coordinate volunteers & shifts','reconcile':'Resolve previous-day movement records'}
CATALOG.update(roster='View child roster',dropoff='Check-in & daily drop-off',pickup='Verified final pickup',movements='Record classroom & temporary movements',reports='View reports',export_reports='Download & share reports')
ALL=set(CATALOG)
ORIGINAL={'attention','checkin','children','support','outings','inventory','messages','volunteers','reconcile'}
LEGACY={'scanner':{'checkin'},'intake':{'checkin','children','messages'},'support':{'checkin','support'},'inventory':{'inventory'},'supervisor':set(ORIGINAL)}
class Grant(BaseModel):
    role:Literal['admin','volunteer']='volunteer'
    permissions:list[Permission]=Field(default_factory=lambda:['checkin'],max_length=15)
class Principal(str):
    def __new__(cls,value,permissions,admin=False,legacy=True):
        obj=super().__new__(cls,value);obj.permissions=set(permissions);obj.admin=admin;obj.legacy=legacy;return obj

def principal(value,owner=False):
    if owner:return Principal('supervisor',ALL,True)
    if isinstance(value,str) and value in LEGACY:return Principal(value,LEGACY[value])
    if isinstance(value,str) and value in ('admin','volunteer'):value={'role':value,'permissions':['checkin']}
    if isinstance(value,dict) and value.get('role') in ('admin','volunteer'):
        admin=value['role']=='admin';permissions=value.get('permissions',[])
        if not isinstance(permissions,list):return None
        return Principal('supervisor' if admin else 'scanner',ALL if admin else {v for v in permissions if isinstance(v,str)}&ALL,admin,legacy=value.get('schema')!=2)
    return None

def can(role,permission):
    p=role if isinstance(role,Principal) else principal(role)
    if not p:return False
    if permission=='outing_movement':return 'checkin' in p.permissions or 'outings' in p.permissions
    if permission in ('dropoff','pickup','movements'):return permission in p.permissions or 'checkin' in p.permissions
    if permission in ('reports','export_reports'):return permission in p.permissions or (p.legacy and 'reconcile' in p.permissions)
    if permission=='checkin':return bool(p.permissions & {'checkin','dropoff','pickup','movements'})
    if permission=='view_children':return bool(p.permissions & {'checkin','children','support','outings','messages','reconcile','attention','roster','dropoff','pickup','movements'})
    if permission=='reconcile':return 'reconcile' in p.permissions
    return permission in p.permissions

def entry(role,permissions=None):
    if role in LEGACY and permissions is None:return role
    if role not in ('admin','volunteer'):raise ValueError('Choose Admin or Volunteer when assigning permissions')
    return {'role':role,'permissions':sorted(ALL if role=='admin' else set(['checkin'] if permissions is None else permissions)&ALL)}

def signature(value,owner=False):
    p=principal(value,owner)
    return (bool(p and p.admin),tuple(sorted(k for k in [*CATALOG,'outing_movement'] if can(p,k))) if p else (),str(value.get('scope','all')) if isinstance(value,dict) else 'all',bool(value.get('read_only')) if isinstance(value,dict) else False)

def info(value,owner=False):
    p=principal(value,owner)
    return {'role':'admin' if p and p.admin else 'volunteer','permissions':sorted(p.permissions) if p else [],'permission_schema':value.get('schema',1) if isinstance(value,dict) else 1}


def profiles():
    return [
      {'id':'jp_admin','label':'JP Admin','description':'Manage Juniors, its settings and team access.','role':'admin','permissions':sorted(ALL),'scope':'all','read_only':False},
      {'id':'supervisor','label':'Supervisor','description':'Coordinate staff and shifts, manage children and outings, reconcile records and view reports. Restricted support notes remain separate.','role':'volunteer','permissions':['checkin','children','outings','volunteers','reconcile','messages','attention','reports','export_reports'],'scope':'all','read_only':False},
      {'id':'classroom_staff','label':'Classroom Staff','description':'View assigned children, record classroom movements and request parent attention. Pickup and drop-off are separate choices.','role':'volunteer','permissions':['roster','movements','attention'],'scope':'assigned','read_only':False},
      {'id':'checkin_desk','label':'Check-in Desk','description':'Check children in, record movements and verify final pickup. Does not grant guardian editing or restricted notes.','role':'volunteer','permissions':['roster','dropoff','pickup','movements'],'scope':'all','read_only':False},
      {'id':'supplies','label':'Supplies Coordinator','description':'Manage inventory without child roster or guardian access.','role':'volunteer','permissions':['inventory'],'scope':'all','read_only':False},
      {'id':'viewer','label':'Read-only Viewer','description':'View the roster and reports. No operational changes or report downloads.','role':'volunteer','permissions':['roster','reports'],'scope':'all','read_only':True},
    ]

def action_permission(action):
    return 'outing_movement' if action in ('outing_depart','outing_return') else 'support' if action in ('clear_allergy','clear_accommodation') else 'pickup' if action=='release' else 'dropoff' if action in ('convention_checkin','dropoff','screening','assign_wristband') else 'movements'
