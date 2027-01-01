import { useCallback, useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '../api'
import { SharedLiveWorkspacePage } from '../components/live/LiveSimpleWorkspace'
import WorkflowDisplayTargets from '../components/live/WorkflowDisplayTargets'
import usePresenterClock, { timerRemaining } from '../components/live/usePresenterClock'
import '../components/live/ExperienceWorkflowsPanel.css'

const BROADCAST_SCENES = [
  ['welcome', 'Welcome'], ['join', 'Join / QR'], ['agenda', 'Agenda'], ['question', 'Question'],
  ['responding', 'Voting'], ['results', 'Current result'], ['all_results', 'All results'], ['correct_answer', 'Answer'], ['leaderboard', 'Leaderboard'],
  ['team_battle', 'Teams'], ['rating', 'Rating'], ['feedback', 'Feedback'], ['word_cloud', 'Word cloud'],
  ['q_and_a', 'Q&A'], ['room_pulse', 'Room pulse'], ['ai_insight', 'AI insight'], ['idea_galaxy', 'Idea galaxy'],
  ['announcement', 'Announcement'], ['break', 'Break'], ['countdown', 'Countdown'], ['celebration', 'Celebrate'],
  ['custom_message', 'Custom'],
]
const BROADCAST_THEMES = [
  ['youth', '#d8f65c'], ['aurora', '#65f5c6'], ['citrus', '#ffd84d'], ['ocean', '#37d8ff'], ['festio', '#ffad72'], ['mono', '#fff'],
]

const SHOW_PHASE_LABELS = {
  lobby: 'Lobby · audience joining', intro: 'Activity introduction', question_preview: 'Question preview',
  answering: 'Voting open', locked: 'Answers locked', reveal: 'Answer reveal', results: 'Results',
  leaderboard: 'Leaderboard', complete: 'Show complete',
}
const SHOW_AUTOMATION_DEFAULTS = { lobby: 10, intro: 8, question_preview: 5, answering: 30, locked: 3, reveal: 6, results: 10, leaderboard: 8 }

function CountdownStatus({ deadlineAt, prefix, suffix = '' }) {
  const calculate = () => Math.max(0, Math.ceil((new Date(deadlineAt).getTime() - Date.now()) / 1000))
  const [remaining, setRemaining] = useState(calculate)
  useEffect(() => {
    const timer = setInterval(() => setRemaining(calculate()), 500)
    return () => clearInterval(timer)
  }, [deadlineAt]) // eslint-disable-line react-hooks/exhaustive-deps
  return <span>{prefix}{remaining}s{suffix}</span>
}

function guidedActionLabel(activity) {
  if (activity?.config?.show_mode !== 'guided') return 'Start guided show'
  const phase = activity.config?.show_phase || 'lobby'
  const currentId = activity.config?.current_question_id
  const questions = (activity.questions || []).filter((question) => question.status === 'active')
  const currentIndex = questions.findIndex((question) => question.id === currentId)
  const hasNext = currentIndex < questions.length - 1
  const current = questions[currentIndex]
  if (phase === 'lobby') return 'Show activity intro →'
  if (phase === 'intro' && activity.type === 'q_and_a') return 'Open Q&A →'
  if (phase === 'answering' && activity.type === 'q_and_a') return 'Show questions →'
  if (phase === 'intro') return ['survey', 'feedback', 'q_and_a'].includes(activity.type) ? 'Open participation →' : 'Preview first question →'
  if (phase === 'question_preview') return 'Open voting →'
  if (phase === 'answering') return 'Lock responses →'
  if (phase === 'locked') return current?.options?.some((option) => option.is_correct) ? 'Reveal answer →' : 'Reveal results →'
  if (phase === 'reveal') return 'Show full results →'
  if (phase === 'results' && activity.type === 'quiz' && activity.config?.leaderboard_enabled) return 'Show leaderboard →'
  if (phase === 'results' || phase === 'leaderboard') return hasNext ? 'Preview next question →' : 'Finish show →'
  return 'Restart guided show'
}

// A lightweight console for a Presenter or Moderator share-link (Settings →
// Share Links in the admin page) — no Festio login. New links carry only a
// short opaque code; the browser exchanges it for the capability-scoped JWT
// without putting that JWT in the address bar. Legacy ?token= links still work.
export default function LiveControlPage() {
  return new URLSearchParams(window.location.search).get('workspace') === '1'
    ? <SharedLiveWorkspacePage /> : <LegacyLiveControlPage />
}

function LegacyLiveControlPage() {
  const { shareCode } = useParams()
  const params = new URLSearchParams(window.location.search)
  const [token, setToken] = useState(params.get('token') || '')
  const [role, setRole] = useState(params.get('role') || 'presenter')
  const [activities, setActivities] = useState(null)
  const [activityId, setActivityId] = useState(params.get('activity') || null)
  const [activity, setActivity] = useState(null)
  const [results, setResults] = useState(null)
  const [qna, setQna] = useState(null)
  const [displays, setDisplays] = useState(null)
  const [displayId, setDisplayId] = useState(params.get('display') || '')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [resultQuestionIds, setResultQuestionIds] = useState([])
  const [resultPageSeconds, setResultPageSeconds] = useState(8)
  const [experienceRun, setExperienceRun] = useState(null)
  const [experienceName, setExperienceName] = useState('')
  const [workflows, setWorkflows] = useState([])
  const [workflowId, setWorkflowId] = useState(params.get('workflow') || '')
  const [catalogLoading, setCatalogLoading] = useState(false)
  const [materials, setMaterials] = useState([])
  const [presentingMaterial, setPresentingMaterial] = useState(null)
  const initialSelection = useRef(false)
  const selection = useRef({ activityId, workflowId, runId: null })
  selection.current.activityId = activityId
  selection.current.workflowId = workflowId
  selection.current.runId = experienceRun?.id
  const clock = usePresenterClock()
  const serverOffset = useRef({ snapshot: null, value: 0 })
  if (experienceRun?.server_now && serverOffset.current.snapshot !== experienceRun.server_now) {
    serverOffset.current = { snapshot: experienceRun.server_now, value: new Date(experienceRun.server_now).getTime() - Date.now() }
  }
  const experienceDisplay = displays?.find((display) => experienceRun?.display_ids?.includes(display.id))
  const refreshCatalog = useCallback(async () => {
    if (!token) return
    setCatalogLoading(true)
    const responses = await Promise.allSettled([
      api.liveControlActivities(token, role),
      ...(role === 'presenter' ? [api.liveControlDisplays(token), api.liveControlWorkflows(token)] : []),
    ])
    if (responses[0].status === 'fulfilled') setActivities(responses[0].value)
    else setError(responses[0].reason.message)
    if (responses[1]?.status === 'fulfilled') {
      setDisplays(responses[1].value)
      setDisplayId((current) => current || responses[1].value[0]?.id || '')
    }
    if (responses[2]?.status === 'fulfilled') setWorkflows(responses[2].value)
    setCatalogLoading(false)
  }, [token, role])

  function chooseActivity(id) {
    selection.current = { activityId: id, workflowId: '', runId: null }
    setActivityId(id || null); setActivity(null); setResults(null); setQna(null)
    setWorkflowId(''); setExperienceRun(null); setError('')
  }

  async function chooseWorkflow(id, requestedRunId = '') {
    selection.current = { activityId: null, workflowId: id, runId: null }
    setActivityId(null); setActivity(null); setExperienceRun(null); setWorkflowId(id); setError('')
    if (!id && !requestedRunId) return
    setBusy(true)
    try {
      const run = requestedRunId ? await api.liveControlWorkflowRun(token, requestedRunId) : (await api.liveControlActiveWorkflowRun(token, id)).run
      if (selection.current.workflowId !== id) return
      if (run && id && run.workflow_id !== id) throw new Error('This run belongs to a different experience.')
      setExperienceRun(run || null)
      if (run) setWorkflowId(run.workflow_id)
      setExperienceName(workflows.find((item) => item.id === (run?.workflow_id || id))?.name || 'Guided Experience')
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  async function assignExperienceDisplays(ids) {
    if (!experienceRun) return
    setBusy(true); setError('')
    try {
      setExperienceRun(await api.liveControlAssignWorkflowDisplays(token, experienceRun.id, {
        display_ids: ids, expected_version: experienceRun.state_version,
        idempotency_key: crypto.randomUUID(),
      }))
      await refreshCatalog()
    } catch (e) {
      setError(e.message)
      setExperienceRun(await api.liveControlWorkflowRun(token, experienceRun.id).catch(() => experienceRun))
    } finally { setBusy(false) }
  }


  useEffect(() => {
    if (!shareCode || token) return
    api.liveResolveShareLink(shareCode)
      .then(async (resolved) => {
        setToken(resolved.token); setRole(resolved.role)
        if (resolved.role === 'presenter') setMaterials(await api.livePresenterMaterials(shareCode))
      })
      .catch((e) => setError(e.message))
  }, [shareCode, token])

  useEffect(() => {
    if (!token) {
      if (!shareCode) setError('This link is missing its access token.')
      return undefined
    }
    refreshCatalog()
    const poll = setInterval(refreshCatalog, 15000)
    return () => clearInterval(poll)
  }, [refreshCatalog, token, shareCode])

  useEffect(() => {
    if (!token || !workflows.length || initialSelection.current) return
    initialSelection.current = true
    const requestedWorkflow = params.get('workflow') || ''
    const requestedRun = params.get('run') || ''
    if (requestedWorkflow || requestedRun) chooseWorkflow(requestedWorkflow, requestedRun)
  }, [token, workflows]) // Initial contextual selection only; polling must not change the operator's choice.

  useEffect(() => {
    if (!token || !experienceRun?.id || !['ready', 'live', 'paused'].includes(experienceRun.status)) return undefined
    const refresh = () => api.liveControlWorkflowRun(token, experienceRun.id).then((run) => { if (selection.current.runId === run.id) setExperienceRun(run) }).catch(() => {})
    let poll = null
    const stopFallback = () => { if (poll) { clearInterval(poll); poll = null } }
    const startFallback = () => { if (!poll) poll = setInterval(refresh, 5000) }
    if (!experienceDisplay) { startFallback(); return stopFallback }
    const events = new EventSource(`/api/engagement/v1/live/${encodeURIComponent(experienceDisplay.display_code)}/stream?token=${encodeURIComponent(experienceDisplay.access_token)}&observer=true`)
    events.onopen = stopFallback
    events.onerror = startFallback
    ;[
      'workflow.start', 'workflow.next', 'workflow.previous', 'workflow.jump',
      'workflow.pause', 'workflow.resume', 'workflow.complete',
      'workflow.video_play', 'workflow.video_pause', 'workflow.video_restart',
      'workflow.timer_start', 'workflow.timer_pause', 'workflow.timer_resume',
      'workflow.timer_reset', 'workflow.timer_add',
      'workflow.reveal_results', 'workflow.reopen_voting', 'workflow.displays_changed', 'display.changed',
    ].forEach((name) => events.addEventListener(name, refresh))
    return () => { events.close(); stopFallback() }
  }, [token, experienceRun?.id, experienceRun?.status, experienceDisplay?.id])

  async function commandExperience(action, stepId = null, extra = {}) {
    if (!experienceRun) return
    setBusy(true); setError('')
    try {
      const next = await api.liveControlCommandWorkflowRun(token, experienceRun.id, {
        action, step_id: stepId, expected_version: experienceRun.state_version,
        idempotency_key: `${Date.now()}-${crypto.randomUUID?.() || Math.random().toString(36).slice(2)}`, ...extra,
      })
      setExperienceRun(next)
    } catch (e) {
      setError(e.message)
      try { setExperienceRun(await api.liveControlWorkflowRun(token, experienceRun.id)) } catch {}
    } finally { setBusy(false) }
  }

  const load = useCallback(async () => {
    if (!activityId || !token) return
    try {
      const a = await api.liveControlActivity(token, activityId)
      if (selection.current.activityId !== activityId) return
      setActivity(a)
      if (role === 'presenter') { const data = await api.liveControlResults(token, activityId); if (selection.current.activityId === activityId) setResults(data) }
      if (role === 'moderator') { const data = await api.liveControlQnaList(token, activityId); if (selection.current.activityId === activityId) setQna(data) }
    } catch (e) { setError(e.message) }
  }, [token, activityId, role])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (!activityId) return undefined
    const poll = setInterval(load, 5000)
    return () => clearInterval(poll)
  }, [activityId, load])

  async function setStatus(status) {
    setBusy(true)
    try { await api.liveControlSetStatus(token, activityId, status); await load() }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function advance(questionId) {
    setBusy(true)
    try { await api.liveControlAdvance(token, activityId, questionId); await load() }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function startGuidedShow() {
    setBusy(true); setError('')
    try {
      const updated = await api.liveControlStartGuidedShow(token, activityId)
      setActivity(updated)
      if (displayId) {
        const display = await api.liveControlUpdateDisplay(token, displayId, {
          assigned_activity_id: activityId,
          settings: { control_mode: 'guided', follow_activity: true },
        })
        setDisplays((current) => (current || []).map((item) => item.id === display.id ? display : item))
      }
      await load()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function advanceGuidedShow() {
    setBusy(true); setError('')
    try { setActivity(await api.liveControlAdvanceGuidedShow(token, activityId)); await load() }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function previousGuidedShow() {
    if (busy) return
    setBusy(true); setError('')
    try { setActivity(await api.liveControlPreviousGuidedShow(token, activityId)); await load() }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function toggleGuidedAutomation() {
    setBusy(true); setError('')
    try {
      const updated = await api.liveControlConfigureGuidedShowAutomation(token, activityId, {
        enabled: !activity.config?.show_automation_enabled,
        timings: { ...SHOW_AUTOMATION_DEFAULTS, ...(activity.config?.show_automation_timings || {}) },
      })
      setActivity(updated)
      await load()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function setQuestionState(questionId, state) {
    setBusy(true); setError('')
    try { await api.liveControlQuestionState(token, questionId, state); await load() }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function moderate(qnaId, status) {
    setBusy(true)
    try { await api.liveControlQnaModerate(token, qnaId, status); await load() }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function updateDisplay(patch) {
    if (!displayId) return
    setBusy(true); setError('')
    try {
      const updated = await api.liveControlUpdateDisplay(token, displayId, patch)
      setDisplays((current) => (current || []).map((display) => display.id === updated.id ? updated : display))
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  async function presentResults(mode, extra = {}) {
    if (!displayId || !activityId || !resultQuestionIds.length) return
    setBusy(true); setError('')
    try {
      const currentDisplay = displays?.find((display) => display.id === displayId)
      const settings = currentDisplay?.settings || {}
      const configuredCurrent = resultQuestionIds.includes(settings.results_question_id) ? settings.results_question_id : null
      const activityCurrent = resultQuestionIds.includes(activity.config?.current_question_id) ? activity.config.current_question_id : null
      const updated = await api.liveControlPresentResults(token, displayId, {
        activity_id: activityId, mode,
        question_id: mode === 'current' ? (extra.question_id || configuredCurrent || activityCurrent || resultQuestionIds[0]) : null,
        question_ids: resultQuestionIds,
        freeze: extra.freeze ?? !!settings.results_frozen,
        page: extra.page ?? Number(settings.results_page || 0),
        auto_rotate: extra.auto_rotate ?? settings.results_auto_rotate !== false,
        page_seconds: Number(resultPageSeconds) || 8,
      })
      setDisplays((current) => (current || []).map((display) => display.id === updated.id ? updated : display))
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function setRehearsal(enabled) {
    if (!displayId) return
    setBusy(true); setError('')
    try {
      const updated = await api.liveControlSetRehearsal(token, displayId, { activity_id: activityId, enabled, participants: 10 })
      setDisplays((current) => (current || []).map((display) => display.id === updated.id ? updated : display))
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const selectedDisplay = displays?.find((display) => display.id === displayId)
  useEffect(() => {
    if (!activity?.questions?.length) { setResultQuestionIds([]); return }
    const activeIds = activity.questions.filter((question) => question.status === 'active').map((question) => question.id)
    const configured = (selectedDisplay?.settings?.results_question_ids || []).filter((questionId) => activeIds.includes(questionId))
    setResultQuestionIds(configured.length ? configured : activeIds)
    setResultPageSeconds(selectedDisplay?.settings?.results_page_seconds || 8)
  }, [activity?.id, activity?.questions?.length, selectedDisplay?.id, selectedDisplay?.settings?.results_question_ids, selectedDisplay?.settings?.results_page_seconds])
  const currentQuestionIndex = activity?.questions?.findIndex((question) => question.id === activity.config?.current_question_id) ?? -1
  const currentQuestion = currentQuestionIndex >= 0 ? activity.questions[currentQuestionIndex] : null
  const currentResult = results?.questions?.find((question) => question.question_id === currentQuestion?.id)
  const questionDeadline = currentQuestion?.time_limit_seconds && currentQuestion.config?.opened_at
    ? new Date(new Date(currentQuestion.config.opened_at).getTime() + currentQuestion.time_limit_seconds * 1000).toISOString()
    : null
  const automationDeadline = activity?.config?.show_automation_enabled ? activity.config?.show_phase_deadline_at : null
  const resultPageCount = Math.max(1, Math.ceil(resultQuestionIds.length / 6))
  const resultPage = Math.min(resultPageCount - 1, Number(selectedDisplay?.settings?.results_page || 0))

  const secondsRemaining = questionDeadline ? Math.max(0, Math.ceil((new Date(questionDeadline).getTime() - clock) / 1000)) : null
  const presentMaterial = async (material, patch = {}) => {
    if (!selectedDisplay) { setError('Choose a display channel before presenting a file.'); return }
    const previous = presentingMaterial?.material?.id === material.id ? presentingMaterial : { material, page: 1, blackout: false }
    const next = { ...previous, ...patch, material }
    setBusy(true); setError('')
    try {
      const display = await api.liveControlUpdateDisplay(token, selectedDisplay.id, {
        scene: 'presentation', assigned_activity_id: null,
        settings: { control_mode: 'manual', follow_activity: false, presentation: {
          material_id: material.id, title: material.title, url: material.metadata?.present_url || material.source_url,
          content_type: material.content_type, kind: material.kind, page: next.page,
          blackout: next.blackout, autoplay: material.kind === 'video', total_pages: material.metadata?.page_count || null,
        } },
      })
      setDisplays((rows) => rows?.map((row) => row.id === display.id ? display : row))
      setPresentingMaterial(next)
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  const materialLibrary = role === 'presenter' && materials.length ? <section className="rounded-2xl border border-emerald-200 bg-white p-4 shadow-sm">
    <div className="mb-3"><div className="text-[10px] font-black uppercase tracking-[.16em] text-emerald-700">Presenter library</div><h2 className="text-lg font-black">Approved session materials</h2><p className="text-xs text-slate-500">Open your notes or send an approved deck, PDF, image, video, or cloud presentation to the selected display.</p></div>
    <div className="grid gap-2">{materials.map((item) => <article key={item.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 p-3"><div className="min-w-0 flex-1"><b className="block truncate">{item.title}</b><span className="text-xs text-slate-500">{item.session_title || 'Event-wide'} · {item.kind}</span>{item.presenter_notes && <p className="mt-1 text-xs font-semibold text-amber-800">Presenter note: {item.presenter_notes}</p>}</div><a className="rounded-lg border px-3 py-2 text-xs font-bold" href={item.source_url} target="_blank" rel="noreferrer">Open</a><button type="button" disabled={busy || !selectedDisplay || item.metadata?.processing_status === 'conversion_failed'} title={item.metadata?.processing_status === 'conversion_failed' ? 'This presentation could not be converted. Ask the organizer to upload it again.' : undefined} onClick={() => presentMaterial(item)} className="rounded-lg bg-emerald-700 px-3 py-2 text-xs font-black text-white disabled:opacity-40">Present</button></article>)}</div>
    {presentingMaterial && <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl bg-slate-950 p-3 text-white"><b className="mr-auto text-xs">Live: {presentingMaterial.material.title}</b><button disabled={busy || presentingMaterial.page <= 1} onClick={() => presentMaterial(presentingMaterial.material, { page: Math.max(1, presentingMaterial.page - 1) })} className="rounded border px-2 py-1 text-xs">← Previous</button><span className="text-xs">Page {presentingMaterial.page}</span><button disabled={busy} onClick={() => presentMaterial(presentingMaterial.material, { page: presentingMaterial.page + 1 })} className="rounded border px-2 py-1 text-xs">Next →</button><button disabled={busy} onClick={() => presentMaterial(presentingMaterial.material, { blackout: !presentingMaterial.blackout })} className="rounded border px-2 py-1 text-xs">{presentingMaterial.blackout ? 'Restore' : 'Blackout'}</button></div>}
  </section> : null

  const previewDisplay = (display) => {
    if (!display) return
    const url = display.short_code ? `/d/${display.short_code}?observer=true` : `/live/${display.display_code}?token=${encodeURIComponent(display.access_token)}&observer=true`
    window.open(url, '_blank', 'noopener,noreferrer')
  }
  const navigation = <nav aria-label="Live presenter navigation" className="sticky top-0 z-20 mb-4 grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 text-slate-950 shadow-sm">
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="grid gap-1 text-xs font-bold">Activity<select aria-label="Control activity" disabled={busy} value={activityId || ''} onChange={(event) => chooseActivity(event.target.value)} className="rounded-lg border p-2"><option value="">Choose activity…</option>{(activities || []).map((item) => <option key={item.id} value={item.id}>{item.title} · {item.status}</option>)}</select></label>
      {role === 'presenter' && <label className="grid gap-1 text-xs font-bold">Experience<select aria-label="Control experience" disabled={busy} value={workflowId} onChange={(event) => chooseWorkflow(event.target.value)} className="rounded-lg border p-2"><option value="">Choose experience…</option>{workflows.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}
    </div>
    {role === 'presenter' && <div className="flex flex-wrap items-end gap-2"><label className="grid flex-1 gap-1 text-xs font-bold">Display channel<select aria-label="Control display" value={displayId || ''} onChange={(event) => setDisplayId(event.target.value)} className="rounded-lg border p-2"><option value="">Choose display…</option>{(displays || []).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><button type="button" disabled={!selectedDisplay} onClick={() => previewDisplay(selectedDisplay)} className="rounded-lg border p-2 text-xs font-bold">Preview display ↗</button></div>}
    <div className="flex justify-between gap-2 text-xs"><span>Choose content here; sending it to a display is a separate action.</span><button type="button" disabled={catalogLoading} onClick={refreshCatalog}>Refresh list</button></div>
  </nav>

  if (experienceRun) {
    const current = experienceRun.current_step
    const presenter = current?.config?.presenter || {}
    const timer = experienceRun.runtime?.timer
    const remaining = timerRemaining(timer, clock, serverOffset.current.value)
    const activeRun = ['live', 'paused'].includes(experienceRun.status)
    const interactive = ['poll', 'multi_select', 'rating', 'ranking'].includes(current?.step_type)
    return <div className="min-h-screen bg-[#f5f7fa] px-4 py-7 text-slate-950"><main className="mx-auto grid max-w-2xl gap-4">{navigation}{materialLibrary}<WorkflowDisplayTargets run={experienceRun} displays={displays || []} busy={busy} onAssign={assignExperienceDisplays}/>
      <header className="text-center"><div className="text-[11px] font-black uppercase tracking-[.22em] text-teal-600">Festio Live · Experience Presenter</div><h1 className="mt-2 text-2xl font-black">{experienceName}</h1><div className="mt-3 flex justify-center gap-4 text-xs font-bold"><span className="rounded-full bg-emerald-100 px-3 py-1 text-emerald-700">● {experienceRun.status.toUpperCase()}</span><span className="px-2 py-1 text-slate-500">▣ {experienceRun.display_ids?.length || 0} display channel(s) assigned</span></div></header>
      {error && <div className="rounded-xl bg-rose-50 p-3 text-sm font-bold text-rose-700">{error}</div>}
      <section className="rounded-2xl bg-gradient-to-br from-[#070d24] via-[#201052] to-[#32116d] p-6 text-white shadow-xl"><div className="text-[10px] font-black uppercase tracking-[.2em] text-teal-300">Guided Experience</div><div className="mt-2 flex items-end justify-between gap-4"><div><h2 className="text-2xl font-black">{String((experienceRun.steps || []).findIndex((step) => step.id === current?.id) + 1).padStart(2, '0')} · {current?.title || 'Ready to begin'}</h2><p className="mt-1 text-xs font-bold text-slate-300">Scene {Math.max(1, (experienceRun.steps || []).findIndex((step) => step.id === current?.id) + 1)} of {experienceRun.steps?.length || 0}</p></div>{timer && <strong className="text-5xl tabular-nums">{String(Math.floor((remaining || 0) / 60)).padStart(2, '0')}:{String((remaining || 0) % 60).padStart(2, '0')}</strong>}</div>
      {experienceRun.status === 'ready' && <button disabled={busy} onClick={() => commandExperience('start')} className="mt-5 min-h-14 w-full rounded-xl bg-gradient-to-r from-cyan-300 to-teal-300 font-black text-slate-950">Start experience</button>}
      {['countdown','game'].includes(current?.step_type) && <button disabled={busy} onClick={() => commandExperience(timer?.status === 'running' ? 'timer_pause' : timer?.status === 'paused' ? 'timer_resume' : 'timer_start')} className="mt-5 min-h-14 w-full rounded-xl bg-gradient-to-r from-cyan-300 to-teal-300 font-black text-slate-950">{timer?.status === 'running' ? 'Pause timer' : timer?.status === 'paused' ? 'Resume timer' : 'Start timer'}</button>}
      <div className="mt-4 text-right text-xs font-bold text-teal-200">✓ Server synchronized</div></section>
      <section className="grid grid-cols-2 gap-3 rounded-2xl bg-white p-4 shadow-sm sm:grid-cols-4"><button disabled={busy || !activeRun} onClick={() => commandExperience('previous')} className="rounded-xl border p-4 font-extrabold">←<br/>Previous</button><button disabled={busy || !activeRun} onClick={() => commandExperience('next')} className="rounded-xl border p-4 font-extrabold">→<br/>Next scene</button><button disabled={busy || !activeRun} onClick={() => commandExperience(experienceRun.status === 'paused' ? 'resume' : 'pause')} className="rounded-xl border p-4 font-extrabold">Ⅱ<br/>{experienceRun.status === 'paused' ? 'Resume' : 'Pause'}</button><button disabled={busy || !interactive} onClick={() => commandExperience(current?.display_phase === 'results' ? 'reopen_voting' : 'reveal_results')} className="rounded-xl border p-4 font-extrabold text-amber-700">✦<br/>{current?.display_phase === 'results' ? 'Reopen voting' : 'Reveal results'}</button><select disabled={busy || !activeRun} aria-label="Jump to scene" value={current?.id || ''} onChange={(event) => commandExperience('jump', event.target.value)} className="col-span-2 rounded-xl border p-3 font-bold"><option value="" disabled>Jump to scene…</option>{experienceRun.steps?.map((step, index) => <option key={step.id} value={step.id}>{String(index + 1).padStart(2,'0')} · {step.title}</option>)}</select><button disabled={!experienceDisplay} onClick={() => previewDisplay(experienceDisplay)} className="col-span-2 rounded-xl border p-3 font-bold">Preview assigned display ↗</button></section>
      {current?.step_type === 'video' && <section className="rounded-2xl border border-violet-200 bg-white p-4 shadow-sm"><div className="text-[10px] font-black uppercase tracking-[.18em] text-violet-600">Projector video</div><div className="mt-3 grid grid-cols-3 gap-2"><button disabled={busy} onClick={() => commandExperience('video_play')} className="min-h-12 rounded-xl bg-violet-600 font-black text-white">▶ Play</button><button disabled={busy} onClick={() => commandExperience('video_pause')} className="min-h-12 rounded-xl border font-black">Ⅱ Pause</button><button disabled={busy} onClick={() => commandExperience('video_restart')} className="min-h-12 rounded-xl border font-black">↺ Restart</button></div><p className="mt-2 text-xs font-semibold text-slate-500">These controls operate the video on the assigned projector display.</p></section>}
      <section className="overflow-hidden rounded-2xl border border-amber-200 bg-white shadow-sm"><header className="flex items-center justify-between bg-amber-50 px-5 py-3"><div><div className="text-[10px] font-black uppercase tracking-[.18em] text-amber-700">Private · Presenter Notes</div><div className="mt-0.5 text-xs font-bold text-slate-500">Only you can see this guidance</div></div>{presenter.target_duration && <b className="rounded-full bg-white px-3 py-1 text-xs text-slate-700">Target {presenter.target_duration}</b>}</header><div className="grid gap-4 p-5"><div><div className="text-[10px] font-black uppercase tracking-wider text-violet-600">Talking point</div><p className="mt-2 text-base font-semibold leading-7 text-slate-800">{presenter.talking_point || current?.presenter_notes || 'No talking point has been added for this scene.'}</p></div>{presenter.action_cue && <div className="rounded-xl border border-teal-200 bg-teal-50 p-4"><div className="text-[10px] font-black uppercase tracking-wider text-teal-700">Action cue</div><b className="mt-1 block text-sm text-teal-950">{presenter.action_cue}</b></div>}{presenter.transition && <div><div className="text-[10px] font-black uppercase tracking-wider text-fuchsia-600">Transition to next scene</div><p className="mt-1 text-sm font-semibold italic text-slate-700">“{presenter.transition}”</p></div>}{presenter.private_notes && <div className="rounded-xl bg-slate-100 p-3 text-xs font-semibold text-slate-600"><b className="mr-1 text-slate-900">Organizer note:</b>{presenter.private_notes}</div>}</div></section>
      <section className="grid grid-cols-2 divide-x rounded-2xl bg-white shadow-sm"><div className="p-4"><div className="text-[10px] font-black uppercase tracking-wider text-violet-600">Up next</div><b>{experienceRun.next_step?.title || 'Closing'}</b></div><div className="p-4"><div className="text-[10px] font-black uppercase tracking-wider text-teal-700">Audience</div><b>{current?.data?.response_count || 0} responses</b></div></section>
      <button type="button" disabled={busy} onClick={() => chooseActivity('')} className="rounded-lg border bg-white p-3 font-bold">Back to activities</button>
      <footer className="flex items-center justify-between rounded-2xl bg-white p-4 shadow-sm"><button disabled={busy || !['live','paused'].includes(experienceRun.status)} onClick={() => window.confirm('End this experience?') && commandExperience('complete')} className="rounded-lg border border-rose-300 px-4 py-2 text-sm font-black text-rose-600">End experience</button><span className="text-xs font-bold text-emerald-700">✓ Server synchronized</span></footer>
    </main></div>
  }

  return (
    <div className="min-h-screen bg-slate-50 px-4 py-8 dark:bg-slate-950">
      <div className="mx-auto max-w-2xl">
        {navigation}{materialLibrary}
        <div className="mb-6 text-xs font-extrabold uppercase tracking-[0.2em] text-teal-500">Festio Live · {role === 'moderator' ? 'Moderator' : 'Presenter'} console</div>
        {error && <div className="mb-4 rounded-xl bg-rose-50 p-3 text-sm font-bold text-rose-700 dark:bg-rose-950 dark:text-rose-200">{error}</div>}

        {workflowId && !experienceRun && <section className="mb-4 rounded-xl border bg-white p-4"><h2 className="font-bold">{workflows.find((item) => item.id === workflowId)?.name}</h2><p className="my-2 text-sm">No active run. Prepare it, choose the displays, then start when ready.</p><button disabled={busy} className="rounded-lg bg-teal-600 p-3 font-bold text-white" onClick={async () => { setBusy(true); try { setExperienceRun(await api.liveControlCreateWorkflowRun(token, workflowId)); setExperienceName(workflows.find((item) => item.id === workflowId)?.name || 'Guided Experience') } catch (e) { setError(e.message) } finally { setBusy(false) } }}>Prepare experience</button></section>}
        {!activityId && !workflowId && (
          <div className="grid gap-3">
            <p className="text-sm text-slate-500">Pick an activity to control:</p>
            {activities === null ? <p className="text-sm text-slate-400">Loading…</p> : activities.length === 0 ? (
              <p className="text-sm text-slate-400">Nothing is live right now.</p>
            ) : activities.map((a) => (
              <button key={a.id} type="button" onClick={() => chooseActivity(a.id)}
                className="rounded-xl border border-slate-200 bg-white p-4 text-left text-sm font-extrabold text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-white">
                {a.title} <span className="ml-2 text-xs font-bold uppercase text-teal-500">{a.status}</span>
              </button>
            ))}
          </div>
        )}

        {activityId && activity?.id === activityId && (
          <div className="grid gap-4">
            <button type="button" onClick={() => chooseActivity('')} className="text-left text-xs font-extrabold uppercase tracking-wide text-slate-400">← Change activity</button>
            <div className="text-xl font-extrabold text-slate-900 dark:text-white">{activity.title}</div>

            {role === 'presenter' && (
              <>
                <section className="overflow-hidden rounded-2xl bg-gradient-to-br from-slate-950 via-violet-950 to-slate-900 text-white shadow-xl">
                  <div className="p-5">
                    <div className="flex items-start justify-between gap-3"><div><div className="text-[10px] font-black uppercase tracking-[.2em] text-teal-300">Guided Show Mode</div><h2 className="mt-1 text-xl font-black">{activity.type === 'q_and_a' && activity.config?.show_phase === 'answering' ? 'Q&A open' : activity.type === 'q_and_a' && activity.config?.show_phase === 'results' ? 'Questions on screen' : SHOW_PHASE_LABELS[activity.config?.show_phase] || 'Ready to begin'}</h2><p className="mt-1 text-xs font-semibold text-slate-300">One action keeps the projector, guest phones, voting, timer and results in sync.</p></div><span className={`rounded-full px-2.5 py-1 text-[10px] font-black uppercase ${activity.config?.show_mode === 'guided' ? 'bg-teal-300 text-slate-950' : 'bg-white/10 text-slate-300'}`}>{activity.config?.show_mode === 'guided' ? 'Active' : 'Off'}</span></div>
                    {currentQuestion && <div className="mt-4 rounded-xl border border-white/10 bg-white/5 p-3"><div className="text-[10px] font-black uppercase tracking-wider text-slate-400">Question {currentQuestionIndex + 1} of {activity.questions.length}</div><div className="mt-1 text-sm font-extrabold">{currentQuestion.prompt}</div></div>}
                    <button type="button" disabled={busy || activity.config?.show_mode !== 'guided' || !activity.config?.show_phase || activity.config?.show_phase === 'lobby'} onClick={previousGuidedShow} className="mt-3 min-h-11 w-full rounded-xl border border-slate-400 px-4 font-bold disabled:opacity-40">← Previous slide</button>
                    <button type="button" disabled={busy} onClick={activity.config?.show_mode === 'guided' && activity.config?.show_phase !== 'complete' ? advanceGuidedShow : startGuidedShow} className="mt-4 min-h-14 w-full rounded-xl bg-gradient-to-r from-teal-300 via-cyan-300 to-violet-400 px-4 text-sm font-black text-slate-950 shadow-lg disabled:opacity-40">{busy ? 'Updating every screen…' : guidedActionLabel(activity)}</button>
                    <p className="mt-2 text-xs text-slate-400">Going back pauses automation and keeps all responses.</p>
                    <div className="mt-3 flex items-center justify-between text-[11px] font-bold text-slate-400"><span>{selectedDisplay ? `Main screen: ${selectedDisplay.name}` : 'Select a main screen below'}</span>{automationDeadline ? <CountdownStatus deadlineAt={automationDeadline} prefix="Auto advance in "/> : questionDeadline && activity.config?.show_phase === 'answering' ? <CountdownStatus deadlineAt={questionDeadline} prefix="" suffix=" remaining"/> : <span>Server synchronized</span>}</div>
                    <button type="button" disabled={busy} onClick={toggleGuidedAutomation} className="mt-3 w-full rounded-xl border border-white/20 px-3 py-2 text-xs font-extrabold text-white">{activity.config?.show_automation_enabled ? 'Pause automation' : 'Resume automation'}</button>
                  </div>
                </section>
                <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-700 dark:bg-slate-900">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div><div className="text-xs font-extrabold uppercase tracking-[.16em] text-fuchsia-500">Festio Broadcast</div><div className="mt-1 text-sm font-bold text-slate-500">Control every projector without leaving this screen</div></div>
                    {selectedDisplay && <button type="button" onClick={() => previewDisplay(selectedDisplay)} className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-extrabold text-slate-700 dark:text-white">Preview display ↗</button>}
                  </div>
                  {displays?.length ? <div className="mt-4 grid gap-4">
                    <div className="flex gap-2"><select value={displayId || ''} onChange={(e) => setDisplayId(e.target.value)} className="min-w-0 flex-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-bold dark:border-slate-700 dark:bg-slate-950 dark:text-white">{displays.map((display) => <option key={display.id} value={display.id}>{display.name}</option>)}</select><button type="button" disabled={busy || selectedDisplay?.assigned_activity_id === activityId} onClick={() => updateDisplay({ assigned_activity_id: activityId })} className="rounded-xl border border-slate-300 px-3 py-2 text-xs font-extrabold text-slate-700 disabled:opacity-40 dark:text-white">Use this activity</button></div>
                    <div className="grid grid-cols-2 gap-2"><button type="button" disabled={busy} onClick={() => updateDisplay({ assigned_activity_id: activityId, settings: { control_mode: 'guided', follow_activity: true } })} className={`rounded-xl border-2 px-3 py-2 text-xs font-extrabold ${selectedDisplay?.settings?.control_mode === 'guided' ? 'border-teal-400 bg-teal-50 text-teal-800' : 'border-slate-200 text-slate-600'}`}>Guided by activity</button><button type="button" disabled={busy} onClick={() => updateDisplay({ settings: { control_mode: 'manual', follow_activity: false } })} className={`rounded-xl border-2 px-3 py-2 text-xs font-extrabold ${selectedDisplay?.settings?.control_mode === 'manual' ? 'border-fuchsia-400 bg-fuchsia-50 text-fuchsia-800' : 'border-slate-200 text-slate-600'}`}>Manual broadcast</button></div>
                    <div className="rounded-2xl border border-violet-200 bg-gradient-to-br from-teal-50 via-white to-violet-50 p-3 dark:border-violet-800 dark:from-slate-900 dark:via-slate-900 dark:to-violet-950">
                      <div className="flex items-start justify-between gap-3"><div><div className="text-[10px] font-black uppercase tracking-[.16em] text-teal-700 dark:text-teal-300">Results-only control</div><div className="mt-1 text-sm font-black text-slate-900 dark:text-white">Show the outcome immediately</div></div><span className="rounded-full bg-slate-900 px-2 py-1 text-[9px] font-black uppercase text-teal-300">{selectedDisplay?.settings?.rehearsal_mode ? 'Rehearsal' : selectedDisplay?.settings?.results_frozen ? 'Frozen' : 'Ready'}</span></div>
                      <div className="mt-3 grid grid-cols-2 gap-2"><button type="button" disabled={busy || !resultQuestionIds.length} onClick={() => presentResults('current')} className="rounded-xl border-2 border-teal-300 px-3 py-2 text-xs font-extrabold text-teal-800 dark:text-teal-200">Current result</button><button type="button" disabled={busy || !resultQuestionIds.length} onClick={() => presentResults('all')} className="rounded-xl bg-gradient-to-r from-teal-300 to-violet-400 px-3 py-2 text-xs font-black text-slate-950">All results</button></div>
                      <div className="mt-2 grid grid-cols-2 gap-2"><button type="button" disabled={busy || !['results', 'all_results'].includes(selectedDisplay?.scene)} onClick={() => presentResults(selectedDisplay?.settings?.results_mode || 'all', { freeze: !selectedDisplay?.settings?.results_frozen })} className="rounded-xl border border-slate-300 px-3 py-2 text-[11px] font-extrabold dark:text-white">{selectedDisplay?.settings?.results_frozen ? 'Return to live' : 'Freeze now'}</button><button type="button" disabled={busy} onClick={() => updateDisplay({ assigned_activity_id: activityId, scene: 'join', settings: { control_mode: 'manual', follow_activity: false, rehearsal_mode: false, results_frozen: false, results_snapshot: null } })} className="rounded-xl border border-slate-300 px-3 py-2 text-[11px] font-extrabold dark:text-white">Join screen</button></div>
                      <div className="mt-2 grid grid-cols-[auto_1fr_auto] items-center gap-2"><button type="button" disabled={busy || resultPage <= 0} onClick={() => presentResults('all', { auto_rotate: false, page: resultPage - 1 })} className="rounded-lg border border-slate-300 px-2 py-1.5 text-[10px] font-black">←</button><div className="text-center text-[10px] font-extrabold text-slate-500">Page {resultPage + 1}/{resultPageCount}</div><button type="button" disabled={busy || resultPage >= resultPageCount - 1} onClick={() => presentResults('all', { auto_rotate: false, page: resultPage + 1 })} className="rounded-lg border border-slate-300 px-2 py-1.5 text-[10px] font-black">→</button></div>
                      <div className="mt-2 flex flex-wrap items-center gap-3 text-[10px] font-extrabold text-slate-600 dark:text-slate-300"><label className="flex items-center gap-1"><input type="checkbox" checked={selectedDisplay?.settings?.results_auto_rotate !== false} onChange={(event) => presentResults('all', { auto_rotate: event.target.checked, page: resultPage })}/> Auto-rotate</label><label className="flex items-center gap-1">Every <input className="w-12 rounded border px-1 py-0.5 dark:bg-slate-950" type="number" min="3" max="60" value={resultPageSeconds} onChange={(event) => setResultPageSeconds(event.target.value)}/> sec</label></div>
                      <div className="mt-3 flex flex-wrap gap-2"><button type="button" disabled={busy} onClick={() => updateDisplay({ assigned_activity_id: activityId, settings: { control_mode: 'guided', follow_activity: true, rehearsal_mode: false, results_frozen: false, results_snapshot: null } })} className="rounded-lg border border-violet-300 px-2.5 py-1.5 text-[10px] font-black text-violet-700 dark:text-violet-200">Resume guided display</button><button type="button" disabled={busy} onClick={() => setRehearsal(!selectedDisplay?.settings?.rehearsal_mode)} className="rounded-lg border border-amber-300 px-2.5 py-1.5 text-[10px] font-black text-amber-700 dark:text-amber-200">{selectedDisplay?.settings?.rehearsal_mode ? 'End rehearsal' : 'Rehearse 10 guests'}</button></div>
                      <details className="mt-3"><summary className="cursor-pointer text-[10px] font-black text-slate-500">Choose result cards ({resultQuestionIds.length})</summary><div className="mt-2 grid gap-1">{activity.questions.filter((question) => question.status === 'active').map((question) => <label key={question.id} className="flex items-start gap-2 rounded-lg border border-slate-200 bg-white p-2 text-[10px] font-bold dark:border-slate-700 dark:bg-slate-950"><input type="checkbox" checked={resultQuestionIds.includes(question.id)} onChange={(event) => setResultQuestionIds((current) => event.target.checked ? [...current, question.id] : current.filter((questionId) => questionId !== question.id))}/><span className="flex-1">{question.prompt}</span><button type="button" onClick={(event) => { event.preventDefault(); presentResults('current', { question_id: question.id }) }} className="font-black text-teal-700">Show</button></label>)}</div></details>
                      <p className="mt-2 text-[9px] font-bold text-slate-400">Rehearsal is display-only and never changes participant analytics.</p>
                    </div>
                    <div><div className="mb-2 text-xs font-extrabold text-slate-500">Manual scenes</div><div className="grid grid-cols-3 gap-1.5">{BROADCAST_SCENES.map(([key, label]) => <button type="button" disabled={busy} key={key} onClick={() => updateDisplay({ scene: key, settings: { control_mode: 'manual', follow_activity: false } })} className={`min-h-10 rounded-lg border px-2 py-1 text-[11px] font-extrabold ${selectedDisplay?.scene === key && selectedDisplay?.settings?.control_mode !== 'guided' ? 'border-fuchsia-500 bg-fuchsia-50 text-fuchsia-800 dark:bg-fuchsia-950 dark:text-fuchsia-200' : 'border-slate-200 text-slate-600 dark:border-slate-700 dark:text-slate-300'}`}>{label}</button>)}</div></div>
                    <div className="flex flex-wrap items-center justify-between gap-3"><div className="flex items-center gap-2">{BROADCAST_THEMES.map(([theme, color]) => <button type="button" key={theme} title={theme} aria-label={`${theme} theme`} onClick={() => updateDisplay({ settings: { theme } })} style={{ background: color }} className={`h-8 w-8 rounded-full border-4 ${selectedDisplay?.settings?.theme === theme || (!selectedDisplay?.settings?.theme && theme === 'aurora') ? 'border-slate-950 dark:border-white' : 'border-white dark:border-slate-900'} shadow ring-1 ring-slate-300`}/>)}</div><div className="flex gap-3 text-xs font-bold text-slate-600 dark:text-slate-300"><label className="flex items-center gap-1"><input type="checkbox" checked={selectedDisplay?.settings?.motion !== false} onChange={(e) => updateDisplay({ settings: { motion: e.target.checked } })}/> Motion</label><label className="flex items-center gap-1"><input type="checkbox" checked={!!selectedDisplay?.settings?.safe_area} onChange={(e) => updateDisplay({ settings: { safe_area: e.target.checked } })}/> Safe area</label><label className="flex items-center gap-1"><input type="checkbox" checked={!!selectedDisplay?.settings?.follow_activity} onChange={(e) => updateDisplay({ settings: { follow_activity: e.target.checked } })}/> Auto-follow</label></div></div>
                  </div> : <p className="mt-4 text-sm text-slate-400">An event admin must create a display before it can be controlled here.</p>}
                </section>
                <div className="flex flex-wrap gap-2">
                  {activity.status === 'draft' && <button type="button" disabled={busy} onClick={() => setStatus('live')} className="rounded-xl bg-teal-400 px-4 py-2 text-sm font-extrabold text-slate-950">Go Live</button>}
                  {activity.status === 'live' && <button type="button" disabled={busy} onClick={() => setStatus('paused')} className="rounded-xl border-2 border-slate-300 px-4 py-2 text-sm font-extrabold text-slate-800 dark:text-white">Pause</button>}
                  {activity.status === 'paused' && <button type="button" disabled={busy} onClick={() => setStatus('live')} className="rounded-xl bg-teal-400 px-4 py-2 text-sm font-extrabold text-slate-950">Resume</button>}
                  {['live', 'paused'].includes(activity.status) && <button type="button" disabled={busy} onClick={() => setStatus('closed')} className="rounded-xl border-2 border-slate-300 px-4 py-2 text-sm font-extrabold text-slate-800 dark:text-white">Close</button>}
                  {activity.status === 'closed' && <button type="button" disabled={busy} onClick={() => window.confirm('End this activity and mark it completed?') && setStatus('completed')} className="rounded-xl bg-slate-900 px-4 py-2 text-sm font-extrabold text-white dark:bg-white dark:text-slate-950">End activity</button>}
                </div>
                {activity.questions.length > 1 && <div className="flex gap-2"><button type="button" disabled={busy || currentQuestionIndex <= 0} onClick={() => advance(activity.questions[currentQuestionIndex - 1].id)} className="rounded-xl border-2 border-slate-300 px-4 py-2 text-sm font-extrabold disabled:opacity-40">← Previous</button><button type="button" disabled={busy || currentQuestionIndex < 0 || currentQuestionIndex >= activity.questions.length - 1} onClick={() => advance(activity.questions[currentQuestionIndex + 1].id)} className="rounded-xl border-2 border-slate-300 px-4 py-2 text-sm font-extrabold disabled:opacity-40">Next →</button></div>}
                {currentQuestion && <div className="grid grid-cols-4 gap-2 rounded-2xl bg-slate-900 p-4 text-white"><div><div className="text-2xl font-extrabold">{currentQuestionIndex + 1}/{activity.questions.length}</div><div className="text-[10px] font-bold uppercase text-slate-400">question</div></div><div><div className="text-2xl font-extrabold">{results?.participant_count || 0}</div><div className="text-[10px] font-bold uppercase text-slate-400">participants</div></div><div><div className="text-2xl font-extrabold">{currentResult?.response_count || 0}</div><div className="text-[10px] font-bold uppercase text-slate-400">responses · {results?.participant_count ? Math.round(((currentResult?.response_count || 0) / results.participant_count) * 100) : 0}%</div></div><div><div className={`text-2xl font-extrabold ${secondsRemaining != null && secondsRemaining <= 5 ? 'text-rose-400' : ''}`}>{secondsRemaining == null ? '—' : `${secondsRemaining}s`}</div><div className="text-[10px] font-bold uppercase text-slate-400">remaining</div></div></div>}
                <div className="grid gap-2">
                  {activity.questions.map((q, i) => (
                    <div key={q.id} className={`flex items-center justify-between rounded-xl border-2 p-3 ${activity.config?.current_question_id === q.id ? 'border-teal-400 bg-teal-50 dark:bg-teal-950' : 'border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900'}`}>
                      <div className="text-sm font-bold text-slate-800 dark:text-white">{i + 1}. {q.prompt}</div>
                      <div className="flex shrink-0 flex-wrap gap-1">
                        {q.live_state === 'pending' && <button type="button" disabled={busy || activity.status !== 'live'} onClick={() => setQuestionState(q.id, 'open')} className="rounded-lg bg-teal-400 px-3 py-1.5 text-xs font-extrabold text-slate-950">Open</button>}
                        {q.live_state === 'open' && <button type="button" disabled={busy} onClick={() => setQuestionState(q.id, 'closed')} className="rounded-lg border-2 border-amber-300 px-3 py-1.5 text-xs font-extrabold text-amber-700">Close voting</button>}
                        {q.live_state === 'closed' && <button type="button" disabled={busy} onClick={() => setQuestionState(q.id, 'results_visible')} className="rounded-lg border-2 border-teal-300 px-3 py-1.5 text-xs font-extrabold text-teal-700">Reveal results</button>}
                        {q.live_state === 'results_visible' && q.options.some((o) => o.is_correct) && <button type="button" disabled={busy} onClick={() => setQuestionState(q.id, 'answer_revealed')} className="rounded-lg border-2 border-emerald-300 px-3 py-1.5 text-xs font-extrabold text-emerald-700">Show answer</button>}
                        {['results_visible', 'answer_revealed'].includes(q.live_state) && <button type="button" disabled={busy} onClick={() => setQuestionState(q.id, 'closed')} className="rounded-lg border-2 border-slate-300 px-3 py-1.5 text-xs font-extrabold">Hide results</button>}
                        {['closed', 'results_visible', 'answer_revealed'].includes(q.live_state) && <button type="button" disabled={busy} onClick={() => setQuestionState(q.id, 'open')} className="rounded-lg border-2 border-slate-300 px-3 py-1.5 text-xs font-extrabold">Reopen</button>}
                      </div>
                    </div>
                  ))}
                  {activity.config?.current_question_id && (
                    <button type="button" disabled={busy} onClick={() => advance(null)} className="text-left text-xs font-extrabold text-slate-400">Clear current question</button>
                  )}
                </div>
                {results && <div className="text-xs font-bold text-slate-400">{results.participant_count} participants · {results.response_count} responses</div>}
              </>
            )}

            {role === 'moderator' && (
              <div className="grid gap-2">
                {qna === null ? <p className="text-sm text-slate-400">Loading…</p> : qna.length === 0 ? (
                  <p className="text-sm text-slate-400">No questions submitted yet.</p>
                ) : qna.map((q) => (
                  <div key={q.id} className="rounded-xl border border-slate-200 bg-white p-3 dark:border-slate-700 dark:bg-slate-900">
                    <div className="text-sm font-bold text-slate-800 dark:text-white">{q.text}</div>
                    <div className="mt-1 text-xs font-bold text-slate-400">{q.upvote_count} upvotes · {q.status}</div>
                    <div className="mt-2 flex gap-2">
                      <button type="button" disabled={busy} onClick={() => moderate(q.id, 'featured')} className="rounded-lg border-2 border-amber-300 px-3 py-1.5 text-xs font-extrabold text-amber-700 dark:text-amber-300">Feature</button>
                      <button type="button" disabled={busy} onClick={() => moderate(q.id, 'answered')} className="rounded-lg border-2 border-emerald-300 px-3 py-1.5 text-xs font-extrabold text-emerald-700 dark:text-emerald-300">Answered</button>
                      <button type="button" disabled={busy} onClick={() => moderate(q.id, 'dismissed')} className="rounded-lg border-2 border-slate-300 px-3 py-1.5 text-xs font-extrabold text-slate-600 dark:text-slate-300">Dismiss</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
