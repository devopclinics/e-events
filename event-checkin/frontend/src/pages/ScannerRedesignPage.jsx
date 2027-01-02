import { scannerResultHeadline } from '../lib/scannerResultHeadline.mjs'
import ScannerActionSettings from '../components/ScannerActionSettings'
import {scannerPresentedResult} from '../lib/scannerPresentation.mjs'
import PassLabels from '../components/PassLabels'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { seatingTerm } from '../seatingTerm'
import { useCurrentEvent } from '../hooks/useCurrentEvent'
import { useEventDetails } from '../hooks/useEventDetails'
import QrCameraScanner from '../components/QrCameraScanner'
import {
  drainExperienceQueue,
  drainOfflineAdmissions,
  enqueueExperienceStep,
  experienceQueueCount,
  loadOfflineManifest,
  offlineAdmissionCount,
  searchOfflineGuests,
  recordOfflineScan,
  saveOfflineManifest,
} from '../offlineExperienceQueue'
import RedesignShell, { Icon, UnadmitDialog } from './redesign/RedesignShell'
import './ScannerRedesignPage.css'
import OfflineScannerPanel from '../components/OfflineScannerPanel'

const MODES = [
  { id: 'camera', label: 'Convention check-in' },
  { id: 'access', label: 'Zone access' },
  { id: 'checkout', label: 'Check-out' },
  { id: 'daily', label: 'Daily attendance' },
  { id: 'manual', label: 'Manual search' },
  { id: 'eventqr', label: 'Event QR' },
]

function extractToken(raw) {
  try {
    const url = new URL(raw)
    return url.pathname.split('/').filter(Boolean).pop() || ''
  } catch {
    return String(raw || '').trim()
  }
}

function extractScanPayload(raw) {
  const value = String(raw || '').trim()
  const checkout = value.match(/^festio-checkout:(.+)$/i)
  if (checkout) return { token: extractToken(checkout[1]), action: 'checkout' }
  try {
    const parts = new URL(value).pathname.split('/').filter(Boolean)
    const checkoutIndex = parts.findIndex((part) => part.toLowerCase() === 'checkout')
    if (checkoutIndex >= 0 && parts[checkoutIndex + 1]) return { token: parts[checkoutIndex + 1], action: 'checkout' }
  } catch {
    // Plain pass tokens fall through.
  }
  return { token: extractToken(value), action: null }
}

function resultTone(result) {
  if (!result) return ''
  if (result.denied || ['denied', 'invalid', 'not_active', 'not_assigned', 'no_seat_available', 'not_paid', 'checkin_disabled', 'group_pass_required'].includes(result.status)) return 'red'
  if (result.status === 'pending_required_step' || result.status === 'guardian_required') return 'amber'
  if (/already/.test(result.status || '')) return 'amber'
  if (result.status === 'offline_queued') return 'blue'
  return 'green'
}

function ResultCard({ result, onStepComplete, stepBusy }) {
  if (!result) return null
  const tone = resultTone(result)
  const guest = result.guest || {}
  const name = result.guest_name || [guest.first_name, guest.last_name].filter(Boolean).join(' ')
  return (
    <div className={`sc-result-card sc-tone-${tone}`} role="status" data-testid="scan-result">
      <div className="sc-result-icon"><Icon name={tone === 'green' ? 'check' : tone === 'amber' ? 'info' : 'shield'} size={28}/></div>
      <div className="sc-result-info">
        <strong>{tone === 'red' ? (result.guest_name ? 'Guest found · Entry not recorded' : 'Check-in needs attention') : (result.status || 'Result').replaceAll('_', ' ')}</strong>
        <p>{result.message || (tone === 'green' ? 'The scan was recorded.' : 'The scan could not be completed.')}</p>
        {result.status === 'group_admitted' && <div><strong>{result.scope}: {result.used} / {result.admission_limit} admitted · {result.remaining} remaining</strong>{result.members.map(member => <p key={member.guest_id}>{member.name}{member.table_name ? ` · ${member.table_name} · Seat ${member.seat_number || '—'}` : ''}</p>)}</div>}
        <PassLabels token={result.pass_token || guest.qr_token}/>
        {name && <div className="sc-result-guest">{name}</div>}
        {(result.table_name || result.seat_number) && (
          <div className="sc-result-table">
            {result.table_name ? `Table ${result.table_name}` : 'No table'}
            {result.seat_number ? ` · Seat ${result.seat_number}` : ''}
          </div>
        )}
        {result.zone_name && <div className="sc-result-guest">{result.direction === 'out' ? 'Exit' : 'Entry'} · {result.zone_name}</div>}
        {result.guardian_name && <div className="sc-result-guest">Guardian: {result.guardian_name}{result.guardian_verification_method?.startsWith('guardian_manual') ? ' / Verified by staff' : result.guardian_verification_method ? ' / QR verified' : ''}</div>}
        {!!result.experience_next_steps?.length && (
          <div className="sc-experience-steps">
            <strong>Next Experience steps</strong>
            {result.experience_next_steps.map(({ step, progress }) => {
              const completable = !['check_in', 'seating_assignment', 'meal_selection', 'consent'].includes(step.type)
              const link = step.config?.external_url
              const guestReported = !!progress?.metadata?.guest_reported_done
              return (
                <div className="sc-experience-step" key={step.id}>
                  <span>{step.title}{step.required ? ' · Required' : ''}{step.blocks_checkin ? ' · Blocks check-in' : ''}</span>
                  {guestReported && <span className="sc-receipt-chip"><Icon name="check" size={12}/> Consent submitted</span>}
                  {link && <a href={link} target="_blank" rel="noopener noreferrer" className="rr-link-btn">Open link ↗</a>}
                  {completable && <button className="rr-btn secondary" disabled={stepBusy} onClick={() => onStepComplete(step)}>{stepBusy ? 'Saving…' : step.type === 'session_attendance' ? 'Check in' : step.blocks_checkin ? (guestReported ? 'Check them in' : 'Confirm completed & check in') : 'Complete'}</button>}
                </div>
              )
            })}
          </div>
        )}
        {result.step_error && <div className="sc-empty">{result.step_error}</div>}
      </div>
    </div>
  )
}

function AdmissionResultPopup({ result, onDismiss, onStepComplete, stepBusy }) {
  const dialogRef = useRef(null)
  const nextRef = useRef(null)
  const title = result.status === 'admitted' ? 'Checked in'
    : result.status === 'already_admitted' ? 'Already checked in'
    : result.status === 'pending_required_step' ? 'Action required before check-in'
    : result.status === 'offline_queued' ? 'Check-in queued offline'
    : 'Unable to check in'
  const tone = result.status === 'admitted' ? 'green'
    : result.status === 'offline_queued' ? 'blue'
    : ['already_admitted', 'pending_required_step'].includes(result.status) ? 'amber' : 'red'

  useEffect(() => {
    const previousFocus = document.activeElement
    dialogRef.current.showModal()
    nextRef.current.focus()
    return () => { if (previousFocus?.isConnected) previousFocus.focus() }
  }, [])

  return <dialog ref={dialogRef} className={`sc-admission-popup sc-admission-popup-${tone}`}
    aria-labelledby="sc-admission-popup-title" onCancel={(event) => { event.preventDefault(); onDismiss() }}>
    <div className="sc-admission-popup-heading">
      <Icon name={tone === 'green' ? 'check' : tone === 'red' ? 'shield' : 'info'} size={30}/>
      <h2 id="sc-admission-popup-title">{title}</h2>
      <button type="button" className="rr-btn secondary" aria-label="Close check-in result" onClick={onDismiss}>×</button>
    </div>
    <CommandResultPanel result={result} onStepComplete={onStepComplete} stepBusy={stepBusy}/>
    <button ref={nextRef} type="button" className="rr-btn primary sc-admission-popup-next" onClick={onDismiss}>Scan next guest</button>
  </dialog>
}

function GuardianCandidate({ candidate, manualEnabled, busy, action, onSelect }) {
  const details = <span><b>{candidate.name}</b><small>{candidate.relationship}</small></span>
  if (!manualEnabled) return <div>{details}</div>
  return <button type="button" className="sc-guardian-candidate" disabled={busy} onClick={onSelect}
    aria-label={`Verify ${candidate.name} and ${action}`}>
    {details}<span className="sc-guardian-action">{busy ? 'Verifying…' : `Verify & ${action}`}</span>
  </button>
}

function GroupAdmissionConfirmation({ groupEntry, groupQuantity, busy, onQuantityChange, onConfirm, onClose }) {
  return <section className="sc-group-confirm" role="region" aria-label="Confirm group admission">
        <span className="sc-group-eyebrow">SHARED GROUP PASS · {groupEntry.scope}</span>
        <h3>{groupEntry.group_name}</h3>
        <p><strong>{groupEntry.used} of {groupEntry.admission_limit}</strong> admitted · <strong>{groupEntry.remaining}</strong> remaining</p>
        <p>Count the people entering now. Confirming creates a record for each person. No admission has been recorded by this preview.</p>
        <label>People entering now<input className="sc-search-input" type="number" min="1" max={Math.min(50, groupEntry.remaining)} step="1" value={groupQuantity} disabled={busy || groupEntry.submitted} onChange={e => onQuantityChange(e.target.value)}/></label>
        <div className="sc-search-row"><button type="button" className="rr-btn primary" disabled={busy || !Number.isInteger(Number(groupQuantity)) || Number(groupQuantity) < 1 || Number(groupQuantity) > Math.min(50, groupEntry.remaining)} onClick={onConfirm}>{busy ? 'Confirming…' : groupEntry.submitted ? 'Retry same admission' : `Admit ${groupQuantity} people`}</button>
        <button type="button" className="rr-btn secondary" disabled={busy || groupEntry.submitted} onClick={onClose}>Close</button></div>
        {groupEntry.submitted && <p>After a connection interruption, retry this same admission before starting another. Ask staff to check the group history if the outcome is uncertain.</p>}
      </section>
}

export function TokenScanner({ event, zones, gates, sections, mode, offlineManifest, onManifestChange, onQueueChange, onRefreshManifest, onResult }) {
  const [token, setToken] = useState('')
  const [scanSource, setScanSource] = useState('camera')
  const passInputRef = useRef(null)
  const scanPending = useRef(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [gateId, setGateId] = useState('')
  const [zoneId, setZoneId] = useState('')
  const [direction, setDirection] = useState('in')
  const [groupEntry, setGroupEntry] = useState(null)
  const [groupQuantity, setGroupQuantity] = useState(1)
  const groupPending = useRef(false)
  const [guardianToken, setGuardianToken] = useState('')
  const [guardianStep, setGuardianStep] = useState(null)
  const [guardianSearch, setGuardianSearch] = useState('')
  const [sectionId, setSectionId] = useState(sections.length === 1 ? sections[0].id : '')
  const accessMode = !!event?.venue_access_enabled && (!event?.separate_admission_access_enabled || mode === 'access')
  const activeZone = zones.find(z => z.id === (zoneId || gates.find(g => g.id === gateId)?.zone_id))
  const sessionSeating = event?.setup_preferences?.session_seating_modes?.[activeZone?.id]
  const activeDirection = gates.find(g => g.id === gateId)?.direction || direction
  const emitResult = value => onResult(value?{...value,scanner_context:{mode:accessMode?'zone':mode==='checkout'?'checkout':'admission',zone_id:accessMode?activeZone?.id:null,direction:activeDirection}}:null)
  const guardianChildName = guardianStep?.guest
    ? [guardianStep.guest.first_name, guardianStep.guest.last_name].filter(Boolean).join(' ')
    : 'this junior'
  const guardianCandidates = (guardianStep?.candidates || []).filter((candidate) =>
    !guardianSearch.trim() || `${candidate.name} ${candidate.relationship || ''}`.toLowerCase().includes(guardianSearch.trim().toLowerCase())
  )

  useEffect(() => {
    if (sections.length === 1) setSectionId(sections[0].id)
    else if (!sections.some((section) => section.id === sectionId)) setSectionId('')
  }, [sections])

  useEffect(() => {
    if (scanSource === 'hardware' && !busy && !groupEntry && !document.querySelector('dialog[open]')) {
      passInputRef.current?.focus()
    }
  }, [scanSource, busy, guardianStep, groupEntry])

  function startGuardianStep(value, action, response, manifestGuest) {
    setGuardianStep({
      childToken: value,
      action,
      guest: response.guest || manifestGuest,
      candidates: response.guardian_candidates || [],
    })
    setGuardianToken('')
    setGuardianSearch('')
  }

  function cancelGuardianStep() {
    setGuardianStep(null)
    setGuardianToken('')
    setGuardianSearch('')
    setError('')
  }

  async function recordGuestScan(value, action, guardianPass = null, guardianGuestId = null) {
    if (!value || busy || groupPending.current) return
    setBusy(true); setError(''); emitResult(null)
    const scanAction = action || (mode === 'checkout' ? 'checkout' : 'checkin')
    const admissionFeedback = scanAction === 'checkin' && !accessMode
    try {
      if (!navigator.onLine) throw new TypeError('Network offline')
      if (scanAction !== 'checkout' && (!accessMode || activeDirection !== 'out')) {
        if (accessMode && !gateId && !zoneId) throw new Error('Select a gate or zone before scanning.')
        const query = accessMode ? (gateId ? { gate_id: gateId } : { zone_id: zoneId }) : {}
        const info = await api.scanGroupPassInfo(value, query)
        if (info.enabled) {
          groupPending.current = true
          setGroupQuantity(1)
          setGroupEntry({ ...info, token: value, query, request_id: crypto.randomUUID(), submitted: false })
          return
        }
      }
      let response
      if (scanAction === 'checkout') {
        response = await api.scanCheckout(value, guardianPass, guardianGuestId)
      }
      else if (accessMode && gateId && event.junior_guardian_handoff_enabled) throw new Error('Select a zone for guardian handoff scanning.')
      else if (accessMode && gateId) response = await api.scanGate(event.id, gateId, value)
      else if (accessMode && zoneId) response = await api.scanZone(value, { zone_id: zoneId, direction, guardian_token: guardianPass, guardian_guest_id: guardianGuestId })
      else if (accessMode) throw new Error('Select a gate or zone before scanning.')
      else {
        const section = sections.find((item) => item.id === sectionId)
        response = await api.scan(value, section ? { station: section.name, station_id: section.id } : undefined)
      }
      const manifestGuest = ((offlineManifest || loadOfflineManifest(event.id))?.guests || []).find((item) => item.qr_token === value)
      const result = {
        ...response, pass_token: value, admission_feedback: admissionFeedback,
        guest: response.guest || manifestGuest,
        denied: response.denied ?? response.allowed === false,
        guest_name: response.guest_name,
        deny_reason: response.deny_reason || (response.allowed === false ? response.message : undefined),
      }
      emitResult(response.status === 'guardian_required' ? {
        ...result, denied: false, message: event.manual_checkin_enabled ? 'Check the guardian’s identity, then select them below, or scan their pass.' : 'Guardian verification required. Scan the authorized guardian’s pass next.',
      } : result)
      if (response.status === 'guardian_required') {
        startGuardianStep(value, action, response, manifestGuest)
      } else {
        cancelGuardianStep()
      }
      setToken('')
      void onRefreshManifest()
    } catch (err) {
      const networkFailure = !err.status && (!navigator.onLine || /failed to fetch|network|load failed|timed?\s*out|timeout/i.test(err.message || ''))
      if (networkFailure && (accessMode || mode === 'checkout') && event.junior_guardian_handoff_enabled) {
        const message = 'Guardian handoffs require an online connection for authorization checks.'
        setError(message); emitResult({ status: 'invalid', message })
        return
      }
      if (networkFailure && mode !== 'checkout' && action !== 'checkout') {
        try {
          const offline = recordOfflineScan({
            eventId: event.id, token: value,
            manifest: offlineManifest || loadOfflineManifest(event.id),
            mode: accessMode ? (gateId ? 'gate' : 'zone') : 'admission', gateId: gateId || null,
            zoneId: zoneId || null, direction,
          })
          if (offline.manifest) onManifestChange(offline.manifest)
          onQueueChange(); emitResult({ ...offline.result, offline: true, admission_feedback: admissionFeedback }); setToken('')
        } catch {
          const message = 'This device could not save the check-in. Free storage or reconnect before admitting this guest.'
          setError(message); emitResult({ status: 'invalid', message, admission_feedback: admissionFeedback })
        }
        return
      }
      const failed = { status: 'invalid', message: networkFailure && scanAction === 'checkout' ? 'Check-out needs a network connection so the exit scan can be recorded.' : err.message || 'Scan failed', admission_feedback: admissionFeedback }
      setError(failed.message); emitResult(failed)
    } finally {
      setBusy(false)
    }
  }

  async function recordScan(rawValue) {
    const { token: value, action } = extractScanPayload(rawValue)
    if (!value || busy || groupPending.current || scanPending.current) return
    scanPending.current = true
    try {
      if (guardianStep) return await recordGuestScan(guardianStep.childToken, guardianStep.action, value)
      return await recordGuestScan(value, action)
    } finally { scanPending.current = false }
  }

  async function confirmGroup() {
    if (!groupEntry || busy) return
    setBusy(true); setError('')
    const entry = { ...groupEntry, submitted: true, quantity: groupEntry.quantity || Number(groupQuantity) }
    setGroupEntry(entry)
    try {
      const response = await api.enterGroupPass(entry.token, { ...entry.query, request_id: entry.request_id, quantity: entry.quantity })
      emitResult({ ...response, pass_token: entry.token }); setGroupEntry(null); groupPending.current = false; setToken('')
      void onRefreshManifest()
    } catch (error) {
      setError(error.message || 'Unable to confirm. Retry the same admission to avoid counting twice.')
      if (error.status && error.status < 500) setGroupEntry({ ...entry, submitted: false, quantity: null, request_id: crypto.randomUUID() })
    }
    finally { setBusy(false) }
  }

  async function submit(e) {
    e.preventDefault()
    if (groupEntry) return
    if (guardianStep) await recordScan(guardianToken)
    else await recordScan(token)
  }

  return (
    <form className="sc-camera-wrap" onSubmit={submit}>{mode === 'access' && !zones.some(z=>z.is_active!==false) && <div role="status" className="sc-error">No active zones are configured. <a href="/addons-redesign?tab=access">Create a zone and assign ticket access</a>, or choose Convention check-in for general admission.</div>}
      <div className="sc-scan-source" role="group" aria-label="Scan method">
        <button type="button" className={`rr-btn ${scanSource === 'camera' ? 'primary' : 'secondary'}`} aria-pressed={scanSource === 'camera'} disabled={busy || !!groupEntry} onClick={() => setScanSource('camera')}>Phone camera</button>
        <button type="button" className={`rr-btn ${scanSource === 'hardware' ? 'primary' : 'secondary'}`} aria-pressed={scanSource === 'hardware'} disabled={busy || !!groupEntry} onClick={() => setScanSource('hardware')}>USB / Bluetooth scanner</button>
      </div>
      {scanSource === 'hardware' && <div className="sc-hardware-help" role="status"><strong>Ready for handheld scanner</strong><p>Connect a USB or Bluetooth scanner in keyboard mode. Scan the guest’s pass into the field below; Enter records the check-in. Use a 2D scanner for Festio QR passes.</p><button type="button" className="rr-btn secondary" disabled={busy || !!groupEntry} onClick={() => passInputRef.current?.focus()}>Focus scan field</button></div>}
      {scanSource === 'camera' && <div className="sc-camera-frame">
        <div className="sc-camera-corners"><span/><span/><span/><span/></div>
        <div className="sc-camera-placeholder">
          <p>{guardianStep ? `Scan guardian QR for ${guardianChildName}` : mode === 'checkout' ? 'Convention check-out scan' : accessMode ? (activeZone ? `${activeZone.name} ${activeDirection === 'out' ? 'check-out' : 'check-in'}` : 'Choose a session or gate below') : 'Convention check-in scan'}</p>
          <QrCameraScanner onScan={recordScan} disabled={busy || (!guardianStep && accessMode && !gateId && !zoneId && mode !== 'checkout')} />
          <small>{guardianStep ? 'Ask the guardian to present their own Festio Pass.' : 'Scan a guest pass, or paste a pass URL or token below.'}</small>
        </div>
      </div>}
      {!guardianStep && accessMode && mode !== 'checkout' && (
        <div className="sc-search-row sc-access-row">
          {gates.length > 0 && <select className="sc-selector" aria-label="Gate" disabled={busy||!!groupEntry} value={gateId} onChange={(e) => { emitResult(null); setGateId(e.target.value); if (e.target.value) setZoneId('') }}><option value="">Select gate</option>{gates.filter((gate) => gate.is_active !== false).map((gate) => <option key={gate.id} value={gate.id}>{gate.name}</option>)}</select>}
          <select className="sc-selector" aria-label="Zone" disabled={busy||!!groupEntry} value={zoneId} onChange={(e) => { emitResult(null); setZoneId(e.target.value); if (e.target.value) setGateId('') }}><option value="">Select zone</option>{zones.filter((zone) => zone.is_active !== false).map((zone) => <option key={zone.id} value={zone.id}>{zone.name}</option>)}</select>
          {zoneId && <select className="sc-selector" aria-label="Direction" disabled={busy||!!groupEntry} value={direction} onChange={(e) => {emitResult(null);setDirection(e.target.value)}}><option value="in">In</option><option value="out">Out</option></select>}
        </div>
      )}
      {!guardianStep && accessMode && activeZone && <div className="sc-session-context"><strong>{activeZone.name}</strong><span>{sessionSeating === 'none' ? 'Attendance only. No table or seat is assigned for this session.' : sessionSeating === 'assigned' ? 'Guests need a preassigned table. Check the table and seat on the result before directing them.' : sessionSeating === 'event' ? 'Uses existing table and seating rules. Check the table and seat on the result before directing the guest.' : 'Check the session and direction before scanning.'}</span></div>}
      {!guardianStep && event.section_mode_enabled && sections.length > 1 && mode !== 'checkout' && <select className="sc-selector" aria-label="Active section" value={sectionId} onChange={(e) => setSectionId(e.target.value)}><option value="">Select section</option>{sections.map((section) => <option key={section.id} value={section.id}>{section.name}</option>)}</select>}
      {groupEntry && <GroupAdmissionConfirmation groupEntry={groupEntry} groupQuantity={groupQuantity} busy={busy} onQuantityChange={setGroupQuantity} onConfirm={confirmGroup} onClose={() => { setGroupEntry(null); groupPending.current = false; setError('') }}/>}
      {!groupEntry && (guardianStep ? (
        <section className="sc-guardian-handoff" aria-live="polite">
          <strong>Guardian required for {guardianChildName}</strong>
          <p>{event.manual_checkin_enabled ? "Check the guardian’s identity in person, then select their name to complete this handoff. You can also scan or paste their pass." : "Scan or paste the authorized guardian’s pass to complete this handoff."}</p>
          {guardianStep.candidates.length > 0 ? <><input className="sc-search-input" aria-label="Search authorized guardians" value={guardianSearch} onChange={(e) => setGuardianSearch(e.target.value)} placeholder="Search authorized guardians"/>
            <div className="sc-guardian-candidates">{guardianCandidates.map((candidate) => <GuardianCandidate key={candidate.guardian_guest_id} candidate={candidate} manualEnabled={event.manual_checkin_enabled} busy={busy} action={guardianStep.action === 'checkout' || mode === 'checkout' ? 'check out' : direction === 'out' ? 'exit zone' : 'enter zone'} onSelect={() => recordGuestScan(guardianStep.childToken, guardianStep.action, null, candidate.guardian_guest_id)}/>)}{guardianCandidates.length === 0 && <p className="sc-empty">No confirmed guardian matches that search.</p>}</div></> : <p className="sc-empty">No confirmed guardian is available for this junior. Ask an event administrator to review the authorization.</p>}
          <div className="sc-search-row sc-token-row"><input className="sc-search-input" ref={passInputRef} disabled={busy} autoComplete="off" spellCheck={false} aria-label="Guardian pass token" value={guardianToken} onChange={(e) => setGuardianToken(e.target.value)} placeholder="Guardian pass URL or QR token"/><button className="rr-btn primary" disabled={!guardianToken.trim() || busy}>{busy ? 'Verifying…' : 'Verify guardian QR'}</button></div>
          <button type="button" className="rr-btn secondary" onClick={cancelGuardianStep} disabled={busy}>Cancel and scan another guest</button>
        </section>
      ) : <div className="sc-search-row sc-token-row"><input className="sc-search-input" ref={passInputRef} disabled={busy} autoComplete="off" spellCheck={false} aria-label="Pass token" value={token} onChange={(e) => setToken(e.target.value)} placeholder="Guest pass URL or QR token"/><button className="rr-btn primary" disabled={!token.trim() || busy}>{busy ? 'Recording…' : mode === 'checkout' ? 'Check out' : accessMode ? (activeZone ? `${activeDirection==='out'?'Check out of':'Check in to'} ${activeZone.name}` : 'Select check-in point') : 'Check in'}</button></div>)}
      {error && <p className="sc-empty">{error}</p>}
    </form>
  )
}
export function ManualMode({ event, sections, zones, onResult, onManifestChange, onQueueChange }) {
  const [groupEntry, setGroupEntry] = useState(null)
  const [groupQuantity, setGroupQuantity] = useState(1)
  const groupPending = useRef(false)
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [busyId, setBusyId] = useState('')
  const [error, setError] = useState('')
  const [unadmitTarget, setUnadmitTarget] = useState(null)
  const [walkin, setWalkin] = useState(false)
  const [form, setForm] = useState({ first_name: '', last_name: '', email: '', phone: '' })
  const [sectionId, setSectionId] = useState(sections.length === 1 ? sections[0].id : '')
  const [tableGroups, setTableGroups] = useState([])
  const [walkinGroupId, setWalkinGroupId] = useState('')
  const [zoneId, setZoneId] = useState('')
  const [direction, setDirection] = useState('in')
  const [guardianToken, setGuardianToken] = useState('')
  const [guardianStep, setGuardianStep] = useState(null)
  const [guardianSearch, setGuardianSearch] = useState('')
  const [operation, setOperation] = useState('admission')
  const separatedAccess = !!event?.venue_access_enabled && !!event?.separate_admission_access_enabled
  const zoneOperation = !!event?.venue_access_enabled && (!separatedAccess || operation === 'access')
  const emitResult = value => onResult(value?{...value,scanner_context:{mode:zoneOperation?'zone':operation==='checkout'?'checkout':'admission',zone_id:zoneOperation?zoneId:null,direction}}:null)
  const groupChoiceEnabled = !!event?.walk_in_group_choice_enabled && !event?.section_mode_enabled
  const guardianCandidates = (guardianStep?.candidates || []).filter((candidate) =>
    !guardianSearch.trim() || `${candidate.name} ${candidate.relationship || ''}`.toLowerCase().includes(guardianSearch.trim().toLowerCase())
  )

  function beginGuardianStep(guest, response) {
    setGuardianStep({ guest, candidates: response.guardian_candidates || [] })
    setGuardianToken('')
    setGuardianSearch('')
  }

  function cancelGuardianStep() {
    setGuardianStep(null)
    setGuardianToken('')
    setGuardianSearch('')
  }

  useEffect(() => {
    if (!event?.id || !groupChoiceEnabled) { setTableGroups([]); return }
    api.listTableGroups(event.id).then(setTableGroups).catch(() => setTableGroups([]))
  }, [event?.id, groupChoiceEnabled])

  useEffect(() => {
    setWalkinGroupId(event?.walk_in_table_group_id || '')
  }, [event?.walk_in_table_group_id])

  useEffect(() => {
    if (!event?.id || (!event.manual_checkin_enabled && !event.checkout_enabled) || query.trim().length < 2) { setResults([]); return }
    let active = true
    const timer = window.setTimeout(() => {
      if (!navigator.onLine) {
        try { setResults(searchOfflineGuests(event.id, query)); setError('Showing the saved guest list. Offline lookup supports convention admission only.') }
        catch (error) { setResults([]); setError(error.message) }
        return
      }
      api.searchGuests(event.id, query.trim())
        .then((items) => { if (active) { setResults(items); setError('') } })
        .catch((err) => {
          if (!active) return
          if (!err.status && (!navigator.onLine || /failed to fetch|network|load failed|timed?\s*out|timeout/i.test(err.message || ''))) {
            try { setResults(searchOfflineGuests(event.id, query)); setError('Showing the saved guest list. Offline lookup supports convention admission only.') }
            catch (offlineError) { setError(offlineError.message); setResults([]) }
          } else setError(err.message)
        })
    }, 250)
    return () => { active = false; window.clearTimeout(timer) }
  }, [event?.id, event?.manual_checkin_enabled, event?.checkout_enabled, query])

  async function confirmGroup() {
    if (!groupEntry || busyId) return
    setBusyId(`${groupEntry.guest.id}:group`); setError('')
    const entry = { ...groupEntry, submitted: true, quantity: groupEntry.quantity || Number(groupQuantity) }
    setGroupEntry(entry)
    try {
      const response = await api.enterGroupPass(entry.token, { ...entry.query, request_id: entry.request_id, quantity: entry.quantity })
      emitResult({ ...response, pass_token: entry.token })
      setGroupEntry(null); groupPending.current = false
      setResults(items => items.map(item => item.id === entry.guest.id ? { ...item, admitted: item.admitted || !entry.query.zone_id } : item))
    } catch (error) {
      setError(error.message || 'Unable to confirm. Retry the same admission to avoid counting twice.')
      if (error.status && error.status < 500) setGroupEntry({ ...entry, submitted: false, quantity: null, request_id: crypto.randomUUID() })
    } finally { setBusyId('') }
  }

  async function checkin(guest, guardianPass = null, guardianGuestId = null) {
    if (busyId || groupPending.current) return
    setBusyId(`${guest.id}:checkin`); setError('')
    try {
      if (!navigator.onLine) throw new TypeError('Network offline')
      if ((zoneOperation && direction === 'in') || (!zoneOperation && operation !== 'checkout')) {
        if (zoneOperation && !zoneId) throw new Error('Select a zone before checking in.')
        const query = zoneOperation ? { zone_id: zoneId } : {}
        const info = await api.scanGroupPassInfo(guest.qr_token, query)
        if (info.enabled) {
          groupPending.current = true; setGroupQuantity(1); emitResult(null)
          setGroupEntry({ ...info, token: guest.qr_token, guest, query, request_id: crypto.randomUUID(), submitted: false })
          return
        }
      }
      const response = zoneOperation
        ? await api.scanZone(guest.qr_token, { zone_id: zoneId, direction, guardian_token: guardianPass, guardian_guest_id: guardianGuestId })
        : operation === 'checkout'
          ? await api.manualCheckout(event.id, guest.id, guardianPass, guardianGuestId)
          : await api.manualCheckin(event.id, guest.id, event.section_mode_enabled ? sectionId || null : null)
      emitResult(response.status === 'guardian_required' ? {
        ...response, denied: false, message: event.manual_checkin_enabled ? 'Check the guardian’s identity, then select them below, or scan their pass.' : 'Guardian verification required. Scan the authorized guardian’s pass next.',
      } : { ...response, guest: response.guest || guest, admission_feedback: !zoneOperation && operation !== 'checkout' })
      if (response.status === 'guardian_required') beginGuardianStep(guest, response)
      else {
        cancelGuardianStep()
        if (!zoneOperation && (response.status === 'checked_out' || response.status === 'already_checked_out' || response.status === 'admitted' || response.status === 'already_admitted')) {
          setResults((items) => items.map((item) => item.id === guest.id ? { ...item, admitted: operation !== 'checkout', checked_out: operation === 'checkout' } : item))
        }
      }
    } catch (err) {
      if (!err.status && (!navigator.onLine || /failed to fetch|network|load failed|timed?\s*out|timeout/i.test(err.message || '')) && !zoneOperation && operation === 'admission') {
        try {
          const offline = recordOfflineScan({ eventId: event.id, token: guest.qr_token, manifest: loadOfflineManifest(event.id) })
          onManifestChange(offline.manifest); onQueueChange()
          emitResult({ ...offline.result, offline: true, admission_feedback: true })
          if (offline.result.status === 'offline_queued') setResults((items) => items.map((item) => item.id === guest.id ? { ...item, admitted: true } : item))
        } catch (storageError) { setError(storageError.message || 'Could not save this check-in. Do not admit yet.') }
      } else { setError(err.message); emitResult({ status: 'invalid', guest, message: err.message, admission_feedback: !zoneOperation && operation !== 'checkout' }) }
    }
    finally { setBusyId('') }
  }

  async function checkout(guest, guardianPass = null, guardianGuestId = null) {
    if (busyId) return
    setBusyId(`${guest.id}:checkout`); setError('')
    try {
      const response = await api.manualCheckout(event.id, guest.id, guardianPass, guardianGuestId)
      emitResult(response.status === 'guardian_required' ? {
        ...response, denied: false, message: event.manual_checkin_enabled ? 'Check the guardian’s identity, then select them below, or scan their pass.' : 'Guardian verification required. Scan the authorized guardian’s pass next.',
      } : response)
      if (response.status === 'guardian_required') beginGuardianStep(guest, response)
      else {
        cancelGuardianStep()
        if (response.status === 'checked_out' || response.status === 'already_checked_out') setResults((items) => items.map((item) => item.id === guest.id ? { ...item, checked_out: true } : item))
      }
    } catch (err) { setError(err.message); emitResult({ status: 'invalid', guest, message: err.message }) }
    finally { setBusyId('') }
  }

  async function confirmGuardian(guardianGuestId = null) {
    const guardianPass = guardianGuestId ? null : extractToken(guardianToken)
    if (!guardianStep || (!guardianPass && !guardianGuestId) || busyId) return
    if (zoneOperation || operation === 'checkout') await checkin(guardianStep.guest, guardianPass, guardianGuestId)
    else await checkout(guardianStep.guest, guardianPass, guardianGuestId)
  }

  async function register(e) {
    e.preventDefault()
    setBusyId('walkin'); setError('')
    try {
      const response = await api.registerWalkIn(event.id, {
        ...form,
        email: form.email.trim() || null,
        phone: form.phone.trim() || null,
        table_group_id: event.section_mode_enabled ? (sectionId || null) : groupChoiceEnabled ? (walkinGroupId || null) : null,
      })
      emitResult({ ...response, admission_feedback: true }); setWalkin(false); setForm({ first_name: '', last_name: '', email: '', phone: '' })
    } catch (err) { setError(err.message); emitResult({ status: 'invalid', message: err.message }) }
    finally { setBusyId('') }
  }

  if (!event?.manual_checkin_enabled && !event?.walk_in_enabled && !event?.checkout_enabled) {
    return <div className="sc-empty">Manual check-in, check-out, and walk-ins are disabled for this event.</div>
  }
  return (
    <div className="sc-manual">
      {event.section_mode_enabled && sections.length > 0 && (
        <select className="sc-selector" aria-label="Active section" value={sectionId} onChange={(e) => setSectionId(e.target.value)}>
          <option value="">Select section</option>
          {sections.map((section) => <option key={section.id} value={section.id}>{section.name}</option>)}
        </select>
      )}
      {!walkin ? <>
        {separatedAccess && (
          <select className="sc-selector" aria-label="Manual operation" value={operation} disabled={!!busyId || !!groupEntry} onChange={(e) => { emitResult(null);cancelGuardianStep(); setOperation(e.target.value) }}>
            <option value="admission">Convention check-in</option>
            <option value="access">Zone access</option>
            <option value="checkout">Convention check-out</option>
          </select>
        )}
        {zoneOperation && (
          <div className="sc-search-row sc-access-row">
            <select className="sc-selector" aria-label="Manual search zone" value={zoneId} disabled={!!busyId || !!groupEntry} onChange={(e) => { emitResult(null);cancelGuardianStep(); setZoneId(e.target.value) }}>
              <option value="">Select zone</option>
              {zones.filter((zone) => zone.is_active !== false).map((zone) => <option key={zone.id} value={zone.id}>{zone.name}</option>)}
            </select>
            <select className="sc-selector" aria-label="Manual search direction" value={direction} disabled={!!busyId || !!groupEntry} onChange={(e) => { emitResult(null);cancelGuardianStep(); setDirection(e.target.value) }}>
              <option value="in">Check in to zone</option><option value="out">Check out of zone</option>
            </select>
          </div>
        )}
        {groupEntry && <GroupAdmissionConfirmation groupEntry={groupEntry} groupQuantity={groupQuantity} busy={!!busyId} onQuantityChange={setGroupQuantity} onConfirm={confirmGroup} onClose={() => { setGroupEntry(null); groupPending.current = false; setError('') }}/>}
        {guardianStep && (
          <section className="sc-guardian-handoff" aria-live="polite">
            <strong>Guardian required for {guardianStep.guest.full_name}</strong>
            <p>{event.manual_checkin_enabled ? "Check the guardian’s identity in person, then select their name to complete this handoff. You can also scan or paste their pass." : "Scan or paste the authorized guardian’s pass to complete this handoff."}</p>
            {guardianStep.candidates.length > 0 ? <><input className="sc-search-input" aria-label="Search authorized guardians" value={guardianSearch} onChange={(e) => setGuardianSearch(e.target.value)} placeholder="Search authorized guardians"/>
              <div className="sc-guardian-candidates">{guardianCandidates.map((candidate) => <GuardianCandidate key={candidate.guardian_guest_id} candidate={candidate} manualEnabled={event.manual_checkin_enabled} busy={!!busyId} action={zoneOperation ? (direction === 'out' ? 'exit zone' : 'enter zone') : 'check out'} onSelect={() => confirmGuardian(candidate.guardian_guest_id)}/>)}{guardianCandidates.length === 0 && <p className="sc-empty">No confirmed guardian matches that search.</p>}</div></> : <p className="sc-empty">No confirmed guardian is available for this junior. Ask an event administrator to review the authorization.</p>}
            <div className="sc-search-row sc-token-row"><input className="sc-search-input" aria-label="Manual guardian pass token" value={guardianToken} onChange={(e) => setGuardianToken(e.target.value)} placeholder="Guardian pass URL or QR token"/><button className="rr-btn primary" disabled={!guardianToken.trim() || !!busyId} onClick={() => confirmGuardian()}>{busyId ? 'Verifying…' : 'Verify guardian QR'}</button></div>
            <button type="button" className="rr-btn secondary" onClick={cancelGuardianStep} disabled={!!busyId || !!groupEntry}>Cancel and choose another guest</button>
          </section>
        )}
        <div className="sc-search-row">
          <input className="sc-search-input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by name or phone…"/>
          {event.walk_in_enabled && <button className="rr-btn primary" onClick={() => setWalkin(true)}><Icon name="plus" size={14}/> Walk-in</button>}
        </div>
        <div className="sc-guest-list">
          {results.map((guest) => <div key={guest.id} className="sc-guest-row">
            <div className="sc-guest-avatar">{guest.full_name?.[0] || '?'}</div>
            <div className="sc-guest-info"><strong>{guest.full_name}</strong><small>{guest.phone_masked || 'No phone'}{guest.table_name ? ` · ${guest.table_name}` : ''}</small></div>
            <div className="sc-guest-actions">
              {event.manual_checkin_enabled && (
                <button className="rr-btn primary" disabled={!!busyId || !!groupEntry || (zoneOperation && !zoneId) || (separatedAccess && operation === 'checkout' && !guest.admitted)} onClick={() => checkin(guest)}>
                  {busyId === `${guest.id}:checkin` ? 'Recording…' : zoneOperation ? `${direction==='in'?'Check in to':'Check out of'} ${zones.find(z=>z.id===zoneId)?.name||'selected zone'}` : operation === 'checkout' ? 'Check out' : guest.admitted ? 'Already checked in' : 'Check in'}
                </button>
              )}
              {!separatedAccess && event.checkout_enabled && guest.admitted && (
                <button className="rr-btn secondary" disabled={!!busyId || !!groupEntry || guest.checked_out} onClick={() => checkout(guest)}>
                  {busyId === `${guest.id}:checkout` ? 'Recording…' : guest.checked_out ? 'Checked out' : 'Check out'}
                </button>
              )}
              {guest.admitted && (
                <button className="rr-btn secondary" disabled={!!busyId || !!groupEntry} onClick={() => setUnadmitTarget(guest)}>{event.venue_access_enabled ? 'Correct event admission' : 'Undo check-in'}</button>
              )}
              {!event.manual_checkin_enabled && !guest.admitted && <span className="sc-guest-state">Not checked in</span>}
            </div>
          </div>)}
        </div>
      </> : <form className="sc-walkin-form" onSubmit={register}>
        <div className="sc-walkin-head"><button type="button" className="rr-btn secondary" onClick={() => setWalkin(false)}>← Back</button><strong>Register walk-in guest</strong></div>
        <label className="rd-field-label">First name *</label><input className="rd-field" required value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })}/>
        <label className="rd-field-label">Last name</label><input className="rd-field" value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })}/>
        <label className="rd-field-label">Email</label><input className="rd-field" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })}/>
        <label className="rd-field-label">Phone</label><input className="rd-field" type="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })}/>
        {groupChoiceEnabled && tableGroups.length > 0 && (
          <>
            <label className="rd-field-label">{seatingTerm(event)} group</label>
            <select className="rd-field" value={walkinGroupId} onChange={(e) => setWalkinGroupId(e.target.value)}>
              <option value="">— none (seat anywhere) —</option>
              {tableGroups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
            </select>
          </>
        )}
        <p className="sc-empty">Contact details are optional and saved to the guest record.</p>
        <button className="rr-btn primary" disabled={!form.first_name.trim() || busyId === 'walkin'}>{busyId === 'walkin' ? 'Registering…' : 'Register & check in'}</button>
      </form>}
      {error && <p className="sc-empty">{error}</p>}
      {unadmitTarget && (
        <UnadmitDialog
          eventId={event.id}
          guest={{ id: unadmitTarget.id, name: unadmitTarget.full_name }}
          hasSeat={!!unadmitTarget.table_name}
          onCancel={() => setUnadmitTarget(null)}
          onDone={() => {
            setResults((items) => items.map((item) => item.id === unadmitTarget.id ? { ...item, admitted: false, checked_out: false, table_name: null } : item))
            setUnadmitTarget(null)
          }}
        />
      )}
    </div>
  )
}

function DailyGuestLookup({ event, onSelect, actionLabel, busyId, emptyMessage }) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    if (!event?.id || query.trim().length < 2) { setResults([]); return }
    let active = true
    const timer = window.setTimeout(() => {
      api.searchGuests(event.id, query.trim())
        .then((items) => { if (active) { setResults(items); setError('') } })
        .catch((err) => { if (active) setError(err.message || 'Guests could not be searched') })
    }, 250)
    return () => { active = false; window.clearTimeout(timer) }
  }, [event?.id, query])

  return <div className="sc-daily-lookup">
    <label className="rd-field-label" htmlFor="daily-guest-search">Find an admitted guest</label>
    <input id="daily-guest-search" className="sc-search-input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by name or phone…" autoComplete="off"/>
    {query.trim().length > 0 && query.trim().length < 2 && <p className="sc-daily-hint">Enter at least two characters to search.</p>}
    {error && <p className="sc-empty">{error}</p>}
    {results.length > 0 && <div className="sc-guest-list">{results.map((guest) => <div key={guest.id} className="sc-guest-row">
      <div className="sc-guest-avatar">{guest.full_name?.[0] || '?'}</div>
      <div className="sc-guest-info"><strong>{guest.full_name}</strong><small>{guest.admitted ? 'Event checked in' : 'Event check-in required'}</small></div>
      <div className="sc-guest-actions">
        <button className="rr-btn primary" disabled={!guest.admitted || !!busyId} onClick={() => onSelect(guest)}>
          {busyId === guest.id ? 'Recording…' : guest.admitted ? actionLabel : 'Check in first'}
        </button>
      </div>
    </div>)}</div>}
    {!results.length && query.trim().length >= 2 && !error && <p className="sc-daily-hint">No matching guest found.</p>}
    {emptyMessage && <p className="sc-daily-hint">{emptyMessage}</p>}
  </div>
}

function DailyAttendanceMode({ event, onResult }) {
  const [tool, setTool] = useState('scan')
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [busyGuestId, setBusyGuestId] = useState('')
  const [error, setError] = useState('')
  const [sessions, setSessions] = useState([])
  const [sessionId, setSessionId] = useState('')
  const [sessionsLoading, setSessionsLoading] = useState(false)
  const [overrideGuest, setOverrideGuest] = useState(null)
  const [overrideReason, setOverrideReason] = useState('')
  const [overrideBusy, setOverrideBusy] = useState(false)

  useEffect(() => {
    if (tool !== 'session' || !event?.id) return
    setSessionsLoading(true)
    api.listExperienceWorkflows(event.id)
      .then((workflows) => {
        const published = workflows.find((workflow) => workflow.status === 'published')
        const items = (published?.steps || []).filter((step) => step.enabled && step.type === 'session_attendance')
        setSessions(items)
        setSessionId((current) => items.some((step) => step.id === current) ? current : (items[0]?.id || ''))
      })
      .catch((err) => { setError(err.message || 'Session attendance could not be loaded'); setSessions([]) })
      .finally(() => setSessionsLoading(false))
  }, [tool, event?.id])

  async function record(raw) {
    const pass = extractToken(raw)
    if (!pass || busy) return
    setBusy(true); setError(''); onResult(null)
    try {
      const response = await api.recordDailyAttendance(pass)
      onResult(response)
      if (response.status === 'daily_recorded' || response.status === 'already_recorded') setToken('')
    } catch (err) {
      const message = err.message || 'Daily attendance could not be recorded.'
      setError(message); onResult({ status: 'invalid', message })
    } finally { setBusy(false) }
  }

  async function recordGuest(guest) {
    setBusyGuestId(guest.id); setError(''); onResult(null)
    try {
      const response = await api.recordDailyAttendance(guest.qr_token)
      onResult(response)
    } catch (err) {
      const message = err.message || 'Daily attendance could not be recorded.'
      setError(message); onResult({ status: 'invalid', message, guest })
    } finally { setBusyGuestId('') }
  }

  async function recordSession(guest) {
    if (!sessionId) return
    setBusyGuestId(guest.id); setError(''); onResult(null)
    try {
      const progress = await api.updateGuestExperienceStep(event.id, guest.id, sessionId, {
        status: 'completed', metadata: { source: 'scanner', action: 'session_check_in' },
      })
      onResult({ status: 'session_checked_in', message: 'Session attendance recorded.', guest, progress })
    } catch (err) {
      const message = err.message || 'Session attendance could not be recorded.'
      if (message.includes('Not eligible for this session')) { setOverrideGuest(guest); setOverrideReason('') }
      setError(message); onResult({ status: 'invalid', message, guest })
    } finally { setBusyGuestId('') }
  }

  async function overrideSessionEntry() {
    if (!overrideGuest || !sessionId || overrideReason.trim().length < 3 || overrideBusy) return
    setOverrideBusy(true); setError('')
    try {
      const progress = await api.overrideSessionEntry(event.id, overrideGuest.id, sessionId, overrideReason.trim())
      onResult({ status: 'session_overridden', message: 'Supervisor override recorded for this session.', guest: overrideGuest, progress })
      setOverrideGuest(null); setOverrideReason('')
    } catch (err) {
      const message = err.message || 'The session override could not be recorded.'
      setError(message); onResult({ status: 'invalid', message, guest: overrideGuest })
    } finally { setOverrideBusy(false) }
  }

  if (!event?.daily_checkin_enabled) return <div className="sc-empty">Daily attendance is disabled for this event.</div>
  return <div className="sc-daily-attendance">
    <p className="sc-daily-intro">Use one station for daily presence and scheduled sessions. Both require the guest to complete normal event check-in first.</p>
    <div className="sc-daily-tools" role="tablist" aria-label="Attendance tools">
      <button type="button" className={tool === 'scan' ? 'active' : ''} aria-selected={tool === 'scan'} onClick={() => setTool('scan')}>Scan QR</button>
      <button type="button" className={tool === 'manual' ? 'active' : ''} aria-selected={tool === 'manual'} onClick={() => setTool('manual')}>Manual lookup</button>
      <button type="button" className={tool === 'session' ? 'active' : ''} aria-selected={tool === 'session'} onClick={() => setTool('session')}>Session attendance</button>
    </div>
    {tool === 'scan' && <>
      <div className="sc-daily-camera">
        <strong>Scan a guest’s Festio Pass</strong>
        <span>Use the camera for the fastest daily attendance mark.</span>
        <QrCameraScanner onScan={record} disabled={busy}/>
      </div>
      <form className="sc-search-row sc-token-row" onSubmit={(e) => { e.preventDefault(); record(token) }}>
        <input className="sc-search-input" aria-label="Daily attendance pass token" value={token} onChange={(e) => setToken(e.target.value)} placeholder="Or paste a guest pass URL or QR token"/>
        <button className="rr-btn primary" disabled={!token.trim() || busy}>{busy ? 'Recording…' : 'Record daily attendance'}</button>
      </form>
    </>}
    {tool === 'manual' && <DailyGuestLookup event={event} onSelect={recordGuest} busyId={busyGuestId} actionLabel="Record daily attendance"/>}
    {tool === 'session' && <div className="sc-daily-session">
      <label className="rd-field-label" htmlFor="daily-session">Session</label>
      <select id="daily-session" className="sc-selector" value={sessionId} onChange={(e) => setSessionId(e.target.value)} disabled={sessionsLoading || !sessions.length}>
        {!sessions.length && <option value="">{sessionsLoading ? 'Loading sessions…' : 'No published sessions available'}</option>}
        {sessions.map((step) => { const groups = step.conditions?.age_groups_include; const label = Array.isArray(groups) ? groups.join(', ') : groups; return <option key={step.id} value={step.id}>{step.title}{label ? ` — ${label}` : ''}</option> })}
      </select>
      {sessions.length > 0 && <DailyGuestLookup event={event} onSelect={recordSession} busyId={busyGuestId} actionLabel="Check in to session" emptyMessage="Session age group, time, capacity, and event check-in are validated before attendance is recorded."/>}
      {overrideGuest && <section className="sc-session-override"><strong>Supervisor override required</strong><p>{overrideGuest.name || 'This guest'} is outside this session’s age eligibility. The override records who authorized entry and why. It does not bypass admission, session timing, or capacity.</p><label className="rd-field-label" htmlFor="session-override-reason">Override reason</label><textarea id="session-override-reason" className="sc-search-input" rows={2} value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)} placeholder="Required: explain why entry is being authorized"/><div className="sc-session-override-actions"><button type="button" className="rr-btn primary" disabled={overrideReason.trim().length < 3 || overrideBusy} onClick={overrideSessionEntry}>{overrideBusy ? 'Recording…' : 'Override and record entry'}</button><button type="button" className="rr-btn secondary" disabled={overrideBusy} onClick={() => { setOverrideGuest(null); setOverrideReason('') }}>Cancel</button></div></section>}
      {!sessionsLoading && !sessions.length && <p className="sc-empty">Publish an Experience workflow with a Session attendance step to use this station.</p>}
    </div>}
    {error && <p className="sc-empty">{error}</p>}
  </div>
}

function EventQRMode({ event }) {
  if (!event?.event_code) return <div className="sc-empty">Enable self check-in to generate an event QR code.</div>
  return <div className="sc-eventqr"><div className="sc-qr-placeholder">
    <img className="sc-qr-box" src={api.selfCheckinQrUrl(event.event_code)} alt="Event self check-in QR code"/>
    <p>{api.selfCheckinUrl(event.event_code, event)}</p>
  </div></div>
}

function ScannerCommandMockup({ event, online }) {
  const expected = Number(event?.guest_count || 0)
  const checkedIn = Number(event?.admitted_count || 0)
  const remaining = Math.max(expected - checkedIn, 0)
  const progress = expected ? Math.round((checkedIn / expected) * 100) : 0
  return (
    <div className="sc-command">
      <div className="sc-mockup-note">
        <span>Design preview</span>
        <p>This command-center concept is isolated from live scanning. Camera and action controls are intentionally disabled.</p>
        <a href="/scanner-redesign">Return to working scanner</a>
      </div>

      <section className="sc-command-hero">
        <div>
          <span className="sc-command-kicker">Live check-in command center</span>
          <h1>{event?.name || 'Selected event'}</h1>
          <p>One focused workspace for arrivals, access decisions, seating guidance, and operator handoff.</p>
        </div>
        <div className="sc-command-health">
          <span className={online ? 'online' : 'offline'}><i />{online ? 'Online' : 'Offline'}</span>
          <span><Icon name="users" size={13}/> Main entrance</span>
          <span><Icon name="clock" size={13}/> Synced just now</span>
        </div>
      </section>

      <div className="sc-command-metrics">
        <article><span>Expected</span><strong>{expected || '—'}</strong><small>Confirmed guest list</small></article>
        <article className="success"><span>Checked in</span><strong>{checkedIn || '—'}</strong><small>{progress}% of expected</small></article>
        <article><span>Remaining</span><strong>{expected ? remaining : '—'}</strong><small>Not yet arrived</small></article>
        <article className="accent"><span>Arrival pace</span><strong>18<small>/hr</small></strong><small>Last 30 minutes</small></article>
      </div>

      <div className="sc-command-tabs">
        <button className="active"><Icon name="ticket" size={14}/> Scan</button>
        <button><Icon name="search" size={14}/> Manual check-in</button>
        <button><Icon name="external" size={14}/> Check-out</button>
        <button><Icon name="ticket" size={14}/> Event QR</button>
      </div>

      <div className="sc-command-workspace">
        <section className="sc-command-panel sc-command-capture">
          <div className="sc-command-panel-head">
            <div><span>Camera station</span><strong>Ready to scan</strong></div>
            <button disabled><Icon name="settings" size={13}/> Station settings</button>
          </div>
          <div className="sc-command-camera">
            <div className="sc-command-reticle"><i/><i/><i/><i/></div>
            <Icon name="ticket" size={44}/>
            <strong>Place the guest QR inside the frame</strong>
            <span>Fast continuous scanning · duplicates are protected</span>
            <button disabled>Start camera</button>
          </div>
          <div className="sc-command-token">
            <Icon name="search" size={14}/>
            <input disabled placeholder="Paste pass URL or QR token" />
            <button disabled>Record scan</button>
          </div>
          <div className="sc-command-station">
            <label>Active lane<select disabled><option>Main entrance</option></select></label>
            <label>Operator<select disabled><option>DevOps Clinics</option></select></label>
            <button disabled><Icon name="settings" size={13}/> Flash</button>
          </div>
        </section>

        <aside className="sc-command-panel sc-command-arrival">
          <div className="sc-command-panel-head"><div><span>Latest arrival</span><strong>Guest guidance</strong></div><span className="sc-command-ready">Ready</span></div>
          <div className="sc-command-guest">
            <span className="sc-command-avatar">AY</span>
            <div><strong>Aminah Yusuf</strong><small>Confirmed guest · pass verified</small></div>
            <span className="sc-command-pass"><Icon name="check" size={14}/> Admitted</span>
          </div>
          <div className="sc-command-guidance">
            <div><Icon name="chair" size={16}/><span>Table assignment<strong>Esteemed Parents · Table 12</strong></span></div>
            <div><Icon name="users" size={16}/><span>Guest party<strong>2 guests · both arrived</strong></span></div>
            <div><Icon name="card" size={16}/><span>Meal note<strong>Standard menu</strong></span></div>
          </div>
          <div className="sc-command-next">
            <span>Next required action</span>
            <strong>Direct guest to Table 12</strong>
            <button disabled>Confirm handoff</button>
          </div>
        </aside>
      </div>

      <div className="sc-command-lower">
        <section className="sc-command-panel">
          <div className="sc-command-panel-head"><div><span>Live arrivals</span><strong>Recent activity</strong></div><button disabled>View attendance</button></div>
          {[
            ['Aminah Yusuf', 'Just now', 'Esteemed Parents · 12', 'Checked in'],
            ['Ibrahim AbdulWaheed', '2 min ago', 'Graduands Guests · 8', 'Checked in'],
            ['Maryam Fashola', '5 min ago', 'Esteemed Parents · 11', 'Checked in'],
          ].map((row) => <div className="sc-command-activity" key={row[0]}><span>{row[0][0]}</span><div><strong>{row[0]}</strong><small>{row[2]}</small></div><time>{row[1]}</time><b>{row[3]}</b></div>)}
        </section>
        <section className="sc-command-panel">
          <div className="sc-command-panel-head"><div><span>Station health</span><strong>Operations</strong></div></div>
          <div className="sc-command-ops">
            <div><span>Camera permission</span><strong className="ok">Ready</strong></div>
            <div><span>Offline manifest</span><strong>236 passes</strong></div>
            <div><span>Pending sync</span><strong className="ok">0 actions</strong></div>
            <div><span>Duplicate protection</span><strong className="ok">On</strong></div>
          </div>
        </section>
      </div>
    </div>
  )
}

export function CommandResultPanel({ result, onStepComplete, stepBusy }) {
  const tone = resultTone(result)
  const guest = result?.guest || {}
  const name = result?.guest_name || [guest.first_name, guest.last_name].filter(Boolean).join(' ')
  const initials = name ? name.split(/\s+/).slice(0, 2).map((part) => part[0]).join('').toUpperCase() : '?'
  const status = scannerResultHeadline(result)
  const nextSteps = result?.experience_next_steps || []
  const requiredSteps = nextSteps.filter(({ step }) => step.required)
  const optionalSteps = nextSteps.filter(({ step }) => !step.required)

  return (
    <aside className="sc-command-panel sc-command-arrival" data-testid={result ? 'scan-result' : undefined} role={result ? 'status' : undefined}>
      <div className="sc-command-panel-head">
        <div><span>Latest scan</span><strong>Guest guidance</strong></div>
        <span className={`sc-command-ready sc-command-ready-${tone || 'idle'}`}>{result ? (tone === 'green' ? 'Confirmed' : tone === 'red' ? 'Denied' : tone === 'blue' ? 'Offline' : 'Review') : 'Waiting'}</span>
      </div>
      {!result ? (
        <div className="sc-command-result-empty">
          <Icon name="ticket" size={30}/>
          <strong>Ready for the next guest</strong>
          <p>Scan a pass or use manual check-in. The admission decision and guest directions will appear here.</p>
        </div>
      ) : (
        <>
          <div className={`sc-command-guest sc-command-guest-${tone}`}>
            <span className="sc-command-avatar">{initials}</span>
            <div>
              <span className={`sc-command-status-headline sc-command-status-${tone}`}><Icon name={tone === 'green' ? 'check' : tone === 'red' ? 'shield' : 'info'} size={24}/>{status}</span>
              <strong>{name || 'Guest identity not confirmed'}</strong>
              <small>{result.message || (tone === 'red' ? 'Do not admit. Review the reason below or contact the event supervisor.' : tone === 'green' ? 'Attendance recorded successfully.' : 'Review the scan details before continuing.')}</small>
              {result.admission_limit != null && <small className="sc-command-group-count">Group admissions: {result.used ?? 0} / {result.admission_limit} admitted{result.remaining != null ? ` · ${result.remaining} remaining` : ''}</small>}
            </div>
          </div>
          <div className="sc-command-guidance">
            {(result.table_name || result.seat_number) && (
              <div className="sc-command-guidance-seat">
                <i aria-hidden="true"><Icon name="chair" size={18}/></i>
                <span>Seating assignment<strong>{result.table_name ? `Table ${result.table_name}` : 'Table not assigned'}{result.seat_number ? ` · Seat ${result.seat_number}` : ''}</strong></span>
              </div>
            )}
            {result.zone_name && <div><Icon name="external" size={16}/><span>Access decision<strong>{result.direction === 'out' ? 'Exit' : 'Entry'} · {result.zone_name}</strong></span></div>}
            {result.deny_reason && <div><Icon name="shield" size={16}/><span>Reason<strong>{result.deny_reason}</strong></span></div>}
            {result.guardian_name && <div><Icon name="users" size={16}/><span>Guardian verification<strong>{result.guardian_name} · {result.guardian_verification_method?.startsWith('guardian_manual') ? 'Verified by staff' : 'QR verified'}</strong></span></div>}
          </div>
          {requiredSteps.length > 0 && (
            <div className="sc-command-next">
              <span>Next required action</span>
              {requiredSteps.map(({ step, progress }) => {
                const completable = !['check_in', 'seating_assignment', 'meal_selection', 'consent'].includes(step.type)
                const link = step.config?.external_url
                const guestReported = !!progress?.metadata?.guest_reported_done
                return (
                  <div className="sc-command-next-step" key={step.id}>
                    <strong>{step.title} · Required{step.blocks_checkin ? ' · Blocks check-in' : ''}</strong>
                    {guestReported && <span className="sc-receipt-chip"><Icon name="check" size={12}/> Consent submitted</span>}
                    {link && <a href={link} target="_blank" rel="noopener noreferrer">Open link ↗</a>}
                    {completable && <button disabled={stepBusy} onClick={() => onStepComplete(step)}>{stepBusy ? 'Saving…' : step.type === 'session_attendance' ? 'Check in' : step.blocks_checkin ? (guestReported ? 'Check them in' : 'Confirm completed & check in') : 'Complete'}</button>}
                  </div>
                )
              })}
            </div>
          )}
          {optionalSteps.length > 0 && (
            <div className="sc-command-next sc-command-next-optional">
              <span>Program sessions (optional)</span>
              {optionalSteps.map(({ step }) => {
                const completable = !['check_in', 'seating_assignment', 'meal_selection', 'consent'].includes(step.type)
                return (
                  <div className="sc-command-next-step" key={step.id}>
                    <strong>{step.title}</strong>
                    {completable && <button disabled={stepBusy} onClick={() => onStepComplete(step)}>{stepBusy ? 'Saving…' : step.type === 'session_attendance' ? 'Check in' : 'Complete'}</button>}
                  </div>
                )
              })}
            </div>
          )}
          {result.step_error && <p className="sc-command-result-error">{result.step_error}</p>}
        </>
      )}
    </aside>
  )
}

function LiveScannerCommandCenter({
  event, attendance, online, mode, setMode, result, zones, gates, sections, offlineManifest,
  queuedAdmissions, queuedActions, recentResults, stepBusy, onManifestChange,
  onQueueChange, onRefreshManifest, onResult, onStepComplete,
}) {
  const expected = Number(attendance?.expected || 0)
  const checkedIn = Number(attendance?.checked_in || 0)
  const remaining = Math.max(expected - checkedIn, 0)
  const progress = expected ? Math.round((checkedIn / expected) * 100) : 0
  const pendingSync = queuedAdmissions + queuedActions
  const manifestCount = Number(offlineManifest?.guests?.length || 0)
  const modeMeta = {
    camera: ['Convention entrance', 'Ready to check in'],
    access: ['Zone station', 'Ready for zone movement'],
    checkout: ['Exit station', 'Ready to check out'],
    daily: ['Daily attendance', 'Ready to record today'],
    manual: ['Guest lookup', 'Manual check-in'],
    eventqr: ['Self check-in', 'Event QR'],
  }[mode]

  return (
    <div className="sc-command sc-command-live">
      <section className="sc-command-hero">
        <div>
          <span className="sc-command-kicker">Live check-in command center</span>
          <h1>{event?.name || 'Selected event'}</h1>
          <p>One focused workspace for arrivals, access decisions, seating guidance, and operator handoff.</p>
        </div>
        <div className="sc-command-health">
          <span className={online ? 'online' : 'offline'}><i />{online ? 'Online' : 'Offline'}</span>
          <span><Icon name="users" size={13}/> Scanner station</span>
          <span><Icon name="clock" size={13}/>{pendingSync ? `${pendingSync} pending sync` : 'Fully synced'}</span>
        </div>
      </section>

      {event?.status !== 'active' && <div className="sc-command-alert">Scanning is available only while this event is active.</div>}

      <div className="sc-command-metrics">
        <article><span>Expected</span><strong>{expected || '—'}</strong><small>Confirmed guest list</small></article>
        <article className="success"><span>Checked in</span><strong>{checkedIn || '—'}</strong><small>{progress}% of expected</small></article>
        <article><span>Remaining</span><strong>{expected ? remaining : '—'}</strong><small>Not yet arrived</small></article>
        <article className="accent"><span>Pending sync</span><strong>{pendingSync}</strong><small>{online ? 'Queued station actions' : 'Will sync when online'}</small></article>
      </div>

      <div className="sc-command-tabs" aria-label="Scanner modes">
        {MODES.filter((item) => (item.id !== 'access' || (event?.venue_access_enabled && event?.separate_admission_access_enabled)) && (item.id !== 'daily' || event?.daily_checkin_enabled)).map((item) => (
          <button key={item.id} type="button" aria-pressed={mode === item.id} aria-label={item.label} className={mode === item.id ? 'active' : ''} onClick={() => { setMode(item.id); onResult(null) }}>
            <Icon name={item.id === 'manual' ? 'search' : item.id === 'checkout' ? 'external' : 'ticket'} size={14}/>
            {item.label}
          </button>
        ))}
      </div>

      <div className="sc-command-workspace">
        <section className={`sc-command-panel sc-command-capture sc-command-mode-${mode}`}>
          <div className="sc-command-panel-head">
            <div><span>{modeMeta[0]}</span><strong>{modeMeta[1]}</strong></div>
            <a href="/checkin-redesign"><Icon name="settings" size={13}/> Station settings</a>
          </div>
          <div className="sc-command-mode-body">
            {(mode === 'camera' || mode === 'access' || mode === 'checkout') && <TokenScanner event={event} zones={zones} gates={gates} sections={sections} mode={mode} offlineManifest={offlineManifest} onManifestChange={onManifestChange} onQueueChange={onQueueChange} onRefreshManifest={onRefreshManifest} onResult={onResult}/>}
            {mode === 'daily' && <DailyAttendanceMode event={event} onResult={onResult}/>}
            {mode === 'manual' && <ManualMode event={event} sections={sections} zones={zones} onResult={onResult} onManifestChange={onManifestChange} onQueueChange={onQueueChange}/>}
            {mode === 'eventqr' && <EventQRMode event={event}/>}
          </div>
        </section>

        <CommandResultPanel result={result} onStepComplete={onStepComplete} stepBusy={stepBusy}/>
      </div>

      <div className="sc-command-lower">
        <section className="sc-command-panel">
          <div className="sc-command-panel-head"><div><span>This station session</span><strong>Recent activity</strong></div><a href="/event-results-redesign?tab=attendance">View attendance</a></div>
          {recentResults.length ? recentResults.map((item) => {
            const itemGuest = item.guest || {}
            const itemName = item.guest_name || [itemGuest.first_name, itemGuest.last_name].filter(Boolean).join(' ') || 'Guest'
            const nameParts = itemName.split(/\s+/).filter(Boolean)
            const activityName = nameParts.length > 1 ? `${nameParts[0]} ${nameParts.at(-1)[0]}.` : itemName
            return <div className="sc-command-activity" key={item.sessionKey} aria-label={`${itemName}, ${String(item.status || 'processed').replaceAll('_', ' ')}`}><span>{itemName[0]}</span><div><strong>{activityName}</strong><small>{item.table_name || item.zone_name || item.message || 'Admission processed'}</small></div><time>{item.recordedAt}</time><b>{String(item.status || 'processed').replaceAll('_', ' ')}</b></div>
          }) : <div className="sc-command-activity-empty">Completed scans from this station will appear here.</div>}
        </section>
        <section className="sc-command-panel">
          <div className="sc-command-panel-head"><div><span>Station health</span><strong>Operations</strong></div></div>
          <div className="sc-command-ops">
            <div><span>Network</span><strong className={online ? 'ok' : ''}>{online ? 'Online' : 'Offline queue active'}</strong></div>
            <div><span>Offline manifest</span><strong>{manifestCount ? `${manifestCount} passes` : 'Not cached'}</strong></div>
            <div><span>Pending sync</span><strong className={pendingSync ? '' : 'ok'}>{pendingSync} actions</strong></div>
            <div><span>Offline duplicate checks</span><strong>This device only</strong></div>
          </div>
        </section>
      </div>
      <OfflineScannerPanel eventId={event.id} manifest={offlineManifest} online={online} onPrepare={onRefreshManifest} onSynced={onRefreshManifest}/>
    </div>
  )
}

export default function ScannerRedesignPage() {
  const [eventId] = useCurrentEvent()
  const { event, error: eventError, refresh: refreshEvent } = useEventDetails(eventId)
  const [mode, setMode] = useState('camera')
  const [result, setResult] = useState(null)
  const [admissionPopup, setAdmissionPopup] = useState(false)
  const resultRevision = useRef(0)
  const [zones, setZones] = useState([])
  const [gates, setGates] = useState([])
  const [sections, setSections] = useState([])
  const [loadError, setLoadError] = useState('')
  const [online, setOnline] = useState(() => navigator.onLine)
  const [offlineManifest, setOfflineManifest] = useState(() => eventId ? loadOfflineManifest(eventId) : null)
  const [queuedAdmissions, setQueuedAdmissions] = useState(() => offlineAdmissionCount(eventId))
  const [queuedActions, setQueuedActions] = useState(() => experienceQueueCount(eventId))
  const [stepBusy, setStepBusy] = useState(false)
  const [recentResults, setRecentResults] = useState([])
  const [attendance, setAttendance] = useState(null)

  useEffect(() => {
    resultRevision.current += 1
    setResult(null); setAdmissionPopup(false)
  }, [eventId])

  useEffect(() => {
    if (!event?.id) return
    if (event.venue_access_enabled) Promise.all([api.listZones(event.id), api.listGates(event.id)]).then(([nextZones, nextGates]) => { setZones(nextZones); setGates(nextGates) }).catch((err) => setLoadError(err.message))
    if (event.section_mode_enabled) api.myEventSections(event.id).then((data) => setSections(data.sections || [])).catch(() => setSections([]))
  }, [event?.id, event?.venue_access_enabled, event?.section_mode_enabled])

  // Expected/checked-in/on-site counts for the header tiles — same composite
  // endpoint the Results command-center uses. Refreshed on a timer (not just
  // after a local scan) since other stations' scans move these numbers too.
  useEffect(() => {
    if (!event?.id) return
    let cancelled = false
    function load() {
      api.resultsCommandCenter(event.id).then((data) => { if (!cancelled) setAttendance(data.attendance || null) }).catch(() => {})
    }
    load()
    const timer = window.setInterval(load, 30000)
    return () => { cancelled = true; window.clearInterval(timer) }
  }, [event?.id, result])

  async function refreshOfflineManifest() {
    if (!eventId || !navigator.onLine) return
    try {
      const manifest = await api.offlineManifest(eventId)
      const saved = saveOfflineManifest(eventId, manifest)
      setOfflineManifest(saved)
      return { manifest: saved }
    } catch (error) {
      setOfflineManifest(loadOfflineManifest(eventId))
      return { error: error.message || 'Could not download the guest list.' }
    }
  }

  useEffect(() => {
    if (!eventId) { setOfflineManifest(null); return }
    setOfflineManifest(loadOfflineManifest(eventId))
    if (event?.status === 'active') refreshOfflineManifest()
  }, [eventId, event?.status])

  useEffect(() => {
    async function drainQueues() {
      setOnline(navigator.onLine)
      if (!eventId || !navigator.onLine) return
      const [steps, admissions] = await Promise.all([drainExperienceQueue(api, eventId), drainOfflineAdmissions(api, eventId)])
      setQueuedActions(steps.remaining)
      setQueuedAdmissions(admissions.remaining)
      if (admissions.sent) await refreshOfflineManifest()
    }
    function markOffline() { setOnline(false) }
    function updateCounts() {
      setQueuedActions(experienceQueueCount(eventId))
      setQueuedAdmissions(offlineAdmissionCount(eventId))
    }
    const safeDrain = () => drainQueues().catch(() => { /* Saved records remain available for staff retry. */ })
    window.addEventListener('online', safeDrain)
    window.addEventListener('offline', markOffline)
    window.addEventListener('experience-queue-change', updateCounts)
    window.addEventListener('offline-admission-change', updateCounts)
    updateCounts()
    const retryTimer = window.setInterval(safeDrain, 15000)
    const refreshTimer = window.setInterval(refreshOfflineManifest, 5 * 60 * 1000)
    safeDrain()
    return () => {
      window.removeEventListener('online', safeDrain)
      window.removeEventListener('offline', markOffline)
      window.removeEventListener('experience-queue-change', updateCounts)
      window.removeEventListener('offline-admission-change', updateCounts)
      window.clearInterval(retryTimer)
      window.clearInterval(refreshTimer)
    }
  }, [eventId])

  async function handleResult(nextResult) {
    const revision = ++resultRevision.current
    setResult(nextResult)
    setAdmissionPopup(!!nextResult?.admission_feedback)
    if (!nextResult) return
    rememberResult(nextResult)
    if (nextResult.offline || nextResult.status === 'offline_queued') return
    if (nextResult.guest?.id && !nextResult.denied && nextResult.status !== 'invalid') void refreshEvent()
    const resultEventId = nextResult.guest?.event_id || eventId
    if (resultEventId && nextResult.guest?.id && !nextResult.experience_next_steps) {
      const nextSteps = await api.getExperienceNextSteps(resultEventId, nextResult.guest.id).catch(() => [])
      if (revision === resultRevision.current) {
        setResult((current) => current ? { ...current, experience_next_steps: nextSteps } : current)
      }
    }
  }

  function rememberResult(nextResult) {
    const guest = nextResult?.guest || {}
    const name = nextResult?.guest_name || [guest.first_name, guest.last_name].filter(Boolean).join(' ')
    if (!name) return
    const recordedAt = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(new Date())
    setRecentResults((items) => [{ ...nextResult, recordedAt, sessionKey: `${Date.now()}-${Math.random()}` }, ...items].slice(0, 5))
  }

  async function completeExperienceStep(step) {
    const resultEventId = result?.guest?.event_id || eventId
    if (!resultEventId || !result?.guest?.id || !step?.id || stepBusy) return
    const boundZone=Object.entries(event?.setup_preferences?.session_attendance_steps||{}).find(([,id])=>id===step.id)?.[0]
    if(boundZone){
      if(!navigator.onLine){setResult(current=>({...current,step_error:'Reconnect to check current session access and seating.'}));return}
      if(result.scanner_context?.zone_id!==boundZone){setResult(current=>({...current,step_error:'Select the matching session zone before checking in.'}));return}
      setStepBusy(true)
      try{const response=await api.scanZone(result.pass_token||result.guest.qr_token,{zone_id:boundZone,direction:'in'});await handleResult({...response,guest:result.guest,pass_token:result.pass_token,scanner_context:result.scanner_context})}
      catch(error){setResult(current=>({...current,step_error:error.message}))}finally{setStepBusy(false)}
      return
    }
    const wasBlockingCheckin = result.status === 'pending_required_step'
    const payload = {
      status: 'completed',
      metadata: { source: 'scanner', ...(step.type === 'session_attendance' ? { action: 'session_check_in' } : {}) },
    }
    setStepBusy(true)
    try {
      await api.updateGuestExperienceStep(resultEventId, result.guest.id, step.id, payload)
      const nextSteps = await api.getExperienceNextSteps(resultEventId, result.guest.id)
      const stillBlocked = nextSteps.some((item) => item.step.required && item.step.blocks_checkin)
      if (wasBlockingCheckin && !stillBlocked && result.guest.qr_token) {
        // Confirming the required step (e.g. "guest signed the waiver") also
        // admits them in the same action — no second scan needed.
        const admitted = await api.scan(result.guest.qr_token)
        await handleResult({ ...admitted, admission_feedback: result.admission_feedback })
        return
      }
      setResult((current) => current ? { ...current, experience_next_steps: nextSteps, step_error: '' } : current)
    } catch (error) {
      if (!navigator.onLine || /failed to fetch|network|load failed|timed?\s*out|timeout/i.test(error.message || '')) {
        enqueueExperienceStep({
          eventId: resultEventId,
          guestId: result.guest.id,
          stepId: step.id,
          payload,
        })
        setQueuedActions(experienceQueueCount())
        setResult((current) => current ? {
          ...current,
          message: `${current.message || 'Scan recorded.'} Experience step queued for sync.`,
          experience_next_steps: (current.experience_next_steps || []).filter((item) => item.step.id !== step.id),
        } : current)
      } else {
        setResult((current) => current ? { ...current, step_error: error.message || 'Experience step could not be completed' } : current)
      }
    } finally {
      setStepBusy(false)
    }
  }

  const presentedResult=scannerPresentedResult(result,event)
  const commandMockup = new URLSearchParams(window.location.search).get('mockup') === 'command'
  if (commandMockup) {
    return <RedesignShell topActive="checkin" eventScoped><ScannerCommandMockup event={event} online={online}/></RedesignShell>
  }
  return (
    <RedesignShell topActive="checkin" eventScoped>
      <div className="sc-page">
        {admissionPopup && result && <AdmissionResultPopup result={presentedResult} onDismiss={() => setAdmissionPopup(false)} onStepComplete={completeExperienceStep} stepBusy={stepBusy}/>}
        {!eventId ? <div className="sc-empty">Select an event before scanning.</div> : (loadError || eventError) ? <div className="sc-empty">{loadError || eventError}</div> : !event ? <div className="sc-empty">Loading scanner configuration…</div> : (
          <><ScannerActionSettings key={event.id} event={event} onSaved={refreshEvent}/><LiveScannerCommandCenter
            event={event}
            attendance={attendance}
            online={online}
            mode={mode}
            setMode={setMode}
            result={presentedResult}
            zones={zones}
            gates={gates}
            sections={sections}
            offlineManifest={offlineManifest}
            queuedAdmissions={queuedAdmissions}
            queuedActions={queuedActions}
            recentResults={recentResults}
            stepBusy={stepBusy}
            onManifestChange={setOfflineManifest}
            onQueueChange={() => setQueuedAdmissions(offlineAdmissionCount(eventId))}
            onRefreshManifest={refreshOfflineManifest}
            onResult={handleResult}
            onStepComplete={completeExperienceStep}
          /></>
        )}
      </div>
    </RedesignShell>
  )
}
