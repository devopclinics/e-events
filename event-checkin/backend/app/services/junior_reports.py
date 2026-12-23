"""Read-only, event-scoped operational reporting. No contact addresses or desk notes."""
from collections import Counter
from datetime import datetime,timezone
from sqlalchemy import select
from ..models import Guest,User,EventUser,Membership,ExperienceWorkflow,ExperienceStep
from ..junior_models import *
from . import junior_days as days,junior_guests as guests,junior_programme as programme,junior_inventory as inventory_service
from .junior_permissions import can,principal
from .junior_practice import is_practice

def iso(value):
    if not value:return None
    return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).isoformat()

def title(value):return (value or '').replace('_',' ').strip().capitalize()

def section(key,label,columns,rows):
    return {'key':key,'title':label,'columns':[{'key':c[0],'label':c[1],**({'type':c[2]} if len(c)>2 else {})} for c in columns],'rows':rows}

async def build(event,cfg,role,db,on=None):
    today=days.day(event);selected=on.isoformat() if on else None;generated=datetime.now(timezone.utc)
    children=list((await db.scalars(select(JuniorChild).where(JuniorChild.event_id==event.id).order_by(JuniorChild.name,JuniorChild.id))).all())
    child_ids=[c.id for c in children]
    identities={g.id:g for g in (await db.scalars(select(Guest).where(Guest.event_id==event.id))).all()}
    names={c.id:guests.person_name(identities[c.guest_id]) if not c.retired_at and c.guest_id in identities else c.name for c in children}
    active={c.id for c in children if not c.retired_at and c.guest_id in identities and guests.is_junior(event,identities[c.guest_id])}
    states={c.id:days.view(c,event) for c in children}
    current=lambda c:bool(states[c.id]['started_today'] and not states[c.id]['prior_day_unresolved'])
    all_moves=list((await db.scalars(select(JuniorMovement).where(JuniorMovement.event_id==event.id).order_by(JuniorMovement.occurred_at,JuniorMovement.id))).all())
    move_day=lambda m:m.programme_date or days.day(event,m.occurred_at)
    dates={today,*[move_day(m) for m in all_moves],*[c.programme_date for c in children if c.programme_date]}
    moves=[m for m in all_moves if not selected or move_day(m)==selected]
    contacts=list((await db.scalars(select(JuniorContact).where(JuniorContact.child_id.in_(child_ids)).order_by(JuniorContact.name))).all()) if child_ids else []
    contact_map={}
    for c in contacts:contact_map.setdefault(c.child_id,[]).append(c)
    workflows=list((await db.scalars(select(ExperienceWorkflow).where(ExperienceWorkflow.event_id==event.id))).all())
    steps=list((await db.scalars(select(ExperienceStep).where(ExperienceStep.workflow_id.in_([w.id for w in workflows])).order_by(ExperienceStep.sort_order))).all()) if workflows else []
    session_names={s.id:s.title for s in steps}
    actor_ids={m.actor_id for m in all_moves}
    audits=list((await db.scalars(select(JuniorAudit).where(JuniorAudit.event_id==event.id).order_by(JuniorAudit.created_at,JuniorAudit.id))).all())
    actor_ids.update(a.actor_id for a in audits)
    dates.update(days.day(event,a.created_at) for a in audits)
    actors={u.id:u.name for u in (await db.scalars(select(User).where(User.id.in_(actor_ids)))).all()} if actor_ids else {}
    profiles=list((await db.scalars(select(JuniorVolunteerProfile).where(JuniorVolunteerProfile.event_id==event.id))).all()) if can(role,'volunteers') else []
    shifts=list((await db.scalars(select(JuniorVolunteerShift).where(JuniorVolunteerShift.event_id==event.id).order_by(JuniorVolunteerShift.starts_at))).all()) if can(role,'volunteers') else []
    dates.update(days.day(event,s.starts_at) for s in shifts)
    people={p.event_user_id:p.name for p in profiles}
    eligible=set()
    team=[]
    if can(role,'volunteers'):
        members=set((await db.scalars(select(Membership.user_id).where(Membership.org_id==event.org_id))).all())
        team=(await db.execute(select(EventUser,User).join(User,User.id==EventUser.user_id).where(EventUser.event_id==event.id))).all()
        eligible={eu.id for eu,u in team if u.is_active and cfg and (u.is_platform_superadmin or u.id in members) and ((eu.event_role=='manager' and not eu.guest_service_scoped) or principal((cfg.staff or {}).get(u.id)))}
        pairs=(await db.execute(select(EventUser.id,User.name).join(User,User.id==EventUser.user_id).where(EventUser.event_id==event.id))).all()
        for id,name in pairs:people.setdefault(id,name)
    rooms=list(dict.fromkeys([*((cfg.classrooms if cfg else []) or []),*[c.classroom for c in children if c.id in active and c.classroom]]))
    if any(not c.classroom for c in children if c.id in active):rooms.append('')
    classes=[]
    for room in rooms:
        cohort=[c for c in children if c.id in active and c.classroom==room]
        counts=Counter(states[c.id]['location'] for c in cohort if current(c))
        on_duty=[s for s in shifts if s.event_user_id in eligible and s.enabled and s.checked_in_at and not s.checked_out_at and s.plan.get('classroom')==room]
        classes.append({'classroom':room,'label':room or 'Unassigned classroom','assigned':len(cohort),'in_classroom':counts['classroom'],'at_jp':sum(counts[k] for k in ['classroom','reception','support_desk']),'away':sum(counts[k] for k in ['clinic','other','outing']),'released':counts['released'],'previous_day_open':sum(states[c.id]['prior_day_unresolved'] for c in cohort),'on_duty':len(on_duty) if can(role,'volunteers') else None})
    totals=Counter(states[c.id]['location'] for c in children if c.id in active and current(c))
    sections=[]
    sections.append(section('classrooms','Live classroom headcounts',[('label','Classroom'),('in_classroom','In classroom'),('assigned','Assigned'),('at_jp','At JP'),('away','Temporarily away'),('released','Released today'),('previous_day_open','Previous day open'),('on_duty','Volunteers on duty')],classes))
    roster=[]
    for c in children:
        s=states[c.id];required=1+int(bool(s.get('allergy',c.allergy)))+int(bool(s.get('accommodation',c.accommodation)))
        band_count=sum([bool(s.get('screening_wristband_assigned',c.screening_wristband_assigned)),bool(s.get('allergy',c.allergy) and s.get('allergy_cleared',c.allergy_cleared)),bool(s.get('accommodation',c.accommodation) and s.get('accommodation_cleared',c.accommodation_cleared))])
        screening='Not screened' if s.get('allergy',c.allergy) is None or s.get('accommodation',c.accommodation) is None else 'Review pending' if (s.get('allergy',c.allergy) and not s.get('allergy_cleared',c.allergy_cleared)) or (s.get('accommodation',c.accommodation) and not s.get('accommodation_cleared',c.accommodation_cleared)) else 'Complete'
        roster.append({'child':names[c.id],'reference':c.retired_reference or c.reference or '', 'group':c.age_group,'classroom':c.classroom or 'Unassigned','status':'Previous day open' if s['prior_day_unresolved'] else title(s['location']),'roster':'Current' if c.id in active else 'Historical record','programme_date':c.programme_date or '', 'session':session_names.get(c.session_id,'') if c.session_id else '', 'screening':screening,'bands':str(band_count)+' / '+str(required),'guardians':', '.join(p.name for p in contact_map.get(c.id,[]) if p.pickup_authorized and p.adult_verified)})
    sections.append(section('roster','Children and current screening',[('child','Child'),('reference','Reference'),('group','Age group'),('classroom','Assigned classroom'),('status','Current status'),('roster','Roster'),('programme_date','Last programme day'),('session','Custody session'),('screening','Screening'),('bands','Bands recorded'),('guardians','Authorized collectors')],roster))
    attendance={}
    for m in moves:
        if m.action in ('intake','correction','contact','convention_checkin'):continue
        key=(move_day(m),m.child_id,m.session_id)
        if m.action=='dropoff':
            r=attendance.setdefault(key,{'date':key[0],'child':names.get(m.child_id,'Historical child'),'session':session_names.get(m.session_id,'Standard JP'),'dropoffs':0,'pickups':0,'first_dropoff':iso(m.occurred_at),'last_pickup':None,'collector':''})
            r['dropoffs']+=1
        if key not in attendance:continue
        r=attendance[key];r['latest_location']=title(m.to_location)
        if m.action=='release':r['pickups']+=1;r['last_pickup']=iso(m.occurred_at);r['collector']=m.adult_name or ''
    attendance_rows=list(attendance.values())
    sections.append(section('attendance','Daily and session attendance',[('date','Programme day'),('child','Child'),('session','Session'),('dropoffs','Drop-offs'),('pickups','Pickups'),('first_dropoff','First drop-off','datetime'),('last_pickup','Last pickup','datetime'),('latest_location','Last recorded status'),('collector','Collector')],attendance_rows))
    sections.append(section('movements','Complete movement log',[('time','Recorded at','datetime'),('day','Programme day'),('child','Child'),('action','Action'),('from','From'),('to','To'),('session','Session'),('adult','Accompanying / collecting adult'),('staff','Recorded by')],[{'time':iso(m.occurred_at),'day':move_day(m),'child':names.get(m.child_id,'Historical child'),'action':title(m.action),'from':title(m.from_location),'to':title(m.to_location),'session':session_names.get(m.session_id,'') if m.session_id else '', 'adult':m.adult_name or '', 'staff':actors.get(m.actor_id,'Former staff')} for m in moves]))
    sections.append(section('wristbands','Screening and wristband history',[('time','Recorded at','datetime'),('day','Programme day'),('child','Child'),('action','Screening action'),('standard','Standard band recorded'),('allergy','Allergy band recorded'),('accommodation','Accommodation band recorded'),('staff','Recorded by')],[{'time':iso(m.occurred_at),'day':move_day(m),'child':names.get(m.child_id,'Historical child'),'action':title(m.action),'standard':bool((m.wristbands or {}).get('screening')),'allergy':bool((m.wristbands or {}).get('allergy')),'accommodation':bool((m.wristbands or {}).get('accommodation')),'staff':actors.get(m.actor_id,'Former staff')} for m in moves if m.action in ['dropoff','screening','assign_wristband','clear_allergy','clear_accommodation']]))
    trips=list((await db.scalars(select(JuniorOuting).where(JuniorOuting.event_id==event.id).order_by(JuniorOuting.outing_date))).all())
    dates.update(t.outing_date for t in trips)
    trips=[t for t in trips if not selected or t.outing_date==selected];trip_map={t.id:t for t in trips}
    members=list((await db.scalars(select(JuniorOutingMember).where(JuniorOutingMember.outing_id.in_(list(trip_map))))).all()) if trip_map else []
    sections.append(section('outings','Outing register',[('day','Outing date'),('outing','Outing'),('child','Child'),('status','Status'),('departed','Departed','datetime'),('returned','Returned','datetime')],[{'day':trip_map[m.outing_id].outing_date,'outing':trip_map[m.outing_id].name,'child':names.get(m.child_id,'Historical child'),'status':'Returned' if m.returned_at else 'Away' if m.departed_at else 'On roster','departed':iso(m.departed_at),'returned':iso(m.returned_at)} for m in members]))
    if can(role,'volunteers'):
        from . import junior_outing_team
        team_rows=[]
        for trip in trips:
            crew=await junior_outing_team.summary(event,trip,db)
            for person in crew['members']:
                team_rows.append({'day':trip.outing_date,'outing':trip.name,'staff':person['name'],'status':person['status'],'handover_room':person.get('handover_classroom') or '', 'handover_note':crew.get('handover_note',''),'starts':person.get('starts_at'),'ends':person.get('ends_at'),'arrival':person.get('checked_in_at'),'finished':person.get('checked_out_at')})
        sections.append(section('outing_team','Outing chaperone team',[('day','Outing date'),('outing','Outing'),('staff','Staff member'),('status','Status'),('handover_room','Return classroom'),('handover_note','Return instructions'),('starts','Scheduled start','datetime'),('ends','Scheduled finish','datetime'),('arrival','Checked in','datetime'),('finished','Checked out','datetime')],team_rows))
    prefs=programme.settings(event);workflow=next((w for w in workflows if w.id==prefs.get('workflow_id')),None)
    linked=[s for s in steps if s.workflow_id==prefs.get('workflow_id') and s.enabled and programme.metadata(s)] if programme.can_preview(event,workflow,role.admin) else []
    plan=[programme.step_out(s,event) for s in linked];dates.update(s['date'] for s in plan if s['date']);plan=[s for s in plan if not selected or s['date']==selected]
    sections.append(section('programme','Programme and custody sessions',[('date','Programme day'),('title','Activity / session'),('kind','Kind'),('group','Group'),('room','Room'),('start','Starts','datetime'),('end','Ends','datetime')],[{'date':s['date'],'title':s['title'],'kind':title(s['kind']),'group':s['group'] or ', '.join(s['groups']),'room':s['room'] or '', 'start':s['starts_at'],'end':s['ends_at']} for s in plan]))
    volunteer_roster=[]
    if can(role,'volunteers'):
        profile_map={p.event_user_id:p for p in profiles}
        for eu,u in team:
            if u.id not in (cfg.staff or {}) and not (eu.event_role=='manager' and not eu.guest_service_scoped):continue
            p=profile_map.get(eu.id)
            volunteer_roster.append({'name':p.name if p else u.name,'rooms':', '.join(p.classrooms or []) if p else '', 'designation':'Teacher' if p and p.staff_type=='teacher' else 'Volunteer','access':'View only' if eu.access_level=='view' else 'Can update', 'account':'Suspended' if not u.is_active else 'Signed in' if u.firebase_uid else 'Awaiting first sign-in'})
        sections.append(section('volunteer_roster','Teachers and volunteers: team and access',[('name','Team member'),('designation','Designation'),('rooms','Classroom assignments'),('access','Access'),('account','Account status')],volunteer_roster))
        shift_rows=[s for s in shifts if not selected or days.day(event,s.starts_at)==selected]
        sections.append(section('volunteers','Team rotations and attendance',[('name','Team member'),('designation','Designation'),('station','Station'),('room','Classroom'),('start','Shift starts','datetime'),('end','Shift ends','datetime'),('in','Checked in','datetime'),('out','Checked out','datetime'),('status','Status')],[{'name':people.get(s.event_user_id,'Former team member'),'designation':'Teacher' if profile_map.get(s.event_user_id) and profile_map[s.event_user_id].staff_type=='teacher' else 'Volunteer','station':s.station,'room':s.plan.get('classroom',''),'start':iso(s.starts_at),'end':iso(s.ends_at),'in':iso(s.checked_in_at),'out':iso(s.checked_out_at),'status':'Finished' if s.checked_out_at else 'On duty' if s.checked_in_at else 'Scheduled' if s.enabled else 'Paused'} for s in shift_rows]))
        hands=list((await db.scalars(select(JuniorVolunteerHandover).where(JuniorVolunteerHandover.event_id==event.id).order_by(JuniorVolunteerHandover.created_at))).all())
        dates.update(days.day(event,h.created_at) for h in hands)
        hands=[h for h in hands if not selected or days.day(event,h.created_at)==selected]
        sections.append(section('handovers','Volunteer handovers',[('time','Offered at','datetime'),('classroom','Classroom'),('from','Outgoing volunteer'),('to','Incoming volunteer'),('headcount','Confirmed count'),('status','Status'),('accepted','Accepted at','datetime')],[{'time':iso(h.created_at),'classroom':h.classroom or '', 'from':h.from_name,'to':h.to_name,'headcount':h.headcount,'status':title(h.status),'accepted':iso(h.accepted_at)} for h in hands]))
    if can(role,'inventory'):
        stock=list((await db.scalars(select(JuniorInventory).where(JuniorInventory.event_id==event.id).order_by(JuniorInventory.name))).all());stock_map={s.id:s for s in stock}
        all_entries=list((await db.scalars(select(JuniorInventoryEntry).where(JuniorInventoryEntry.item_id.in_(list(stock_map))).order_by(JuniorInventoryEntry.created_at,JuniorInventoryEntry.id))).all()) if stock_map else []
        inventory_actors=await inventory_service.actor_names(db,all_entries,stock)
        grouped={s.id:[] for s in stock}
        for entry in all_entries:grouped[entry.item_id].append(entry)
        sections.append(section('inventory','Current inventory balances',[('item','Item'),('unit','Unit'),('category','Category'),('storage','Storage location'),('total','Received total'),('issued','Outstanding'),('damaged','Damaged'),('lost','Lost'),('consumed','Used / consumed'),('available','Available'),('minimum','Minimum stock'),('created_by','Item added by'),('created_at','Item added at','datetime')],[{'item':s.name,'unit':s.unit,'category':s.category,'storage':s.storage_location,'total':s.total,'issued':s.issued,'damaged':s.damaged,'lost':s.lost,'consumed':s.consumed,'available':s.total-s.issued-s.damaged-s.lost-s.consumed,'minimum':s.minimum_stock,'created_by':inventory_actors.get(s.created_by,'Historical record - recorder not stored'),'created_at':iso(s.created_at)} for s in stock]))
        open_issues=[]
        for item in stock:
            allocations,legacy=inventory_service.allocations(item,grouped[item.id])
            for row in allocations:
                if row['outstanding']>0:open_issues.append({'item':item.name,'issue_reference':row['issue_id'],'recipient':row['responsible'],'classroom':row['classroom'] or '', 'issued':row['quantity'],'returned':row['returned'],'damaged':row['damaged'],'lost':row['lost'],'consumed':row['consumed'],'outstanding':row['outstanding'],'time':row['created_at'],'staff':inventory_actors.get(row['actor_id'],'Former staff')})
            if legacy:open_issues.append({'item':item.name,'issue_reference':'Historical aggregate','recipient':'Recipient not recorded','classroom':'','issued':legacy,'returned':None,'damaged':None,'lost':None,'consumed':None,'outstanding':legacy,'time':None,'staff':'Historical record - recorder not stored'})
        sections.append(section('inventory_outstanding','Outstanding inventory by collector',[('item','Item'),('issue_reference','Original issue reference'),('recipient','Collected by'),('classroom','Classroom'),('issued','Issued quantity'),('returned','Returned'),('damaged','Damaged'),('lost','Lost'),('consumed','Used / consumed'),('outstanding','Outstanding quantity'),('time','Issued at','datetime'),('staff','Issued by')],open_issues))
        dates.update(days.day(event,e.created_at) for e in all_entries)
        entries=[e for e in all_entries if not selected or days.day(event,e.created_at)==selected]
        sections.append(section('inventory_log','Complete inventory stock ledger',[('time','Recorded at','datetime'),('item','Item'),('action','Action'),('quantity','Quantity'),('responsible','Supplier / collector'),('classroom','Classroom'),('source','Original issue reference'),('staff','Recorded by')],[{'time':iso(e.created_at),'item':stock_map[e.item_id].name,'action':title(e.action),'quantity':e.quantity,'responsible':e.responsible,'classroom':e.classroom or '', 'source':e.source_entry_id or ('Historical aggregate' if e.legacy_settlement else ''),'staff':inventory_actors.get(e.actor_id,'Former staff')} for e in entries]))
    deliveries=[]
    if can(role,'messages'):
        notifications=list((await db.scalars(select(JuniorNotification).where(JuniorNotification.event_id==event.id).order_by(JuniorNotification.created_at))).all())
        move_map={m.id:m for m in all_moves};contact_names={c.id:c.name for c in contacts}
        requests={r.id:r.child_id for r in (await db.scalars(select(JuniorAttentionRequest).where(JuniorAttentionRequest.event_id==event.id))).all()}
        for n in notifications:
            dates.add(days.day(event,n.created_at))
            if selected and days.day(event,n.created_at)!=selected:continue
            movement=move_map.get(n.movement_id)
            deliveries.append({'time':iso(n.created_at),'kind':'Parent attention' if n.attention_request_id else 'Guardian movement update','child':names.get(movement.child_id,'') if movement else names.get(requests.get(n.attention_request_id),''), 'recipient':contact_names.get(n.contact_id,'Former guardian'),'channel':n.channel.upper(),'status':n.status,'attempted':iso(n.attempted_at)})
        broadcasts=list((await db.scalars(select(JuniorMessageDelivery).where(JuniorMessageDelivery.event_id==event.id).order_by(JuniorMessageDelivery.created_at))).all())
        for n in broadcasts:
            if n.audience=='volunteer' and not can(role,'volunteers'):continue
            dates.add(days.day(event,n.created_at))
            if selected and days.day(event,n.created_at)!=selected:continue
            deliveries.append({'time':iso(n.created_at),'kind':title(n.audience)+' announcement','child':names.get((n.context or {}).get('child_id'),''),'recipient':n.recipient_name,'channel':n.channel.upper(),'status':n.status,'attempted':iso(n.attempted_at)})
    if can(role,'volunteers'):
        for cls,kind in [(JuniorVolunteerMessage,'Volunteer message'),(JuniorVolunteerNotice,'Volunteer reminder')]:
            rows=list((await db.scalars(select(cls).where(cls.event_id==event.id))).all())
            for n in rows:
                when=n.created_at if hasattr(n,'created_at') else n.due_at
                dates.add(days.day(event,when))
                if selected and days.day(event,when)!=selected:continue
                deliveries.append({'time':iso(when),'kind':kind,'child':'','recipient':people.get(n.event_user_id,'Former team member') if hasattr(n,'event_user_id') else people.get(next((s.event_user_id for s in shifts if s.id==n.shift_id),None),'Former team member'),'channel':getattr(n,'channel','email').upper(),'status':n.status,'attempted':iso(getattr(n,'attempted_at',None))})
    if can(role,'messages') or can(role,'volunteers'):
        deliveries.sort(key=lambda n:n['time'] or '')
        sections.append(section('messages','Guardian and volunteer delivery outcomes',[('time','Recorded / due at','datetime'),('kind','Message kind'),('child','Child'),('recipient','Recipient name'),('channel','Channel'),('status','Delivery status'),('attempted','Attempted at','datetime')],deliveries))
    from . import junior_photo_consent as photos
    photo_records=photos.latest(audits)
    photo_rows=[]
    for c in children:
        if c.id not in active:continue
        row=photo_records.get(c.id);p=photos.snapshot(row)
        photo_rows.append({'child':names[c.id],'classroom':c.classroom or 'Unassigned','group':c.age_group,'choice':'yes' if p['photography_allowed'] else 'not_recorded' if p['choice']=='not_recorded' else 'no','permission':'Yes' if p['photography_allowed'] else 'Not recorded — no photos' if p['choice']=='not_recorded' else 'No','internal_allowed':'Yes' if p['internal_allowed'] else 'No','public_allowed':'Yes' if p['public_allowed'] else 'No','guardian':(row.detail or {}).get('guardian_name','') if row else '', 'wording':(row.detail or {}).get('wording','') if row else '', 'recorded_at':iso(row.created_at) if row else None,'recorded_by':actors.get(row.actor_id,'Former staff') if row else ''})
    sections.append(section('photo_consent','Photography permission — current choices',[('child','Child'),('permission','Photography permission'),('classroom','Classroom'),('group','Age group'),('guardian','Confirmed by guardian'),('wording','Consent wording recorded'),('recorded_at','Choice recorded at','datetime'),('recorded_by','Recorded by')],photo_rows))
    photo_history=[{'child':names.get((a.detail or {}).get('child_id'),'Historical child'),'permission':photos.snapshot(a)['label'],'previous':photos.CHOICES.get((a.detail or {}).get('previous_choice'),'Not recorded'),'guardian':(a.detail or {}).get('guardian_name',''),'wording':(a.detail or {}).get('wording',''),'recorded_at':iso(a.created_at),'recorded_by':actors.get(a.actor_id,'Former staff')} for a in audits if a.action=='photo_consent' and (not selected or days.day(event,a.created_at)==selected)]
    sections.append(section('photo_consent_history','Photography permission history',[('child','Child'),('permission','Recorded choice'),('previous','Previous choice'),('guardian','Confirmed by guardian'),('wording','Consent wording recorded'),('recorded_at','Recorded at','datetime'),('recorded_by','Recorded by')],photo_history))
    selected_audits=[a for a in audits if not selected or days.day(event,a.created_at)==selected]
    sections.append(section('audit','Staff action audit',[('time','Recorded at','datetime'),('action','Staff action'),('staff','Recorded by')],[{'time':iso(a.created_at),'action':title(a.action),'staff':actors.get(a.actor_id,'Former staff')} for a in selected_audits]))
    return {'event':{'id':event.id,'name':event.name,'timezone':event.timezone or 'UTC','practice':is_practice(event),'enabled':bool(event.junior_program_enabled)},'generated_at':generated.isoformat(),'today':today,'selected_date':selected,'dates':sorted(dates,reverse=True),'summary':{'photo_consent':dict(Counter(r['choice'] for r in photo_rows)),'roster':len(active),'in_classroom':totals['classroom'],'at_jp':sum(totals[k] for k in ['classroom','reception','support_desk']),'away':sum(totals[k] for k in ['clinic','other','outing']),'released_today':totals['released'],'previous_day_open':sum(states[c.id]['prior_day_unresolved'] for c in children),'period_children':len({m.child_id for m in moves if m.action=='dropoff'}),'period_dropoffs':sum(m.action=='dropoff' for m in moves),'period_pickups':sum(m.action=='release' for m in moves),'message_statuses':dict(Counter(n['status'] for n in deliveries)),**({'volunteers_total':len(volunteer_roster),'volunteers_on_duty':len({s.event_user_id for s in shifts if s.event_user_id in eligible and s.enabled and s.checked_in_at and not s.checked_out_at}),'volunteer_upcoming_shifts':sum(bool(s.event_user_id in eligible and s.enabled and not s.checked_in_at and not s.checked_out_at and iso(s.ends_at)>generated.isoformat()) for s in shifts)} if can(role,'volunteers') else {})},'classes':classes,'sections':sections}
