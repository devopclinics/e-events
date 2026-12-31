import { useCallback, useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '../api'
import { createLiveRefresh, reconnectDelay } from '../lib/liveRefresh.mjs'
import './LiveGuestExperience.css'

function useQueryParams() {
  const [params] = useState(() => new URLSearchParams(window.location.search))
  return params
}

function uid() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

function LiveUnavailableState({ onRetry, onBack, backHref = '/' }) {
  return (
    <div role="alert" className="rounded-2xl border border-amber-200 bg-white p-6 text-center shadow-sm dark:border-amber-900 dark:bg-slate-900">
      <div className="mx-auto grid h-11 w-11 place-items-center rounded-full bg-amber-100 text-xl dark:bg-amber-950" aria-hidden="true">↻</div>
      <h1 className="mt-4 text-xl font-extrabold text-slate-900 dark:text-white">Festio Live is temporarily unavailable</h1>
      <p className="mt-2 text-sm font-medium text-slate-600 dark:text-slate-300">We're having trouble connecting to this live activity. Please try again shortly.</p>
      <div className="mt-5 grid gap-2 sm:grid-cols-2">
        <button type="button" onClick={onRetry} className="min-h-12 rounded-xl bg-teal-400 px-4 py-2.5 text-sm font-extrabold text-slate-950">Retry</button>
        <a href={backHref} onClick={onBack ? e => { e.preventDefault(); onBack(); } : undefined} className="grid min-h-12 place-items-center rounded-xl border-2 border-slate-200 bg-white px-4 py-2.5 text-sm font-extrabold text-slate-800 dark:border-slate-700 dark:bg-slate-950 dark:text-white">Back to Event</a>
      </div>
    </div>
  )
}

function QuestionTimer({ question, deadlineAt, onExpiry }) {
  const calculate = () => {
    if (question.time_limit_seconds && question.config?.opened_at) {
      const elapsed = (Date.now() - new Date(question.config.opened_at).getTime()) / 1000
      return Math.max(0, Math.ceil(question.time_limit_seconds - elapsed))
    }
    if (deadlineAt) return Math.max(0, Math.ceil((new Date(deadlineAt).getTime() - Date.now()) / 1000))
    return null
  }
  const [remaining, setRemaining] = useState(calculate)
  useEffect(() => {
    setRemaining(calculate())
    if (calculate() == null) return undefined
    const interval = setInterval(() => setRemaining(calculate()), 500)
    return () => clearInterval(interval)
  }, [question.id, question.time_limit_seconds, question.config?.opened_at, deadlineAt]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { onExpiry?.(remaining === 0) }, [remaining, onExpiry])
  if (remaining == null) return null
  return <div role="timer" aria-live="off" className={`live-question-timer mt-2 text-xs font-extrabold ${remaining <= 5 ? 'text-rose-600' : 'text-slate-600 dark:text-slate-300'}`}>{remaining}s remaining</div>
}

// Live-updates over SSE when the ticket mints cleanly; a plain interval keeps
// working even if the realtime hop is unavailable, so nothing here depends
// on Redis being up.
function useLiveRefresh(guestToken, activityId, onEvent) {
  const callback = useRef(onEvent)
  callback.current = onEvent
  useEffect(() => {
    if (!guestToken || !activityId) return undefined
    let cancelled = false
    let events = null
    let retryTimer = null
    let attempts = 0
    const refresh = createLiveRefresh((context) => callback.current(context), { delayMs: 500 })
    const retry = () => {
      if (cancelled || retryTimer !== null) return
      retryTimer = setTimeout(() => { retryTimer = null; refresh.request(true); connect() }, reconnectDelay(attempts++))
    }
    const connect = async () => {
      try {
        const { ticket } = await api.liveGuestRealtimeTicket(guestToken, activityId)
        if (cancelled) return
        events?.close()
        const source = new EventSource(`/api/engagement/v1/activities/${activityId}/stream?ticket=${encodeURIComponent(ticket)}`)
        events = source
        source.onopen = () => { attempts = 0 }
        source.onerror = () => { if (events !== source || cancelled) return; source.close(); events = null; retry() }
        source.addEventListener('ready', () => refresh.request(true))
        ;['response.submitted', 'qna.submitted', 'qna.upvoted'].forEach((name) => source.addEventListener(name, () => refresh.request()))
        ;['question.changed', 'question.state_changed', 'show.phase_changed', 'qna.moderated', 'activity.status_changed'].forEach((name) => source.addEventListener(name, () => refresh.request(true)))
      } catch { retry() }
    }
    connect()
    const reconcile = setInterval(() => { if (document.visibilityState === 'visible') refresh.request() }, 30000)
    const onVisible = () => { if (document.visibilityState === 'visible') refresh.request(true) }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      cancelled = true; events?.close(); refresh.dispose(); clearTimeout(retryTimer); clearInterval(reconcile)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [guestToken, activityId])
}

// `draftMode` is the additive path used only by the survey/feedback cohesive
// form (see FeedbackSurveyForm below) — every quiz/poll/Q&A call site simply
// never passes it, so their existing immediate-submit-per-question behavior
// is completely unchanged. In draft mode the component never calls onAnswer
// itself, never shows a per-question "done" card, and never renders its own
// submit button — it only reports the current value up via onDraftChange so
// the parent form can silently autosave it and evaluate branching instantly.
function OptionQuestion({ question, onAnswer, busy, alreadyAnswered, draftMode, draftValue, onDraftChange }) {
  const multiple = question.question_type === 'multiple_choice'
  const [selected, setSelected] = useState(() => (draftMode && draftValue?.selected_option_ids) || [])
  const [feedback, setFeedback] = useState(null)
  const startRef = useRef(Date.now())
  function toggle(id) {
    setSelected((current) => {
      const next = multiple ? (current.includes(id) ? current.filter((x) => x !== id) : [...current, id]) : [id]
      if (draftMode) onDraftChange?.({ selected_option_ids: next })
      return next
    })
  }
  async function submit() {
    if (selected.length === 0) return
    const t0 = startRef.current
    const result = await onAnswer(question.id, { selected_option_ids: selected, response_time_ms: Date.now() - t0 })
    if (result) setFeedback(result)
  }
  if (!draftMode && (alreadyAnswered || feedback)) {
    return (
      <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-bold text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">
        {feedback?.correct === true ? `Correct! +${feedback.score} pts` : feedback?.correct === false ? 'Answer recorded.' : 'Your answer is in.'}
      </div>
    )
  }
  return (
    <div className="grid gap-2">
      {question.options.map((opt, optionIndex) => (
        <button key={opt.id} type="button" aria-pressed={selected.includes(opt.id)} onClick={() => toggle(opt.id)}
          className={`live-option min-h-12 rounded-xl border-2 px-4 py-2.5 text-left text-sm font-bold transition ${selected.includes(opt.id) ? 'border-slate-900 bg-slate-900 text-white dark:border-white dark:bg-white dark:text-slate-900' : 'border-slate-200 bg-white text-slate-800 dark:border-slate-700 dark:bg-slate-900 dark:text-white'}`}>
          <span className="live-option-letter hidden" aria-hidden="true">{String.fromCharCode(65 + optionIndex)}</span><span>{opt.label}</span>
        </button>
      ))}
      {!draftMode && (
        <button type="button" disabled={selected.length === 0 || busy} onClick={submit}
          className="mt-2 min-h-12 rounded-xl bg-teal-400 px-4 py-2.5 text-sm font-extrabold text-slate-950 disabled:opacity-50">
          {busy ? 'Submitting…' : 'Submit answer'}
        </button>
      )}
    </div>
  )
}

function TextQuestion({ question, onAnswer, busy, alreadyAnswered, draftMode, draftValue, onDraftChange }) {
  const [text, setText] = useState(() => (draftMode && draftValue?.answer_value) || '')
  const [done, setDone] = useState(alreadyAnswered)
  function change(value) {
    setText(value)
    if (draftMode) onDraftChange?.({ answer_value: value })
  }
  async function submit() {
    if (!text.trim()) return
    const result = await onAnswer(question.id, { answer_value: text.trim() })
    if (result) setDone(true)
  }
  if (!draftMode && done) return <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-bold text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">Thanks — your response is in.</div>
  return (
    <div className="grid gap-2">
      <textarea value={text} onChange={(e) => change(e.target.value)} rows={draftMode ? 4 : 3}
        className="w-full rounded-xl border-2 border-slate-200 bg-white p-3 text-base dark:border-slate-700 dark:bg-slate-900 dark:text-white"
        placeholder="Type your answer…" />
      {!draftMode && (
        <button type="button" disabled={!text.trim() || busy} onClick={submit}
          className="min-h-12 rounded-xl bg-teal-400 px-4 py-2.5 text-sm font-extrabold text-slate-950 disabled:opacity-50">
          {busy ? 'Submitting…' : 'Submit'}
        </button>
      )}
    </div>
  )
}

function RatingQuestion({ question, onAnswer, busy, alreadyAnswered, draftMode, draftValue, onDraftChange }) {
  const min = question.question_type === 'nps' ? 0 : 1
  const max = ['rating_10', 'nps'].includes(question.question_type) ? 10 : 5
  const [value, setValue] = useState(() => (draftMode ? draftValue?.answer_value ?? null : null))
  const [done, setDone] = useState(alreadyAnswered)
  async function submit(v) {
    setValue(v)
    if (draftMode) { onDraftChange?.({ answer_value: v }); return }
    const result = await onAnswer(question.id, { answer_value: v })
    if (result) setDone(true)
  }
  if (!draftMode && done) return <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-bold text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">Thanks for rating {value ?? ''}!</div>
  return (
    <div className="flex flex-wrap gap-2">
      {Array.from({ length: max - min + 1 }, (_, i) => i + min).map((n) => (
        <button key={n} type="button" disabled={busy} aria-pressed={value === n} onClick={() => submit(n)}
          className={`grid h-12 w-12 place-items-center rounded-xl border-2 text-sm font-extrabold transition ${value === n ? 'border-slate-900 bg-slate-900 text-white dark:border-white dark:bg-white dark:text-slate-900' : 'border-slate-200 bg-white text-slate-800 hover:border-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-white'}`}>
          {n}
        </button>
      ))}
    </div>
  )
}

function NumberQuestion({ question, onAnswer, busy, alreadyAnswered, draftMode, draftValue, onDraftChange }) {
  const [value, setValue] = useState(() => (draftMode && draftValue?.answer_value != null ? String(draftValue.answer_value) : ''))
  const [done, setDone] = useState(alreadyAnswered)
  function change(v) {
    setValue(v)
    if (draftMode && v !== '' && Number.isFinite(Number(v))) onDraftChange?.({ answer_value: Number(v) })
    else if (draftMode && v === '') onDraftChange?.({ answer_value: null })
  }
  async function submit() {
    if (value === '' || !Number.isFinite(Number(value))) return
    const result = await onAnswer(question.id, { answer_value: Number(value) })
    if (result) setDone(true)
  }
  if (!draftMode && done) return <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-bold text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">Your number is in.</div>
  return <div className="grid gap-2"><input type="number" inputMode="numeric" min={question.config?.min} max={question.config?.max} value={value} onChange={(event) => change(event.target.value)} className="min-h-12 rounded-xl border-2 border-slate-200 bg-white px-4 text-base dark:border-slate-700 dark:bg-slate-900 dark:text-white" aria-label="Numeric answer"/>{!draftMode && <button type="button" disabled={value === '' || busy} onClick={submit} className="min-h-12 rounded-xl bg-teal-400 px-4 py-2.5 text-sm font-extrabold text-slate-950 disabled:opacity-50">{busy ? 'Submitting…' : 'Submit number'}</button>}</div>
}

function RankingQuestion({ question, onAnswer, busy, alreadyAnswered, draftMode, draftValue, onDraftChange }) {
  const initialOrder = draftMode && draftValue?.selected_option_ids?.length
    ? draftValue.selected_option_ids.map((id) => question.options.find((option) => option.id === id)).filter(Boolean)
    : question.options
  const [ordered, setOrdered] = useState(initialOrder)
  const [done, setDone] = useState(alreadyAnswered)
  function move(index, direction) {
    const target = index + direction
    if (target < 0 || target >= ordered.length) return
    setOrdered((current) => {
      const next = [...current]; [next[index], next[target]] = [next[target], next[index]]
      if (draftMode) onDraftChange?.({ selected_option_ids: next.map((option) => option.id) })
      return next
    })
  }
  async function submit() {
    const result = await onAnswer(question.id, { selected_option_ids: ordered.map((option) => option.id) })
    if (result) setDone(true)
  }
  if (!draftMode && done) return <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-bold text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">Your ranking is in.</div>
  return <div className="grid gap-2">{ordered.map((option, index) => <div key={option.id} className="flex min-h-12 items-center gap-2 rounded-xl border-2 border-slate-200 bg-white px-3 dark:border-slate-700 dark:bg-slate-900"><strong className="w-6 text-sm text-slate-600 dark:text-slate-300">{index + 1}</strong><span className="flex-1 text-sm font-bold text-slate-800 dark:text-white">{option.label}</span><button type="button" aria-label={`Move ${option.label} up`} disabled={index === 0 || busy} onClick={() => move(index, -1)} className="h-9 w-9 rounded-lg border border-slate-200 disabled:opacity-30">↑</button><button type="button" aria-label={`Move ${option.label} down`} disabled={index === ordered.length - 1 || busy} onClick={() => move(index, 1)} className="h-9 w-9 rounded-lg border border-slate-200 disabled:opacity-30">↓</button></div>)}{!draftMode && <button type="button" disabled={!ordered.length || busy} onClick={submit} className="mt-2 min-h-12 rounded-xl bg-teal-400 px-4 py-2.5 text-sm font-extrabold text-slate-950 disabled:opacity-50">{busy ? 'Submitting…' : 'Submit ranking'}</button>}</div>
}

function pointFromClick(ref, event) {
  const rect = ref.current.getBoundingClientRect()
  const x = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width))
  const y = Math.max(0, Math.min(1, 1 - (event.clientY - rect.top) / rect.height))
  return { x, y }
}

const ARROW_STEP = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }

// Click/tap places a point exactly; a keyboard or switch-only guest has no
// pointer, so arrow keys nudge a point in fixed steps (bigger with Shift) and
// Enter/Space is equivalent to a click at the current spot — same `point`
// state either way, so submission is identical for both input methods.
function handleBoardKeyDown(event, point, setPoint) {
  const step = event.shiftKey ? 0.1 : 0.02
  const delta = ARROW_STEP[event.key]
  if (delta) {
    event.preventDefault()
    const base = point || { x: 0.5, y: 0.5 }
    setPoint({
      x: Math.max(0, Math.min(1, base.x + delta[0] * step)),
      y: Math.max(0, Math.min(1, base.y + delta[1] * step)),
    })
  } else if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    if (!point) setPoint({ x: 0.5, y: 0.5 })
  }
}

function QuadrantQuestion({ question, onAnswer, busy, alreadyAnswered, draftMode, draftValue, onDraftChange }) {
  const boardRef = useRef(null)
  const [point, setPoint] = useState(() => (draftMode ? draftValue?.answer_value ?? null : null))
  const [done, setDone] = useState(alreadyAnswered)
  const labels = question.config || {}
  function place(p) {
    setPoint(p)
    if (draftMode) onDraftChange?.({ answer_value: p })
  }
  async function submit() {
    if (!point) return
    const result = await onAnswer(question.id, { answer_value: point })
    if (result) setDone(true)
  }
  if (!draftMode && done) return <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-bold text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">Your answer is in.</div>
  return (
    <div className="grid gap-2">
      <div ref={boardRef} onClick={(event) => place(pointFromClick(boardRef, event))}
        tabIndex={0} role="button" onKeyDown={(event) => handleBoardKeyDown(event, point, place)}
        aria-label={`Tap anywhere on the grid to place your answer, or use this focused element and the arrow keys. Currently ${point ? `at ${Math.round(point.x * 100)} percent ${labels.x_label_high || 'right'}, ${Math.round(point.y * 100)} percent ${labels.y_label_high || 'up'}` : 'not yet placed'}.`}
        className="relative mx-auto aspect-square w-full max-w-xs cursor-crosshair rounded-xl border-2 border-slate-200 bg-white focus:outline-none focus:ring-4 focus:ring-teal-300 dark:border-slate-700 dark:bg-slate-900">
        <div className="pointer-events-none absolute inset-x-0 top-1/2 h-px bg-slate-200 dark:bg-slate-700" />
        <div className="pointer-events-none absolute inset-y-0 left-1/2 w-px bg-slate-200 dark:bg-slate-700" />
        {point && <div className="pointer-events-none absolute h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-teal-400 shadow" style={{ left: `${point.x * 100}%`, top: `${(1 - point.y) * 100}%` }} />}
        {labels.y_label_high && <span className="pointer-events-none absolute left-1/2 top-1 -translate-x-1/2 text-[10px] font-bold text-slate-500">{labels.y_label_high}</span>}
        {labels.y_label_low && <span className="pointer-events-none absolute bottom-1 left-1/2 -translate-x-1/2 text-[10px] font-bold text-slate-500">{labels.y_label_low}</span>}
        {labels.x_label_low && <span className="pointer-events-none absolute left-1 top-1/2 -translate-y-1/2 text-[10px] font-bold text-slate-500">{labels.x_label_low}</span>}
        {labels.x_label_high && <span className="pointer-events-none absolute right-1 top-1/2 -translate-y-1/2 text-[10px] font-bold text-slate-500">{labels.x_label_high}</span>}
      </div>
      <p className="text-center text-xs font-bold text-slate-500 dark:text-slate-400">Tap to place, or focus the box and use arrow keys — Enter starts at the center.</p>
      {!draftMode && (
        <button type="button" disabled={!point || busy} onClick={submit}
          className="min-h-12 rounded-xl bg-teal-400 px-4 py-2.5 text-sm font-extrabold text-slate-950 disabled:opacity-50">
          {busy ? 'Submitting…' : 'Submit answer'}
        </button>
      )}
    </div>
  )
}

function ImageClickQuestion({ question, onAnswer, busy, alreadyAnswered, draftMode, draftValue, onDraftChange }) {
  const boardRef = useRef(null)
  const [point, setPoint] = useState(() => (draftMode ? draftValue?.answer_value ?? null : null))
  const [done, setDone] = useState(alreadyAnswered)
  function place(p) {
    setPoint(p)
    if (draftMode) onDraftChange?.({ answer_value: p })
  }
  async function submit() {
    if (!point) return
    const result = await onAnswer(question.id, { answer_value: point })
    if (result) setDone(true)
  }
  if (!draftMode && done) return <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-bold text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">Your tap is in.</div>
  return (
    <div className="grid gap-2">
      <div ref={boardRef} onClick={(event) => place(pointFromClick(boardRef, event))}
        tabIndex={0} role="button" onKeyDown={(event) => handleBoardKeyDown(event, point, place)}
        aria-label={`Tap the image to answer, or use this focused element and the arrow keys. Currently ${point ? `at ${Math.round(point.x * 100)} percent across, ${Math.round((1 - point.y) * 100)} percent down` : 'not yet placed'}.`}
        className="relative w-full cursor-crosshair overflow-hidden rounded-xl border-2 border-slate-200 bg-slate-100 bg-cover bg-center focus:outline-none focus:ring-4 focus:ring-teal-300 dark:border-slate-700"
        style={{ backgroundImage: `url("${question.config?.image_url || ''}")`, aspectRatio: '4 / 3' }}>
        {point && <div className="pointer-events-none absolute h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-teal-400 shadow" style={{ left: `${point.x * 100}%`, top: `${(1 - point.y) * 100}%` }} />}
      </div>
      <p className="text-center text-xs font-bold text-slate-500 dark:text-slate-400">Tap to place, or focus the box and use arrow keys — Enter starts at the center.</p>
      {!draftMode && (
        <button type="button" disabled={!point || busy} onClick={submit}
          className="min-h-12 rounded-xl bg-teal-400 px-4 py-2.5 text-sm font-extrabold text-slate-950 disabled:opacity-50">
          {busy ? 'Submitting…' : 'Submit answer'}
        </button>
      )}
    </div>
  )
}

// Branching, mirrored from the server's own _rule_matches (participate.py) so
// a survey/feedback guest sees a question show/hide the instant they answer,
// instead of waiting on a save + reload round trip. The server independently
// re-derives the same visibility at /complete time as the actual authority —
// this copy only drives what's rendered client-side.
function _ruleMatches(operator, actual, expected) {
  if (operator === 'answered') return actual !== null && actual !== undefined
  if (operator === 'not_answered') return actual === null || actual === undefined
  if (operator === 'equals') return JSON.stringify(actual) === JSON.stringify(expected)
  if (operator === 'not_equals') return JSON.stringify(actual) !== JSON.stringify(expected)
  if (operator === 'contains') return (Array.isArray(actual) || typeof actual === 'string') ? actual.includes(expected) : false
  if (operator === 'greater_than') return typeof actual === 'number' && actual > expected
  if (operator === 'less_than') return typeof actual === 'number' && actual < expected
  return false
}
function _draftActual(draft, questionId) {
  const entry = draft[questionId]
  if (!entry) return null
  if (entry.selected_option_ids) return entry.selected_option_ids
  return entry.answer_value ?? null
}
function computeVisibleIds(questions, rules, draft) {
  const visible = new Set(questions.map((q) => q.id))
  for (const rule of rules || []) {
    const matches = _ruleMatches(rule.operator, _draftActual(draft, rule.source_question_id), rule.comparison_value)
    if ((rule.action === 'show' && !matches) || (rule.action === 'hide' && matches)) visible.delete(rule.target_question_id)
  }
  return visible
}
function hasDraftAnswer(entry) {
  if (!entry) return false
  if (entry.selected_option_ids) return entry.selected_option_ids.length > 0
  return entry.answer_value !== null && entry.answer_value !== undefined && entry.answer_value !== ''
}

// One entry point, one cohesive form, one final Submit Feedback button — the
// whole Event Feedback / Survey experience. Every answer autosaves silently
// in the background (via onAutosave) the moment it changes; that alone never
// completes the survey, shows a per-question confirmation, or affects
// analytics — only pressing Submit Feedback (onComplete) does, and it's the
// server, not this component, that has final say on what was required.
function SurveyIntro({ activity, onStart }) {
  return (
    <div className="grid gap-4">
      {activity.description && <p className="text-sm text-slate-600 dark:text-slate-300">{activity.description}</p>}
      <button type="button" onClick={onStart}
        className="min-h-14 rounded-xl bg-teal-400 px-4 py-3 text-base font-extrabold text-slate-950 shadow-lg">
        {activity.type === 'feedback' ? 'Start feedback' : 'Start survey'}
      </button>
    </div>
  )
}

function SurveyForm({ activity, rules, draftAnswersFromServer, completedAt, onAutosave, onComplete, busy, embedded = false }) {
  const [draft, setDraft] = useState(() => draftAnswersFromServer || {})
  const [submitted, setSubmitted] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [missingIds, setMissingIds] = useState([])
  const [submitError, setSubmitError] = useState('')
  const timers = useRef({})

  useEffect(() => () => { Object.values(timers.current).forEach(clearTimeout) }, [])

  const allQuestions = activity.questions.filter((q) => q.status === 'active')
  const visibleIds = computeVisibleIds(allQuestions, rules, draft)
  const visibleQuestions = allQuestions.filter((q) => visibleIds.has(q.id))
  const requiredVisible = visibleQuestions.filter((q) => q.required)
  const answeredRequiredCount = requiredVisible.filter((q) => hasDraftAnswer(draft[q.id])).length
  const progressPercent = requiredVisible.length ? Math.round((answeredRequiredCount / requiredVisible.length) * 100) : 100

  function handleDraftChange(questionId, payload) {
    setDraft((current) => ({ ...current, [questionId]: payload }))
    setMissingIds((current) => current.filter((id) => id !== questionId))
    clearTimeout(timers.current[questionId])
    timers.current[questionId] = setTimeout(() => { onAutosave(questionId, payload) }, 600)
  }

  async function flushPendingSaves() {
    const pending = Object.entries(timers.current).filter(([, timer]) => timer)
    for (const [questionId] of pending) {
      clearTimeout(timers.current[questionId])
      timers.current[questionId] = null
      await onAutosave(questionId, draft[questionId])
    }
  }

  function focusFirstMissing(ids) {
    const target = ids[0]
    if (!target) return
    window.requestAnimationFrame(() => document.getElementById(`question-${target}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }))
  }

  async function handleSubmit() {
    if (submitting) return
    const missingBeforeSave = requiredVisible.filter((q) => !hasDraftAnswer(draft[q.id])).map((q) => q.id)
    if (missingBeforeSave.length > 0) {
      setMissingIds(missingBeforeSave)
      setSubmitError('Please answer the highlighted questions before submitting.')
      focusFirstMissing(missingBeforeSave)
      return
    }
    setSubmitting(true); setSubmitError('')
    try {
      await flushPendingSaves()
      const result = await onComplete()
      if (result?.completed) {
        setSubmitted(true)
      } else if (result) {
        setMissingIds(result.missing_question_ids || [])
        setSubmitError('Please answer the highlighted questions before submitting.')
        focusFirstMissing(result.missing_question_ids || [])
      } else {
        setSubmitError('Something went wrong submitting your feedback. Please try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  if (submitted || completedAt) {
    return (
      <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-8 text-center dark:border-emerald-800 dark:bg-emerald-950">
        <div className="text-2xl font-extrabold text-emerald-900 dark:text-emerald-100">Thank You</div>
        <p className="mt-3 text-sm font-bold text-emerald-800 dark:text-emerald-200">Thank you for sharing your response.</p>
        <p className="mt-2 text-sm text-emerald-700 dark:text-emerald-300">Your input will help the organizing team improve future events.</p>
      </div>
    )
  }

  const sections = []
  for (const question of visibleQuestions) {
    const label = question.config?.section || null
    const last = sections[sections.length - 1]
    if (!last || last.label !== label) sections.push({ label, questions: [question] })
    else last.questions.push(question)
  }

  return (
    <div className="grid gap-4 pb-2">
      {activity.description && <p className="text-sm text-slate-600 dark:text-slate-300">{activity.description}</p>}
      {requiredVisible.length > 0 && (
        <div>
          <div className="flex justify-between text-xs font-bold text-slate-500 dark:text-slate-400"><span>Survey progress</span><span>{progressPercent}%</span></div>
          <div className="mt-1 h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800"><div className="h-full rounded-full bg-teal-400 transition-all" style={{ width: `${progressPercent}%` }} /></div>
        </div>
      )}
      {sections.map((section, sectionIndex) => (
        <div key={sectionIndex} className="grid gap-3">
          {section.label && <div className="mt-2 border-b border-teal-100 pb-1 text-xs font-extrabold uppercase tracking-wide text-teal-700 dark:border-teal-900 dark:text-teal-300">{section.label}</div>}
          {section.questions.map((question) => (
            <QuestionCard key={question.id} question={question} index={visibleQuestions.indexOf(question)} onAnswer={() => {}} busy={busy}
              draftMode draftValue={draft[question.id]} onDraftChange={(payload) => handleDraftChange(question.id, payload)}
              missing={missingIds.includes(question.id)} />
          ))}
        </div>
      ))}
      {submitError && <p role="alert" className="text-sm font-bold text-rose-600 dark:text-rose-300">{submitError}</p>}
      <button type="button" disabled={submitting} onClick={handleSubmit}
        className="sticky bottom-2 min-h-14 rounded-xl bg-teal-400 px-4 py-3 text-base font-extrabold text-slate-950 shadow-lg disabled:opacity-60">
        {submitting ? 'Submitting…' : activity.type === 'feedback' ? 'Submit feedback' : 'Submit survey'}
      </button>
    </div>
  )
}

function QuestionCard({ question, index, onAnswer, busy, alreadyAnswered, draftMode, draftValue, onDraftChange, missing, deadlineAt }) {
  const [expired, setExpired] = useState(false)
  const isOptionType = ['single_choice', 'true_false', 'yes_no', 'multiple_choice'].includes(question.question_type)
  const isRating = ['rating_5', 'rating_10', 'nps'].includes(question.question_type)
  const isNumber = question.question_type === 'number'
  const isRanking = question.question_type === 'ranking'
  const isQuadrant = question.question_type === 'quadrant'
  const isImageClick = question.question_type === 'image_click'
  const isFreeform = !isOptionType && !isRating && !isNumber && !isRanking && !isQuadrant && !isImageClick
  const draftProps = draftMode ? { draftMode: true, draftValue, onDraftChange } : {}
  return (
    <div id={`question-${question.id}`} className={`live-question-card rounded-2xl border p-4 ${missing ? 'border-rose-400 bg-rose-50 dark:border-rose-700 dark:bg-rose-950/40' : 'border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900'}`}>
      <div className="text-xs font-extrabold uppercase tracking-wide text-slate-600 dark:text-slate-300">
        Question {index + 1}{question.required && <span className="ml-1 text-rose-500" aria-hidden="true">*</span>}
      </div>
      <div className="mt-1 text-base font-extrabold text-slate-900 dark:text-white">{question.prompt}</div>
      {missing && <p role="alert" className="mt-1 text-xs font-bold text-rose-600 dark:text-rose-300">This question needs an answer before you can submit.</p>}
      <QuestionTimer question={question} deadlineAt={deadlineAt} onExpiry={draftMode ? undefined : setExpired}/>
      {expired && !draftMode && <p role="status" className="text-sm text-slate-600">Time is up. Waiting for the host’s next update.</p>}
      <fieldset disabled={!draftMode && (expired || busy)} className="mt-3 min-w-0 border-0 p-0">
        {isOptionType && <OptionQuestion question={question} onAnswer={onAnswer} busy={busy} alreadyAnswered={alreadyAnswered} {...draftProps} />}
        {isRating && <RatingQuestion question={question} onAnswer={onAnswer} busy={busy} alreadyAnswered={alreadyAnswered} {...draftProps} />}
        {isNumber && <NumberQuestion question={question} onAnswer={onAnswer} busy={busy} alreadyAnswered={alreadyAnswered} {...draftProps} />}
        {isRanking && <RankingQuestion question={question} onAnswer={onAnswer} busy={busy} alreadyAnswered={alreadyAnswered} {...draftProps} />}
        {isQuadrant && <QuadrantQuestion question={question} onAnswer={onAnswer} busy={busy} alreadyAnswered={alreadyAnswered} {...draftProps} />}
        {isImageClick && <ImageClickQuestion question={question} onAnswer={onAnswer} busy={busy} alreadyAnswered={alreadyAnswered} {...draftProps} />}
        {isFreeform && <TextQuestion question={question} onAnswer={onAnswer} busy={busy} alreadyAnswered={alreadyAnswered} {...draftProps} />}
      </fieldset>
    </div>
  )
}

function QnaPanel({ guestToken, activityId, activityStatus, offline = false, attribution = {}, directQueue = false }) {
  const [items, setItems] = useState(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try { setItems(await api.liveGuestQnaList(guestToken, activityId)) } catch { /* transient */ }
  }, [guestToken, activityId])
  useEffect(() => { load() }, [load])
  useLiveRefresh(guestToken, activityId, load)

  async function submit() {
    if (!text.trim() || busy || offline || !navigator.onLine) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const submitted = await api.liveGuestQnaSubmit(guestToken, activityId, text.trim(), attribution)
      setItems((current) => current ? [...current.filter((item) => item.id !== submitted.id), { ...submitted, is_mine: true }] : [{ ...submitted, is_mine: true }])
      setText('')
      setNotice(directQueue?'Question received. You can ask another question below.':'Question submitted for moderation. You can ask another question below.')
      await load()
    } catch (e) { setError(e.message || 'Your question could not be sent. Please try again.') }
    finally { setBusy(false) }
  }
  async function upvote(id) {
    if (offline || !navigator.onLine) return
    setItems((prev) => prev?.map((q) => q.id === id ? { ...q, upvoted_by_me: true, upvote_count: q.upvoted_by_me ? q.upvote_count : q.upvote_count + 1 } : q))
    try { await api.liveGuestQnaUpvote(guestToken, id); await load() }
    catch (e) { setError(e.message || 'Your vote could not be saved.'); await load() }
  }

  return (
    <div className="grid gap-3">
      {activityStatus !== 'live' && <p role="status" className="rounded-xl border p-4 text-sm">{activityStatus==='paused'?'Questions are paused by the organizer. You can read existing questions.':'This Q&A has ended. You can read the questions shared during the session.'}</p>}
      {activityStatus === 'live' && (
        <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-900">
          <p className="mb-3 text-sm font-semibold text-slate-600 dark:text-slate-300">Ask as many questions as you need while Q&amp;A is open. {directQueue?'All questions go straight to the queue for the speakers to answer.':'A moderator reviews each question before it is public.'}</p>
          <textarea aria-label="Your question" disabled={busy || offline} value={text} onChange={(e) => setText(e.target.value)} rows={2}
            className="w-full rounded-xl border-2 border-slate-200 bg-white p-3 text-sm dark:border-slate-700 dark:bg-slate-950 dark:text-white"
            placeholder="Ask a question…" />
          <button type="button" disabled={!text.trim() || busy} onClick={submit}
            className="mt-2 min-h-11 w-full rounded-xl bg-teal-400 px-4 py-2 text-sm font-extrabold text-slate-950 disabled:opacity-50">
            {busy ? 'Sending…' : items?.some((item) => item.is_mine) ? 'Ask another question' : 'Ask'}
          </button>
          {notice && <div role="status" className="mt-3 rounded-xl bg-teal-50 p-3 text-xs font-bold text-teal-800 dark:bg-teal-950 dark:text-teal-200">{notice}</div>}
          {error && <div role="alert" className="mt-3 rounded-xl bg-rose-50 p-3 text-xs font-bold text-rose-700 dark:bg-rose-950 dark:text-rose-200">{error}</div>}
        </div>
      )}
      <div className="grid gap-2">
        {items === null ? <p className="text-sm text-slate-600 dark:text-slate-300">Loading…</p> : items.length === 0 ? (
          <p className="text-sm text-slate-600 dark:text-slate-300">{activityStatus==='live'?'No questions yet — be the first to ask.':'No questions have been shared yet.'}</p>
        ) : items.map((q) => (
          <div key={q.id} className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-3 dark:border-slate-700 dark:bg-slate-900">
            <button type="button" onClick={() => upvote(q.id)} disabled={activityStatus !== 'live' || q.upvoted_by_me || q.status === 'pending'} aria-label={q.status === 'pending' ? 'Awaiting moderation' : `Upvote question; ${q.upvote_count} votes`}
              className={`grid h-11 w-11 shrink-0 place-items-center rounded-xl border-2 text-xs font-extrabold ${q.upvoted_by_me ? 'border-slate-900 bg-slate-900 text-white dark:border-white dark:bg-white dark:text-slate-900' : 'border-slate-200 text-slate-700 dark:border-slate-700 dark:text-white'}`}>
              ▲ {q.upvote_count}
            </button>
            <div className="flex-1 text-sm font-semibold text-slate-800 dark:text-white">
              {q.text}
              {q.submitted_name && <span className="mt-1 block text-xs font-normal">{q.submitted_name}</span>}
              {q.status === 'pending' && q.is_mine && <span className="ml-2 rounded-full bg-violet-100 px-2 py-0.5 text-[10px] font-extrabold uppercase text-violet-700 dark:bg-violet-900 dark:text-violet-200">Awaiting moderation</span>}
              {q.status === 'answered' && <span className="ml-2 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-extrabold uppercase text-emerald-700 dark:bg-emerald-900 dark:text-emerald-200">Answered</span>}
              {q.status === 'featured' && <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-extrabold uppercase text-amber-700 dark:bg-amber-900 dark:text-amber-200">Featured</span>}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function Leaderboard({ entries }) {
  if (!entries?.length) return null
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-900">
      <div className="text-xs font-extrabold uppercase tracking-wide text-slate-600 dark:text-slate-300">Leaderboard</div>
      <div className="mt-2 grid gap-1.5">
        {entries.map((e) => (
          <div key={e.participant_id} className="flex items-center justify-between text-sm font-bold text-slate-800 dark:text-white">
            <span>#{e.rank} {e.display_name}</span>
            <span className="text-teal-700 dark:text-teal-300">{e.score} pts</span>
          </div>
        ))}
      </div>
    </div>
  )
}

function GuestResultCard({ question, result, myAnswer }) {
  if (!question || !result) return null
  const counts = result.option_counts || {}
  const total = Object.values(counts).reduce((sum, count) => sum + count, 0)
  return (
    <div className="rounded-2xl border border-teal-200 bg-white p-4 shadow-sm dark:border-teal-800 dark:bg-slate-900">
      <div className="text-xs font-extrabold uppercase tracking-wide text-teal-700 dark:text-teal-300">Results revealed</div>
      <div className="mt-1 text-base font-extrabold text-slate-900 dark:text-white">{question.prompt}</div>
      {question.options?.length > 0 && (
        <div className="mt-4 grid gap-3">
          {question.options.map((option) => {
            const count = counts[option.id] || 0
            const percent = total ? Math.round((count / total) * 100) : 0
            const selectedByMe = myAnswer?.selected_option_ids?.includes(option.id)
            return <div key={option.id} className={option.is_correct ? 'rounded-xl bg-emerald-50 p-2 dark:bg-emerald-950/50' : selectedByMe ? 'rounded-xl bg-violet-50 p-2 dark:bg-violet-950/50' : ''}>
              <div className="mb-1 flex justify-between gap-3 text-xs font-bold text-slate-700 dark:text-slate-200"><span>{option.label}{option.is_correct && <b className="ml-2 text-emerald-600 dark:text-emerald-300">✓ Correct</b>}{selectedByMe && <b className="ml-2 text-violet-600 dark:text-violet-300">Your answer</b>}</span><span>{percent}%</span></div>
              <div className="h-2.5 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800"><div className={`h-full rounded-full ${option.is_correct ? 'bg-gradient-to-r from-emerald-500 to-teal-400' : 'bg-gradient-to-r from-violet-500 to-teal-400'}`} style={{ width: `${Math.max(percent, count ? 3 : 0)}%` }} /></div>
            </div>
          })}
        </div>
      )}
      {result.average_rating != null && <div className="mt-4 rounded-xl bg-teal-50 p-4 text-center dark:bg-teal-950"><strong className="text-3xl text-teal-600 dark:text-teal-300">{result.average_rating.toFixed(1)}</strong><span className="ml-1 text-sm font-bold text-slate-500">average</span></div>}
      {!!result.word_cloud?.length && <div className="mt-4 flex flex-wrap gap-2">{result.word_cloud.slice(0, 12).map((entry) => <span key={entry.word} className="rounded-full border border-violet-200 bg-violet-50 px-3 py-1.5 text-xs font-extrabold text-violet-800 dark:border-violet-700 dark:bg-violet-950 dark:text-violet-200">{entry.word} <b className="text-teal-600">{entry.count}</b></span>)}</div>}
      {myAnswer?.answer_value != null && <div className="mt-3 rounded-xl bg-slate-50 p-3 text-xs font-bold text-slate-600 dark:bg-slate-800 dark:text-slate-200"><span className="text-slate-400">Your response: </span>{typeof myAnswer.answer_value === 'object' ? 'Recorded on the activity canvas' : String(myAnswer.answer_value)}</div>}
      {!question.options?.length && result.average_rating == null && <div className="mt-4 rounded-xl bg-teal-50 p-4 text-sm font-bold text-teal-800 dark:bg-teal-950 dark:text-teal-200">Your response is part of {result.response_count} voices shaping this result.</div>}
      <div className="mt-4 text-xs font-bold text-slate-600 dark:text-slate-300">{result.response_count} verified responses · Updated live</div>
    </div>
  )
}

function ParticipantReview({ activity, results, myAnswers, leaderboard }) {
  return <div className="grid gap-4">
    <div className="overflow-hidden rounded-2xl border border-emerald-200 bg-white shadow-sm dark:border-emerald-800 dark:bg-slate-900"><div className="h-2 bg-gradient-to-r from-emerald-400 via-teal-400 to-violet-500"/><div className="p-5"><div className="text-xs font-extrabold uppercase tracking-[.16em] text-emerald-600 dark:text-emerald-300">Activity complete</div><h2 className="mt-2 text-xl font-black text-slate-950 dark:text-white">Review every result</h2><p className="mt-2 text-sm font-semibold text-slate-600 dark:text-slate-300">{results?.participant_count || 0} participants shared {results?.response_count || 0} answers across {results?.questions?.length || 0} questions.</p></div></div>
    {(results?.questions || []).map((result) => {
      const question = activity.questions.find((item) => item.id === result.question_id)
      return <GuestResultCard key={result.question_id} question={question} result={result} myAnswer={myAnswers?.[result.question_id]}/>
    })}
    <Leaderboard entries={leaderboard}/>
  </div>
}

function GuidedGuestNotice({ phase, activity }) {
  const copy = {
    lobby: ['You’re in', 'Keep this screen open. The host will begin shortly.'],
    intro: ['Starting now', 'Look at the main screen for the activity introduction.'],
    question_preview: ['Get ready', 'Read the question on the main screen. Voting will open in a moment.'],
    locked: ['Answers locked', 'Your response is safe. The host is about to reveal the result.'],
    results: ['Results are live', 'Look at the main screen to see what the room chose.'],
    leaderboard: ['Leaderboard update', 'See who moved up on the main screen.'],
    complete: ['Thanks for taking part', 'You helped shape this live moment.'],
  }
  const [title, message] = copy[phase] || ['Waiting for the presenter', 'The next live moment will appear automatically.']
  const timerQuestion = { id: `phase-${phase}`, time_limit_seconds: null, config: {} }
  return <div role="status" className="overflow-hidden rounded-2xl border border-violet-200 bg-white shadow-sm dark:border-violet-800 dark:bg-slate-900"><div className="h-2 bg-gradient-to-r from-violet-500 via-fuchsia-500 to-teal-400"/><div className="p-5"><div className="text-xs font-extrabold uppercase tracking-[.16em] text-violet-600 dark:text-violet-300">{activity.title}</div><div className="mt-2 text-xl font-black text-slate-950 dark:text-white">{title}</div><p className="mt-2 text-sm font-semibold text-slate-600 dark:text-slate-300">{message}</p>{activity.config?.show_automation_enabled && <QuestionTimer question={timerQuestion} deadlineAt={activity.config?.show_phase_deadline_at}/>}</div></div>
}

export function ActivityView({ guestToken, activityId, onBack, embedded = false, offline = false }) {
  const [state, setState] = useState(null)
  const [busy, setBusy] = useState(false)
  // Survey/feedback only: show the description + a "Start Survey" button
  // first, and only reveal the progress bar + questions once tapped --
  // resets on every fresh mount so a returning guest sees it again, which is
  // fine (one extra tap) and keeps the flow simple.
  const [started, setStarted] = useState(false)
  const [leaderboard, setLeaderboard] = useState(null)
  const [revealedResult, setRevealedResult] = useState(null)
  const [reviewResults, setReviewResults] = useState(null)
  const [error, setError] = useState('')
  const idemKeys = useRef({})
  const [anonymous,setAnonymous]=useState(true),[submittedName,setSubmittedName]=useState('')
  useEffect(()=>{setAnonymous(true);setSubmittedName('')},[activityId])
  function attribution(){return state?.activity.config?.simple_workspace?{anonymous,submitted_name:anonymous?null:submittedName.trim()}:undefined}

  const load = useCallback(async ({ isCurrent = () => true } = {}) => {
    try {
      setError('')
      const s = await api.liveGuestParticipate(guestToken, activityId)
      if (!isCurrent()) return
      setState(s)
      const isComplete = s.activity.config?.show_mode === 'guided' && s.activity.config?.show_phase === 'complete'
      if (isComplete) {
        const payload = await api.liveGuestResults(guestToken, activityId)
        if (isCurrent()) setReviewResults(payload)
      } else setReviewResults(null)
      const revealed = s.activity.questions.find((question) => question.id === s.activity.config?.current_question_id && ['results_visible', 'answer_revealed'].includes(question.live_state))
      if (revealed) {
        api.liveGuestResults(guestToken, activityId).then((payload) => { if (isCurrent()) setRevealedResult(payload.questions.find((question) => question.question_id === revealed.id) || null) }).catch(() => { if (isCurrent()) setRevealedResult(null) })
      } else setRevealedResult(null)
      if (s.activity.config?.leaderboard_enabled) {
        api.liveGuestLeaderboard(guestToken, activityId).then((r) => { if (isCurrent()) setLeaderboard(r.entries) }).catch(() => {})
      }
    } catch (e) { if (isCurrent()) setError(e) }
  }, [guestToken, activityId])
  useEffect(() => { load() }, [load])
  useLiveRefresh(guestToken, activityId, load)

  async function onAnswer(questionId, payload) {
    if (offline || !navigator.onLine) { setError('Reconnect before sending a response.'); return null }
    setBusy(true); setError('')
    try {
      if (!idemKeys.current[questionId]) idemKeys.current[questionId] = uid()
      const result = await api.liveGuestRespond(guestToken, activityId, { question_id: questionId, idempotency_key: idemKeys.current[questionId], ...payload, ...attribution() })
      await load()
      return result
    } catch (e) { setError(e); return null } finally { setBusy(false) }
  }

  // Survey/feedback autosave: unlike onAnswer above, every call needs its OWN
  // fresh idempotency key -- the guest may revise the same question's draft
  // more than once before Submit Feedback, and reusing one key per question
  // (as onAnswer deliberately does for quiz/poll's answer-once model) would
  // silently freeze the saved value at whatever the first save captured.
  // Doesn't await/trigger a full reload -- SSE/polling already keeps `state`
  // fresh, and a reload isn't needed for the local draft to stay correct.
  async function autosaveAnswer(questionId, payload) {
    if (offline || !navigator.onLine) { setError('Reconnect to save your response.'); return false }
    try {
      await api.liveGuestRespond(guestToken, activityId, { question_id: questionId, idempotency_key: uid(), ...payload, ...attribution() })
      return true
    } catch (e) { setError(e); return false }
  }

  async function completeSurvey() {
    if (offline || !navigator.onLine) { setError('Reconnect to submit your response.'); return null }
    try {
      const result = await api.liveGuestComplete(guestToken, activityId, attribution())
      await load()
      return result
    } catch (e) { setError(e); return null }
  }

  if (error?.code === 'FESTIO_LIVE_UNAVAILABLE') return <LiveUnavailableState onRetry={() => { setError(''); load() }} onBack={embedded ? onBack : undefined} />
  if (!state) return error ? <div role="alert"><p>{error.message || String(error)}</p><button onClick={() => load()} className="primary">Try again</button><button onClick={onBack} className="text-button">← All activities</button></div> : <p className="text-sm text-slate-600 dark:text-slate-300">Loading…</p>
  const { activity, already_responded_question_ids, my_answers } = state
  const answered = new Set(already_responded_question_ids)
  const currentQuestion = activity.questions.find((question) => question.id === activity.config?.current_question_id)
  const guided = activity.config?.show_mode === 'guided'
  const showPhase = activity.config?.show_phase || 'lobby'

  return (
    <div className={embedded ? "gh-live-participation grid gap-4" : "grid gap-4"}>
      <button type="button" onClick={onBack} className="text-left text-xs font-extrabold uppercase tracking-wide text-slate-600 dark:text-slate-300">← All activities</button>
      <div>
        <div className="text-xl font-extrabold text-slate-900 dark:text-white">{activity.title}</div>
        <div className="text-xs font-bold uppercase tracking-wide text-teal-700 dark:text-teal-300">{activity.status === 'live' ? (['survey', 'feedback'].includes(activity.type) ? 'Open now' : 'Live now') : activity.status}</div>
      </div>
      {error && error.code !== 'FESTIO_LIVE_UNAVAILABLE' && <div role="alert" className="rounded-xl bg-rose-50 p-3 text-sm font-bold text-rose-700 dark:bg-rose-950 dark:text-rose-200">{error.message || error}</div>}

      {activity.config?.simple_workspace&&activity.status==='live'&&<section className="rounded-xl border p-4" aria-label="Your name choice"><label className="flex items-center gap-2 text-sm font-semibold"><input type="checkbox" checked={!anonymous} disabled={busy||offline} onChange={e=>setAnonymous(!e.target.checked)}/>Include my name (optional)</label>{!anonymous&&<label className="mt-3 block text-sm">Your name<input className="mt-2 w-full rounded-xl border bg-transparent p-3" maxLength={100} autoComplete="name" value={submittedName} disabled={busy||offline} onChange={e=>setSubmittedName(e.target.value)}/></label>}<p className="mt-2 text-xs">{anonymous?'New submissions are anonymous by default. This does not change answers already sent.':'Your provided name accompanies new submissions for the team and may appear when text is shown on screen.'}</p></section>}
      <fieldset disabled={offline || (activity.config?.simple_workspace&&!anonymous&&!submittedName.trim()) || activity.status !== 'live'} className="live-response-fields grid min-w-0 gap-3 border-0 p-0 m-0">
      {activity.status==='paused' && ['survey','feedback'].includes(activity.type) && <p role="status">The organizer has paused submissions. Your saved answers have not changed.</p>}
      {activity.type === 'q_and_a' ? (
        !guided || ['answering', 'results', 'complete'].includes(showPhase)
          ? <QnaPanel guestToken={guestToken} activityId={activityId} activityStatus={activity.status} offline={offline} attribution={attribution()} directQueue={!!activity.config?.simple_workspace} />
          : <GuidedGuestNotice phase={showPhase} activity={activity}/>
      ) : activity.status === 'closed' || activity.status === 'completed' ? (
        guided && reviewResults ? <ParticipantReview activity={activity} results={reviewResults} myAnswers={my_answers} leaderboard={leaderboard}/> : guided ? <GuidedGuestNotice phase="complete" activity={activity}/> : <div className="rounded-2xl border border-slate-200 bg-white p-4 text-sm font-bold text-slate-500 dark:border-slate-700 dark:bg-slate-900">This activity has ended — thanks for joining!</div>
      ) : ['survey', 'feedback'].includes(activity.type) ? (
        !guided || showPhase === 'answering'
          ? (started || state.completed_at
              ? <SurveyForm embedded={embedded} activity={activity} rules={state.rules} draftAnswersFromServer={state.draft_answers} completedAt={state.completed_at} onAutosave={autosaveAnswer} onComplete={completeSurvey} busy={busy} />
              : <SurveyIntro activity={activity} onStart={() => setStarted(true)} />)
          : <GuidedGuestNotice phase={showPhase} activity={activity}/>
      ) : (
        <div className="grid gap-3">
          {activity.status === 'paused' && <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm font-bold text-amber-800">The presenter has paused this activity.</div>}
          {currentQuestion && ['results_visible', 'answer_revealed'].includes(currentQuestion.live_state) && <GuestResultCard question={currentQuestion} result={revealedResult} />}
          {guided && showPhase !== 'answering' && !['reveal', 'results'].includes(showPhase) && <GuidedGuestNotice phase={showPhase} activity={activity}/>}
          {!guided && activity.status === 'live' && currentQuestion && ['results_visible', 'answer_revealed'].includes(currentQuestion.live_state) && <div role="status" className="rounded-xl bg-slate-100 p-3 text-sm font-bold text-slate-600 dark:bg-slate-800 dark:text-slate-200">Results are on screen. Waiting for the host to reopen this question or start the next one.</div>}
          {!guided && !activity.questions.some((q) => q.id === activity.config?.current_question_id && ['open', 'results_visible', 'answer_revealed'].includes(q.live_state)) && activity.status === 'live' && <p className="text-sm text-slate-600 dark:text-slate-300">Waiting for the presenter to open the next question…</p>}
          {activity.questions.filter((q) => activity.status === 'live' && q.id === activity.config?.current_question_id && q.live_state === 'open').map((q) => (
            <QuestionCard key={q.id} question={q} index={activity.questions.findIndex((item) => item.id === q.id)} onAnswer={onAnswer} busy={busy} alreadyAnswered={answered.has(q.id)} deadlineAt={activity.config?.show_automation_enabled ? activity.config?.show_phase_deadline_at : null} />
          ))}
        </div>
      )}

      </fieldset>
      {(!guided || showPhase === 'leaderboard') && <Leaderboard entries={leaderboard} />}
    </div>
  )
}

function AnonJoinForm({ eventId, onJoined, eventName, questionHref }) {
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const joining = useRef(false)

  async function join(withName = false) {
    if (joining.current || (withName && !name.trim())) return
    joining.current = true; setBusy(true); setError('')
    let anonId = ''
    try { anonId = localStorage.getItem(`festio_live_anon:${eventId}`) || '' } catch { /* private browsing */ }
    try {
      const session = await api.liveAnonSession(eventId, withName ? name.trim() : '', anonId)
      try { localStorage.setItem(`festio_live_anon:${eventId}`, session.anon_id) } catch { /* private browsing */ }
      onJoined(session.token)
    } catch (e) { setError(e.message) } finally { joining.current = false; setBusy(false) }
  }

  return <section className="live-welcome-layout" aria-label="Welcome to Festio Live">
    <div className="live-welcome-story">
      <div className="live-welcome-event">{eventName || 'Your event · Festio Live'}</div>
      <h1>You’re part of the conversation.</h1>
      <p>Ask questions, share your thoughts and take part in activities with the room.</p>
      <div className="live-welcome-features"><span><b aria-hidden="true">↗</b> Ask questions</span><span><b aria-hidden="true">≋</b> Join activities</span></div>
    </div>
    <div className="live-welcome-card">
      <span className="live-welcome-privacy"><span aria-hidden="true">◈</span> Anonymous by default</span>
      <h2>Ready when you are.</h2>
      <p>No account, password or download needed.</p>
      {error && <p className="live-welcome-error" role="alert">{error}</p>}
      {questionHref && <a className="live-welcome-question" href={questionHref}>Ask a question <span aria-hidden="true">→</span></a>}
      <button className={`live-welcome-continue${questionHref ? " live-welcome-activity-choice" : ""}`} type="button" disabled={busy} onClick={() => join(false)}>{busy ? 'Connecting…' : 'Continue anonymously'}<span aria-hidden="true"> →</span></button>
      <p className="live-welcome-reassurance">You can choose to include your name when you send a question.</p>
      <details className="live-welcome-name"><summary>Prefer to use a display name?</summary>
        <form onSubmit={e => { e.preventDefault(); join(true) }}>
          <label htmlFor="live-display-name">Display name</label>
          <input id="live-display-name" value={name} onChange={e => setName(e.target.value)} maxLength={100} autoComplete="nickname" disabled={busy} required placeholder="How you’d like to appear"/>
          <p>A display name may appear in activities or leaderboards. Choose separately whether to name each question.</p>
          <button type="submit" disabled={busy || !name.trim()}>Continue with this name</button>
        </form>
      </details>
    </div>
    <p className="live-welcome-footer">Your phone is your way to take part. Follow the presenter and watch for the next activity.</p>
  </section>
}

function JoinCodeForm() {
  const [code, setCode] = useState('')
  const normalized = code.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 6)

  function openEvent(event) {
    event.preventDefault()
    if (normalized.length === 6) window.location.assign(`/live/join/${normalized}`)
  }

  return (
    <form onSubmit={openEvent} className="overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-xl shadow-teal-950/10 dark:border-slate-700 dark:bg-slate-900">
      <div className="bg-gradient-to-br from-violet-600 via-fuchsia-500 to-orange-400 px-6 py-8 text-center text-white">
        <div className="text-4xl" aria-hidden="true">✦</div>
        <h1 className="mt-2 text-2xl font-black">Join the live moment</h1>
        <p className="mt-2 text-sm font-semibold text-white/90">Enter the six-character code shown on screen.</p>
      </div>
      <div className="p-5">
        <label htmlFor="festio-live-code" className="block text-xs font-extrabold uppercase tracking-[0.16em] text-slate-600 dark:text-slate-300">Join code</label>
        <input id="festio-live-code" autoFocus autoComplete="one-time-code" inputMode="text" maxLength={6}
          value={normalized} onChange={(event) => setCode(event.target.value)} placeholder="A7K9Q2"
          className="mt-2 min-h-16 w-full rounded-2xl border-2 border-slate-200 bg-slate-50 px-4 text-center text-2xl font-black uppercase tracking-[0.35em] text-slate-950 outline-none focus:border-violet-500 dark:border-slate-700 dark:bg-slate-950 dark:text-white" />
        <button type="submit" disabled={normalized.length !== 6}
          className="mt-4 min-h-12 w-full rounded-xl bg-slate-950 px-4 py-2.5 text-sm font-extrabold text-white transition hover:bg-violet-700 disabled:cursor-not-allowed disabled:opacity-40 dark:bg-teal-400 dark:text-slate-950">
          Join Festio Live
        </button>
      </div>
    </form>
  )
}

export default function LiveGuestPage() {
  const params = useQueryParams()
  const { joinCode = '' } = useParams()
  const queryEventId = params.get('event') || ''
  const passToken = params.get('pass') || ''
  const sessionId = params.get('session') || ''
  const requestedActivity = params.get('activity') || ''
  const openedRequest = useRef('')
  const broadcastMode = !passToken // no personal pass token → QR/broadcast join
  const [welcomeInfo, setWelcomeInfo] = useState(null)
  const [resolvedEventId, setResolvedEventId] = useState('')
  const eventId = queryEventId || resolvedEventId
  const [guestToken, setGuestToken] = useState(null)
  const [error, setError] = useState('')
  const [retryNonce, setRetryNonce] = useState(0)
  const [activities, setActivities] = useState(null)
  const [activitySearch, setActivitySearch] = useState('')
  const [questionsOnly, setQuestionsOnly] = useState(false)
  const [activityId, setActivityId] = useState(null)
  const [workflowRun, setWorkflowRun] = useState(null)
  // Purely additive: only events on the "forest-editorial" hub_style (set in
  // Design Studio) get this override -- every other event keeps its exact
  // existing behavior, picking the guest_preset the Experience workflow step
  // already configures (or the 'cinematic' default), completely unchanged.
  const [hubStyle, setHubStyle] = useState('')
  useEffect(() => {
    let active = true
    setWelcomeInfo(null)
    if (eventId) api.liveWelcome(eventId).then(info => { if (active) setWelcomeInfo(info) }).catch(() => {})
    return () => { active = false }
  }, [eventId])
  const questionHref = welcomeInfo?.question_url || ''
  useEffect(() => {
    if (!eventId) return
    let cancelled = false
    api.publicDesignTheme(eventId).then(
      (theme) => { if (!cancelled) setHubStyle(theme?.hub_style || '') },
      () => {},
    )
    return () => { cancelled = true }
  }, [eventId])
  const guestTheme = hubStyle === 'forest-editorial'
    ? 'forest-editorial'
    : (workflowRun?.current_step?.theme?.guest_preset || workflowRun?.theme?.guest_preset || 'cinematic')
  const codeEntryMode = !queryEventId && !joinCode && window.location.pathname.replace(/\/+$/, '') === '/live/join'

  useEffect(() => {
    if (queryEventId || !joinCode) return
    setError('')
    setResolvedEventId('')
    api.liveResolveJoinCode(joinCode.toUpperCase())
      .then((result) => setResolvedEventId(result.event_id))
      .catch((e) => setError(e))
  }, [queryEventId, joinCode])

  useEffect(() => {
    if (!eventId) {
      if (joinCode || codeEntryMode) return
      setError('This link is missing information — open Festio Live from your Guest Hub.')
      return
    }
    if (broadcastMode) return // handled by AnonJoinForm below instead
    api.liveGuestSession(eventId, passToken)
      .then((s) => setGuestToken(s.token))
      .catch((e) => setError(e))
  }, [eventId, passToken, broadcastMode, retryNonce])

  const loadActivities = useCallback(async () => {
    if (!guestToken) return
    try {
      const available = await api.liveGuestActivities(guestToken)
      const scoped = sessionId ? available.filter((activity) => activity.session_id === sessionId) : available
      setActivities(scoped)
      // Land directly on the one activity there is to do instead of a list
      // of one tile to click through -- was previously gated to sessionId
      // scoping only, but the same reasoning applies whenever there's just
      // one activity, full stop (e.g. a standalone post-event survey).
      if (requestedActivity && openedRequest.current !== requestedActivity) {
        const requested = scoped.find(a => a.id === requestedActivity);
        if (requested) { setActivityId(requested.id); setError(''); openedRequest.current = requestedActivity; }
        else { setError('This session activity is not available to your guest access right now.'); }
      } else if (!requestedActivity && scoped.length === 1) setActivityId(scoped[0].id)
    }
    catch (e) { setError(e) }
  }, [guestToken, sessionId, requestedActivity])
  useEffect(() => { loadActivities() }, [loadActivities])
  const loadWorkflow = useCallback(async () => {
    if (!guestToken) return
    try {
      const result = await api.liveGuestCurrentWorkflowRun(guestToken)
      const nextRun = result.run || null
      setWorkflowRun(nextRun)
      // Only pull the guest INTO a newly-live workflow step -- never force
      // them back out to the list. This poll/SSE-driven refresh used to also
      // reset activityId to null whenever the workflow had no active step
      // (or a different one), which meant a guest mid-survey on a standalone
      // activity that isn't part of the workflow (e.g. an ad-hoc feedback
      // survey during a non-interactive segment like breakfast) got bounced
      // back to the activity list every ~5-10s, losing their place.
      if (!requestedActivity && !sessionId && nextRun?.active_activity_id) setActivityId(nextRun.active_activity_id)
    } catch { /* workflows may be disabled; existing activity UX remains intact */ }
  }, [guestToken, requestedActivity, sessionId])
  useEffect(() => {
    loadWorkflow()
  }, [guestToken, loadWorkflow])
  useEffect(() => {
    if (!guestToken) return undefined
    if (!workflowRun?.id || !workflowRun?.public_token) {
      const discoveryPoll = setInterval(loadWorkflow, 10000)
      return () => clearInterval(discoveryPoll)
    }
    let fallback = null
    const stopFallback = () => { if (fallback) { clearInterval(fallback); fallback = null } }
    const startFallback = () => { if (!fallback) fallback = setInterval(loadWorkflow, 5000) }
    const events = new EventSource(`/api/engagement/v1/runs/${encodeURIComponent(workflowRun.id)}/stream?token=${encodeURIComponent(workflowRun.public_token)}`)
    const refresh = () => loadWorkflow()
    events.onopen = stopFallback
    events.onerror = startFallback
    ;[
      'workflow.start', 'workflow.next', 'workflow.previous', 'workflow.jump',
      'workflow.pause', 'workflow.resume', 'workflow.complete',
      'workflow.timer_start', 'workflow.timer_pause', 'workflow.timer_resume',
      'workflow.timer_reset', 'workflow.timer_add',
      'workflow.reveal_results', 'workflow.reopen_voting',
    ].forEach((name) => events.addEventListener(name, refresh))
    return () => { events.close(); stopFallback() }
  }, [guestToken, workflowRun?.id, workflowRun?.public_token, loadWorkflow])
  useEffect(() => {
    if (!guestToken || activityId) return undefined
    const poll = setInterval(loadActivities, 6000)
    return () => clearInterval(poll)
  }, [guestToken, activityId, loadActivities])

  const welcomeMode = broadcastMode && !guestToken && !!eventId && !error
  return (
    <div className={`live-guest-experience live-guest-${guestTheme}${welcomeMode ? ' live-guest-welcome' : ''} min-h-screen px-4 py-8`}>
      <div className="mx-auto max-w-md">
        <div className="mb-6 text-center">
          {passToken && <a href={`/r/${encodeURIComponent(passToken)}${sessionId ? '#/programme' : '#guest-hub'}`} className="mb-4 inline-flex min-h-11 items-center rounded-xl border px-4 text-sm font-bold">← Back to GuestHub</a>}
          <div className="live-guest-brand text-xs font-extrabold uppercase tracking-[0.2em]">{welcomeMode?<><span className="live-welcome-mark" aria-hidden="true">f.</span><span>festio <em>live</em></span></>:'Festio Live'}</div>
        </div>
        {error?.code === 'FESTIO_LIVE_UNAVAILABLE' && <LiveUnavailableState onRetry={() => { setError(''); setActivities(null); if (guestToken) loadActivities(); else setRetryNonce((value) => value + 1) }} backHref={passToken ? `/scan/${encodeURIComponent(passToken)}/hub` : '/'} />}
        {error && error.code !== 'FESTIO_LIVE_UNAVAILABLE' && <div role="alert" className="mb-4 rounded-xl bg-rose-50 p-3 text-sm font-bold text-rose-700 dark:bg-rose-950 dark:text-rose-200">{error.message || error}{joinCode && <a className="mt-2 block underline" href="/live/join">Try another code</a>}</div>}
        {questionHref && !welcomeMode && <a className="live-audience-question-link" href={questionHref}>Ask a question <span>Choose a speaker · anonymous by default</span></a>}
        {!error && codeEntryMode && <JoinCodeForm />}
        {!error && joinCode && !eventId && <p className="text-center text-sm font-bold text-slate-600 dark:text-slate-300">Finding your event…</p>}
        {!error && broadcastMode && !guestToken && eventId && <AnonJoinForm eventId={eventId} onJoined={setGuestToken} eventName={welcomeInfo?.event_name} questionHref={questionHref} />}
        {!error && !broadcastMode && !guestToken && <p className="text-center text-sm text-slate-600 dark:text-slate-300">Connecting…</p>}
        {guestToken && !activityId && (
          <div className="grid gap-3">
            {workflowRun && <div className="overflow-hidden rounded-2xl border border-teal-200 bg-white shadow-sm dark:border-teal-800 dark:bg-slate-900"><div className="h-2 bg-gradient-to-r from-teal-400 via-cyan-400 to-violet-500"/><div className="p-5"><div className="text-xs font-extrabold uppercase tracking-[.16em] text-teal-700 dark:text-teal-300">Guided experience · {workflowRun.status}</div><h2 className="mt-2 text-xl font-black text-slate-950 dark:text-white">{workflowRun.current_step?.title || 'The next moment will begin shortly'}</h2><p className="mt-2 text-sm font-semibold text-slate-600 dark:text-slate-300">{workflowRun.status === 'paused' ? 'The presenter has paused this experience.' : 'Watch the main screen. An interaction will appear here when it is time to participate.'}</p></div></div>}
            {!!activities?.length && <section className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-900">
              <label className="block text-sm font-bold">Find a speaker, session or activity<input type="search" value={activitySearch} onChange={(e) => setActivitySearch(e.target.value)} placeholder="Search by name or session title" className="mt-2 w-full rounded-xl border border-slate-300 bg-transparent p-3"/></label>
              <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={questionsOnly} onChange={(e) => setQuestionsOnly(e.target.checked)}/> Questions &amp; answers only</label>
              {questionsOnly && <p className="mt-2 text-sm">Choose the named speaker or session before submitting. Each Q&amp;A has its own question queue; you can submit more than one question.</p>}
              {activities.filter((a) => (!questionsOnly || a.type === 'q_and_a') && `${a.title} ${a.session_title || ''}`.toLowerCase().includes(activitySearch.trim().toLowerCase())).length === 0 && <p role="status" className="mt-3 text-sm">No activities match. Try a different name or show all activity types.</p>}
            </section>}
            {activities === null ? <p className="text-center text-sm text-slate-600 dark:text-slate-300">Loading…</p> : activities.length === 0 ? (
              !workflowRun && <div className="rounded-2xl border border-slate-200 bg-white p-6 text-center text-sm font-bold text-slate-500 dark:border-slate-700 dark:bg-slate-900">Nothing is live right now — check back once your host starts something.</div>
            ) : activities.filter((a) => (!questionsOnly || a.type === 'q_and_a') && `${a.title} ${a.session_title || ''}`.toLowerCase().includes(activitySearch.trim().toLowerCase())).map((a) => (
              <button key={a.id} type="button" onClick={() => setActivityId(a.id)}
                className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-4 text-left dark:border-slate-700 dark:bg-slate-900">
                <div>
                  <div className="text-sm font-extrabold text-slate-900 dark:text-white">{a.title}</div>
                  {a.config?.simple_phase && <div className="mt-1 text-xs">{{before:'Before the event',during:'During the event',after:'After the event'}[a.config.simple_phase]} · Anonymous by default</div>}
                  <div className="text-xs font-bold uppercase tracking-wide text-teal-700 dark:text-teal-300">{a.status === 'live' ? (['survey', 'feedback'].includes(a.type) ? 'Open now' : 'Live now') : ['closed', 'completed'].includes(a.status) ? 'Review results' : 'Paused'}{a.session_title ? ` · ${a.session_title}` : ''}</div>
                </div>
                <span aria-hidden="true">›</span>
              </button>
            ))}
          </div>
        )}
        {guestToken && activityId && (
          <ActivityView guestToken={guestToken} activityId={activityId} onBack={() => setActivityId(null)} />
        )}
      </div>
    </div>
  )
}
