import {isNCNMO,juniorEventName} from '../juniorProgramme.mjs'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Link } from 'react-router-dom'
import JuniorsAppShell from '../components/JuniorsAppShell'
import JuniorVolunteerHub from '../components/JuniorVolunteerHub'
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
import Outings from '../components/JuniorOutings'
import {useAuth} from '../context/AuthContext'
import JuniorParentAttention from '../components/JuniorParentAttention'
import JuniorHistoryList from '../components/JuniorHistoryList'
import JuniorGuardianMessages from '../components/JuniorGuardianMessages'
import JuniorQuickMessages from '../components/JuniorQuickMessages'
import {juniorCan,juniorViewChildren} from '../utils/juniorPermissions'
import './JuniorPlatformPage.css'
import './JuniorsExperience.css'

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
function nextActions(child,support,config={}){const actions=rawNextActions(child,support,config);return !Array.isArray(config.permissions)?actions:actions.filter(action=>juniorCan(config,action.startsWith('clear_')?'support':'checkin'))}
function childMode(child,config){if(child.location==='released'&&child.started_today&&!child.prior_day_unresolved)return 'complete';return nextActions(child,juniorCan(config,'support'),config)[0]||(juniorCan(config,'children')?'correction':juniorCan(config,'support')?'clear_allergy':juniorCan(config,'checkin')?(config.dropoff_start_date?'convention_checkin':'screening'):'')}
function WorkspaceDialog({children,onClose,title}) {
  const ref=useRef(null)
  useEffect(()=>{const el=ref.current;el.showModal();return()=>el.close()},[])
  return <dialog ref={ref} className="jp-dialog" aria-label={title} onCancel={e=>{e.preventDefault();onClose()}} onClick={e=>{if(e.target===e.currentTarget)onClose()}}>{children}</dialog>
}

function ContactFields({ contact = {}, guestPool = [] }) {
  const [selected,setSelected] = useState(contact.guardian_guest_id || "")
  return <fieldset><legend>Guardian / authorized collector</legend>
    <label>Choose an existing guardian from Guest List<select aria-label="Existing guardian" value={selected} disabled={!!contact.id} onChange={e=>{const id=e.target.value;setSelected(id);const g=guestPool.find(p=>p.id===id);const form=e.target.form;for(const [field,value] of Object.entries({guardian_name:g?.name||'',email:g?.email||'',phone:g?.phone||''}))form.elements[field].value=value;form.elements.sms_consent.checked=!!g?.sms_consent;form.elements.adult_verified.checked=false;form.elements.pickup_authorized.checked=false}}><option value="">Add a missing guardian to Guest List</option>{guestPool.filter(g=>!g.is_junior).map(g=><option key={g.id} value={g.id}>{g.name}{g.email?' · '+g.email:''}</option>)}{contact.guardian_guest_id&&!guestPool.some(g=>g.id===contact.guardian_guest_id)&&<option value={contact.guardian_guest_id}>{contact.name}</option>}</select></label>
    <input type="hidden" name="guardian_guest_id" value={selected}/><input type="hidden" name="guardian_updated_at" value={contact.guardian_updated_at || ""}/>{selected&&!contact.id&&<p>Using the shared Guest List details. To change these, link the guardian, then choose Edit contact.</p>}

    <label>Name<input name="guardian_name" required readOnly={!!selected && !contact.id} maxLength={255} defaultValue={contact.name || ""} /></label>
    <label>Relationship<select name="relationship" defaultValue={contact.relationship || "parent"}>{relationOptions}</select></label>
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

function DropoffFields({contacts}) {
  const linkedContacts=contacts.filter(c=>c.guardian_guest_id).sort((a,b)=>Number(b.relationship==='parent')-Number(a.relationship==='parent')||a.name.localeCompare(b.name))
  const [selected,setSelected]=useState(()=>linkedContacts[0]?.id||'')
  const [manual,setManual]=useState({name:'',relationship:'parent',phone:''})
  const linked=linkedContacts.find(c=>c.id===selected)
  const knownRelationship=linked&&['parent','chaperone','adult_sibling'].includes(linked.relationship)
  const resetVerification=form=>{if(form){form.elements.identity_checked.checked=false;form.elements.adult_verified.checked=false}}
  return <>
    <label>Person dropping off<select aria-label="Person dropping off" value={linked?.id||''} onChange={e=>{setSelected(e.target.value);resetVerification(e.target.form)}}>{linkedContacts.map(c=><option key={c.id} value={c.id}>{c.name} · {label(c.relationship)}</option>)}<option value="">Another person — enter their details</option></select></label>
    <input type="hidden" name="contact_id" value={linked?.id||''}/>
    {linked?<p className="jp-muted">Linked guardian selected. Confirm this is the person present, or choose Another person. Guardian details will be recorded from the shared profile.</p>:<p className="jp-muted">Record this person for today’s drop-off. This does not add them as a guardian or authorize pickup.</p>}
    <label>Adult dropping off<input name="adult_name" required maxLength={255} readOnly={!!linked} value={linked?.name||manual.name} onChange={e=>{setManual({...manual,name:e.target.value});resetVerification(e.target.form)}}/></label>
    <label>Relationship<select aria-label="Drop-off relationship" name={knownRelationship?undefined:'relationship'} disabled={!!knownRelationship} value={knownRelationship?linked.relationship:manual.relationship} onChange={e=>{setManual({...manual,relationship:e.target.value});resetVerification(e.target.form)}}>{relationOptions}</select></label>{knownRelationship&&<input type="hidden" name="relationship" value={linked.relationship}/>}
    <label>Drop-off phone (optional)<input name={linked?undefined:"phone"} type="tel" pattern="\+[1-9][0-9]{7,14}" title="Use the full international number, including + and country code" readOnly={!!linked} value={linked?(linked.phone||''):manual.phone} onChange={e=>setManual({...manual,phone:e.target.value})} placeholder={linked?'Recorded from linked guardian profile':'+12025550146'}/></label>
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

export function ChildPanel({ child, config, outings, role, call, refresh, close, busy: externalBusy, tz, guestPool, outingContext,sessionContext,programmeData,eventName }) {
  const releasedToday=child.location==='released'&&child.started_today&&!child.prior_day_unresolved
  const pickup=releasedToday?[...child.history].filter(m=>m.action==='release').sort((a,b)=>b.occurred_at.localeCompare(a.occurred_at))[0]:null
  const titles={...actionTitles,complete:'Released — pickup completed',dropoff:releasedToday?'Record same-day re-entry':actionTitles.dropoff,convention_checkin:config.ncnmo_programme?"Platform check-in":actionTitles.convention_checkin}
  const [showAttention,setShowAttention]=useState(false)
  const [showGuardianMessage,setShowGuardianMessage]=useState(false)
  const [showGuardianEditor,setShowGuardianEditor]=useState(false),[guardianError,setGuardianError]=useState('')
  const resumeGuardianMessage=useRef(false)
  const missingGuardianAddress=child.contacts.length>0&&child.contacts.every(c=>!c.email&&!c.phone)
  const guardianIds=[...new Set(child.contacts.map(c=>c.guardian_guest_id).filter(Boolean))]
  const attentionAvailable=child.started_today&&!child.prior_day_unresolved&&['reception','support_desk','classroom'].includes(child.location)
  const [saving,setSaving]=useState(false)
  const busy=externalBusy||saving
  const [mode, setMode] = useState(()=>sessionContext?.sessionId?'dropoff':outingContext?.action||childMode(child,config))
  const [assignmentPending,setAssignmentPending]=useState(false)
  const [assignmentDraft,setAssignmentDraft]=useState(null)
  const assignmentBlocked=mode==='dropoff'&&assignmentPending&&!(assignmentDraft?.valid&&juniorCan(config,'children'))
  const [selectedSession,setSelectedSession]=useState(sessionContext?.sessionId||'')
  const programmeGroups=programmeData?.groups||[]
  const assignedGroup=programmeGroupFor(child,programmeGroups)
  const readyGroup=assignmentDraft?.pending&&assignmentDraft.valid&&juniorCan(config,'children')?assignmentDraft.group:assignedGroup
  const session=programmeData?.sessions?.find(s=>s.id===selectedSession)
  const missingProgrammeGroup=mode==='dropoff'&&!!(selectedSession||config.sessions_required)&&!readyGroup
  const wrongSessionGroup=mode==='dropoff'&&!!session&&!!readyGroup&&!(session.groups||[]).includes(readyGroup.key)
  const [editContact, setEditContact] = useState(null)
  const [referral,setReferral]=useState(false)
  const collectors=child.contacts.filter(c=>c.pickup_authorized&&c.adult_verified)
  const missingClassroom=mode==='classroom'&&!child.classroom
  const missingCollector=mode==='release'&&!collectors.length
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
  const canChangeChild=canCheckin||support||intake
  const deskProfile=child.screening_profile?.[mode==='clear_allergy'?'allergy':'accommodation']
  const deskDefault=deskProfile?.details&&deskProfile.details.length<=2000?deskProfile.details:child[mode==='clear_allergy'?'allergy_notes':'accommodation_notes']||''
  const [error, setError] = useState('')
  useEffect(()=>{setMode(sessionContext?.sessionId&&['not_arrived','released'].includes(child.location)?'dropoff':outingContext?.action||childMode(child,config));setError('')},[child.location,child.allergy_cleared,child.accommodation_cleared,child.convention_admitted,child.today,config.dropoff_start_date,JSON.stringify(config.permissions)])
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
        phone: field(data, 'phone') || null, contact_id: field(data, 'contact_id') || null, identity_checked: checked(data, 'identity_checked'),
        adult_verified: checked(data, 'adult_verified'), allergy: data.has('allergy') && field(data, 'allergy') !== '' ? field(data, 'allergy') === 'yes' : null,
        accommodation: data.has('accommodation') && field(data, 'accommodation') !== '' ? field(data, 'accommodation') === 'yes' : null,
        allergy_handling:field(data,'allergy_handling')||'refer', accommodation_handling:field(data,'accommodation_handling')||'refer', allergy_notes:field(data,'allergy_notes')||null, accommodation_notes:field(data,'accommodation_notes')||null, allergy_wristband_assigned:checked(data,'allergy_wristband_assigned'), accommodation_wristband_assigned:checked(data,'accommodation_wristband_assigned'),
        notes: field(data, 'notes') || null, wristband_assigned: checked(data, 'wristband_assigned'), screening_wristband_assigned: checked(data,'screening_wristband_assigned'), outing_id: field(data, 'outing_id') || null },actionVersion)
      await refresh()
      setSaved('Saved to this child’s record.')
      requestAnimationFrame(()=>{const dialog=detailRef.current?.closest('dialog');if(dialog)dialog.scrollTop=0})
    } catch (err) { setError(err.message); if (err.status === 409) await refresh() } finally {setSaving(false)}
  }
  return <section ref={detailRef} className="jp-panel jp-detail" aria-label="Child record">
    <div className="jp-row jp-detail-heading"><div><span className="jp-eyebrow">Child record · {child.reference || 'Guest List'}</span><h2>{child.name}</h2>{config.can_open_guest_list&&<Link to={'/guests-redesign?guest='+child.guest_id}>Shared Guest List record</Link>}{child.session_name&&<p className="jp-notice">Custody session: {child.session_name}</p>}<p>{child.age_group} · {child.classroom || 'Awaiting classroom assignment'}</p></div><Button busy={busy && !config.read_only} type="button" className="jp-close" onClick={close} aria-label="Close child record"><Icon name="plus"/>Close</Button></div>
    {(juniorCan(config,'attention')||juniorCan(config,'messages'))&&(attentionAvailable||!juniorCan(config,'messages'))&&<Button type="button" className="jp-parent-attention-action jp-primary" busy={busy||config.read_only||!attentionAvailable} onClick={()=>setShowAttention(true)}>Request parent attention</Button>}
    {juniorCan(config,'messages')&&<Button type="button" className={'jp-parent-attention-action '+(!attentionAvailable?'jp-primary':'')} busy={busy||config.read_only} onClick={()=>setShowGuardianMessage(true)}>Message guardian</Button>}
    {intake&&child.contacts.length>0&&<Button type="button" busy={busy||config.read_only} onClick={()=>editGuardianContact(false)}>{missingGuardianAddress?'Add guardian email / mobile':'Edit guardian contact'}</Button>}
    {showGuardianEditor&&<WorkspaceDialog title={'Guardian contact: '+child.name} onClose={()=>{if(!busy)setShowGuardianEditor(false)}}><section className="jp-panel"><div className="jp-row"><h2>Guardian contact · {child.contacts[0]?.name}</h2><button type="button" aria-label="Close guardian contact" disabled={busy} onClick={()=>setShowGuardianEditor(false)}>Close</button></div><form onSubmit={saveGuardianContact}><fieldset disabled={busy||config.read_only}><ContactFields contact={child.contacts[0]} guestPool={guestPool}/>{guardianError&&<p role="alert" className="jp-error">{guardianError}</p>}<Button className="jp-primary" busy={busy||config.read_only}>Save guardian contact</Button></fieldset></form></section></WorkspaceDialog>}
    {showGuardianMessage&&<WorkspaceDialog title={'Message guardian: '+child.name} onClose={()=>setShowGuardianMessage(false)}><div className="jp-panel"><div className="jp-row"><h2>Message guardian · {child.name}</h2><button type="button" onClick={()=>setShowGuardianMessage(false)} aria-label="Close guardian message">Close</button></div><p>Send a general message to the linked guardian. This does not record drop-off, screening or pickup.</p>{missingGuardianAddress&&<div className="jp-warning" role="alert"><p>No guardian email or mobile is saved. Add one before sending.</p>{intake?<button type="button" onClick={()=>editGuardianContact(true)}>Add guardian email / mobile</button>:<p>Ask an Admin to update the guardian contact.</p>}</div>}<JuniorQuickMessages call={call} config={config} eventName={eventName} initialParentIds={guardianIds} childId={child.id}/></div></WorkspaceDialog>}
    {showAttention&&<WorkspaceDialog title={'Parent attention: '+child.name} onClose={()=>{if(!busy)setShowAttention(false)}}><JuniorParentAttention child={child} call={call} onClose={()=>{if(!busy)setShowAttention(false)}}/></WorkspaceDialog>}
    {saved&&<p className="jp-success jp-saved-feedback" role="status"><Icon name="check" size={17}/>{saved}</p>}
    {releasedToday&&<section className="jp-released-summary" aria-label="Pickup complete"><span className="jp-eyebrow">Pickup complete</span><h3><Icon name="check" size={22}/>Released</h3><p>{pickup?<>Picked up <time dateTime={pickup.occurred_at.endsWith('Z')?pickup.occurred_at:pickup.occurred_at+'Z'}>{stamp(pickup.occurred_at,tz)}</time>{pickup.adult_name&&<> · {pickup.adult_name}</>}</>:'Pickup time unavailable. Review the movement history.'}</p><p>This child is no longer in JP custody. Record same-day re-entry only if an adult brings them back for another supervised session today. Verify the adult and confirm screening and wristbands again.</p></section>}
    <section className="jp-day-status" aria-label="Daily check-in status"><div className="jp-row"><strong>Today · {child.today}</strong><span className={'jp-status '+(child.convention_admitted?'jp-classroom':'jp-support_desk')}>{config.ncnmo_programme?'Platform':'Convention'}: {child.convention_admitted?'Checked in':'Not checked in'}</span></div><p>{releasedToday?'Pickup is complete for today. No further action is needed unless the child returns.':beforeDropoff?`${config.ncnmo_programme?'Day 0: Platform check-in only. Daily':'Convention check-in only.'} JP drop-off begins ${config.dropoff_start_date}.`:needsConvention?(config.ncnmo_programme?'Complete Platform check-in before daily JP drop-off.':'Complete convention check-in before JP drop-off.'):child.started_today?'Today’s JP drop-off is recorded.':'A fresh JP drop-off is required for today.'}{child.programme_date&&' Last programme day: '+child.programme_date+'.'}</p></section>
    {child.prior_day_unresolved&&<p className="jp-warning" role="alert">Previous-day custody is still open. A supervisor must reconcile the last recorded location before a new daily drop-off. This record has not been automatically released or reset.</p>}
    <p className={`jp-status jp-${child.prior_day_unresolved?'support_desk':child.location}`}>{child.prior_day_unresolved?'Previous day open · ':''}{locationTitle(child.location)}</p>
    {!collectors.length && !releasedToday && <div className="jp-warning"><p>No authorized adult collector. Final release is blocked; drop-off and screening can continue.</p>{intake?<Button busy={busy} type="button" onClick={()=>recover('contact')}>{child.contacts.length?'Review collector authorization':'Add authorized collector'}</Button>:<><p>Ask an Admin or a volunteer with guardian-edit permission to authorize the collector.</p><Button type="button" busy={busy} onClick={()=>setReferral(true)}>Refer to help desk</Button></>}</div>}
    <div className="jp-next-action"><span className="jp-eyebrow">{mode==='complete'?'Current state':'Next step'}</span><h3>{nextActions(child,support,config).length ? (titles[mode]||'Choose what happens next') : (!canChangeChild?'View child record':beforeDropoff?(config.ncnmo_programme?'Platform check-in completed':'Convention arrival completed'):'Support desk clearance required')}</h3>{canChangeChild && !nextActions(child,support,config).length && !beforeDropoff && <p>Ask an authorized support desk volunteer to review this child before classroom arrival.</p>}<div className="jp-action-choices">{nextActions(child,support,config).map(action=><button type="button" key={action} aria-pressed={mode===action} disabled={busy||config.read_only||(child.prior_day_unresolved&&!config.can_reconcile)} onClick={()=>{setMode(action);setEditContact(null);setError('');attempt.current=null}}><Icon name={action==='release'?'shield':action==='classroom'?'check':'arrow'} size={17}/>{action==='return'?(child.location==='clinic'?'Return from clinic':'Return from other departure'):titles[action]}</button>)}</div></div>
    {support&&canCheckin&&['clear_allergy','clear_accommodation'].includes(mode)&&<Button type="button" busy={busy||config.read_only} onClick={()=>recover('screening')}>Review all screening &amp; wristbands together</Button>}
    {missingClassroom&&<div className="jp-warning" role="alert"><p>Classroom not assigned. Confirm the child’s assigned room before classroom arrival.</p>{intake?<Button type="button" busy={busy||config.read_only} onClick={()=>recover('correction')}>Assign classroom</Button>:<Button type="button" busy={busy} onClick={()=>setReferral(true)}>Refer to help desk</Button>}</div>}
    {referral&&<div className="jp-notice" role="status"><strong>Help desk referral</strong><p>Keep {child.name} with a supervising volunteer at the current recorded location. Ask an Admin or a volunteer with Add/correct children &amp; guardians permission to open this record and {missingClassroom?'assign the classroom':'verify and authorize the collector'}. No movement or release has been recorded by this referral.</p><Button type="button" onClick={()=>setReferral(false)}>Dismiss referral instructions</Button></div>}
    {['contact','correction'].includes(mode)&&<Button type="button" busy={busy} onClick={()=>recover(childMode(child,config))}>Return to next step</Button>}
    {canChangeChild&&<details className="jp-other-actions"><summary>Other staff actions</summary><label>Staff action<select aria-label="Staff action" value={mode} disabled={busy||config.read_only||(child.prior_day_unresolved&&!config.can_reconcile)} onChange={e => { setMode(e.target.value); setEditContact(null); setError(''); attempt.current = null }}>
      {releasedToday&&<option value="complete">Released — pickup completed</option>}
      {canCheckin&&<><option value="convention_checkin">{titles.convention_checkin}</option><option value="dropoff" disabled={custodyBlocked}>{titles.dropoff}</option><option value="screening" disabled={custodyBlocked}>Complete screening</option><option value="assign_wristband" disabled={custodyBlocked}>Record standard screening wristband</option>
      <option value="classroom" disabled={custodyBlocked}>Confirm classroom arrival</option><option value="clinic" disabled={custodyBlocked}>Temporary departure: clinic</option><option value="other" disabled={custodyBlocked}>Temporary departure: other</option>
      <option value="return" disabled={custodyBlocked}>Return from clinic / other</option><option value="outing_depart" disabled={custodyBlocked}>Outing departure</option><option value="outing_return" disabled={custodyBlocked}>Outing return to JP</option><option value="release" disabled={custodyBlocked}>Final pickup / release</option></>}
      {support && <><option value="clear_allergy" disabled={custodyBlocked}>Clear allergy desk</option><option value="clear_accommodation" disabled={custodyBlocked}>Clear accommodation desk</option></>}
      {intake && <><option value="contact">Add guardian / collector</option><option value="correction">Correct name / classroom</option></>}
    </select></label></details>}
    {releasedToday&&mode==='dropoff'&&<Button type="button" busy={busy} onClick={()=>recover('complete')}>Cancel re-entry</Button>}
    {canChangeChild&&mode!=='complete'&&<form className="jp-movement-form" key={mode + child.today + (editContact?.id || "")} onSubmit={submit}>
      {mode === 'convention_checkin' && <><p>Register arrival at the convention. This does not record JP drop-off, screening, wristbands or classroom custody.</p><label className="jp-check"><input name="identity_checked" type="checkbox" required />Child’s convention registration verified in person</label></>}
      {mode === 'dropoff' && <>{config.sessions_required&&!programmeData?.session_recording_available&&<p className="jp-warning">The programme session is unavailable. Refresh before recording this drop-off.</p>}<p className="jp-muted">{releasedToday?'Same-day re-entry starts a new custody handoff. Use this only when the child is physically back with the adult dropping them off. Confirm both screening answers and all required wristbands again.':config.dropoff_start_date?'After convention check-in, each JP day starts with a verified drop-off. This records today’s JP attendance.':'Each JP day starts with a verified drop-off. Confirming also completes convention check-in if needed and records today’s attendance.'}</p>{(programmeData?.sessions.length>0||config.sessions_required)&&<label>Programme session<select aria-label="Programme session" name="session_id" value={selectedSession} onChange={e=>setSelectedSession(e.target.value)} required={!!config.sessions_required} disabled={!programmeData?.session_recording_available}><option value="">{config.sessions_required?'Choose today’s session':'Standard drop-off (no named session)'}</option>{programmeData?.sessions.filter(s=>s.date===child.today).map(s=><option key={s.id} value={s.id}>{s.title}</option>)}</select></label>}{programmeGroups.length>0&&<JuniorProgrammeAssignment child={child} groups={programmeGroups} assignedGroup={assignedGroup} onPendingChange={setAssignmentPending} onDraftChange={setAssignmentDraft} canEdit={intake} readOnly={config.read_only} busy={busy} call={call} refresh={refresh}/>}
      {missingProgrammeGroup&&<p className="jp-warning" role="alert">Choose this child’s programme group and classroom. They will be saved when you confirm drop-off.</p>}
      {wrongSessionGroup&&<p className="jp-warning" role="alert">This session does not include the selected programme group. Choose a session for {readyGroup.label}.</p>}<DropoffFields contacts={child.contacts}/></>}
      {['dropoff', 'screening'].includes(mode) && <JuniorScreeningFields key={mode+child.id+(child.programme_date||'new')} profile={child.screening_profile} canComplete={support} standardAssigned={mode!=='dropoff'&&!!child.screening_wristband_assigned}/>}
      {mode==='assign_wristband'&&<label className="jp-check jp-band-confirm"><input name="screening_wristband_assigned" type="checkbox" required defaultChecked={mode!=='dropoff'&&!!child.screening_wristband_assigned}/>Standard screening wristband physically issued or checked on this child</label>}
      {['clear_allergy', 'clear_accommodation'].includes(mode) && <>{deskProfile?.details&&<details><summary>Saved screening details</summary><p style={{whiteSpace:'pre-wrap'}}>{deskProfile.details}</p>{deskProfile.details.length>2000&&<p>Record the relevant summary below (up to 2,000 characters). The full saved answer remains above.</p>}</details>}<label>Restricted details<input name="notes" required maxLength={2000} defaultValue={deskDefault} /></label><label className="jp-check"><input name="wristband_assigned" type="checkbox" required />Details reviewed and wristband assigned</label></>}
      {['clinic', 'other'].includes(mode) && <><label>Accompanying adult<input name="adult_name" required maxLength={255} /></label><label>Reason / internal note{mode === 'other' ? ' (required)' : ' (optional)'}<textarea name="notes" required={mode === 'other'} maxLength={2000} /></label><p>Internal details are excluded from guardian messages.</p></>}
      {['outing_depart', 'outing_return'].includes(mode) && <label>Outing<select aria-label="Outing" name="outing_id" defaultValue={outingContext?.outingId||''} required><option value="">Choose an outing</option>{outings.filter(o => !o.closed && o.members.some(m => m.id === child.id)).map(o => <option key={o.id} value={o.id}>{o.name} · {o.date}</option>)}</select></label>}
      {mode === 'release' && <><p id="jp-pickup-guidance" className={missingCollector?'jp-warning':'jp-muted'}>{missingCollector?'Pickup is blocked: no verified, authorized adult collector is recorded. Use the collector action above or refer to the help desk before release.':'Select the authorized adult who is physically present, then verify their identity before confirming pickup.'}</p><label>Authorized collector<select aria-label="Authorized collector" aria-describedby="jp-pickup-guidance" name="contact_id" required disabled={missingCollector} onInvalid={e=>e.target.setCustomValidity('Select the verified, authorized adult who is collecting this child. If they are not listed, refer to the help desk.')} onChange={e=>e.target.setCustomValidity('')}><option value="">Select verified adult</option>{collectors.map(c => <option key={c.id} value={c.id}>{c.name} · {label(c.relationship)}</option>)}</select></label><label className="jp-check"><input name="identity_checked" type="checkbox" required onInvalid={e=>e.target.setCustomValidity('Verify the collector’s identity in person and check this box before confirming pickup.')} onChange={e=>e.target.setCustomValidity('')}/>Identity checked in person against the authorized collector</label><p>Different collector? Refer to the help desk before release.</p></>}
      {mode === 'contact' && <><h3>{editContact ? 'Edit guardian / authorization' : 'New guardian contact'}</h3><ContactFields contact={editContact || {}} guestPool={guestPool} /></>}
      {mode === 'correction' && <><label>Correct child name<input name="name" required defaultValue={child.name} /></label><label>Age group<input name="age_group" defaultValue={child.age_group} /></label><label>Classroom<select name="classroom" defaultValue={child.classroom}><option value="">Awaiting classroom assignment</option>{config.classrooms.map(x => <option key={x}>{x}</option>)}</select></label><label>Reason for correction<textarea name="notes" required minLength={3} /></label></>}
      {error && <p role="alert" className="jp-error">{error}</p>}
      <Button busy={busy || missingClassroom || missingCollector || missingProgrammeGroup || wrongSessionGroup || assignmentBlocked || !juniorCan(config,['contact','correction'].includes(mode)?'children':mode.startsWith('clear_')?'support':'checkin') || config.read_only || (custodyBlocked&&!['convention_checkin','contact','correction'].includes(mode)) || (mode==='convention_checkin'&&child.convention_admitted) || (mode==='dropoff'&&config.sessions_required&&!programmeData?.session_recording_available) || (child.prior_day_unresolved&&!config.can_reconcile)} className="jp-primary">{busy ? 'Recording…' : mode === 'release' ? 'Confirm verified pickup' : mode === 'contact' ? 'Save guardian details' : mode === 'correction' ? 'Save shared record' : 'Confirm ' + ({convention_checkin:config.ncnmo_programme?'Platform check-in':'convention check-in',dropoff:releasedToday?'same-day re-entry':'drop-off',assign_wristband:'screening wristband',classroom:'classroom arrival',screening:'screening',clear_allergy:'allergy desk clearance',clear_accommodation:'accommodation desk clearance',clinic:'clinic departure',other:'temporary departure',return:'return to JP',outing_depart:'outing departure',outing_return:'outing return'}[mode] || 'movement')}</Button>
      <p className="jp-muted jp-delivery-hint"><Icon name="bell" size={15}/>{config.notifications_enabled ? 'Guardian updates are enabled. Check Notifications for delivery.' : 'Guardian sending is paused. This change will still be recorded.'}</p>
    </form>}
    <details className="jp-child-secondary"><summary>Festio Juniors badge QR</summary><img width="160" height="160" src={child.badge_data_url} alt={`Festio Juniors badge for ${child.name}`} /><p>This badge identifies the child; it does not authorize pickup.</p><a href={child.badge_data_url} download={`junior-${child.reference || child.id}.png`}>Download badge QR</a></details>
    {!beforeDropoff&&!['dropoff','screening'].includes(mode)&&<><div className="jp-screening"><span>Allergy: {child.allergy === null ? 'Not screened' : child.allergy ? child.allergy_cleared ? 'Review complete' : 'Review needed' : 'No'}</span><span>Accommodation: {child.accommodation === null ? 'Not screened' : child.accommodation ? child.accommodation_cleared ? 'Review complete' : 'Review needed' : 'No'}</span></div>
    <div className="jp-wristband-record" aria-label="Wristband record"><div className="jp-row"><strong>Wristbands</strong><span>{[child.screening_wristband_assigned,child.allergy&&child.allergy_cleared,child.accommodation&&child.accommodation_cleared].filter(Boolean).length} of {1+Number(!!child.allergy)+Number(!!child.accommodation)} required bands recorded</span></div><div>{[['Standard screening',true,child.screening_wristband_assigned],['Allergy',child.allergy,child.allergy_cleared],['Accommodation',child.accommodation,child.accommodation_cleared]].filter(([,required])=>required).map(([name,,issued])=><span className={'jp-status '+(issued?'jp-classroom':'jp-support_desk')} key={name}>{name}: {issued?'Issued':'Pending'}</span>)}</div><p>Every screened child needs the standard band. Allergy and accommodation bands are additional; a child with both needs all three.</p></div>
    </>}
    {!!child.contacts.length&&<section className="jp-guardian-summary" aria-label="Linked guardians"><Icon name="users" size={21}/><div><small>Linked guardian{child.contacts.length>1?'s':''}</small>{child.contacts.map(c=><div key={c.id}><strong>{c.name}</strong>{(intake||juniorCan(config,'messages'))&&<span>{c.phone&&<a href={'tel:'+c.phone}>Call</a>}{c.email&&<a href={'mailto:'+c.email}>Email</a>}</span>}</div>)}</div></section>}
    <TemporaryCycle child={child} tz={tz}/>
    {support && <details><summary>Restricted desk notes</summary><p>Allergy: {child.allergy_notes || 'No details recorded'}</p><p>Accommodation: {child.accommodation_notes || 'No details recorded'}</p></details>}
    {(intake||juniorCan(config,'messages')) && <details><summary>Guardian contacts and authorizations</summary>{child.contacts.map(c => <div key={c.id} className="jp-contact"><strong>{c.name} · {label(c.relationship)}</strong><p>{c.email || 'Email missing'} · {c.phone || 'Phone missing'}</p><p>{c.pickup_authorized ? 'Pickup authorized' : 'Pickup not authorized'} · SMS {c.sms_consent ? 'permission recorded' : 'permission missing'}</p><>{intake&&<Button busy={busy} type="button" onClick={() => {setMode("contact");setEditContact(c);setError("")}}>Edit contact / authorization</Button>}{intake&&<Button busy={busy} type="button" onClick={async () => { if (!window.confirm(`Remove ${c.name} from this child’s contacts?`)) return; try { await call(`/children/${child.id}/contacts/${c.id}`, 'DELETE'); await refresh() } catch (err) { setError(err.message) } }}>Remove authorization / contact</Button>}</></div>)}</details>}
    <JuniorHistoryList key={child.id+':'+child.version} items={child.history} initialCursor={child.history_next_cursor} path={`/children/${child.id}/history`} call={call} title="Movement history" buttonLabel="Load older movements" renderItems={history=>(<ol className="jp-history">{history.map(m => <li key={m.id}><strong>{m.action==='convention_checkin'&&config.ncnmo_programme?'Platform check-in':label(m.action)}</strong> · {stamp(m.occurred_at, tz)}{m.session_name&&<small>Session: {m.session_name}</small>}{m.programme_date&&<small>Programme day: {m.programme_date}</small>}<small>Recorded by {m.actor_name || 'Staff'}</small>{m.correction && <p>{m.correction.before.name} → {m.correction.after?.name || child.name} · {m.correction.reason}</p>}<br />{label(m.from_location)} → {label(m.to_location)}{m.adult_name && <span> · {m.adult_name}</span>}{m.wristbands&&<small>Wristbands recorded: {Object.entries(m.wristbands).filter(([,issued])=>issued).map(([name])=>label(name)).join(' · ')||'None at this step'}</small>}</li>)}</ol>)}/>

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

function Inventory({ items, call, refresh, busy: externalBusy, tz }) {
  const [saving,setSaving]=useState(false)
  const busy=externalBusy||saving
  const [selected, setSelected] = useState(null)
  const [history, setHistory] = useState([])
  const [error, setError] = useState('')
  const [saved,setSaved]=useState('')
  const attempt = useRef(crypto.randomUUID())
  const item = items.find(x => x.id === selected)
  return <><section className="jp-panel"><h2>JP supplies and equipment</h2><p>See what is available, what has been issued and what needs to come back.</p><div className="jp-stock-grid">{items.map(r=><article className="jp-stock-card" key={r.id}><div className="jp-row"><span className="jp-task-icon"><Icon name="grid" size={23}/></span><h3>{r.name}</h3></div><div className="jp-stock-available"><strong>{r.total-r.issued-r.damaged-r.lost}</strong><span>available of {r.total}</span></div><div className="jp-stock-stats"><span><b>{r.issued}</b>Issued</span><span><b>{r.damaged}</b>Damaged</span><span><b>{r.lost}</b>Lost</span></div><Button busy={busy} aria-label={'Manage '+r.name} onClick={async()=>{setError('');setSaved('');setHistory([]);setSelected(r.id);attempt.current=crypto.randomUUID();try{setHistory(await call(`/inventory/${r.id}/history`))}catch(err){setError(err.message)}}}>Manage item<Icon name="arrow" size={16}/></Button></article>)}</div>{!items.length&&<div className="jp-empty"><h3>Ready to stock your workspace</h3><p>Add your first item below to start tracking supplies.</p></div>}</section>
    {item && <WorkspaceDialog title={'Inventory item: '+item.name} onClose={()=>{if(!busy)setSelected(null)}}><section className="jp-panel"><div className="jp-row jp-detail-heading"><div><span className="jp-eyebrow">Inventory record</span><h2>{item.name}</h2><p>{item.total-item.issued-item.damaged-item.lost} available · {item.issued} issued</p></div><Button className="jp-close" aria-label="Close inventory record" busy={busy} onClick={()=>setSelected(null)}><Icon name="plus" size={20}/></Button></div>{error&&<p className="jp-error" role="alert">{error}</p>}{saved&&<p className="jp-success" role="status">{saved}</p>}<form onSubmit={async e => { e.preventDefault(); if(busy)return; setSaving(true);setSaved('');setError('');let recorded=false; const data = new FormData(e.currentTarget); try { await call(`/inventory/${item.id}/actions`, 'POST', { request_id: attempt.current, version: item.version, action: field(data, 'action'), quantity: Number(data.get('quantity')), responsible: field(data, 'responsible'), notes: field(data, 'notes') || null }); recorded=true;setSaved('Inventory action recorded.');attempt.current = crypto.randomUUID(); setHistory(await call(`/inventory/${item.id}/history`)); await refresh(); setError('') } catch (err) { setError(recorded?'Saved, but could not reload the latest history. Close this record and refresh before making another change.':err.message); await refresh() } finally {setSaving(false)} }}><label>Action<select aria-label="Action" name="action"><option value="issue">Issue</option><option value="return">Return in good condition</option><option value="damaged">Return damaged</option><option value="lost">Report issued item lost</option></select></label><label>Quantity<input type="number" min="1" name="quantity" required /></label><label>Responsible volunteer<input name="responsible" required /></label><label>Note<textarea name="notes" /></label><Button busy={busy} className="jp-primary">Record inventory action</Button></form><JuniorHistoryList key={item.id+":"+item.version} items={history} initialCursor={history.length>=200?history.at(-1)?.id:null} path={`/inventory/${item.id}/history/page`} call={call} title="Issue / return history" buttonLabel="Load older inventory entries" renderItems={rows=><ol className="jp-history">{rows.map(h=><li key={h.id}>{label(h.action)} · {h.quantity} · {h.responsible} · {stamp(h.created_at,tz)}</li>)}</ol>}/></section></WorkspaceDialog>}
    <section className="jp-panel"><h2>Add inventory item</h2><form onSubmit={async e => { e.preventDefault(); if(busy)return; setSaving(true); const data = new FormData(e.currentTarget); try { await call('/inventory', 'POST', { name: field(data, 'name'), total: Number(data.get('total')) }); e.target.reset(); await refresh(); setError('') } catch (err) { setError(err.message) } finally {setSaving(false)} }}><label>Item name<input name="name" required /></label><label>Total quantity<input type="number" min="1" name="total" required /></label><Button busy={busy}>Add item</Button></form></section>{!item&&error && <p className="jp-error" role="alert">{error}</p>}</>
}

function Settings({ config, call, reload, busy }) {
  const [error, setError] = useState('')
  const [classroomsDirty,setClassroomsDirty]=useState(false)
  return <section className="jp-panel"><h2>Festio Juniors settings</h2><p>Settings apply only to this event. Guest List holds the shared child and guardian records. JP keeps its own custody, screening and outing history.</p><JuniorClassroomSettings config={config} call={call} reload={reload} busy={busy} onDirtyChange={setClassroomsDirty}/><h3>Access, schedule & notifications</h3><form onSubmit={async e => {
    e.preventDefault(); if(classroomsDirty){setError('Save your classroom changes above first.');return} const data = new FormData(e.currentTarget); setError('')
    try { await call('/config','PUT',{ enabled: checked(data,'enabled'), notifications_enabled: checked(data,'notifications_enabled'), dropoff_start_date:field(data,'dropoff_start_date')||null }); await reload() } catch(err) { setError(err.message) }
  }}><label className="jp-check"><input name="enabled" type="checkbox" defaultChecked={config.enabled} />Enable Festio Juniors for this event</label><label>JP drop-off starts<input type="date" name="dropoff_start_date" defaultValue={config.dropoff_start_date||""}/></label><p>{config.ncnmo_programme?'Day 0 is Platform check-in. From Day 1, daily JP drop-off begins on the configured date. Children complete Platform check-in first.':'Set the first JP drop-off date to separate convention arrival from daily child handoffs. Children must complete convention check-in first. Leave blank to keep combined admission and drop-off.'}</p><p>Use Volunteers to assign the Admin or Volunteer role and choose each volunteer’s permissions.</p><label className="jp-check"><input name="notifications_enabled" type="checkbox" defaultChecked={config.notifications_enabled} />Send guardian email and SMS for new transitions</label><p>Verified guardian contacts, SMS permission, provider setup and message credits are required. This controls Festio Juniors updates independently of convention notifications. Enabling sending does not replay paused historical notices.</p>{error && <p role="alert" className="jp-error">{error}</p>}<Button busy={busy||classroomsDirty} className="jp-primary">Save access, schedule & notifications</Button></form></section>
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
  const [classroomFilter,setClassroomFilter]=useState('all')
  const searchRef=useRef(null)
  const [tab, setTab] = useState(()=>new URLSearchParams(window.location.search).get('tab')||'overview'), [query, setQuery] = useState(''), [location, setLocation] = useState('all'), [camera, setCamera] = useState(false)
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
        juniorViewChildren(cfg)?call('/children'):[], juniorViewChildren(cfg)?call('/outings'):[],
        juniorCan(cfg,'inventory')?call('/inventory'):[], juniorCan(cfg,'messages')?call('/notifications'):[], juniorCan(cfg,'children')?call('/guests'):[],call('/team/mine'),(cfg.programme_configured||cfg.can_configure?call('/programme').catch(()=>null):null)])
      if(!mounted.current)return;setProgrammeData(programme);setMyShifts(mine.shifts||[]);setChildren(kids);setOutings(trips);setItems(stock);setNotices(messages);setGuestPool(guests);setResourcesReady(true);setError('')
    }catch(err){if(mounted.current)setError(err.message)}
  },[call])
  useEffect(()=>{load()},[load])
  useEffect(()=>{const target=new URLSearchParams(window.location.search).get('guest');if(target&&openedGuest.current!==target){const found=children.find(c=>c.guest_id===target);if(found){openedGuest.current=target;open(found.id)}}},[children])
  useEffect(()=>{const id=setInterval(()=>{if(!document.hidden&&!busy&&!child&&!panel)load()},15000);return()=>clearInterval(id)},[load,busy,child,panel])
  function closeChild(){selectedChild.current=null;setChild(null);setOutingContext(null);setSessionContext(null)}
  async function open(id,context=null){selectedChild.current=id;setOutingContext(context);setError('');try {const result=await call(`/children/${id}`);if(mounted.current&&selectedChild.current===id){const trip=context&&outings.find(o=>o.id===context.outingId);const valid=context&&trip&&!trip.closed&&!result.prior_day_unresolved&&(context.action==='outing_return'?result.location==='outing':result.location==='classroom'&&trip.date===result.today);setOutingContext(valid?context:null);setSessionContext(context?.sessionId&&programmeData?.sessions.some(s=>s.id===context.sessionId)&&['not_arrived','released'].includes(result.location)?context:null);setChild(result);setPanel('')}}catch(err){if(selectedChild.current===id)setError(err.message)}}
  async function refreshChild(){if(child&&selectedChild.current===child.id)await open(child.id);await load()}
  if(!eventId)return <p className="jp-panel">Choose an event to open Festio Juniors.</p>
  if(!config)return <section className="jp-panel jp-loading" role="status"><Icon name="shield" size={32}/><h2>{error ? 'Unable to load Festio Juniors' : 'Getting your workspace ready…'}</h2>{error&&<><p>{error}</p><Button onClick={load}>Try again</Button></>}</section>
  if(config.enabled&&config.role&&!resourcesReady)return <main className="jp-workspace"><section className="jp-panel jp-loading" role="status"><Icon name="shield" size={32}/><h2>{error?'Unable to load workspace':'Loading your event workspace…'}</h2><p>{error||'Getting current headcounts and available tasks.'}</p>{error&&<Button onClick={load}>Try again</Button>}</section></main>
  const role=config.role, intake=juniorCan(config,'children') && !config.read_only
  const canReport=juniorCan(config,'reconcile')&&juniorViewChildren(config)
  const tabs=[['overview','Overview'],...(config.programme_configured?[['classroom','My classroom'],['programme','Programme'],...(juniorViewChildren(config)?[['gala','Gala childcare']]:[]),...(config.can_configure||juniorCan(config,'volunteers')||juniorCan(config,'reconcile')?[['supervisor','Supervisor']]:[])]:config.can_configure?[['programme','Programme setup']]:[]),...(juniorViewChildren(config)?[['children','Children & movements'],['referrals','Support desks'],['outings','Outings']]:[]),...(juniorCan(config,'inventory')?[['inventory','Inventory']]:[]),...(juniorCan(config,'messages')?[['notifications','Notifications']]:[]),...(['messages','attention','volunteers'].some(p=>juniorCan(config,p))?[['quick_messages','Send a message']]:[]),...(canReport?[['reports','JP Reports']]:[]),['guide','Volunteer guide'],['help','Help & flow'],['volunteers',juniorCan(config,'volunteers')?'Volunteers':'My shifts'],...(config.can_configure?[['settings','Settings']]:[])]
  const activeTab=tabs.some(([id])=>id===tab)?tab:'overview'
  const primaryTabs=['overview','children','classroom','programme','reports'].flatMap(key=>tabs.filter(([id])=>id===key))
  const toolGroups=[['Daily workspace',['classroom','programme']],['Child movements',['gala','referrals','outings']],['Team & operations',['supervisor','volunteers','inventory','notifications','quick_messages','reports']],['Help & setup',['guide','help','settings']]]
  const secondaryActive=!primaryTabs.some(([id])=>id===activeTab)
  const counts=children.reduce((acc,c)=>c.prior_day_unresolved?acc:({...acc,[c.location]:(acc[c.location]||0)+1}),{})
  const searchTerm=query.trim().toLowerCase()
  const showResults=activeTab==='referrals'||!!searchTerm||location!=='all'||classroomFilter!=='all'
  const showFilters=showResults||location!=='all'||classroomFilter!=='all'
  const filtered=children.filter(c=>(`${c.name} ${c.reference||''} ${c.classroom}`).toLowerCase().includes(searchTerm)&&(location==='all'||(location==='classroom_today'?inClassroomNow(c):c.location===location)||(location==='onsite'&&!c.prior_day_unresolved&&['reception','support_desk','classroom'].includes(c.location))||(location==='away'&&!c.prior_day_unresolved&&['clinic','other','outing'].includes(c.location)))&&(classroomFilter==='all'||c.classroom===classroomFilter||(classroomFilter==='__unassigned__'&&!c.classroom))&&(activeTab!=='referrals'||c.location==='support_desk'))
  const onsite=['reception','support_desk','classroom'].reduce((n,k)=>n+(counts[k]||0),0)
  const away=['clinic','other','outing'].reduce((n,k)=>n+(counts[k]||0),0)
  const missingClasses=children.filter(c=>!c.classroom).length
  const chooseTab=(id,filter)=>{const params=new URLSearchParams(window.location.search);params.delete('guest');if(id==='overview')params.delete('tab');else params.set('tab',id);window.history.replaceState(window.history.state,'',window.location.pathname+(params.size?'?'+params.toString():''));setMoreOpen(false);setTab(id);setPanel('');closeChild();setCamera(false);setLocation(filter||'all');setQuery('');setClassroomFilter('all');window.scrollTo?.({top:0,behavior:'instant'})}
  const openClassroom=room=>{chooseTab('children','classroom_today');setClassroomFilter(room||'__unassigned__')}
  const classroomOverview=juniorViewChildren(config)?<JuniorClassroomOverview children={children} classrooms={config.classrooms||[]} onOpen={openClassroom} onReports={canReport?()=>chooseTab('reports'):null}/>:null
  const startScan=()=>{chooseTab('children');setCamera(true)}
  const tabIcons={overview:'grid',classroom:'grid',programme:'calendar',gala:'users',supervisor:'shield',children:'users',referrals:'shield',outings:'external',inventory:'grid',notifications:'bell',quick_messages:'bell',reports:'file',guide:'file',help:'help',volunteers:'team',settings:'settings'}
  const overview=juniorViewChildren(config)&&<div className="jp-overview" aria-label="Live child headcounts">{[
        {title:'At Festio Juniors',value:onsite,note:'Reception, desks & classrooms',icon:'users',tone:'green',target:'onsite'},
        {title:'Expected arrivals',value:counts.not_arrived||0,note:'Awaiting JP drop-off',icon:'clock',tone:'blue',target:'not_arrived'},
        {title:'Temporarily away',value:away,note:'Clinic, outing & other departures',icon:'external',tone:'amber',target:'away'},
        {title:'Released',value:counts.released||0,note:'Collected by a verified adult',icon:'shield',tone:'neutral',target:'released'}
      ].map(k=><button className={'jp-overview-card jp-tone-'+k.tone} key={k.target} aria-pressed={location===k.target} onClick={()=>{chooseTab('children');setLocation(k.target);searchRef.current?.focus()}}><div className="jp-overview-top"><span>{k.title}</span><span className="jp-metric-icon"><Icon name={k.icon} size={18}/></span></div><strong>{k.value}<span>children</span></strong><small>{k.note}</small></button>)}</div>
  return <main className="jp-workspace jp-phone-experience">
    <header className="jp-heading"><div><span className="jp-eyebrow"><span className="jp-live-dot"/>Event operations / Festio Juniors</span><h1>{isNCNMO(eventId)?'JP 2026':'Festio Juniors'}</h1><p>{juniorEventName(event)} <span className="jp-heading-divider">/</span> <span className="jp-role">{label(config.simple_role || 'volunteer')} workspace</span> <span className="jp-heading-divider">/</span> Programme day: {config.today}</p></div><div className="jp-header-actions">{!window.location.pathname.startsWith('/juniors')&&<a className="jp-link-button" href={'/juniors/?event='+encodeURIComponent(eventId)}><Icon name="external" size={16}/>Open simple app</a>}{config.can_open_guest_list&&<Link className="jp-link-button" to="/guests-redesign"><Icon name="users" size={16}/>Guest List<Icon name="external" size={14}/></Link>}<Button busy={busy} onClick={load} aria-label="Refresh Festio Juniors"><Icon name="clock" size={16}/>Refresh</Button></div></header>
    <div className="jp-context-bar"><span><Icon name="shield" size={15}/>Festio Juniors <span className="jp-context-separator">·</span> Staff only</span><button className="jp-sending-state" onClick={()=>{if(juniorCan(config,'messages'))chooseTab('notifications')}} disabled={!juniorCan(config,'messages')}><span className={config.notifications_enabled?'jp-live-dot':'jp-paused-dot'}/>{config.notifications_enabled?'Guardian updates enabled':'Guardian updates paused'}<Icon name="arrow" size={13}/></button></div>
    {config.practice_mode&&<details className="jp-practice-banner"><summary>Practice event · test records only</summary><p>You can practise convention check-in, then daily drop-off, screening, movements and verified pickup today. Guardian messages and volunteer reminders cannot be sent from this event.</p>{config.practice_source_event_id&&<a href={'/juniors/?event='+encodeURIComponent(config.practice_source_event_id)}>Return to scheduled event →</a>}</details>}
    {config.read_only && <p className="jp-warning">View-only event access. Your administrator must enable editing before you can record changes.</p>}
    {error&&<p role="alert" className="jp-error">{error}</p>}{children.some(c=>c.prior_day_unresolved)&&<p className="jp-warning">{children.filter(c=>c.prior_day_unresolved).length} previous-day custody records remain open. Ask a supervisor to reconcile them; they have not been automatically reset.</p>}{success&&<p role="status" className="jp-success"><Icon name="check" size={17}/>{success}</p>}
    {!config.enabled?<><section className="jp-panel"><h2>Festio Juniors is off for this event</h2><p>Existing RSVP, convention admission and scanner flows continue as usual.</p>{canReport&&<Button onClick={()=>chooseTab('reports')}>View saved JP reports</Button>}</section>{canReport&&activeTab==='reports'&&<JuniorReports call={call}/>}{config.can_configure&&<Settings config={config} call={call} busy={busy} reload={async()=>{await load();await refreshEvent()}}/>}</>:!role?<p className="jp-panel">Ask the event administrator to grant you a Festio Juniors role.</p>:<>
      <div className="jp-desktop-metrics">{!['children','overview'].includes(activeTab)&&overview}</div>
      <nav className="jp-workspace-nav" aria-label="Festio Juniors sections">{primaryTabs.map(([id,title])=><button key={id} aria-current={activeTab===id?'page':undefined} onClick={()=>chooseTab(id)}><Icon name={tabIcons[id]} size={18}/><span>{id==='children'?'Children':title}</span></button>)}<button className="jp-workspace-more" aria-haspopup="dialog" aria-expanded={moreOpen} aria-current={secondaryActive?'page':undefined} onClick={()=>setMoreOpen(v=>!v)}><Icon name="more" size={18}/><span>{secondaryActive?tabs.find(([id])=>id===activeTab)?.[1]:'More'}</span><Icon name="chevrondown" size={15}/>{!!counts.support_desk&&<span className="jp-tools-attention" aria-label={counts.support_desk+' children at support desks'}>{counts.support_desk}</span>}</button></nav>
      {activeTab==='overview'&&<JuniorOverview volunteerOverview={<JuniorVolunteerOverview call={call} canManage={juniorCan(config,'volunteers')} shifts={myShifts} timezone={event?.timezone} onNavigate={chooseTab}/>} classroomOverview={classroomOverview} tabs={tabs} icons={tabIcons} onNavigate={chooseTab} onScan={startScan} userName={user?.name} counts={counts} shifts={myShifts} timezone={event?.timezone} busy={busy} headcounts={overview} role={role} childrenCount={children.length} openOutings={outings.filter(o=>!o.closed).length} itemsCount={items.length} deskCount={counts.support_desk||0}/>}
      <div className={['children','referrals'].includes(activeTab)?'jp-work-grid':''}><div className="jp-main-content">
      {['children','referrals'].includes(activeTab)&&<section className="jp-panel jp-roster-panel"><div className="jp-roster-heading"><div><span className="jp-eyebrow">{activeTab==='referrals'?'Screening & wristbands':'One shared Guest List'}</span><h2>{activeTab==='referrals'?'Awaiting desk clearance':'Find a junior'}{activeTab==='referrals'&&<span className="jp-total">{counts.support_desk||0}</span>}</h2>{activeTab==='children'&&<p>Search their name or scan a badge to open their record.</p>}</div><Button className="jp-primary jp-scan-button" busy={busy} onClick={()=>setCamera(!camera)}><Icon name="scan" size={18}/>{camera?'Close camera':'Scan child badge'}</Button></div>
      {camera&&<div className="jp-camera"><QrCameraScanner responsive disabled={busy} onScan={async raw=>{setCamera(false);try{const found=await call('/resolve','POST',{token:raw});await open(found.child_id)}catch(err){setError(err.message)}}}/></div>}
      <div className="jp-search-row"><label className="jp-search-label"><span className="jp-sr-only">Find child</span><Icon name="search" size={19}/><input ref={searchRef} type="search" aria-label="Find child" autoComplete="off" enterKeyHint="search" aria-describedby="jp-search-hint" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Enter junior’s name or badge…" onKeyDown={e=>{if(e.key==='Enter'&&searchTerm&&filtered.length===1){e.preventDefault();open(filtered[0].id)}}}/>{query?<button type="button" className="jp-clear" aria-label="Clear search" onClick={()=>{setQuery('');setLocation('all');setClassroomFilter('all');searchRef.current?.focus()}}>×</button>:<kbd>/</kbd>}</label>{showFilters&&<label className="jp-class-filter"><span className="jp-sr-only">Classroom filter</span><select value={classroomFilter} onChange={e=>setClassroomFilter(e.target.value)}><option value="all">All classrooms</option><option value="__unassigned__">Not assigned</option>{[...new Set(children.map(c=>c.classroom).filter(Boolean))].sort().map(c=><option key={c}>{c}</option>)}</select></label>}</div>
      <p id="jp-search-hint" className="jp-search-hint">Results appear as you type. Press Enter to open a single match.</p>
      {showFilters&&<div className="jp-location-filters" aria-label="Filter children by location">{[['all','All children',children.length],['not_arrived','Not arrived',counts.not_arrived||0],['onsite','At JP',onsite],['away','Away',away],['released','Released',counts.released||0]].map(([id,title,count])=><button key={id} aria-pressed={location===id} onClick={()=>setLocation(id)}>{title}<span>{count}</span></button>)}<label className="jp-location-select"><span className="jp-sr-only">Current location</span><select value={location} onChange={e=>setLocation(e.target.value)}><option value="all">All locations</option><option value="classroom_today">In classroom today</option><option value="onsite">At Festio Juniors</option><option value="away">Temporarily away</option>{locations.map(k=><option key={k} value={k}>{locationTitle(k)}</option>)}</select></label></div>}
      {showResults&&<><p className="jp-search-results" role="status">{filtered.length} {filtered.length===1?'junior':'juniors'} {activeTab==='referrals'?'in this support queue':'found'}</p><div className="jp-child-cards">{filtered.map(c=><article className="jp-child-card" key={c.id}><div className="jp-person"><span className="jp-avatar" aria-hidden="true">{initials(c.name)}</span><div><h3>{c.name}</h3><small>{c.age_group||'Age group not recorded'}</small></div></div><span className={`jp-status jp-${c.prior_day_unresolved?'support_desk':c.location}`}><span/>{c.prior_day_unresolved?'Previous day open · ':''}{locationTitle(c.location)}</span><div className="jp-child-card-meta"><span><Icon name="grid" size={15}/>{c.classroom||'Classroom not assigned'}</span>{c.reference&&<small>{c.reference}</small>}</div><Button className="jp-open-child" busy={busy} aria-label={'Open '+c.name} onClick={()=>open(c.id)}>Open child record<Icon name="arrow" size={16}/></Button></article>)}</div></>}
      {!showResults&&<div className="jp-empty jp-search-start"><span className="jp-empty-icon"><Icon name="search" size={30}/></span><h3>Search or scan to begin</h3><p>Find the junior in front of you, then record their next step. Names appear only after you search.</p><div className="jp-search-steps"><span><b>1</b> Find junior</span><span><b>2</b> Confirm details</span><span><b>3</b> Record next step</span></div></div>}
      {showResults&&!filtered.length&&<div className="jp-empty"><span className="jp-empty-icon"><Icon name="search" size={25}/></span><h3>{children.length?'No children match these filters':'Ready for your first child'}</h3><p>{children.length?'Check the spelling, try a badge reference, or clear the filters. If they are missing, intake staff can add them to Guest List.':'Add a missing child or paste the received names into the shared Guest List.'}</p>{children.length>0&&<Button onClick={()=>{setQuery('');setLocation('all');setClassroomFilter('all')}}>Clear filters</Button>}</div>}
      <div className="jp-roster-footer"><span>{showResults?`${filtered.length} of ${children.length} juniors`:'Connected to Guest List'} <span className="jp-footer-dot">·</span> Updates every 15s</span>{intake&&<div><Button busy={busy} onClick={()=>{setPanel('add');closeChild()}}><Icon name="plus" size={16}/>Add missing child</Button><Button busy={busy} onClick={()=>{setPanel('import');closeChild()}}><Icon name="upload" size={16}/>Paste roster</Button></div>}</div></section>}
      {activeTab==='children'&&overview}
      {activeTab==='reports'&&<JuniorReports call={call} onOpenClassroom={openClassroom}/>}
      {activeTab==='outings'&&<Outings config={config} outings={outings} children={children} role={role} call={call} refresh={load} open={open} busy={busy}/>}
      {activeTab==='inventory'&&<Inventory items={items} call={call} refresh={load} busy={busy || config.read_only} tz={event?.timezone}/>}
      {activeTab==='quick_messages'&&<JuniorQuickMessages initialVolunteerIds={quickMessageRecipients} call={call} config={config} children={children} eventName={event?.name}/> }
      {activeTab==='notifications'&&<JuniorGuardianMessages onCompose={()=>{setQuickMessageRecipients(null);chooseTab('quick_messages')}} notices={notices} formatTime={value=>stamp(value,event?.timezone)} timezone={event?.timezone} busy={busy} config={config} call={call} onRetry={async n=>{if(!window.confirm('Queue this guardian update now? Confirm the contact and timing are still correct.'))return;try{await call(`/notifications/${n.id}/retry`,'POST');await load()}catch(err){setError(err.message)}}}/>}
      {activeTab==='volunteers'&&<JuniorVolunteerHub onCompose={juniorCan(config,'volunteers')?(ids=[])=>{setQuickMessageRecipients(ids);chooseTab('quick_messages')}:null} call={call} busy={busy} timezone={event?.timezone} role={role} config={config} refreshAccess={load}/>}
      {['classroom','programme','supervisor','gala'].includes(activeTab)&&<JuniorProgramme key={activeTab} view={activeTab} call={call} config={config} children={children} onOpenChild={open} onNavigate={chooseTab} eventId={eventId} onLoaded={d=>{if(d.selected_date===d.today)setProgrammeData(d)}}/>}
      {activeTab==='help'&&<JuniorHelp onNavigate={chooseTab} eventId={eventId}/>}
      {activeTab==='guide'&&<JuniorVolunteerGuide eventName={juniorEventName(event)} eventId={eventId} onNavigate={id=>{if(!tabs.some(([key])=>key===id)){setError('Your Festio Juniors role does not include this section. Ask your supervisor for help.');return}setTab(id);closeChild();setPanel('')}}/>}{activeTab==='settings'&&<Settings key={eventId} config={config} call={call} busy={busy} reload={async()=>{await load();await refreshEvent()}}/>}
      </div>{['children','referrals'].includes(activeTab)&&<aside className="jp-side-rail"><section className="jp-attention-card"><div className="jp-rail-title"><Icon name="bell" size={18}/><h2>Needs attention</h2></div><p>Complete each handoff so children keep moving safely.</p><button onClick={()=>chooseTab('referrals')}><span className="jp-attention-icon jp-tone-amber"><Icon name="shield" size={18}/></span><span><strong>Support desk</strong><small>Screening & wristband review</small></span><b>{counts.support_desk||0}</b><Icon name="arrow" size={15}/></button>{intake&&<button onClick={()=>{chooseTab('children');setClassroomFilter('__unassigned__')}}><span className="jp-attention-icon jp-tone-blue"><Icon name="grid" size={18}/></span><span><strong>Classroom assignment</strong><small>{missingClasses?'Open a record to assign a class':'Everyone has a classroom'}</small></span><b>{missingClasses}</b><Icon name="arrow" size={15}/></button>}{[['clinic','Clinic returns'],['other','Other returns']].map(([kind,title])=><button key={kind} onClick={()=>{chooseTab('children');setLocation(kind)}}><span className="jp-attention-icon jp-tone-amber"><Icon name="clock" size={18}/></span><span><strong>{title}</strong><small>Temporary departures awaiting return</small></span><b>{counts[kind]||0}</b><Icon name="arrow" size={15}/></button>)}<button onClick={()=>chooseTab('outings')}><span className="jp-attention-icon jp-tone-green"><Icon name="external" size={18}/></span><span><strong>Outing headcount</strong><small>Children awaiting return</small></span><b>{outings.filter(o=>!o.closed).reduce((n,o)=>n+o.outstanding.length,0)}</b><Icon name="arrow" size={15}/></button></section><section className="jp-guide-card"><span className="jp-guide-mark"><Icon name="file" size={25}/></span><span className="jp-eyebrow">A confident first shift</span><h2>New to the desk?</h2><p>A visual walkthrough of check-in, movements and verified pickup.</p><button onClick={()=>chooseTab('guide')}>Open volunteer guide<Icon name="arrow" size={17}/></button></section><p className="jp-rail-footnote"><Icon name="shield" size={16}/>Verify the adult in person before every final release.</p></aside>}</div>
      {child&&<WorkspaceDialog onClose={()=>{if(!busy)closeChild()}} title={'Child record: '+child.name}><ChildPanel key={child.id} child={child} config={config} outings={outings} role={role} outingContext={outingContext} sessionContext={sessionContext} programmeData={programmeData} eventName={event?.name} guestPool={guestPool} call={call} refresh={refreshChild} close={closeChild} busy={busy || config.read_only} tz={event?.timezone}/></WorkspaceDialog>}
      <JuniorMobileNavigation active={activeTab} onNavigate={chooseTab} onScan={startScan} canFind={juniorViewChildren(config)} busy={busy} moreOpen={moreOpen} onMore={()=>setMoreOpen(v=>!v)}/>
      {moreOpen&&<WorkspaceDialog title="More Juniors tools" onClose={()=>setMoreOpen(false)}><section className="jp-panel jp-more-tools"><div className="jp-row"><h2>More tools</h2><button onClick={()=>setMoreOpen(false)} aria-label="Close more tools">Close</button></div><p>Choose what you need for this shift.</p>{toolGroups.map(([heading,ids])=>{const available=tabs.filter(([id])=>ids.includes(id));return !!available.length&&<section className="jp-tool-group" key={heading} aria-label={heading}><h3>{heading}</h3>{available.map(([id,title])=><button key={id} aria-current={activeTab===id?'page':undefined} onClick={()=>chooseTab(id)}><Icon name={tabIcons[id]} size={21}/><span>{title}</span>{id==='referrals'&&!!counts.support_desk&&<span className="jp-tools-attention">{counts.support_desk}</span>}<Icon name="arrow" size={17}/></button>)}</section>})}<div className="jp-tools-footer"><button onClick={()=>{setMoreOpen(false);load()}}><Icon name="clock" size={22}/>Refresh workspace</button>{config.can_open_guest_list&&<Link to="/guests-redesign">Open shared Guest List</Link>}</div></section></WorkspaceDialog>}
      {panel==='add'&&<WorkspaceDialog onClose={()=>{if(!busy)setPanel('')}} title="Add a missing child"><AddChild config={config} guestPool={guestPool} call={call} done={async()=>{setPanel('');await load()}} busy={busy}/></WorkspaceDialog>}
      {panel==='import'&&<WorkspaceDialog onClose={()=>{if(!busy)setPanel('')}} title="Paste Festio Juniors roster"><BulkImport config={config} call={call} done={async()=>{setPanel('');await load()}} busy={busy}/></WorkspaceDialog>}
      </>}
  </main>
}
export default function JuniorPlatformPage({standalone=false}){const[eventId]=useCurrentEvent();const workspace=<Workspace key={eventId} eventId={eventId}/>;return standalone?<JuniorsAppShell>{workspace}</JuniorsAppShell>:<RedesignShell topActive="junior" eventScoped>{workspace}</RedesignShell>}
