"""One explicit current-day handover can confirm unchanged, completed prior-day screening."""
import hashlib,json
from datetime import date,timedelta
from sqlalchemy import select
from ..junior_models import JuniorMovement,JuniorContact
from ..models import Guest
from . import junior_days as days,junior_screening as screening,junior_guests as shared
from .junior_permissions import can

async def plan(event,child,config,role,db,profile=None):
 def unavailable(reason):return {'available':False,'reason':reason}
 if not (event.setup_preferences or {}).get('junior_returning_dropoff_enabled'):return unavailable('Returning drop-off is not enabled')
 if not config or not child.classroom or child.classroom not in config.classrooms:return unavailable('The classroom assignment needs review')
 today=days.day(event);previous=(date.fromisoformat(today)-timedelta(days=1)).isoformat()
 if child.programme_date!=previous or child.location!='released':return unavailable('A completed previous-day handover is required')
 if child.allergy is None or child.accommodation is None or not child.screening_wristband_assigned:return unavailable('Previous screening or bands are incomplete')
 if child.allergy or child.accommodation:return unavailable('Confirm allergy and accommodation requirements for today’s drop-off')
 if any(getattr(child,k) and not getattr(child,k+'_cleared') for k in ('allergy','accommodation')):return unavailable('Previous support clearance is incomplete')
 if (child.allergy or child.accommodation) and not can(role,'support'):return unavailable('Support staff must review the saved support requirements')
 moves=(await db.scalars(select(JuniorMovement).where(JuniorMovement.child_id==child.id,JuniorMovement.programme_date==previous).order_by(JuniorMovement.occurred_at,JuniorMovement.id))).all()
 drops=[m for m in moves if m.action=='dropoff'];screened=[m for m in moves if m.action in ('dropoff','screening','assign_wristband') and (m.wristbands or {}).get('screening')]
 if not drops or not screened:return unavailable('No completed previous-day screening record is available')
 last_drop=drops[-1]
 profile=profile or await screening.profile(event,child,db,restricted=True)
 reviewed=max(m.occurred_at for m in moves if m.action in ('dropoff','screening','clear_allergy','clear_accommodation','assign_wristband'))
 for key in ('allergy','accommodation'):
  saved=profile.get(key,{})
  if saved.get('value') is not getattr(child,key):return unavailable('Registration screening has changed; review today’s details')
  if saved.get('recorded_at') and screening.instant(saved['recorded_at'])>screening.instant(reviewed):return unavailable('New registration details need review')
  if getattr(child,key) and not (getattr(child,key+'_notes') or '').strip():return unavailable('Saved support details need review')
 contacts=(await db.scalars(select(JuniorContact).where(JuniorContact.child_id==child.id))).all()
 contact=next((c for c in contacts if c.id==last_drop.contact_id),None)
 if contact is None:
  matches=[c for c in contacts if c.name.strip().casefold()==(last_drop.adult_name or '').strip().casefold()]
  if len(matches)==1:contact=matches[0]
 if contact is None:return unavailable('Choose today’s dropping-off guardian')
 guardian=await db.get(Guest,contact.guardian_guest_id) if contact.guardian_guest_id else None
 if not guardian or guardian.event_id!=event.id or shared.is_junior(event,guardian):return unavailable('The saved adult guardian needs review')
 if contact.relationship=='adult_sibling' and not contact.adult_verified:return unavailable('Verify the adult sibling before drop-off')
 proof={'day':today,'child':child.id,'version':child.version,'previous_dropoff':last_drop.id,'reviewed_at':str(reviewed),'allergy':child.allergy,'accommodation':child.accommodation,'allergy_notes':child.allergy_notes,'accommodation_notes':child.accommodation_notes,'guardian_id':guardian.id,'guardian_updated_at':str(guardian.updated_at),'name':shared.person_name(guardian),'phone':guardian.phone,'relationship':contact.relationship,'contact_id':contact.id,'classroom':child.classroom}
 token=hashlib.sha256(json.dumps(proof,sort_keys=True,default=str).encode()).hexdigest()
 return {'available':True,'token':token,'previous_day':previous,'guardian':{'id':contact.id,'name':shared.person_name(guardian),'relationship':contact.relationship},'allergy':child.allergy,'accommodation':child.accommodation,'required_bands':1+int(child.allergy)+int(child.accommodation)}
