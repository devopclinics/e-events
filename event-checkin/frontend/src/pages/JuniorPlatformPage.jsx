import {useCurrentJuniorSession} from '../hooks/useCurrentJuniorSession'
import JuniorNameTags from '../components/JuniorNameTags'
import JuniorCareNeeds from '../components/JuniorCareNeeds'
import JuniorGuardianBadges from '../components/JuniorGuardianBadges'
import JuniorSupportRooms from '../components/JuniorSupportRooms'
import {phoneQuery} from '../utils/contactSearch.mjs'
import JuniorOutingQualification from '../components/JuniorOutingQualification'
import {matchesOutingFilter} from '../components/juniorOutingQualification.mjs'
import JuniorParticipantSync from '../components/JuniorParticipantSync'
import JuniorFamilyCheckin from '../components/JuniorFamilyCheckin'
import JuniorQuickCheckin,{JuniorQuickCheckinSetting} from '../components/JuniorQuickCheckin'
import {QUICK_STATIONS,quickActions,quickWaiting} from '../utils/juniorQuickCheckin.mjs'
import {isNCNMO,juniorEventName} from '../juniorProgramme.mjs'
import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Link } from 'react-router-dom'
import JuniorsAppShell from '../components/JuniorsAppShell'
import JuniorVolunteerHub from '../components/JuniorVolunteerHub'
import Inventory from '../components/JuniorInventory'
import JuniorStaffOnboarding from '../components/JuniorStaffOnboarding'
import JuniorClassroomSettings from '../components/JuniorClassroomSettings'
import JuniorVolunteerGuide from '../components/JuniorVolunteerGuide'
import JuniorProgramme from '../components/JuniorProgramme'
import JuniorProgrammeAssignment from '../components/JuniorProgrammeAssignment'
import JuniorHelp from '../components/JuniorHelp'
import { useCurrentEvent } from '../hooks/useCurrentEvent'
import { useEventDetails } from '../hooks/useEventDetails'
import RedesignShell, { Icon } from './redesign/RedesignShell'
import QrCameraScanner from '../components/QrCameraScanner'
import JuniorOverview from '../components/JuniorOverview'
import JuniorVolunteerOverview from '../components/JuniorVolunteerOverview'
import JuniorClassroomOverview from '../components/JuniorClassroomOverview'
import JuniorReports from '../components/JuniorReports'
import {inClassroomNow} from '../components/juniorClassroomCounts.mjs'
import JuniorMobileNavigation from '../components/JuniorMobileNavigation'
import JuniorScreeningFields from '../components/JuniorScreeningFields'
import JuniorPhotoConsent,{JuniorPhotoBadge} from '../components/JuniorPhotoConsent'
import JuniorPickupCollector from '../components/JuniorPickupCollector'
import Outings from '../components/JuniorOutings'
import {useAuth} from '../context/AuthContext'
import JuniorParentAttention from '../components/JuniorParentAttention'
import JuniorHistoryList from '../components/JuniorHistoryList'
import JuniorMovementHistory from '../components/JuniorMovementHistory'
import JuniorGuardianMessages from '../components/JuniorGuardianMessages'
import JuniorQuickMessages from '../components/JuniorQuickMessages'
import {juniorCan,juniorViewChildren,juniorActionCan} from '../utils/juniorPermissions'
import './JuniorPlatformPage.css'
import './JuniorsExperience.css'
import './JuniorWorkspaceDesign.css'
import './JuniorWorkspaceCompact.css'
import './JuniorFestioTheme.css'

const label = value => (value || '').replaceAll('_', ' ')
const stamp = (value, tz) => value ? new Date(value.endsWith('Z') ? value : `${value}Z`).toLocaleString([], { timeZone: tz || 'UTC' }) : '—'
const field = (data, key) => String(data.get(key) || '').trim()
const checked = (data, key) => data.get(key) === 'on'
const relationOptions = <><option value="parent">Parent</option><option value="chaperone">Chaperone</option><option value="adult_sibling">Adult sibling (18+)</option></>

const locations = ['not_arrived','reception','support_desk','classroom','clinic','other','outing','released']
const locationTitle = value => ({not_arrived:'Not arrived',reception:'Checked in',support_desk:'Support desk',classroom:'In classroom',clinic:'At clinic',other:'Temporary departure',outing:'On outing',released:'Released'}[value] || label(value))
const initials = name => name.split(/\s+/).filter(Boolean).slice(0,2).map(n=>n[0]).join('')
const actionTitles = {convention_checkin:'Convention check-in',dropoff:'Record drop-off',screening:'Complete screening',assign_wristband:'Record screening wristband',clear_allergy:'Clear allergy desk',clear_accommodation:'Clear accommodation desk',classroom:'Classroom arrival',clinic:'Temporary departure: clinic',other:'Temporary departure: other',return:'Return from clinic / other',outing_depart:'Outing departure',outing_return:'Outing return to JP',release:'Final pickup / release',contact:'Add guardian / collector',correction:'Correct name / classroom'}
function rawNextActions(child, support, config={}) {
  if(config.dropoff_start_date&&['not_arrived','released'].includes(child.location)) {
    if(!child.convention_admitted)return ['convention_checkin']
    if(child.today<config.dropoff_start_date)return []
  }
  if (['not_arrived','released'].includes(child.location)) return ['dropoff']
  if (['clinic','other'].includes(child.location)) return ['return']
  if (child.location === 'outing') return ['outing_return']
  if (child.allergy === null || child.accommodation === null) return ['screening']
  if (['reception','support_desk'].includes(child.location) && !child.screening_wristband_assigned) return ['assign_wristband']
  const desks = [...(child.allergy && !child.allergy_cleared ? ['clear_allergy'] : []), ...(child.accommodation && !child.accommodation_cleared ? ['clear_accommodation'] : [])]
  if (desks.length) return support ? desks : []
  if (['reception','support_desk'].includes(child.location)) return ['classroom']
  return ['release','clinic','other','outing_depart']
}
function nextActions(child,support,config={}){const actions=rawNextActions(child,support,config);return !Array.isArray(config.permissions)?actions:actions.filter(action=>juniorActionCan(config,action))}
function childMode(child,config){if(child.location==='released'&&child.started_today&&!child.prior_day_unresolved)return 'complete';return nextActions(child,juniorCan(config,'support'),config)[0]||(juniorCan(config,'children')?'correction':juniorCan(config,'support')?'clear_allergy':juniorCan(config,'dropoff')?(config.dropoff_start_date?'convention_checkin':'screening'):juniorCan(config,'movements')?'classroom':juniorCan(config,'pickup')?'release':'')}
function WorkspaceDialog({children,onClose,title,className=''}) {
  const ref=useRef(null)
  useEffect(()=>{const el=ref.current;el.showModal();return()=>el.close()},[])
  return <dialog ref={ref} className={'jp-dialog '+className} aria-label={title} onCancel={e=>{e.preventDefault();onClose()}} onClick={e=>{if(e.target===e.currentTarget)onClose()}}>{children}</dialog>
}

function ContactFields({ contact = {}, guestPool = [] }) {
  const [selected,setSelected] = useState(contact.guardian_guest_id || "")
  return <fieldset><legend>Guardian / authorized collector</legend>
    <label>Choose an existing guardian from Guest List<select aria-label="Existing guardian" value={selected} disabled={!!contact.id} onChange={e=>{const id=e.target.value;setSelected(id);const g=guestPool.find(p=>p.id===id);const form=e.target.form;for(const [field,value] of Object.entries({guardian_name:g?.name||'',email:g?.email||'',phone:g?.phone||''}))form.elements[field].value=value;form.elements.sms_consent.checked=!!g?.sms_consent;form.elements.adult_verified.checked=false;form.elements.pickup_authorized.checked=false}}><option value="">Add a missing guardian to Guest List</option>{guestPool.filter(g=>!g.is_junior).map(g=><option key={g.id} value={g.id}>{g.name}{g.email?' · '+g.email:''}</option>)}{contact.guardian_guest_id&&!guestPool.some(g=>g.id===contact.guardian_guest_id)&&<option value={contact.guardian_guest_id}>{contact.name}</option>}</select></label>
    <input type="hidden" name="guardian_guest_id" value={selected}/><input type="hidden" name="guardian_updated_at" value={contact.guardian_updated_at || ""}/>{selected&&!contact.id&&<p>Using the shared Guest List details. To change these, link the guardian, then choose Edit contact.</p>}

    <label>Name<input name="guardian_name" required readOnly={!!selected && !contact.id} maxLength={255} defaultValue={contact.name || ""} /></label>
    <label>Relationship<select name="relationship" defaultValue={contact.relationship || "parent"}>{relationOptions}{contact.relationship&&!['parent','chaperone','adult_sibling'].includes(contact.relationship)&&<option value={contact.relationship}>{contact.relationship}</option>}</select></label>
    <label>Guardian email<input name="email" type="email" readOnly={!!selected && !contact.id} defaultValue={contact.email || ""} /></label>
    <label>Guardian mobile<input name="phone" type="tel" pattern="\+[1-9][0-9]{7,14}" title="Use the full international number, including + and country code" readOnly={!!selected && !contact.id} placeholder="+12025550146" defaultValue={contact.phone || ""} /></label>
    <label className="jp-check"><input name="sms_consent" type="checkbox" disabled={!!selected && !contact.id} defaultChecked={!!contact.sms_consent} />SMS notification permission recorded</label>
    <label className="jp-check"><input name="adult_verified" type="checkbox" defaultChecked={!!contact.adult_verified} />Staff verified this person is an adult (18+)</label>
    <label className="jp-check"><input name="pickup_authorized" type="checkbox" defaultChecked={!!contact.pickup_authorized} />Authorized to collect this child</label>
    <label className="jp-check"><input name="notify" type="checkbox" defaultChecked={contact.notify !== false} />Receive guardian email and SMS updates</label>
  </fieldset>
}
function contactBody(data) {
  return { guardian_guest_id: field(data,'guardian_guest_id') || null, guardian_updated_at: field(data,'guardian_updated_at') || null, name: field(data, 'guardian_name'), relationship: field(data, 'relationship'), email: field(data, 'email') || null,
    phone: field(data, 'phone') || null, sms_consent: checked(data, 'sms_consent'), adult_verified: checked(data, 'adult_verified'),
    pickup_authorized: checked(data, 'pickup_authorized'), notify: checked(data, 'notify') }
}
function Button({ children, busy, ...props }) { return <button disabled={busy} {...props}>{children}</button> }

function TemporaryCycle({child,tz}) {
  if(!child.started_today&&!child.prior_day_unresolved)return null
  const history=[...child.history].filter(m=>!m.programme_date||m.programme_date===child.programme_date).sort((a,b)=>b.occurred_at.localeCompare(a.occurred_at))
  const departure=history.find(m=>['clinic','other'].includes(m.action))
  if(!departure)return null
  const returned=history.find(m=>m.action==='return' && m.occurred_at>=departure.occurred_at && m.from_location===departure.action)
  const classroom=returned && history.find(m=>m.action==='classroom' && m.occurred_at>=returned.occurred_at)
  const title=departure.action==='clinic'?'Clinic':'Other temporary departure'
  return <section className="jp-temporary-cycle" aria-label={title+' cycle'}><div className="jp-row"><h3>{title} · complete movement record</h3><span className={'jp-status '+(returned?'jp-classroom':'jp-clinic')}>{returned?'Return recorded':'Awaiting return'}</span></div><ol>{[[title+' departure',departure],['Return to JP',returned],['Classroom arrival',classroom]].map(([name,entry])=><li key={name} data-recorded={!!entry}><span className="jp-cycle-dot">{entry?'✓':'○'}</span><div><strong>{name}</strong><small>{entry?stamp(entry.occurred_at,tz):'Not recorded yet'}</small>{entry&&<small>Recorded by {entry.actor_name||'Staff'}</small>}</div></li>)}</ol><p>Record the return when the child is physically back. Confirm classroom arrival if they resume class, or follow verified pickup if they are leaving for the day.</p></section>
}

function DropoffFields({contacts,compact=false}) {
  const linkedContacts=contacts.filter(c=>c.guardian_guest_id).sort((a,b)=>Number(b.relationship==='parent')-Number(a.relationship==='parent')||a.name.localeCompare(b.name))
  const [selected,setSelected]=useState(()=>linkedContacts[0]?.id||'')
  const [manual,setManual]=useState({name:'',relationship:'parent',phone:''})
  const linked=linkedContacts.find(c=>c.id===selected)
  const knownRelationship=!!linked
  const resetVerification=form=>{if(form)for(const name of ['identity_checked','adult_verified']){const input=form.elements.namedItem(name);if(input)input.checked=false}}
  return <>
    <label>Person dropping off<select aria-label="Person dropping off" value={linked?.id||''} onChange={e=>{setSelected(e.target.value);resetVerification(e.target.form)}}>{linkedContacts.map(c=><option key={c.id} value={c.id}>{c.name} · {label(c.relationship)}</option>)}<option value="">Another person — enter their details</option></select></label>
    <input type="hidden" name="contact_id" value={linked?.id||''}/>
    {linked?<p className="jp-muted">Linked guardian selected. Confirm this is the person present, or choose Another person. Guardian details will be recorded from the shared profile.</p>:<p className="jp-muted">Record this person for today’s drop-off. This does not add them as a guardian or authorize pickup.</p>}
    {compact&&linked?<><input type="hidden" name="adult_name" value={linked.name}/><p className="jp-quick-guardian"><strong>{linked.name}</strong><small>{label(linked.relationship)} · Existing linked guardian. Verify this is the adult present.</small></p></>:<label>Adult dropping off<input name="adult_name" required maxLength={255} readOnly={!!linked} value={linked?.name||manual.name} onChange={e=>{setManual({...manual,name:e.target.value});resetVerification(e.target.form)}}/></label>}
    {!(compact&&linked)&&<label>Relationship<select aria-label="Drop-off relationship" name={knownRelationship?undefined:'relationship'} disabled={!!knownRelationship} value={knownRelationship?linked.relationship:manual.relationship} onChange={e=>{setManual({...manual,relationship:e.target.value});resetVerification(e.target.form)}}>{relationOptions}{linked&&!['parent','chaperone','adult_sibling'].includes(linked.relationship)&&<option value={linked.relationship}>{linked.relationship}</option>}</select></label>}{knownRelationship&&<input type="hidden" name="relationship" value={['parent','chaperone','adult_sibling'].includes(linked.relationship)?linked.relationship:''}/>}
    {!(compact&&linked)&&<label>Drop-off phone (optional)<input name={linked?undefined:"phone"} type="tel" pattern="\+[1-9][0-9]{7,14}" title="Use the full international number, including + and country code" readOnly={!!linked} value={linked?(linked.phone||''):manual.phone} onChange={e=>setManual({...manual,phone:e.target.value})} placeholder={linked?'Recorded from linked guardian profile':'+12025550146'}/></label>}
    <label className="jp-check"><input name="identity_checked" type="checkbox" required/>Staff verified drop-off in person</label>
    {(knownRelationship?linked.relationship:manual.relationship)==='adult_sibling'&&<label className="jp-check"><input name="adult_verified" type="checkbox" required/>Sibling age 18+ verified</label>}
  </>
}

// Match the backend's explicit age-group mapping and unique-room fallback.
export function programmeGroupFor(child,groups=[]) {
 const exact=groups.filter(g=>child.age_group&&(g.age_groups||[]).includes(child.age_group))
 if(exact.length===1)return exact[0]
 const rooms=groups.filter(g=>child.classroom&&(g.classrooms||[]).includes(child.classroom))
 return rooms.length===1?rooms[0]:null
}

function QuickAssignment({compact,assignedGroup,room,children}){return compact?<details className="jp-quick-assignment" open={!assignedGroup}><summary>Assigned room: {room||"Needs confirmation"} · Review / change</summary>{children}</details>:<Fragment>{children}</Fragment>}

function QuickSecondary({enabled,children}){return enabled?<details className="jp-quick-more"><summary>More child information and tools</summary>{children}</details>:<Fragment>{children}</Fragment>}

export function ChildPanel({ child, config, outings, role, call, refresh, close, busy: externalBusy, tz, guestPool, outingContext,sessionContext,programmeData,eventName,quickStation=null,onStandard }) {
  const quickMode=config.quick_checkin_enabled===true&&QUICK_STATIONS.some(([id])=>id===quickStation)
  const stationActions=quickMode?quickActions(child,quickStation,config):null
  const releasedToday=child.location==='released'&&child.started_today&&!child.prior_day_unresolved
  const pickup=releasedToday?[...child.history].filter(m=>m.action==='release').sort((a,b)=>b.occurred_at.localeCompare(a.occurred_at))[0]:null
  const titles={...actionTitles,complete:'Released — pickup completed',dropoff:releasedToday?'Record same-day re-entry':actionTitles.dropoff,convention_checkin:config.ncnmo_programme?"Platform check-in":actionTitles.convention_checkin}
  const [showAttention,setShowAttention]=useState(false)
  const [showGuardianMessage,setShowGuardianMessage]=useState(false)
  const [guardianMessageDraft,setGuardianMessageDraft]=useState(null)
  const [showGuardianEditor,setShowGuardianEditor]=useState(false),[guardianError,setGuardianError]=useState('')
  const resumeGuardianMessage=useRef(false)
  const missingGuardianAddress=child.contacts.length>0&&child.contacts.every(c=>!c.email&&!c.phone)
  const guardianIds=[...new Set(child.contacts.map(c=>c.guardian_guest_id).filter(Boolean))]
  const attentionAvailable=child.started_today&&!child.prior_day_unresolved&&['reception','support_desk','classroom'].includes(child.location)
  const [saving,setSaving]=useState(false)
  const busy=externalBusy||saving
  const [mode, setMode] = useState(()=>quickMode?(stationActions[0]||'quick_wait'):sessionContext?.sessionId?'dropoff':outingContext?.action||childMode(child,config))
  const [reviewReturning,setReviewReturning]=useState(false)
  const returning=mode==='dropoff'&&!reviewReturning&&child.returning_dropoff?.available?child.returning_dropoff:null
  useEffect(()=>setReviewReturning(false),[child.id,child.today])
  const [assignmentPending,setAssignmentPending]=useState(false)
  const [assignmentDraft,setAssignmentDraft]=useState(null)
  const assignmentBlocked=mode==='dropoff'&&assignmentPending&&!(assignmentDraft?.valid&&juniorCan(config,'children'))
  const programmeGroups=programmeData?.groups||[]
  const assignedGroup=programmeGroupFor(child,programmeGroups)
  const readyGroup=assignmentDraft?.pending&&assignmentDraft.valid&&juniorCan(config,'children')?assignmentDraft.group:assignedGroup
  const [selectedSession,setSelectedSession]=useCurrentJuniorSession(programmeData,child.today,readyGroup?[readyGroup.key]:[],sessionContext?.sessionId)
  const session=programmeData?.sessions?.find(s=>s.id===selectedSession)
  const missingProgrammeGroup=mode==='dropoff'&&!!(selectedSession||config.sessions_required)&&!readyGroup
  const wrongSessionGroup=mode==='dropoff'&&!!session&&!!readyGroup&&!(session.groups||[]).includes(readyGroup.key)
  const [editContact, setEditContact] = useState(null)
  const [referral,setReferral]=useState(false)
  const [newCollector,setNewCollector]=useState(false)
  useEffect(()=>setNewCollector(false),[mode,child.id])
  const collectors=child.contacts.filter(c=>c.pickup_authorized&&c.adult_verified||juniorCan(config,'children'))
  const missingClassroom=mode==='classroom'&&!child.classroom
  const missingCollector=mode==='release'&&!collectors.length&&!(newCollector&&juniorCan(config,'children'))
  function recover(next){setMode(next);setEditContact(next==='contact'?(child.contacts[0]||null):null);setError('');setReferral(false);requestAnimationFrame(()=>detailRef.current?.querySelector('.jp-movement-form')?.scrollIntoView({block:'nearest',behavior:'smooth'}))}
  const attempt = useRef(null)
  const detailRef=useRef(null)
  const [saved,setSaved]=useState('')
  const beforeDropoff=!!config.dropoff_start_date&&child.today<config.dropoff_start_date
  const needsConvention=!!config.dropoff_start_date&&!child.convention_admitted
  const custodyBlocked=(beforeDropoff||needsConvention)&&['not_arrived','released'].includes(child.location)
  const canCheckin=juniorCan(config,'checkin')
  const support = juniorCan(config,'support')
  const intake = juniorCan(config,'children')
  const visibleActions=quickMode?stationActions:nextActions(child,support,config)
  const canChangeChild=canCheckin||support||intake
  const deskProfile=child.screening_profile?.[mode==='clear_allergy'?'allergy':'accommodation']
  const deskDefault=deskProfile?.details&&deskProfile.details.length<=2000?deskProfile.details:child[mode==='clear_allergy'?'allergy_notes':'accommodation_notes']||''
  const [error, setError] = useState('')
  useEffect(()=>{setMode(quickMode?(quickActions(child,quickStation,config)[0]||'quick_wait'):sessionContext?.sessionId&&['not_arrived','released'].includes(child.location)?'dropoff':outingContext?.action||childMode(child,config));setError('')},[child.location,child.allergy_cleared,child.accommodation_cleared,quickMode?child.screening_wristband_assigned:undefined,child.convention_admitted,child.today,config.dropoff_start_date,JSON.stringify(config.permissions),quickMode,quickStation])
  function editGuardianContact(resume=false){resumeGuardianMessage.current=resume;setGuardianError('');setShowGuardianMessage(false);setShowGuardianEditor(true)}
  async function saveGuardianContact(e){
    e.preventDefault();if(busy||config.read_only||!intake||!child.contacts[0])return
    const data=new FormData(e.currentTarget);setSaving(true);setGuardianError('')
    try{await call(`/children/${child.id}/contacts/${child.contacts[0].id}`,'PUT',{...contactBody(data),version:child.version});await refresh();setShowGuardianEditor(false);if(resumeGuardianMessage.current)setShowGuardianMessage(true)}
    catch(err){setGuardianError(err.message)}finally{setSaving(false)}
  }
  async function execute(data,version=child.version) {
    const signature = JSON.stringify(data)
    if (!attempt.current || attempt.current.signature !== signature) attempt.current = { signature, id: crypto.randomUUID() }
    await call(`/children/${child.id}/actions`, 'POST', { ...data, version, request_id: attempt.current.id })
    attempt.current = null
  }
  async function submit(e) {
    e.preventDefault(); if(!juniorCan(config,['contact','correction'].includes(mode)?'children':mode.startsWith('clear_')?'support':'checkin'))return; if(busy||config.read_only||missingClassroom||missingCollector||missingProgrammeGroup||wrongSessionGroup||assignmentBlocked||(custodyBlocked&&!['convention_checkin','contact','correction'].includes(mode))||(mode==='convention_checkin'&&child.convention_admitted) || (mode==='dropoff'&&config.sessions_required&&!programmeData?.session_recording_available)||(child.prior_day_unresolved&&!config.can_reconcile))return; setSaving(true); setError('');setSaved('')
    const data = new FormData(e.currentTarget)
    try {
      let actionVersion=child.version
      if(mode==='dropoff'&&assignmentDraft?.pending&&assignmentDraft.valid&&intake){
        const updated=await call(`/children/${child.id}`,'PATCH',{version:child.version,name:child.name,age_group:assignmentDraft.ageGroup,classroom:assignmentDraft.room,reason:'Programme group and classroom confirmed by staff with JP drop-off.'})
        actionVersion=updated.version
      }
      if (mode === 'contact') await call(`/children/${child.id}/contacts${editContact ? '/' + editContact.id : ''}`, editContact ? 'PUT' : 'POST', { ...contactBody(data), ...(editContact ? {version:child.version} : {}) })
      else if (mode === 'correction') await call(`/children/${child.id}`, 'PATCH', { version: child.version, name: field(data, 'name'), classroom: field(data, 'classroom'), age_group: field(data, 'age_group') || null, reason: field(data, 'notes') })
      else await execute({ action: mode, session_id:mode==='dropoff'?(field(data,'session_id')||null):null, programme_date:child.today,adult_name: field(data, 'adult_name') || null, relationship: field(data, 'relationship') || null,
        phone: field(data, 'phone') || null, ...(mode==='release'&&field(data,'verify_existing_collector')==='yes'?{verify_existing_collector:true,collector_adult_verified:checked(data,'collector_adult_verified'),collector_authorization_confirmed:checked(data,'collector_authorization_confirmed')}:{}), contact_id: field(data, 'contact_id')==='__new__'?null:field(data, 'contact_id') || null, ...(mode==='release'&&field(data,'collector_mode')==='new'?{new_collector:{name:field(data,'collector_name'),phone:field(data,'collector_phone'),relationship:field(data,'collector_relationship'),adult_verified:checked(data,'collector_adult_verified'),authorization_confirmed:checked(data,'collector_authorization_confirmed')}}:{}), identity_checked: checked(data, 'identity_checked'),
        adult_verified: checked(data, 'adult_verified'), allergy: data.has('allergy') && field(data, 'allergy') !== '' ? field(data, 'allergy') === 'yes' : null,
        accommodation: data.has('accommodation') && field(data, 'accommodation') !== '' ? field(data, 'accommodation') === 'yes' : null,
        allergy_handling:field(data,'allergy_handling')||'refer', accommodation_handling:field(data,'accommodation_handling')||'refer', allergy_notes:field(data,'allergy_notes')||null, accommodation_notes:field(data,'accommodation_notes')||null, allergy_wristband_assigned:checked(data,'allergy_wristband_assigned'), accommodation_wristband_assigned:checked(data,'accommodation_wristband_assigned'),
        notes: field(data, 'notes') || null, wristband_assigned: checked(data, 'wristband_assigned'), screening_wristband_assigned: checked(data,'screening_wristband_assigned'), outing_id: field(data, 'outing_id') || null, ...(returning?{reuse_previous_screening:true,returning_dropoff_token:returning.token,returning_bands_checked:true,identity_checked:true}:{}) },actionVersion)
      await refresh()
      setSaved('Saved to this child’s record.')
      requestAnimationFrame(()=>{const dialog=detailRef.current?.closest('dialog');if(dialog)dialog.scrollTop=0})
    } catch (err) { setError(err.message); if (err.status === 409) await refresh() } finally {setSaving(false)}
  }
  return <section ref={detailRef} className={"jp-panel jp-detail"+(quickMode?" jp-quick-detail":"")} aria-label="Child record">
    {quickMode&&<div className="jp-quick-toolbar"><strong>Quick check-in · {QUICK_STATIONS.find(([id])=>id===quickStation)?.[1]}</strong><Button type="button" busy={busy} onClick={onStandard}>Open standard child record</Button></div>}
    <div className="jp-row jp-detail-heading"><div><span className="jp-eyebrow">Child record · {child.reference || 'Guest List'}</span><h2>{child.name}</h2>{config.can_open_guest_list&&<Link to={'/guests-redesign?guest='+child.guest_id}>Shared Guest List record</Link>}{child.session_name&&<p className="jp-notice">Custody session: {child.session_name}</p>}<p>{child.age_group} · {child.classroom || 'Awaiting classroom assignment'}</p></div><Button busy={busy && !config.read_only} type="button" className="jp-close" onClick={close} aria-label="Close child record"><Icon name="plus"/>Close</Button></div>
    {!quickMode&&(juniorCan(config,'attention')||juniorCan(config,'messages'))&&(attentionAvailable||!juniorCan(config,'messages'))&&<Button type="button" className="jp-parent-attention-action jp-primary" busy={busy||config.read_only||!attentionAvailable} onClick={()=>setShowAttention(true)}>Request parent attention</Button>}
    {!quickMode&&juniorCan(config,'messages')&&<Button type="button" className={'jp-parent-attention-action '+(!attentionAvailable?'jp-primary':'')} busy={busy||config.read_only} onClick={()=>{setGuardianMessageDraft(null);setShowGuardianMessage(true)}}>Message guardian</Button>}
    {!quickMode&&intake&&child.contacts.length>0&&<Button type="button" busy={busy||config.read_only} onClick={()=>editGuardianContact(false)}>{missingGuardianAddress?'Add guardian email / mobile':'Edit guardian contact'}</Button>}
    {showGuardianEditor&&<WorkspaceDialog title={'Guardian contact: '+child.name} onClose={()=>{if(!busy)setShowGuardianEditor(false)}}><section className="jp-panel"><div className="jp-row"><h2>Guardian contact · {child.contacts[0]?.name}</h2><button type="button" aria-label="Close guardian contact" disabled={busy} onClick={()=>setShowGuardianEditor(false)}>Close</button></div><form onSubmit={saveGuardianContact}><fieldset disabled={busy||config.read_only}><ContactFields contact={child.contacts[0]} guestPool={guestPool}/>{guardianError&&<p role="alert" className="jp-error">{guardianError}</p>}<Button className="jp-primary" busy={busy||config.read_only}>Save guardian contact</Button></fieldset></form></section></WorkspaceDialog>}
    {showGuardianMessage&&<WorkspaceDialog title={'Message guardian: '+child.name} onClose={()=>setShowGuardianMessage(false)}><div className="jp-panel"><div className="jp-row"><h2>Message guardian · {child.name}</h2><button type="button" onClick={()=>setShowGuardianMessage(false)} aria-label="Close guardian message">Close</button></div><p>Send a general message to the linked guardian. This does not record drop-off, screening or pickup.</p>{missingGuardianAddress&&<div className="jp-warning" role="alert"><p>No guardian email or mobile is saved. Add one before sending.</p>{intake?<button type="button" onClick={()=>editGuardianContact(true)}>Add guardian email / mobile</button>:<p>Ask an Admin to update the guardian contact.</p>}</div>}<JuniorQuickMessages call={call} config={config} eventName={eventName} initialParentIds={guardianIds} childId={child.id} initialDraft={guardianMessageDraft}/></div></WorkspaceDialog>}
    {showAttention&&<WorkspaceDialog title={'Parent attention: '+child.name} onClose={()=>{if(!busy)setShowAttention(false)}}><JuniorParentAttention child={child} call={call} onClose={()=>{if(!busy)setShowAttention(false)}}/></WorkspaceDialog>}
    {saved&&<p className="jp-success jp-saved-feedback" role="status"><Icon name="check" size={17}/>{saved}</p>}
    {releasedToday&&<section className="jp-released-summary" aria-label="Pickup complete"><span className="jp-eyebrow">Pickup complete</span><h3><Icon name="check" size={22}/>Released</h3><p>{pickup?<>Picked up <time dateTime={pickup.occurred_at.endsWith('Z')?pickup.occurred_at:pickup.occurred_at+'Z'}>{stamp(pickup.occurred_at,tz)}</time>{pickup.adult_name&&<> · {pickup.adult_name}</>}</>:'Pickup time unavailable. Review the movement history.'}</p><p>This child is no longer in JP custody. Record same-day re-entry only if an adult brings them back for another supervised session today. Verify the adult and confirm screening and wristbands again.</p></section>}
    <section className="jp-day-status" aria-label="Daily check-in status"><div className="jp-row"><strong>Today · {child.today}</strong><span className={'jp-status '+(child.convention_admitted?'jp-classroom':'jp-support_desk')}>{config.ncnmo_programme?'Platform':'Convention'}: {child.convention_admitted?'Checked in':'Not checked in'}</span></div><p>{releasedToday?'Pickup is complete for today. No further action is needed unless the child returns.':beforeDropoff?`${config.ncnmo_programme?'Day 0: Platform check-in only. Daily':'Convention check-in only.'} JP drop-off begins ${config.dropoff_start_date}.`:needsConvention?(config.ncnmo_programme?'Complete Platform check-in before daily JP drop-off.':'Complete convention check-in before JP drop-off.'):child.started_today?'Today’s JP drop-off is recorded.':'A fresh JP drop-off is required for today.'}{child.programme_date&&' Last programme day: '+child.programme_date+'.'}</p></section>
    <JuniorPhotoConsent key={child.id+':photo:'+child.version} child={child} config={config} call={call} onSaved={refresh} disabled={busy}/>
    <JuniorOutingQualification qualification={child.outing_qualification} detail call={call} childId={child.id} child={child} canConfirm={!!config.can_configure} onApproved={refresh} disabled={busy||config.read_only} onMessage={juniorCan(config,'messages')?draft=>{setGuardianMessageDraft(draft);setShowGuardianMessage(true)}:null}/>
    {child.prior_day_unresolved&&<p className="jp-warning" role="alert">Previous-day custody is still open. A supervisor must reconcile the last recorded location before a new daily drop-off. This record has not been automatically released or reset.</p>}
    <p className={`jp-status jp-${child.prior_day_unresolved?'support_desk':child.location}`}>{child.prior_day_unresolved?'Previous day open · ':''}{locationTitle(child.location)}</p>
    {!collectors.length && !releasedToday && <div className="jp-warning"><p>No authorized adult collector. Final release is blocked; drop-off and screening can continue.</p>{intake?<Button busy={busy} type="button" onClick={()=>recover('contact')}>{child.contacts.length?'Review collector authorization':'Add authorized collector'}</Button>:<><p>Ask an Admin or a volunteer with guardian-edit permission to authorize the collector.</p><Button type="button" busy={busy} onClick={()=>setReferral(true)}>Refer to help desk</Button></>}</div>}
    <div className="jp-next-action"><span className="jp-eyebrow">{mode==='complete'||mode==='quick_wait'?'Current state':'Next step'}</span><h3>{mode==='quick_wait'?'No handover to record here':visibleActions.length ? (titles[mode]||'Choose what happens next') : (!canChangeChild?'View child record':beforeDropoff?(config.ncnmo_programme?'Platform check-in completed':'Convention arrival completed'):'Support desk clearance required')}</h3>{!quickMode && canChangeChild && !visibleActions.length && !beforeDropoff && <p>Ask an authorized support desk volunteer to review this child before classroom arrival.</p>}<div className="jp-action-choices">{visibleActions.map(action=><button type="button" key={action} aria-pressed={mode===action} disabled={busy||config.read_only||(child.prior_day_unresolved&&!config.can_reconcile)} onClick={()=>{setMode(action);setEditContact(null);setError('');attempt.current=null}}><Icon name={action==='release'?'shield':action==='classroom'?'check':'arrow'} size={17}/>{action==='return'?(child.location==='clinic'?'Return from clinic':'Return from other departure'):titles[action]}</button>)}</div></div>
    {support&&juniorCan(config,'dropoff')&&['clear_allergy','clear_accommodation'].includes(mode)&&<Button type="button" busy={busy||config.read_only} onClick={()=>recover('screening')}>Review all screening &amp; wristbands together</Button>}
    {missingClassroom&&<div className="jp-warning" role="alert"><p>Classroom not assigned. Confirm the child’s assigned room before classroom arrival.</p>{intake?<Button type="button" busy={busy||config.read_only} onClick={()=>recover('correction')}>Assign classroom</Button>:<Button type="button" busy={busy} onClick={()=>setReferral(true)}>Refer to help desk</Button>}</div>}
    {referral&&<div className="jp-notice" role="status"><strong>Help desk referral</strong><p>Keep {child.name} with a supervising volunteer at the current recorded location. Ask an Admin or a volunteer with Add/correct children &amp; guardians permission to open this record and {missingClassroom?'assign the classroom':'verify and authorize the collector'}. No movement or release has been recorded by this referral.</p><Button type="button" onClick={()=>setReferral(false)}>Dismiss referral instructions</Button></div>}
    {['contact','correction'].includes(mode)&&<Button type="button" busy={busy} onClick={()=>recover(childMode(child,config))}>Return to next step</Button>}
    {quickMode&&mode==='quick_wait'&&<p className="jp-notice jp-quick-wait" role="status">{quickWaiting(child,quickStation,config)}</p>}
    {!quickMode&&canChangeChild&&<details className="jp-other-actions"><summary>Other staff actions</summary><label>Staff action<select aria-label="Staff action" value={mode} disabled={busy||config.read_only||(child.prior_day_unresolved&&!config.can_reconcile)} onChange={e => { setMode(e.target.value); setEditContact(null); setError(''); attempt.current = null }}>
      {releasedToday&&<option value="complete">Released — pickup completed</option>}
      {['convention_checkin','dropoff','screening','assign_wristband','classroom','clinic','other','return','outing_depart','outing_return','release'].filter(action=>juniorActionCan(config,action)).map(action=><option key={action} value={action} disabled={action!=='convention_checkin'&&custodyBlocked}>{titles[action]||label(action)}</option>)}
      {support && <><option value="clear_allergy" disabled={custodyBlocked}>Clear allergy desk</option><option value="clear_accommodation" disabled={custodyBlocked}>Clear accommodation desk</option></>}
      {intake && <><option value="contact">Add guardian / collector</option><option value="correction">Correct name / classroom</option></>}
    </select></label></details>}
    {releasedToday&&mode==='dropoff'&&<Button type="button" busy={busy} onClick={()=>recover('complete')}>Cancel re-entry</Button>}
    {canChangeChild&&mode!=='complete'&&mode!=='quick_wait'&&<form className="jp-movement-form" key={mode + child.today + (editContact?.id || "")} onSubmit={submit}>
      {mode === 'convention_checkin' && <><p>Register arrival at the convention. This does not record JP drop-off, screening, wristbands or classroom custody.</p><label className="jp-check"><input name="identity_checked" type="checkbox" required />Child’s convention registration verified in person</label></>}
      {mode === 'dropoff' && <>{config.sessions_required&&!programmeData?.session_recording_available&&<p className="jp-warning">The programme session is unavailable. Refresh before recording this drop-off.</p>}<p className="jp-muted">{releasedToday?'Same-day re-entry starts a new custody handoff. Use this only when the child is physically back with the adult dropping them off. Confirm both screening answers and all required wristbands again.':config.dropoff_start_date?'After convention check-in, each JP day starts with a verified drop-off. This records today’s JP attendance.':'Each JP day starts with a verified drop-off. Confirming also completes convention check-in if needed and records today’s attendance.'}</p>{(programmeData?.sessions.length>0||config.sessions_required)&&<label>Programme session<select aria-label="Programme session" name="session_id" value={selectedSession} onChange={e=>setSelectedSession(e.target.value)} required={!!config.sessions_required} disabled={!programmeData?.session_recording_available}><option value="">{config.sessions_required?'Choose today’s session':'Standard drop-off (no named session)'}</option>{programmeData?.sessions.filter(s=>s.date===child.today).map(s=><option key={s.id} value={s.id}>{s.title}</option>)}</select></label>}{!returning&&programmeGroups.length>0&&<QuickAssignment compact={quickMode} assignedGroup={assignedGroup} room={child.classroom}><JuniorProgrammeAssignment child={child} groups={programmeGroups} assignedGroup={assignedGroup} onPendingChange={setAssignmentPending} onDraftChange={setAssignmentDraft} canEdit={intake} readOnly={config.read_only} busy={busy} call={call} refresh={refresh}/></QuickAssignment>}
      {missingProgrammeGroup&&<p className="jp-warning" role="alert">Choose this child’s programme group and classroom. They will be saved when you confirm drop-off.</p>}
      {wrongSessionGroup&&<p className="jp-warning" role="alert">This session does not include the selected programme group. Choose a session for {readyGroup.label}.</p>}{returning?<section className="jp-notice" aria-label="Returning child drop-off"><strong>Ready for today · {returning.guardian.name}</strong><p>Using screening confirmed on {returning.previous_day}. Allergy: {returning.allergy?'Yes':'No'} · Accommodation: {returning.accommodation?'Yes':'No'} · {returning.required_bands} required wristband{returning.required_bands===1?'':'s'}.</p><p>Confirm drop-off means this guardian is physically present, the screening details are unchanged, and you checked the required wristbands today.</p><button type="button" disabled={busy} onClick={()=>setReviewReturning(true)}>Review / change today’s details</button></section>:<DropoffFields contacts={child.contacts} compact={quickMode}/>}</>}
      {mode==='dropoff'&&config.dropoff_classroom_receipt_enabled&&<p className="jp-notice">Confirm drop-off also records arrival in <strong>{assignmentDraft?.valid?assignmentDraft.room:child.classroom||'the assigned classroom'}</strong>. Pending screening, wristbands or support referrals must be completed first.</p>}
      {!returning&&['dropoff', 'screening'].includes(mode) && <JuniorScreeningFields key={mode+child.id+(child.programme_date||'new')} profile={child.screening_profile} compact={quickMode} canComplete={support} standardAssigned={mode!=='dropoff'&&!!child.screening_wristband_assigned}/>}
      {mode==='assign_wristband'&&<label className="jp-check jp-band-confirm"><input name="screening_wristband_assigned" type="checkbox" required defaultChecked={mode!=='dropoff'&&!!child.screening_wristband_assigned}/>Standard screening wristband physically issued or checked on this child</label>}
      {['clear_allergy', 'clear_accommodation'].includes(mode) && <>{deskProfile?.details&&<details><summary>Saved screening details</summary><p style={{whiteSpace:'pre-wrap'}}>{deskProfile.details}</p>{deskProfile.details.length>2000&&<p>Record the relevant summary below (up to 2,000 characters). The full saved answer remains above.</p>}</details>}<label>Restricted details<input name="notes" required maxLength={2000} defaultValue={deskDefault} /></label><label className="jp-check"><input name="wristband_assigned" type="checkbox" required />Details reviewed and wristband assigned</label></>}
      {mode==='classroom'&&<p className="jp-notice">Assigned classroom: <strong>{child.classroom||'Not assigned — ask the help desk'}</strong>. Classroom receipt uses this child’s saved assignment.</p>}
      {['clinic', 'other'].includes(mode) && <><label>Accompanying adult<input name="adult_name" required maxLength={255} /></label><label>Reason / internal note{mode === 'other' ? ' (required)' : ' (optional)'}<textarea name="notes" required={mode === 'other'} maxLength={2000} /></label><p>Internal details are excluded from guardian messages.</p></>}
      {['outing_depart', 'outing_return'].includes(mode) && <label>Outing<select aria-label="Outing" name="outing_id" defaultValue={outingContext?.outingId||''} required><option value="">Choose an outing</option>{outings.filter(o => !o.closed && o.members.some(m => m.id === child.id)).map(o => <option key={o.id} value={o.id}>{o.name} · {o.date}</option>)}</select></label>}
      {mode === 'release' && <JuniorPickupCollector collectors={collectors} canAdd={intake&&!config.read_only} isNew={newCollector&&intake} onNewChange={setNewCollector} childId={child.id}/>}
      {mode === 'contact' && <><h3>{editContact ? 'Edit guardian / authorization' : 'New guardian contact'}</h3><ContactFields contact={editContact || {}} guestPool={guestPool} /></>}
      {mode === 'correction' && <><label>Correct child name<input name="name" required defaultValue={child.name} /></label><label>Age group<input name="age_group" defaultValue={child.age_group} /></label><label>Classroom<select name="classroom" defaultValue={child.classroom}><option value="">Awaiting classroom assignment</option>{config.classrooms.map(x => <option key={x}>{x}</option>)}</select></label><label>Reason for correction<textarea name="notes" required minLength={3} /></label></>}
      {quickMode&&["classroom","clinic","other","return","outing_depart","outing_return"].includes(mode)&&<label className="jp-check"><input type="checkbox" name="quick_handover_confirmed" required/>I witnessed this physical handover and verified the child is present.</label>}
      {error && <p role="alert" className="jp-error">{error}</p>}
      <Button busy={busy || missingClassroom || missingCollector || missingProgrammeGroup || wrongSessionGroup || assignmentBlocked || !juniorCan(config,['contact','correction'].includes(mode)?'children':mode.startsWith('clear_')?'support':'checkin') || config.read_only || (custodyBlocked&&!['convention_checkin','contact','correction'].includes(mode)) || (mode==='convention_checkin'&&child.convention_admitted) || (mode==='dropoff'&&config.sessions_required&&!programmeData?.session_recording_available) || (child.prior_day_unresolved&&!config.can_reconcile)} className="jp-primary">{busy ? 'Recording…' : mode === 'release' ? 'Confirm verified pickup' : mode === 'contact' ? 'Save guardian details' : mode === 'correction' ? 'Save shared record' : 'Confirm ' + ({convention_checkin:config.ncnmo_programme?'Platform check-in':'convention check-in',dropoff:releasedToday?'same-day re-entry':'drop-off',assign_wristband:'screening wristband',classroom:'classroom arrival',screening:'screening',clear_allergy:'allergy desk clearance',clear_accommodation:'accommodation desk clearance',clinic:'clinic departure',other:'temporary departure',return:'return to JP',outing_depart:'outing departure',outing_return:'outing return'}[mode] || 'movement')}</Button>
      <p className="jp-muted jp-delivery-hint"><Icon name="bell" size={15}/>{config.notifications_enabled ? 'Guardian updates are enabled. Check Notifications for delivery.' : 'Guardian sending is paused. This change will still be recorded.'}</p>
    </form>}
    <QuickSecondary enabled={quickMode}><JuniorNameTags call={call} eventName={eventName} disabled={externalBusy} children={[child]}/>
    <details className="jp-child-secondary"><summary>Festio Juniors badge QR</summary><img width="160" height="160" src={child.badge_data_url} alt={`Festio Juniors badge for ${child.name}`} /><p>This badge identifies the child; it does not authorize pickup.</p><a href={child.badge_data_url} download={`junior-${child.reference || child.id}.png`}>Download badge QR</a></details>
    {!beforeDropoff&&!['dropoff','screening'].includes(mode)&&<><div className="jp-screening"><span>Allergy: {child.allergy === null ? 'Not screened' : child.allergy ? child.allergy_cleared ? 'Review complete' : 'Review needed' : 'No'}</span><span>Accommodation: {child.accommodation === null ? 'Not screened' : child.accommodation ? child.accommodation_cleared ? 'Review complete' : 'Review needed' : 'No'}</span></div>
    <div className="jp-wristband-record" aria-label="Wristband record"><div className="jp-row"><strong>Wristbands</strong><span>{[child.screening_wristband_assigned,child.allergy&&child.allergy_cleared,child.accommodation&&child.accommodation_cleared].filter(Boolean).length} of {1+Number(!!child.allergy)+Number(!!child.accommodation)} required bands recorded</span></div><div>{[['Standard screening',true,child.screening_wristband_assigned],['Allergy',child.allergy,child.allergy_cleared],['Accommodation',child.accommodation,child.accommodation_cleared]].filter(([,required])=>required).map(([name,,issued])=><span className={'jp-status '+(issued?'jp-classroom':'jp-support_desk')} key={name}>{name}: {issued?'Issued':'Pending'}</span>)}</div><p>Every screened child needs the standard band. Allergy and accommodation bands are additional; a child with both needs all three.</p></div>
    </>}
    {!!child.contacts.length&&<section className="jp-guardian-summary" aria-label="Linked guardians"><Icon name="users" size={21}/><div><small>Linked guardian{child.contacts.length>1?'s':''}</small>{child.contacts.map(c=><div key={c.id}><strong>{c.name}</strong>{(intake||juniorCan(config,'messages'))&&<span>{c.phone&&<a href={'tel:'+c.phone}>Call</a>}{c.email&&<a href={'mailto:'+c.email}>Email</a>}</span>}</div>)}</div></section>}
    <TemporaryCycle child={child} tz={tz}/>
    {support && <details><summary>Restricted desk notes</summary><p>Allergy: {child.allergy_notes || 'No details recorded'}</p><p>Accommodation: {child.accommodation_notes || 'No details recorded'}</p></details>}
    {(intake||juniorCan(config,'messages')) && <details><summary>Guardian contacts and authorizations</summary>{child.contacts.map(c => <div key={c.id} className="jp-contact"><strong>{c.name} · {label(c.relationship)}</strong><p>{c.email || 'Email missing'} · {c.phone || 'Phone missing'}</p><p>{c.pickup_authorized ? 'Pickup authorized' : 'Pickup not authorized'} · SMS {c.sms_consent ? 'permission recorded' : 'permission missing'}</p><>{intake&&<Button busy={busy} type="button" onClick={() => {setMode("contact");setEditContact(c);setError("")}}>Edit contact / authorization</Button>}{intake&&<Button busy={busy} type="button" onClick={async () => { if (!window.confirm(`Remove ${c.name} from this child’s contacts?`)) return; try { await call(`/children/${child.id}/contacts/${c.id}`, 'DELETE'); await refresh() } catch (err) { setError(err.message) } }}>Remove authorization / contact</Button>}</></div>)}</details>}
    <JuniorHistoryList key={child.id+':'+child.version} items={child.history} initialCursor={child.history_next_cursor} path={`/children/${child.id}/history`} call={call} title="Movement history" buttonLabel="Load older movements" renderItems={history=><JuniorMovementHistory rows={history} childName={child.name} timezone={tz} ncnmo={config.ncnmo_programme}/>}/>
    </QuickSecondary>
  </section>
}

function AddChild({ config, call, done, busy, guestPool }) {
  const [error, setError] = useState('')
  const [hasGuardian,setHasGuardian] = useState(true)
  const [selectedGuest,setSelectedGuest] = useState('')
  return <section className="jp-panel"><h2>Add a missing child</h2><p>Search Guest List first. New children are saved once in Guest List as juniors; adding them does not record attendance or authorize release.</p><form onSubmit={async e => {
    e.preventDefault(); const data = new FormData(e.currentTarget); setError('')
    try { await call('/children', 'POST', { guest_id: selectedGuest || null, confirm_junior: checked(data,'confirm_junior'), name: field(data, 'name'), reference: field(data, 'reference') || null, age_group: field(data, 'age_group'), classroom: field(data, 'classroom'), guardian: field(data, 'guardian_name') ? contactBody(data) : null, confirm_same_name: checked(data, 'confirm_same_name') }); await done() } catch (err) { setError(err.message) }
  }}><label>Use an existing guest<select aria-label="Existing child guest" value={selectedGuest} onChange={e=>{setSelectedGuest(e.target.value);e.target.form.elements.name.value=guestPool.find(g=>g.id===e.target.value)?.name||''}}><option value="">Create a missing child in Guest List</option>{guestPool.filter(g=>!g.enrolled).map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>{selectedGuest&&<label className="jp-check"><input type="checkbox" name="confirm_junior" required/>I checked this Guest List record and confirm they are a child</label>}<label>Child’s real full name<input name="name" required readOnly={!!selectedGuest} maxLength={255} /></label><label>Roster reference / badge ID (optional)<input name="reference" maxLength={100} /></label><label>Age group (if known)<input name="age_group" placeholder="Pending confirmation" maxLength={80} /></label><label>Assigned classroom<select name="classroom"><option value="">Assign later at help desk</option>{config.classrooms.map(x => <option key={x}>{x}</option>)}</select></label>
    <label className="jp-check"><input type="checkbox" checked={hasGuardian} onChange={e=>setHasGuardian(e.target.checked)}/>Guardian details available now</label>{hasGuardian ? <ContactFields guestPool={guestPool} /> : <p className="jp-warning">Guardian details pending. Final release stays blocked until an adult is authorized.</p>}<label className="jp-check"><input name="confirm_same_name" type="checkbox" />I checked: this is a different child with the same name</label>
    {error && <p className="jp-error" role="alert">{error}</p>}<div className="jp-row"><Button busy={busy} className="jp-primary">Save child</Button><Button busy={busy} type="button" onClick={done}>Cancel</Button></div></form></section>
}

function BulkImport({ config, call, done, busy }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const rows = text.replace(/\r/g, '').split('\n').filter(line=>line.trim()).map(line => line.split('\t').map(x => x.trim()))
  return <section className="jp-panel"><h2>Paste the Festio Juniors roster</h2><p>Paste spreadsheet rows without a header. Columns: <b>Child full name, Roster reference, Age group, Classroom, Guardian name, Guardian email, Guardian mobile.</b> Only the child’s name is required; leave unknown columns empty. Tab-separated; up to 200 rows. Use +country-code phone numbers.</p><p>SMS permission and pickup authorization remain unconfirmed after import. Intake staff must verify them.</p><label>Roster rows<textarea className="jp-paste" value={text} onChange={e => setText(e.target.value)} placeholder={'Amina Yusuf\tJP-024\tAges 5–6\tGroup C\tMaryam Yusuf\tmaryam@example.com\t+12025550146'} /></label>
    <p>{text.trim() ? rows.length : 0} rows · Classrooms: {config.classrooms.join(', ') || 'Configure classrooms first'}</p>
    {error && <p className="jp-error" role="alert">{error}</p>}<div className="jp-row"><Button busy={busy || !text.trim()} className="jp-primary" onClick={async () => {
      setError(''); if (rows.some(r => r.length > 7 || !r[0])) { setError('Provide a child name and up to seven tab-separated columns.'); return }
      try { await call('/import', 'POST', { children: rows.map(r => ({ name: r[0], reference: r[1] || null, age_group: r[2] || '', classroom: r[3] || '', guardian: r[4] ? { name: r[4], relationship: 'parent', email: r[5] || null, phone: r[6] || null, notify: true } : null })) }); await done() } catch (err) { setError(err.message) }
    }}>Import roster</Button><Button busy={busy} onClick={done}>Cancel</Button></div></section>
}

function Settings({ config, call, reload, busy }) {
  const [error, setError] = useState('')
  const [classroomsDirty,setClassroomsDirty]=useState(false)
  const [supportRoomsDirty,setSupportRoomsDirty]=useState(false)
  return <section className="jp-panel"><h2>Festio Juniors settings</h2><JuniorQuickCheckinSetting config={config} call={call} reload={reload} busy={busy}/><p>Settings apply only to this event. Guest List holds the shared child and guardian records. JP keeps its own custody, screening and outing history.</p><JuniorClassroomSettings config={config} call={call} reload={reload} busy={busy} onDirtyChange={setClassroomsDirty}/><JuniorSupportRooms config={config} call={call} reload={reload} busy={busy} onDirtyChange={setSupportRoomsDirty}/><h3>Access, schedule & notifications</h3><form onSubmit={async e => {
    e.preventDefault(); if(classroomsDirty||supportRoomsDirty){setError('Save your room changes above first.');return} const data = new FormData(e.currentTarget); setError('')
    try { await call('/config','PUT',{ enabled: checked(data,'enabled'), notifications_enabled: checked(data,'notifications_enabled'), photo_consent_enabled:checked(data,'photo_consent_enabled'),photo_consent_wording:field(data,'photo_consent_wording'), guardian_badges_enabled:checked(data,'guardian_badges_enabled'), guardian_sms_footer:checked(data,'guardian_sms_footer'), guardian_channels:data.getAll('guardian_channels'), guardian_actions:data.getAll('guardian_actions'), dropoff_start_date:field(data,'dropoff_start_date')||null }); await reload() } catch(err) { setError(err.message) }
  }}><label className="jp-check"><input name="enabled" type="checkbox" defaultChecked={config.enabled} />Enable Festio Juniors for this event</label><label>JP drop-off starts<input type="date" name="dropoff_start_date" defaultValue={config.dropoff_start_date||""}/></label><p>{config.ncnmo_programme?'Day 0 is Platform check-in. From Day 1, daily JP drop-off begins on the configured date. Children complete Platform check-in first.':'Set the first JP drop-off date to separate convention arrival from daily child handoffs. Children must complete convention check-in first. Leave blank to keep combined admission and drop-off.'}</p><p>Use Volunteers to assign the Admin or Volunteer role and choose each volunteer’s permissions.</p><fieldset><legend>Photography permission</legend><label className="jp-check"><input name="photo_consent_enabled" type="checkbox" defaultChecked={config.photo_consent_policy?.enabled}/>Show Yes / No photography permission at check-in</label><label>Photography question<textarea name="photo_consent_wording" minLength={30} maxLength={2000} required defaultValue={config.photo_consent_policy?.wording||''}/></label><p>Unanswered means no photos. The existing guardian link is used automatically. Turning this off hides the question and keeps previously recorded answers.</p></fieldset><fieldset><legend>Automatic guardian movement updates</legend><label className="jp-check"><input name="notifications_enabled" type="checkbox" defaultChecked={config.notifications_enabled} />Enable automatic movement messages</label><p>Send only after staff records a handoff. Turning this off pauses automatic movement messages; staff attention requests and manual badge sharing are separate. Paused history is not replayed.</p><strong>Channels</strong>{[['sms','SMS'],['email','Email']].map(([id,title])=><label className="jp-check" key={id}><input name="guardian_channels" type="checkbox" value={id} defaultChecked={(config.guardian_channels||['email','sms']).includes(id)}/>{title}</label>)}<strong>Notify guardians for</strong>{[['dropoff','JP drop-off'],['release','Final authorized pickup'],['outing_depart','Outing departure'],['outing_return','Outing return'],['classroom','Classroom arrival'],['clinic','Clinic departure'],['other','Other temporary departure'],['return','Return from temporary departure']].map(([id,title])=><label className="jp-check" key={id}><input name="guardian_actions" type="checkbox" value={id} defaultChecked={(config.guardian_actions||['dropoff','release','outing_depart','outing_return','classroom','clinic','other','return']).includes(id)}/>{title}</label>)}<p>Recommended: SMS for drop-off, final pickup and outing departure/return only. All moves remain in history. Use a staff-approved attention message or call for clinic concerns. Each recipient still needs current contact details and recorded channel permission; SMS also requires provider readiness and message credits.</p></fieldset><fieldset><legend>Guardian SMS wording</legend><label className="jp-check"><input name="guardian_sms_footer" type="checkbox" defaultChecked={config.guardian_sms_footer!==false}/>Include SMS help and opt-out footer</label><p>Controls the footer on JP movement, parent-attention and child QR SMS. It does not change recipient permissions or provider suppression lists.</p></fieldset><fieldset><legend>Manual child QR sharing</legend><label className="jp-check"><input name="guardian_badges_enabled" type="checkbox" defaultChecked={config.guardian_badges_enabled!==false}/>Allow reviewed QR badge sharing by SMS or email</label><p>Open Children → Send children’s QR badges to preview recipients and messages. SMS sends private links; email sends images. Nothing is distributed automatically. Turning this off also blocks unsent queued badge batches.</p></fieldset>{error && <p role="alert" className="jp-error">{error}</p>}<Button busy={busy||classroomsDirty} className="jp-primary">Save access, schedule & notifications</Button></form></section>
}


function Workspace({ eventId }) {
  const { event, refresh: refreshEvent } = useEventDetails(eventId)
  const {user}=useAuth()
  const [programmeData,setProgrammeData]=useState(null),[sessionContext,setSessionContext]=useState(null)
  const [moreOpen,setMoreOpen]=useState(false),[myShifts,setMyShifts]=useState([]),[outingContext,setOutingContext]=useState(null)
  const [guestPool,setGuestPool]=useState([])
  const openedGuest=useRef('')
  const selectedChild=useRef(null)
  const [config, setConfig] = useState(null), [children, setChildren] = useState([]), [outings, setOutings] = useState([]), [items, setItems] = useState([]), [notices, setNotices] = useState([])
  const [outingFilter,setOutingFilter]=useState('all')
  const [classroomFilter,setClassroomFilter]=useState('all')
  const searchRef=useRef(null)
  const [tab, setTab] = useState(()=>new URLSearchParams(window.location.search).get('tab')||'overview'), [query, setQuery] = useState(''), [location, setLocation] = useState('all'), [camera, setCamera] = useState(false)
  const [familyOpen,setFamilyOpen]=useState(false)
  const [childrenView,setChildrenView]=useState('find')
  const [quickChildStation,setQuickChildStation]=useState(null)
  const [phoneLookup,setPhoneLookup]=useState({key:'',ids:[],pending:false,error:''})
  const [child, setChild] = useState(null), [panel, setPanel] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false), [success, setSuccess] = useState('')
  const [resourcesReady,setResourcesReady]=useState(false)
  const [quickMessageRecipients,setQuickMessageRecipients]=useState(null)
  const mounted = useRef(true)
  useEffect(()=>{const key=e=>{if(e.key==='/'&&!['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName)&&!document.querySelector('dialog[open]')){e.preventDefault();searchRef.current?.focus()}};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key)},[])
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[])
  const call = useCallback(async (path, method='GET',body) => {
    const write=method!=='GET' && path!=='/resolve'; if(write) {setBusy(true);setSuccess('')}
    try { const result=await api.junior(eventId,path,method,body); if(write && mounted.current)setSuccess(path.endsWith('/actions') ? (body?.action==='convention_checkin'?(isNCNMO(eventId)?'Platform check-in recorded. Daily JP drop-off remains separate.':'Convention check-in recorded. JP drop-off remains separate.'):body?.action==='dropoff'?'Today’s JP drop-off recorded.':'Movement recorded. The headcount is up to date.') : path==='/classrooms' ? 'Classrooms saved for this event.' : path==='/config' ? 'Event settings saved.' : 'Saved to the shared event record.'); return result }
    finally {if(write && mounted.current)setBusy(false)}
  },[eventId])
  const load=useCallback(async()=>{
    if(!eventId)return
    try {
      const cfg=await call('/config'); if(!mounted.current)return; setConfig({...cfg,ncnmo_programme:isNCNMO(eventId)})
      if(!cfg.enabled || !cfg.role)return
      const [kids,trips,stock,messages,guests,mine,programme]=await Promise.all([
        juniorViewChildren(cfg)?call('/children'):[], juniorViewChildren(cfg)&&cfg.classroom_scope!=='assigned'?call('/outings'):[],
        juniorCan(cfg,'inventory')?call('/inventory'):[], juniorCan(cfg,'messages')?call('/notifications'):[], juniorCan(cfg,'children')?call('/guests'):[],call('/team/mine'),(cfg.programme_configured||cfg.can_configure?call('/programme').catch(()=>null):null)])
      if(!mounted.current)return;setProgrammeData(programme);setMyShifts(mine.shifts||[]);setChildren(kids);setOutings(trips);setItems(stock);setNotices(messages);setGuestPool(guests);setResourcesReady(true);setError('')
    }catch(err){if(mounted.current)setError(err.message)}
  },[call])
  useEffect(()=>{load()},[load])
  useEffect(()=>{const target=new URLSearchParams(window.location.search).get('guest');if(target&&openedGuest.current!==target){const found=children.find(c=>c.guest_id===target);if(found){openedGuest.current=target;open(found.id)}}},[children])
  useEffect(()=>{const id=setInterval(()=>{if(!document.hidden&&!busy&&!child&&!panel)load()},15000);return()=>clearInterval(id)},[load,busy,child,panel])
  function closeChild(){setQuickChildStation(null);selectedChild.current=null;setChild(null);setOutingContext(null);setSessionContext(null)}
  async function open(id,context=null){selectedChild.current=id;setOutingContext(context);setError('');try {const result=await call(`/children/${id}`);if(mounted.current&&selectedChild.current===id){const trip=context&&outings.find(o=>o.id===context.outingId);const valid=context&&trip&&!trip.closed&&!result.prior_day_unresolved&&(context.action==='outing_return'?result.location==='outing':result.location==='classroom'&&trip.date===result.today);setOutingContext(valid?context:null);setSessionContext(context?.sessionId&&programmeData?.sessions.some(s=>s.id===context.sessionId)&&['not_arrived','released'].includes(result.location)?context:null);setChild(result);setPanel('')}}catch(err){if(selectedChild.current===id)setError(err.message)}}
  async function openQuick(id,station){setQuickChildStation(station);await open(id)}
  async function refreshChild(){if(child&&selectedChild.current===child.id)await open(child.id);await load()}
  const guardianDigits=phoneQuery(query)
  const canFindGuardian=!!config&&['checkin','children','messages'].some(p=>juniorCan(config,p))
  const guardianKey=guardianDigits&&canFindGuardian?eventId+':'+guardianDigits+':'+(config.classrooms||[]).join('|'):''
  const guardianPending=!!guardianKey&&(phoneLookup.key!==guardianKey||phoneLookup.pending)
  useEffect(()=>{
    let alive=true
    if(!guardianKey){setPhoneLookup(old=>old.key?{key:'',ids:[],pending:false,error:''}:old);return}
    setPhoneLookup({key:guardianKey,ids:[],pending:true,error:''})
    const timer=setTimeout(()=>{call('/children?guardian_phone='+encodeURIComponent(guardianDigits)).then(rows=>{if(alive)setPhoneLookup({key:guardianKey,ids:rows.map(c=>c.id),pending:false,error:''})}).catch(e=>{if(alive)setPhoneLookup({key:guardianKey,ids:[],pending:false,error:e.message})})},250)
    return()=>{alive=false;clearTimeout(timer)}
  },[guardianKey,guardianDigits,call,children])
  if(!eventId)return <p className="jp-panel">Choose an event to open Festio Juniors.</p>
  if(!config)return <section className="jp-panel jp-loading" role="status"><Icon name="shield" size={32}/><h2>{error ? 'Unable to load Festio Juniors' : 'Getting your workspace ready…'}</h2>{error&&<><p>{error}</p><Button onClick={load}>Try again</Button></>}</section>
  if(config.enabled&&config.role&&!resourcesReady)return <main className="jp-workspace"><section className="jp-panel jp-loading" role="status"><Icon name="shield" size={32}/><h2>{error?'Unable to load workspace':'Loading your event workspace…'}</h2><p>{error||'Getting current headcounts and available tasks.'}</p>{error&&<Button onClick={load}>Try again</Button>}</section></main>
  const role=config.role, intake=juniorCan(config,'children') && !config.read_only
  const canReport=juniorCan(config,'reports')
  const tabs=[['overview','Overview'],...(config.quick_checkin_enabled&&juniorViewChildren(config)?[['quick_checkin','Quick check-in (optional)']]:[]),...(config.programme_configured?[['classroom','My classroom'],['programme','Programme'],...(juniorViewChildren(config)&&config.classroom_scope!=='assigned'?[['gala','Gala childcare']]:[]),...(config.can_configure||juniorCan(config,'volunteers')||juniorCan(config,'reconcile')?[['supervisor','Supervisor']]:[])]:config.can_configure?[['programme','Programme setup']]:[]),...(juniorViewChildren(config)?[['children','Children & movements'],['referrals','Support desks'],...(config.classroom_scope!=='assigned'?[['outings','Outings']]:[])]:[]),...(juniorCan(config,'inventory')?[['inventory','Inventory']]:[]),...(juniorCan(config,'messages')?[['notifications','Notifications']]:[]),...(['messages','attention','volunteers'].some(p=>juniorCan(config,p))?[['quick_messages','Send a message']]:[]),...(canReport?[['reports','JP Reports']]:[]),['welcome','Staff welcome'],['guide','Volunteer guide'],['help','Help & flow'],['volunteers',juniorCan(config,'volunteers')?'Teachers & volunteers':'My shifts'],...(config.can_configure?[['settings','Settings']]:[])]
  const activeTab=tabs.some(([id])=>id===tab)?tab:'overview'
  const careActive=activeTab==='children'&&!familyOpen&&childrenView==='care'&&juniorCan(config,'support')
  const primaryTabs=(juniorCan(config,'volunteers')?['overview','classroom','programme','children','volunteers','inventory','reports']:['overview','children','classroom','programme','volunteers']).flatMap(key=>tabs.filter(([id])=>id===key))
  const toolGroups=[['Daily workspace',['classroom','programme']],['Child movements',['gala','referrals','outings']],['Team & operations',['supervisor','volunteers','inventory','notifications','quick_messages','reports']],['Help & setup',['quick_checkin','welcome','guide','help','settings']]]
  const secondaryActive=!primaryTabs.some(([id])=>id===activeTab)
  const counts=children.reduce((acc,c)=>c.prior_day_unresolved?acc:({...acc,[c.location]:(acc[c.location]||0)+1}),{})
  const searchTerm=query.trim().toLowerCase()
  const showResults=activeTab==='referrals'||!!searchTerm||location!=='all'||classroomFilter!=='all'||outingFilter!=='all'
  const showFilters=showResults||location!=='all'||classroomFilter!=='all'
  const filtered=children.filter(c=>matchesOutingFilter(c,outingFilter)&&((`${c.name} ${c.reference||''} ${c.classroom}`).toLowerCase().includes(searchTerm)||(phoneLookup.key===guardianKey&&phoneLookup.ids.includes(c.id)))&&(location==='all'||(location==='classroom_today'?inClassroomNow(c):c.location===location)||(location==='onsite'&&!c.prior_day_unresolved&&['reception','support_desk','classroom'].includes(c.location))||(location==='away'&&!c.prior_day_unresolved&&['clinic','other','outing'].includes(c.location)))&&(classroomFilter==='all'||c.classroom===classroomFilter||(classroomFilter==='__unassigned__'&&!c.classroom))&&(activeTab!=='referrals'||c.location==='support_desk'))
  const onsite=['reception','support_desk','classroom'].reduce((n,k)=>n+(counts[k]||0),0)
  const away=['clinic','other','outing'].reduce((n,k)=>n+(counts[k]||0),0)
  const missingClasses=children.filter(c=>!c.classroom).length
  const chooseTab=(id,filter)=>{const params=new URLSearchParams(window.location.search);params.delete('guest');if(id==='overview')params.delete('tab');else params.set('tab',id);window.history.replaceState(window.history.state,'',window.location.pathname+(params.size?'?'+params.toString():''));setMoreOpen(false);setTab(id);setChildrenView('find');setPanel('');closeChild();setCamera(false);setLocation(filter||'all');setQuery('');setClassroomFilter('all');setOutingFilter('all');window.scrollTo?.({top:0,behavior:'instant'})}
  const openClassroom=room=>{chooseTab('children','classroom_today');setClassroomFilter(room||'__unassigned__')}
  const classroomOverview=juniorViewChildren(config)?<JuniorClassroomOverview children={children} classrooms={config.classrooms||[]} onOpen={openClassroom} onReports={canReport?()=>chooseTab('reports'):null}/>:null
  const startScan=()=>{chooseTab('children');setCamera(true)}
  const tabIcons={quick_checkin:'scan',overview:'grid',classroom:'grid',programme:'calendar',gala:'users',supervisor:'shield',children:'users',referrals:'shield',outings:'external',inventory:'grid',notifications:'bell',quick_messages:'bell',reports:'file',welcome:'file',guide:'file',help:'help',volunteers:'team',settings:'settings'}
  const overview=juniorViewChildren(config)&&<div className="jp-overview" aria-label="Live child headcounts">{[
        {title:'At Festio Juniors',value:onsite,note:'Reception, desks & classrooms',icon:'users',tone:'green',target:'onsite'},
        {title:'Expected arrivals',value:counts.not_arrived||0,note:'Awaiting JP drop-off',icon:'clock',tone:'blue',target:'not_arrived'},
        {title:'Temporarily away',value:away,note:'Clinic, outing & other departures',icon:'external',tone:'amber',target:'away'},
        {title:'Released',value:counts.released||0,note:'Collected by a verified adult',icon:'shield',tone:'neutral',target:'released'}
      ].map(k=><button className={'jp-overview-card jp-tone-'+k.tone} key={k.target} aria-pressed={location===k.target} onClick={()=>{chooseTab('children');setLocation(k.target);searchRef.current?.focus()}}><div className="jp-overview-top"><span>{k.title}</span><span className="jp-metric-icon"><Icon name={k.icon} size={18}/></span></div><strong>{k.value}<span>children</span></strong><small>{k.note}</small></button>)}</div>
  return <main className="jp-workspace jp-phone-experience jp-compact-workspace" data-jp-tab={activeTab}>
    <header className="jp-heading"><div><span className="jp-eyebrow"><span className="jp-live-dot"/>Your Junior Platform workspace</span><h1>{isNCNMO(eventId)?'JP 2026':'Festio Juniors'} <span className="jp-role-pill">{label(config.simple_role||'volunteer')}</span></h1><p>{juniorEventName(event)}</p></div><div className="jp-header-actions">{!window.location.pathname.startsWith('/juniors')&&<a className="jp-link-button" href={'/juniors/?event='+encodeURIComponent(eventId)}><Icon name="external" size={16}/>Open simple app</a>}{config.can_open_guest_list&&<Link className="jp-link-button" to="/guests-redesign"><Icon name="users" size={16}/>Guest List<Icon name="external" size={14}/></Link>}<Button busy={busy} onClick={load} aria-label="Refresh Festio Juniors"><Icon name="clock" size={16}/>Refresh</Button></div></header>
    <div className="jp-environment"><div className="jp-context-bar"><span><Icon name="calendar" size={15}/>{config.today?new Date(config.today+'T12:00:00Z').toLocaleDateString([],{timeZone:'UTC',weekday:'short',month:'short',day:'numeric'}):'Today'} <span className="jp-context-separator">·</span> Every safe handoff</span><button className="jp-sending-state" onClick={()=>{if(juniorCan(config,'messages'))chooseTab('notifications')}} disabled={!juniorCan(config,'messages')}><span className={config.notifications_enabled?'jp-live-dot':'jp-paused-dot'}/>{config.notifications_enabled?'Guardian updates enabled':'Guardian updates paused'}<Icon name="arrow" size={13}/></button></div>
    {config.practice_mode&&<details className="jp-practice-banner"><summary>Practice event · test records only</summary><p>You can practise convention check-in, then daily drop-off, screening, movements and verified pickup today. Guardian messages and volunteer reminders cannot be sent from this event.</p>{config.practice_source_event_id&&<a href={'/juniors/?event='+encodeURIComponent(config.practice_source_event_id)}>Return to scheduled event →</a>}</details>}
    </div>
    {config.read_only && <p className="jp-warning">View-only event access. Your administrator must enable editing before you can record changes.</p>}
    {error&&<p role="alert" className="jp-error">{error}</p>}{['overview','children','referrals','classroom','supervisor'].includes(activeTab)&&children.some(c=>c.prior_day_unresolved)&&<p className="jp-warning">{children.filter(c=>c.prior_day_unresolved).length} previous-day custody records remain open. Ask a supervisor to reconcile them; they have not been automatically reset.</p>}{success&&<p role="status" className="jp-success"><Icon name="check" size={17}/>{success}</p>}
    {!config.enabled?<><section className="jp-panel"><h2>Festio Juniors is off for this event</h2><p>Existing RSVP, convention admission and scanner flows continue as usual.</p>{canReport&&<Button onClick={()=>chooseTab('reports')}>View saved JP reports</Button>}</section>{canReport&&activeTab==='reports'&&<JuniorReports canExport={juniorCan(config,'export_reports')} call={call}/>}{config.can_configure&&<Settings config={config} call={call} busy={busy} reload={async()=>{await load();await refreshEvent()}}/>}</>:!role?<p className="jp-panel">Ask the event administrator to grant you a Festio Juniors role.</p>:<>
      <nav className="jp-workspace-nav" aria-label="Festio Juniors sections">{primaryTabs.map(([id,title])=><button key={id} aria-current={activeTab===id?'page':undefined} onClick={()=>chooseTab(id)}><Icon name={tabIcons[id]} size={18}/><span>{({children:'Children',volunteers:'Team',inventory:'Supplies'})[id]||title}</span></button>)}<button className="jp-workspace-more" aria-haspopup="dialog" aria-expanded={moreOpen} aria-current={secondaryActive?'page':undefined} onClick={()=>setMoreOpen(v=>!v)}><Icon name="more" size={18}/><span>{secondaryActive?tabs.find(([id])=>id===activeTab)?.[1]:'More'}</span><Icon name="chevrondown" size={15}/>{!!counts.support_desk&&<span className="jp-tools-attention" aria-label={counts.support_desk+' children at support desks'}>{counts.support_desk}</span>}</button></nav>
      {activeTab==='overview'&&<JuniorOverview volunteerOverview={<JuniorVolunteerOverview call={call} canManage={juniorCan(config,'volunteers')} shifts={myShifts} timezone={event?.timezone} onNavigate={chooseTab}/>} classroomOverview={classroomOverview} tabs={tabs} icons={tabIcons} onNavigate={chooseTab} onScan={startScan} userName={user?.name} counts={counts} shifts={myShifts} timezone={event?.timezone} busy={busy} headcounts={overview} role={role} childrenCount={children.length} openOutings={outings.filter(o=>!o.closed).length} itemsCount={items.length} deskCount={counts.support_desk||0}/>}
      <div className={['children','referrals'].includes(activeTab)&&!careActive?'jp-work-grid':''}><div className="jp-main-content">
      {activeTab==='children'&&!familyOpen&&juniorCan(config,'support')&&<div className="jp-care-view-switch" aria-label="Children view">{[['find','Find a junior'],['care','Care needs']].map(([key,title])=><button type="button" key={key} aria-pressed={childrenView===key} onClick={()=>{setChildrenView(key);setCamera(false)}}>{title}</button>)}</div>}
      {activeTab==='children'&&!familyOpen&&childrenView==='care'&&juniorCan(config,'support')&&<JuniorCareNeeds key={eventId} children={children} config={config} eventName={event?.name} onOpen={open} busy={busy}/>}
      {activeTab==='children'&&childrenView==='find'&&!familyOpen&&config.quick_checkin_enabled&&<button type="button" className="jp-quick-choice" disabled={busy} onClick={()=>chooseTab('quick_checkin')}>Try optional quick check-in →</button>}
      {activeTab==='quick_checkin'&&config.quick_checkin_enabled&&<JuniorQuickCheckin key={eventId} config={config} call={call} children={children} busy={busy} onOpen={openQuick} onStandard={()=>chooseTab('children')} onFamily={juniorCan(config,'dropoff')&&config.classroom_scope!=='assigned'?()=>{chooseTab('children');setFamilyOpen(true)}:null} onTeam={()=>{const params=new URLSearchParams(window.location.search);params.set('team_tab','mine');window.history.replaceState(window.history.state,'',window.location.pathname+'?'+params.toString());chooseTab('volunteers')}}/>}
      {activeTab==='children'&&childrenView==='find'&&!familyOpen&&config.can_configure&&<JuniorGuardianBadges call={call} disabled={busy||config.read_only||config.guardian_badges_enabled===false}/>}
      {activeTab==='children'&&familyOpen&&<JuniorFamilyCheckin key={eventId} call={call} config={config} programmeData={programmeData} onOpenChild={open} onSaved={load} onClose={()=>setFamilyOpen(false)}/>}
      {['children','referrals'].includes(activeTab)&&!(activeTab==='children'&&(familyOpen||(childrenView==='care'&&juniorCan(config,'support'))))&&<section className="jp-panel jp-roster-panel"><div className="jp-roster-heading"><div><span className="jp-eyebrow">{activeTab==='referrals'?'Screening & wristbands':'One shared Guest List'}</span><h2>{activeTab==='referrals'?'Awaiting desk clearance':'Find a junior'}{activeTab==='referrals'&&<span className="jp-total">{counts.support_desk||0}</span>}</h2>{activeTab==='children'&&<p>Search their name or scan a badge to open their record.</p>}</div><div className="jp-roster-actions">{activeTab==='children'&&<JuniorNameTags key={eventId} call={call} eventName={event?.name} disabled={busy} initialClassroom={classroomFilter} children={children}/>}{activeTab==='children'&&juniorCan(config,'dropoff')&&config.classroom_scope!=='assigned'&&<Button busy={busy||config.read_only} onClick={()=>{setFamilyOpen(true);closeChild();setPanel('')}}>Check in a family</Button>}<Button className="jp-primary jp-scan-button" busy={busy} onClick={()=>setCamera(!camera)}><Icon name="scan" size={18}/>{camera?'Close camera':'Scan child badge'}</Button></div></div>
      {camera&&<div className="jp-camera"><QrCameraScanner responsive disabled={busy} onScan={async raw=>{setCamera(false);try{const found=await call('/resolve','POST',{token:raw});await open(found.child_id)}catch(err){setError(err.message)}}}/></div>}
      <div className="jp-search-row"><label className="jp-search-label"><span className="jp-sr-only">Find child</span><Icon name="search" size={19}/><input ref={searchRef} type="search" aria-label="Find child" autoComplete="off" enterKeyHint="search" aria-describedby="jp-search-hint" value={query} onChange={e=>setQuery(e.target.value)} placeholder={canFindGuardian?"Name, badge or guardian phone…":"Enter junior’s name or badge…"} onKeyDown={e=>{if(e.key==='Enter'&&searchTerm&&!guardianPending&&filtered.length===1){e.preventDefault();open(filtered[0].id)}}}/>{query?<button type="button" className="jp-clear" aria-label="Clear search" onClick={()=>{setQuery('');setLocation('all');setClassroomFilter('all');setOutingFilter('all');searchRef.current?.focus()}}>×</button>:<kbd>/</kbd>}</label>{showFilters&&<label className="jp-class-filter"><span className="jp-sr-only">Classroom filter</span><select value={classroomFilter} onChange={e=>setClassroomFilter(e.target.value)}><option value="all">All classrooms</option><option value="__unassigned__">Not assigned</option>{[...new Set(children.map(c=>c.classroom).filter(Boolean))].sort().map(c=><option key={c}>{c}</option>)}</select></label>}</div>
      {children.some(c=>c.outing_qualification)&&<div className="jp-outing-search-tools"><label>Outing status<select aria-label="Outing status" value={outingFilter} onChange={e=>setOutingFilter(e.target.value)}><option value="all">All outing statuses</option><option value="paid">Paid & matched</option><option value="authorized">Authorized outing roster</option><option value="held">On hold / needs review</option><option value="not_listed">Not on outing list</option></select></label><small>Paid entries need reviewed roster approval before departure.</small></div>}
      <p id="jp-search-hint" className="jp-search-hint">{guardianPending?'Searching linked guardian phones…':phoneLookup.key===guardianKey&&phoneLookup.error?'Guardian phone lookup unavailable: '+phoneLookup.error:'Results appear as you type. Press Enter to open a single match.'}</p>
      {showFilters&&<div className="jp-location-filters" aria-label="Filter children by location">{[['all','All children',children.length],['not_arrived','Not arrived',counts.not_arrived||0],['onsite','At JP',onsite],['away','Away',away],['released','Released',counts.released||0]].map(([id,title,count])=><button key={id} aria-pressed={location===id} onClick={()=>setLocation(id)}>{title}<span>{count}</span></button>)}<label className="jp-location-select"><span className="jp-sr-only">Current location</span><select value={location} onChange={e=>setLocation(e.target.value)}><option value="all">All locations</option><option value="classroom_today">In classroom today</option><option value="onsite">At Festio Juniors</option><option value="away">Temporarily away</option>{locations.map(k=><option key={k} value={k}>{locationTitle(k)}</option>)}</select></label></div>}
      {showResults&&<><p className="jp-search-results" role="status">{filtered.length} {filtered.length===1?'junior':'juniors'} {activeTab==='referrals'?'in this support queue':'found'}</p><div className="jp-child-cards">{filtered.map(c=><article className="jp-child-card" key={c.id}><div className="jp-person"><span className="jp-avatar" aria-hidden="true">{initials(c.name)}</span><div><h3>{c.name}</h3><small>{c.age_group||'Age group not recorded'}</small></div></div><span className={`jp-status jp-${c.prior_day_unresolved?'support_desk':c.location}`}><span/>{c.prior_day_unresolved?'Previous day open · ':''}{locationTitle(c.location)}</span>{(config.photo_consent_policy?.enabled||(c.photo_consent?.choice&&c.photo_consent.choice!=='not_recorded'))&&<JuniorPhotoBadge consent={c.photo_consent}/>}<JuniorOutingQualification qualification={c.outing_qualification}/><div className="jp-child-card-meta"><span><Icon name="grid" size={15}/>{c.classroom||'Classroom not assigned'}</span>{c.reference&&<small>{c.reference}</small>}</div><Button className="jp-open-child" busy={busy} aria-label={'Open '+c.name} onClick={()=>open(c.id)}>Open child record<Icon name="arrow" size={16}/></Button></article>)}</div></>}
      {!showResults&&<div className="jp-empty jp-search-start"><span className="jp-empty-icon"><Icon name="search" size={30}/></span><h3>Search or scan to begin</h3><p>Find the junior in front of you, then record their next step. Names appear only after you search.</p><div className="jp-search-steps"><span><b>1</b> Find junior</span><span><b>2</b> Confirm details</span><span><b>3</b> Record next step</span></div></div>}
      {showResults&&!filtered.length&&<div className="jp-empty"><span className="jp-empty-icon"><Icon name="search" size={25}/></span><h3>{children.length?'No children match these filters':'Ready for your first child'}</h3><p>{children.length?'Check the spelling, try a badge reference, or clear the filters. If they are missing, intake staff can add them to Guest List.':'Add a missing child or paste the received names into the shared Guest List.'}</p>{children.length>0&&<Button onClick={()=>{setQuery('');setLocation('all');setClassroomFilter('all');setOutingFilter('all')}}>Clear filters</Button>}</div>}
      <div className="jp-roster-footer">{config.can_configure&&<Button onClick={()=>{closeChild();setPanel('participant-source')}}><Icon name="upload" size={16}/>Import & sync</Button>}<span>{showResults?`${filtered.length} of ${children.length} juniors`:'Connected to Guest List'} <span className="jp-footer-dot">·</span> Updates every 15s</span>{intake&&<div><Button busy={busy} onClick={()=>{setPanel('add');closeChild()}}><Icon name="plus" size={16}/>Add missing child</Button><Button busy={busy} onClick={()=>{setPanel('import');closeChild()}}><Icon name="upload" size={16}/>Paste roster</Button></div>}</div></section>}
      {activeTab==='children'&&overview}
      {activeTab==='reports'&&<JuniorReports canExport={juniorCan(config,'export_reports')} call={call} onOpenClassroom={openClassroom}/>}
      {activeTab==='outings'&&<Outings config={config} outings={outings} children={children} role={role} call={call} refresh={load} open={open} busy={busy}/>}
      {activeTab==='inventory'&&<Inventory classrooms={config.staff_rooms||config.classrooms} supportRooms={config.support_rooms||[]} items={items} call={call} refresh={load} busy={busy || config.read_only} tz={event?.timezone}/>}
      {activeTab==='quick_messages'&&<JuniorQuickMessages initialVolunteerIds={quickMessageRecipients} call={call} config={config} children={children} eventName={event?.name}/> }
      {activeTab==='notifications'&&<JuniorGuardianMessages onCompose={()=>{setQuickMessageRecipients(null);chooseTab('quick_messages')}} notices={notices} formatTime={value=>stamp(value,event?.timezone)} timezone={event?.timezone} busy={busy} config={config} call={call} onRetry={async n=>{if(!window.confirm('Queue this guardian update now? Confirm the contact and timing are still correct.'))return;try{await call(`/notifications/${n.id}/retry`,'POST');await load()}catch(err){setError(err.message)}}}/>}
      {activeTab==='volunteers'&&<JuniorVolunteerHub eventId={eventId} onCompose={juniorCan(config,'volunteers')?(ids=[])=>{setQuickMessageRecipients(ids);chooseTab('quick_messages')}:null} call={call} busy={busy} timezone={event?.timezone} role={role} config={config} refreshAccess={load}/>}
      {['classroom','programme','supervisor','gala'].includes(activeTab)&&<JuniorProgramme key={activeTab} view={activeTab} call={call} config={config} children={children} onOpenChild={open} onNavigate={chooseTab} eventId={eventId} onLoaded={d=>{if(d.selected_date===d.today)setProgrammeData(d)}}/>}
      {activeTab==='help'&&<JuniorHelp onNavigate={chooseTab} eventId={eventId}/>}
      {activeTab==='welcome'&&<JuniorStaffOnboarding eventId={eventId} eventName={juniorEventName(event)} onNavigate={chooseTab} signedIn/>}
      {activeTab==='guide'&&<JuniorVolunteerGuide eventName={juniorEventName(event)} eventId={eventId} onNavigate={id=>{if(!tabs.some(([key])=>key===id)){setError('Your Festio Juniors role does not include this section. Ask your supervisor for help.');return}setTab(id);closeChild();setPanel('')}}/>}{activeTab==='settings'&&<Settings key={eventId} config={config} call={call} busy={busy} reload={async()=>{await load();await refreshEvent()}}/>}
      </div>{['children','referrals'].includes(activeTab)&&!careActive&&<aside className="jp-side-rail"><section className="jp-attention-card"><div className="jp-rail-title"><Icon name="bell" size={18}/><h2>Needs attention</h2></div><p>Complete each handoff so children keep moving safely.</p><button onClick={()=>chooseTab('referrals')}><span className="jp-attention-icon jp-tone-amber"><Icon name="shield" size={18}/></span><span><strong>Support desk</strong><small>Screening & wristband review</small></span><b>{counts.support_desk||0}</b><Icon name="arrow" size={15}/></button>{intake&&<button onClick={()=>{chooseTab('children');setClassroomFilter('__unassigned__')}}><span className="jp-attention-icon jp-tone-blue"><Icon name="grid" size={18}/></span><span><strong>Classroom assignment</strong><small>{missingClasses?'Open a record to assign a class':'Everyone has a classroom'}</small></span><b>{missingClasses}</b><Icon name="arrow" size={15}/></button>}{[['clinic','Clinic returns'],['other','Other returns']].map(([kind,title])=><button key={kind} onClick={()=>{chooseTab('children');setLocation(kind)}}><span className="jp-attention-icon jp-tone-amber"><Icon name="clock" size={18}/></span><span><strong>{title}</strong><small>Temporary departures awaiting return</small></span><b>{counts[kind]||0}</b><Icon name="arrow" size={15}/></button>)}<button onClick={()=>chooseTab('outings')}><span className="jp-attention-icon jp-tone-green"><Icon name="external" size={18}/></span><span><strong>Outing headcount</strong><small>Children awaiting return</small></span><b>{outings.filter(o=>!o.closed).reduce((n,o)=>n+o.outstanding.length,0)}</b><Icon name="arrow" size={15}/></button></section><section className="jp-guide-card"><span className="jp-guide-mark"><Icon name="file" size={25}/></span><span className="jp-eyebrow">A confident first shift</span><h2>New to the desk?</h2><p>A visual walkthrough of check-in, movements and verified pickup.</p><button onClick={()=>chooseTab('guide')}>Open volunteer guide<Icon name="arrow" size={17}/></button></section><p className="jp-rail-footnote"><Icon name="shield" size={16}/>Verify the adult in person before every final release.</p></aside>}</div>
      {child&&<WorkspaceDialog onClose={()=>{if(!busy)closeChild()}} title={'Child record: '+child.name}><ChildPanel key={child.id+':'+(config.quick_checkin_enabled&&quickChildStation||'standard')} quickStation={quickChildStation} onStandard={()=>setQuickChildStation(null)} child={child} config={config} outings={outings} role={role} outingContext={outingContext} sessionContext={sessionContext} programmeData={programmeData} eventName={event?.name} guestPool={guestPool} call={call} refresh={refreshChild} close={closeChild} busy={busy || config.read_only} tz={event?.timezone}/></WorkspaceDialog>}
      <JuniorMobileNavigation teamLabel={juniorCan(config,'volunteers')?'Team':'My shift'} active={activeTab} onNavigate={chooseTab} onScan={startScan} canFind={juniorViewChildren(config)} busy={busy} moreOpen={moreOpen} onMore={()=>setMoreOpen(v=>!v)}/>
      {moreOpen&&<WorkspaceDialog title="More Juniors tools" onClose={()=>setMoreOpen(false)}><section className="jp-panel jp-more-tools"><div className="jp-row"><h2>More tools</h2><button onClick={()=>setMoreOpen(false)} aria-label="Close more tools">Close</button></div><p>Choose what you need for this shift.</p>{toolGroups.map(([heading,ids])=>{const available=tabs.filter(([id])=>ids.includes(id));return !!available.length&&<section className="jp-tool-group" key={heading} aria-label={heading}><h3>{heading}</h3>{available.map(([id,title])=><button key={id} aria-current={activeTab===id?'page':undefined} onClick={()=>chooseTab(id)}><Icon name={tabIcons[id]} size={21}/><span>{title}</span>{id==='referrals'&&!!counts.support_desk&&<span className="jp-tools-attention">{counts.support_desk}</span>}<Icon name="arrow" size={17}/></button>)}</section>})}<div className="jp-tools-footer"><button onClick={()=>{setMoreOpen(false);load()}}><Icon name="clock" size={22}/>Refresh workspace</button>{config.can_open_guest_list&&<Link to="/guests-redesign">Open shared Guest List</Link>}</div></section></WorkspaceDialog>}
      {panel==='add'&&<WorkspaceDialog onClose={()=>{if(!busy)setPanel('')}} title="Add a missing child"><AddChild config={config} guestPool={guestPool} call={call} done={async()=>{setPanel('');await load()}} busy={busy}/></WorkspaceDialog>}
      {panel==='participant-source'&&<WorkspaceDialog title="Participant import & sync" className="jp-participant-dialog" onClose={()=>{if(!busy)setPanel('')}}><JuniorParticipantSync onClose={()=>setPanel('')} call={call} readOnly={config.read_only} onApplied={load} onOpenChild={id=>{setPanel('');open(id)}}/></WorkspaceDialog>}
      {panel==='import'&&<WorkspaceDialog onClose={()=>{if(!busy)setPanel('')}} title="Paste Festio Juniors roster"><BulkImport config={config} call={call} done={async()=>{setPanel('');await load()}} busy={busy}/></WorkspaceDialog>}
      </>}
  </main>
}
export default function JuniorPlatformPage({standalone=false}){const[eventId]=useCurrentEvent();const workspace=<Workspace key={eventId} eventId={eventId}/>;return standalone?<JuniorsAppShell>{workspace}</JuniorsAppShell>:<RedesignShell topActive="junior" eventScoped>{workspace}</RedesignShell>}
