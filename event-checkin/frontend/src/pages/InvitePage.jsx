import { shouldEnterGuestHub, experienceGuestHubEligible } from '../lib/guestHubEntry.mjs'
import { previewGuestHubLayout } from '../lib/invitationPreview.mjs'
import { readRegistrationDraft, saveRegistrationDraft, removeRegistrationDraft, restoreDraftAnswers, registrationBlocker } from '../lib/registrationDraft.mjs'
import GuestSelfCheckinLink from '../components/checkin/GuestSelfCheckinLink'
import ConventionGuestHub, { ConventionRegistration } from '../components/convention/ConventionReview'
import { ConventionCreative } from '../components/convention/ConventionCreative'
import PassLabels from '../components/PassLabels'
import FestioLogo from '../components/branding/FestioLogo'
import OrganizerContacts from '../components/invite/OrganizerContacts';
import { personalEnvelopeScope } from '../components/invitations/envelopePersonalization.mjs'
import EventWebsiteLink from '../components/guesthub/EventWebsiteLink'
import GuestSpeakers from '../components/guesthub/GuestSpeakers'
import { readDraftPreview, readDraftPreviewEvent } from '../components/design-studio/model.mjs'
import ProgrammeAudience from '../components/guesthub/ProgrammeAudience.jsx';
import { filterProgramme } from '../components/guesthub/programmeAudience.mjs';
import InvitationOpening, { shouldShowEnvelope, rememberEnvelope, envelopeVisitKey } from '../components/invitations/InvitationOpening'
import { useState, useEffect, useCallback, useRef } from 'react'
import confetti from 'canvas-confetti'
import { useParams } from 'react-router-dom'
import { api } from '../api'
import { useGuestPush } from '../hooks/useGuestPush'
import { parseUtc, fmtEventDateRange } from '../timeutil'
import { seatingTerm, seatTerm } from '../seatingTerm'
import { normalizePhone, phoneInputSettings } from '../lib/rsvpPhone.mjs'
import { eventBrandingKey, eventBrandingStyle } from '../lib/eventBranding.mjs'
import './GuestHubThemes.css'
import PublicTicketCheckout from '../components/PublicTicketCheckout'
import EventApp from '../components/guesthub/EventApp'
import WelcomeLanding from '../components/invite/WelcomeLanding'
import FoundingEditionLanding from '../components/invite/FoundingEditionLanding'
import GuestHubRecovery from '../components/invite/GuestHubRecovery'
import InvitationContactAccess from '../components/invite/InvitationContactAccess'
import PublicProgrammeEntry from '../components/invite/PublicProgrammeEntry'

// ── Invite page helpers ───────────────────────────────────────────────────────

/** Days remaining until event_date (event timezone-agnostic — counts calendar days). */
function daysUntil(isoDate) {
  if (!isoDate) return null
  const now = new Date()
  const target = new Date(isoDate)
  const diff = Math.ceil((target - now) / 86400000)
  return diff
}

/** A share-safe event URL that never includes a guest's capability token. */
function publicInviteUrl(event) {
  if (!event?.id || typeof window === 'undefined') return ''
  return `${window.location.origin}/invite/${encodeURIComponent(event.id)}`
}

/** Google Calendar deeplink for an event. */
function googleCalUrl(event) {
  const fmt = (d) => parseUtc(d).toISOString().replace(/[-:]/g, '').replace('.000', '')
  const start = fmt(event.event_date)
  const end   = event.event_end_date ? fmt(event.event_end_date) : fmt(new Date(parseUtc(event.event_date).getTime() + 2 * 3600000))
  const loc   = [event.venue_name, event.venue_address].filter(Boolean).join(', ')
  return `https://calendar.google.com/calendar/render?action=TEMPLATE` +
    `&text=${encodeURIComponent(event.name)}` +
    `&dates=${start}/${end}` +
    (loc ? `&location=${encodeURIComponent(loc)}` : '') +
    (event.description ? `&details=${encodeURIComponent(event.description.slice(0, 500))}` : '')
}

/** Download an ICS calendar file for the event. */
function downloadICS(event) {
  const fmt = (d) => parseUtc(d).toISOString().replace(/[-:]/g, '').replace('.000', '').replace('Z', 'Z')
  const start = fmt(event.event_date)
  const end   = event.event_end_date ? fmt(event.event_end_date) : fmt(new Date(parseUtc(event.event_date).getTime() + 2 * 3600000))
  const loc   = [event.venue_name, event.venue_address].filter(Boolean).join(', ')
  const ics = [
    'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Festio//EN', 'CALSCALE:GREGORIAN',
    'BEGIN:VEVENT',
    `DTSTART:${start}`, `DTEND:${end}`,
    `SUMMARY:${event.name.replace(/,/g, '\\,')}`,
    loc ? `LOCATION:${loc.replace(/,/g, '\\,')}` : '',
    event.description ? `DESCRIPTION:${event.description.slice(0, 500).replace(/\n/g, '\\n').replace(/,/g, '\\,')}` : '',
    `URL:${publicInviteUrl(event)}`,
    `UID:festio-${event.id}@festio.events`,
    'END:VEVENT', 'END:VCALENDAR',
  ].filter(Boolean).join('\r\n')
  const blob = new Blob([ics], { type: 'text/calendar' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `${event.name.replace(/[^a-z0-9]/gi, '_').toLowerCase()}.ics`
  a.click()
  URL.revokeObjectURL(a.href)
}

/** WhatsApp share URL. */
function whatsappShareUrl(text) {
  return `https://wa.me/?text=${encodeURIComponent(text)}`
}

// ── Theme definitions ─────────────────────────────────────────────────────────

// Fallback "Guest type" options for the additional-invitee repeater, used
// whenever an event has no rsvp_invitee_type_options override configured
// (Guests → Multi-invitee settings → Guest type options).
const DEFAULT_INVITEE_TYPES = ['Spouse/Partner', 'Child', 'Parent/Guardian', 'Sibling', 'Relative', 'Friend', 'Invited Guest', 'Teacher', 'School/Staff', 'VIP/Dignitary', 'Other']

const THEMES = {
  default: {
    bg: 'bg-gradient-to-br from-teal-50 to-cyan-100 dark:from-slate-900 dark:to-slate-800',
    card: 'bg-white/90 dark:bg-slate-800/90',
    header: 'bg-teal-600',
    accent: 'text-teal-700 dark:text-teal-300',
    btn: 'bg-teal-600 hover:bg-teal-700',
    border: 'border-teal-200 dark:border-teal-800',
    badge: 'bg-teal-50 text-teal-800 dark:bg-teal-900/30 dark:text-teal-200',
  },
  gold: {
    bg: 'bg-gradient-to-br from-amber-50 to-yellow-100 dark:from-stone-900 dark:to-stone-800',
    card: 'bg-white/90 dark:bg-stone-800/90',
    header: 'bg-amber-500',
    accent: 'text-amber-700 dark:text-amber-300',
    btn: 'bg-amber-500 hover:bg-amber-600',
    border: 'border-amber-200 dark:border-amber-800',
    badge: 'bg-amber-50 text-amber-800 dark:bg-amber-900/30 dark:text-amber-200',
  },
  rose: {
    bg: 'bg-gradient-to-br from-pink-50 to-rose-100 dark:from-slate-900 dark:to-rose-950',
    card: 'bg-white/90 dark:bg-slate-800/90',
    header: 'bg-rose-500',
    accent: 'text-rose-700 dark:text-rose-300',
    btn: 'bg-rose-500 hover:bg-rose-600',
    border: 'border-rose-200 dark:border-rose-800',
    badge: 'bg-rose-50 text-rose-800 dark:bg-rose-900/30 dark:text-rose-200',
  },
  midnight: {
    bg: 'bg-gradient-to-br from-slate-900 to-purple-950',
    card: 'bg-slate-800/90',
    header: 'bg-purple-700',
    accent: 'text-purple-300',
    btn: 'bg-purple-600 hover:bg-purple-700',
    border: 'border-purple-800',
    badge: 'bg-purple-900/50 text-purple-200',
  },
  forest: {
    bg: 'bg-gradient-to-br from-green-50 to-emerald-100 dark:from-stone-900 dark:to-emerald-950',
    card: 'bg-white/90 dark:bg-stone-800/90',
    header: 'bg-emerald-700',
    accent: 'text-emerald-700 dark:text-emerald-300',
    btn: 'bg-emerald-700 hover:bg-emerald-800',
    border: 'border-emerald-200 dark:border-emerald-800',
    badge: 'bg-emerald-50 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-200',
  },
  'iedpu-green-gold': {
    bg: 'bg-gradient-to-br from-emerald-50 to-amber-50 dark:from-emerald-950 dark:to-stone-950',
    card: 'bg-white/95 dark:bg-emerald-950/90',
    header: 'bg-amber-400 text-slate-950',
    accent: 'text-amber-700 dark:text-amber-300',
    btn: 'bg-amber-400 text-slate-950 hover:bg-amber-300',
    border: 'border-amber-200 dark:border-amber-700',
    badge: 'bg-amber-50 text-amber-900 dark:bg-amber-400/15 dark:text-amber-200',
  },
}

const EVENT_PALETTES = {
  // The IEDPU cover is deep green with gold ornamentation. Carry those two
  // colors through the page so controls stand apart from the green artwork.
  '8882c06c-9cd4-425d-902c-ac5833121454': {
    primary: '#064e3b',
    secondary: '#0b3327',
    accent: '#e3b341',
    background: '#061f18',
    surface: '#0b3327',
  },
}

// ── Helpers ───────────────────────────────────────────────────────────────────

// Render event times in the EVENT's timezone (passed from event.timezone), not
// the viewer's browser zone — otherwise a guest in another region sees a shifted
// time. Falls back to the viewer's zone only when the event has no tz set yet.
function fmtDate(iso, tz) {
  const d = parseUtc(iso)
  if (!d) return ''
  return d.toLocaleDateString(undefined, { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric', ...(tz && { timeZone: tz }) })
}

function fmtTime(iso, tz) {
  const d = parseUtc(iso)
  if (!d) return ''
  return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', ...(tz && { timeZone: tz, timeZoneName: 'short' }) })
}

function fmtLocalDateTime(value, tz) {
  const d = parseUtc(value)
  if (!d) return ''
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', ...(tz && { timeZone: tz }) })
}

function programSegmentState(segment, now = Date.now()) {
  if (['ended', 'ongoing', 'upcoming', 'scheduled'].includes(segment?.state)) return segment.state
  const startsAt = new Date(segment?.starts_at).getTime()
  const endsAt = segment?.ends_at ? new Date(segment.ends_at).getTime() : NaN
  if (Number.isFinite(endsAt) && endsAt <= now) return 'ended'
  if (segment?.active || (Number.isFinite(startsAt) && Number.isFinite(endsAt) && startsAt <= now && now < endsAt)) return 'ongoing'
  return 'upcoming'
}

const PASTED_URL_RE = /(https?:\/\/[^\s<]+|www\.[^\s<]+)/gi

function LinkifiedText({ text, color }) {
  return String(text || '').split(PASTED_URL_RE).map((part, index) => {
    if (!/^(https?:\/\/|www\.)/i.test(part)) return <span key={index}>{part}</span>
    const trailing = part.match(/[),.!?;:]+$/)?.[0] || ''
    const label = trailing ? part.slice(0, -trailing.length) : part
    const href = /^www\./i.test(label) ? `https://${label}` : label
    return <span key={index}>
      <a href={href} target="_blank" rel="noopener noreferrer" className="break-all font-semibold underline decoration-2 underline-offset-2 hover:opacity-80" style={{ color }}>
        {label}
      </a>{trailing}
    </span>
  })
}

function sessionSummary(session = {}) {
  const parts = []
  if (session.topic) parts.push(session.topic)
  if (session.date) parts.push(session.date)
  if (session.start_time || session.end_time) parts.push([session.start_time, session.end_time].filter(Boolean).join('-'))
  if (session.room) parts.push(session.room)
  if (session.speaker) parts.push(`Speaker: ${session.speaker}`)
  return parts.filter(Boolean).join(' · ')
}

function sessionWindowText(session = {}) {
  if (session.checkin_window_minutes === undefined || session.checkin_window_minutes === null || session.checkin_window_minutes === '') return ''
  return `Check-in opens ${session.checkin_window_minutes} min before this session.`
}

function roomAssignmentText(metadata = {}) {
  const assignment = metadata.room_assignment || {}
  const table = assignment.table_name || assignment.table_group_name || ''
  const seat = assignment.seat_number ? `Seat ${assignment.seat_number}` : ''
  return [table, seat].filter(Boolean).join(' · ')
}

function isGenericEventName(value) {
  const name = (value || '').trim().toLowerCase()
  return !name || ['event', 'e-event', 'new event', 'untitled event', 'test event'].includes(name)
}

function eventTitle(event) {
  const name = (event?.name || '').trim()
  if (!isGenericEventName(name)) return name
  const text = `${event?.description || ''} ${event?.invite_message || ''}`.toLowerCase()
  if (text.includes('birthday')) return 'Birthday Celebration'
  return 'Special Celebration'
}

function venueText(event) {
  const name = event?.venue_name || event?.venue || event?.location || ''
  const address = event?.venue_address || event?.address || ''
  if (name && address && name !== address) return `${name} · ${address}`
  return name || address
}

function hostText(event) {
  const host = event?.host_name || event?.organizer_name || event?.couples_name || ''
  return isGenericEventName(host) ? '' : host
}

function deadlineText(event) {
  return event?.rsvp_deadline ? fmtDate(event.rsvp_deadline, event?.timezone) : ''
}

function scrollToRsvp() {
  document.getElementById('rsvp')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function designColors(theme, event) {
  return { ...(theme?.colors || {}), ...(EVENT_PALETTES[event?.id] || {}) }
}

function inviteTheme(event) {
  return EVENT_PALETTES[event?.id] ? 'iedpu-green-gold' : (event?.invite_theme || 'default')
}

// font_pairing has been a real, saveable field since the original template
// catalog (design-service/app/catalog.py), and Design Studio's "Apply
// palette" (FestioHub styles) already writes it — but until now nothing on
// this page ever read it back: it only ever reached design-service's flyer
// PNG renderer. Ten new visual themes with the same generic system font
// would have looked identical to each other beyond color, so this is a real
// gap worth closing, not just for these — any event with a font_pairing set
// benefits.
const FONT_STACKS = {
  'modern-sans': "'Inter', -apple-system, 'Segoe UI', sans-serif",
  'classic-serif': "Georgia, 'Times New Roman', serif",
  'elegant-serif': "'Cormorant Garamond', Georgia, serif",
  'display-rounded': "'Nunito', -apple-system, 'Segoe UI', sans-serif",
  'bold-sans': "'Space Grotesk', -apple-system, 'Segoe UI', sans-serif",
}
function designFontFamily(theme) {
  return FONT_STACKS[theme?.font_pairing] || FONT_STACKS['modern-sans']
}

function designCover(theme, event) {
  // cover_image_url is an explicit photo upload (uploadFlyerPhoto in Design
  // Studio) — it should always win. flyer_image_url is only a fallback: it
  // can be a real rendered flyer, but can also just be a template's stock
  // preview thumbnail left over from picking a flyer template without ever
  // rendering/applying one (chooseFlyerTemplate in the legacy Design Studio
  // sets it to the template's preview image as a provisional placeholder).
  // Letting that placeholder outrank an actual uploaded photo meant an
  // organizer's own photo could never appear on the live guest page.
  return theme?.cover_image_url || theme?.flyer_image_url || event?.invite_cover_image || ''
}

function themedPageBackground(colors) {
  if (!colors?.background) return undefined
  const accent = colors.accent || '#14b8a6'
  const surface = colors.surface || '#0f172a'
  return {
    background: `radial-gradient(circle at 18% 0%, ${accent}38, transparent 36rem), linear-gradient(140deg, ${colors.background} 0%, ${surface} 52%, ${colors.background} 100%)`,
  }
}

// Hero-only fallback for events with no uploaded cover photo. Several of the
// 10 GuestHub color presets carry their real identity in `primary` (Coastal
// Club's navy, Verdant's forest green, Haze's pink) rather than in
// `background`/`surface` (often just a light neutral) — themedPageBackground()
// alone renders those as a washed-out neutral hero instead of the template's
// actual mood. Fades primary/accent to near-black instead, matching the
// "no photo yet" placeholder look used in the GuestHub template previews.
function heroFallbackBackground(colors) {
  const base = colors?.primary || colors?.accent
  if (!base) return { background: 'linear-gradient(145deg, #0f172a 0%, #113f46 52%, #14b8a6 100%)' }
  const glow = colors?.accent || base
  return {
    background: `radial-gradient(120% 100% at 80% 0%, ${glow}40, transparent 60%), linear-gradient(160deg, ${base} 0%, #0a0a0a 100%)`,
  }
}

function hexToRgb(hex) {
  const clean = String(hex || '').replace('#', '').trim()
  if (!/^[0-9a-f]{6}$/i.test(clean)) return null
  return {
    r: parseInt(clean.slice(0, 2), 16),
    g: parseInt(clean.slice(2, 4), 16),
    b: parseInt(clean.slice(4, 6), 16),
  }
}

function isLightColor(hex) {
  const rgb = hexToRgb(hex)
  if (!rgb) return false
  return ((rgb.r * 299) + (rgb.g * 587) + (rgb.b * 114)) / 1000 > 170
}

function readableTone(colors = {}) {
  const background = colors.background || '#07111f'
  const surface = colors.surface || '#0f172a'
  const light = isLightColor(background) && isLightColor(surface)
  return {
    background,
    surface,
    accent: colors.accent || '#14b8a6',
    primary: colors.primary || (light ? '#0f172a' : '#ffffff'),
    text: light ? '#0f172a' : '#ffffff',
    muted: light ? '#475569' : '#cbd5e1',
    label: light ? '#64748b' : '#94a3b8',
    panel: light ? 'rgba(255,255,255,.86)' : 'rgba(255,255,255,.08)',
    panelStrong: light ? 'rgba(255,255,255,.94)' : 'rgba(15,23,42,.42)',
    chip: light ? 'rgba(15,23,42,.07)' : 'rgba(255,255,255,.10)',
    border: light ? 'rgba(15,23,42,.12)' : 'rgba(255,255,255,.12)',
    shadow: light ? 'rgba(15,23,42,.16)' : 'rgba(0,0,0,.28)',
  }
}

function PrimaryButton({ children, className = '', ...props }) {
  return (
    <button
      {...props}
      className={`inline-flex min-h-14 items-center justify-center rounded-2xl bg-teal-400 px-7 py-3.5 text-base font-extrabold text-slate-950 shadow-xl shadow-teal-950/25 transition hover:-translate-y-0.5 hover:bg-teal-300 hover:shadow-2xl hover:shadow-teal-950/30 focus:outline-none focus:ring-4 focus:ring-teal-300/35 disabled:pointer-events-none disabled:opacity-55 ${className}`}
    >
      {children}
    </button>
  )
}

function SecondaryButton({ children, className = '', ...props }) {
  return (
    <button
      {...props}
      className={`inline-flex min-h-14 items-center justify-center rounded-2xl border border-white/15 bg-white/[0.08] px-7 py-3.5 text-base font-bold text-white transition hover:-translate-y-0.5 hover:bg-white/[0.14] focus:outline-none focus:ring-4 focus:ring-teal-300/25 disabled:pointer-events-none disabled:opacity-55 ${className}`}
    >
      {children}
    </button>
  )
}

function mapUrl(address) {
  return address ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(address)}` : ''
}

// A question with depends_on_question_id set is only shown (and only
// enforced as required) once the referenced question's current answer
// equals depends_on_value — keep in sync with the same check server-side
// in backend/app/routers/invite.py's _require_questions_answered.
function questionConditionMet(question, answers) {
  if (!question.depends_on_question_id) return true
  return (answers[question.depends_on_question_id] || '') === (question.depends_on_value || '')
}

function externalUrl(value) {
  const text = String(value || '').trim()
  if (!text) return ''
  const candidate = /^https?:\/\//i.test(text) ? text : `https://${text}`
  try {
    const url = new URL(candidate)
    return ['http:', 'https:'].includes(url.protocol) ? url.toString() : ''
  } catch {
    return ''
  }
}

const DEFAULT_PAGE_CONFIG = {
  hero: { showWelcomeLabel: true, showTitle: true, showHost: true, overlayOpacity: 55, focusX: 50, focusY: 20, imageSize: 480, imageFit: 'cover' },
  organizer: { show: true, label: 'Organized by' },
  details: { showVenue: true, showHotel: true, showHost: true, showAdmission: true },
  about: { show: true, ctaLabel: '' },
}

function publicPageConfig(config = {}) {
  return {
    hero: { ...DEFAULT_PAGE_CONFIG.hero, ...(config.hero || {}) },
    organizer: { ...DEFAULT_PAGE_CONFIG.organizer, ...(config.organizer || {}) },
    details: { ...DEFAULT_PAGE_CONFIG.details, ...(config.details || {}) },
    about: { ...DEFAULT_PAGE_CONFIG.about, ...(config.about || {}) },
  }
}

function DetailRow({ icon, label, value, tone, href }) {
  if (!value) return null
  const t = tone || readableTone()
  return (
    <div className="flex gap-3 rounded-2xl border p-4" style={{ background: t.panel, borderColor: t.border, color: t.text }}>
      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-lg" style={{ background: `${t.accent}22` }} aria-hidden="true">{icon}</span>
      <div>
        <div className="text-xs font-extrabold uppercase tracking-[0.16em]" style={{ color: t.label }}>{label}</div>
        {href ? <a href={href} target="_blank" rel="noopener noreferrer" className="mt-1 block text-sm font-semibold leading-relaxed underline decoration-2 underline-offset-2 hover:opacity-80 sm:text-[15px]" style={{ color: t.accent }}>{value}</a>
          : <div className="mt-1 text-sm font-semibold leading-relaxed sm:text-[15px]" style={{ color: t.text }}>{value}</div>}
      </div>
    </div>
  )
}

// ── Question input components ──────────────────────────────────────────────────

function QuestionField({ question, value, onChange, feedback = '', multiline = false }) {
  const fieldId = `rsvp-question-${question.id}`
  const Field = multiline ? 'textarea' : 'input'
  const baseInput = 'w-full min-h-12 rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-950 placeholder-slate-400 focus:outline-none focus:ring-4 focus:ring-teal-300/20'

  if (question.question_type === 'boolean') {
    return (
      <label className="flex items-center gap-3 cursor-pointer select-none">
        <input
          type="checkbox"
          checked={value === 'yes'}
          onChange={(e) => onChange(e.target.checked ? 'yes' : 'no')}
          className="h-5 w-5 accent-teal-500"
        />
        <span className="text-sm font-semibold text-slate-800">{question.question}</span>
        {question.is_required && <span className="text-red-500 text-xs" aria-label="required">*</span>}
      </label>
    )
  }

  if (question.question_type === 'select') {
    let options = []
    try { options = JSON.parse(question.options || '[]') } catch { /* noop */ }
    return (
      <div>
        <label htmlFor={fieldId} className="rsvp-question-label mb-2 block text-sm font-bold text-slate-700">
          {question.question}
          {question.is_required && <span className="ml-1 text-red-500" aria-label="required">*</span>}
        </label>
        <select
          id={fieldId} aria-invalid={!!feedback} aria-describedby={feedback ? `${fieldId}-feedback` : undefined} ref={el => el?.setCustomValidity(feedback)}
          value={value || ''}
          onChange={(e) => onChange(e.target.value)}
          className={baseInput}
          required={question.is_required}
        >
          <option value="">Select an option</option>
          {options.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
        {feedback && <p id={`${fieldId}-feedback`} role="alert" className="rsvp-eligibility-error">{feedback}</p>}
      </div>
    )
  }

  // default: text
  return (
    <div>
      <label htmlFor={fieldId} className="rsvp-question-label mb-2 block text-sm font-bold text-slate-700">
        {question.question}
        {question.is_required && <span className="ml-1 text-red-500" aria-label="required">*</span>}
      </label>
      <Field
        id={fieldId}
        type={multiline ? undefined : "text"}
        rows={multiline ? 3 : undefined}
        value={value || ''}
        onChange={(e) => onChange(e.target.value)}
        className={baseInput}
        placeholder="Your answer"
        required={question.is_required}
      />
    </div>
  )
}

// ── RSVP form ─────────────────────────────────────────────────────────────────

// Shipping address + per-shipment size selectors for the logistics add-on.
// Rendered only when the invite payload includes a `shipping` block.
function ShippingSection({ shipping, addr, setAddr, sizes, setSizes, inputCls, accent }) {
  if (!shipping) return null
  const sa = (k) => (e) => setAddr((p) => ({ ...p, [k]: e.target.value }))
  const withSize = (shipping.shipments || []).filter((s) => s.collect_size)
  return (
    <div className="space-y-3 pt-1">
      <div className={`text-xs font-extrabold uppercase tracking-[0.18em] ${accent}`}>Shipping details</div>
      <p className="-mt-1 text-sm text-slate-500">Where should we ship your item(s)?</p>
      <input className={inputCls} placeholder="Street address" value={addr.ship_address1 || ''} onChange={sa('ship_address1')} />
      <input className={inputCls} placeholder="Apartment, suite (optional)" value={addr.ship_address2 || ''} onChange={sa('ship_address2')} />
      <div className="grid grid-cols-2 gap-3">
        <input className={inputCls} placeholder="City" value={addr.ship_city || ''} onChange={sa('ship_city')} />
        <input className={inputCls} placeholder="State / Region" value={addr.ship_state || ''} onChange={sa('ship_state')} />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <input className={inputCls} placeholder="Postal code" value={addr.ship_postal || ''} onChange={sa('ship_postal')} />
        <input className={inputCls} placeholder="Country" value={addr.ship_country || ''} onChange={sa('ship_country')} />
      </div>
      {withSize.map((s) => (
        <div key={s.shipment_id}>
          <label className="mb-2 block text-sm font-bold text-slate-700">{s.name} size</label>
          {s.size_options?.length ? (
            <select className={inputCls} value={sizes[s.shipment_id] || ''} onChange={(e) => setSizes((p) => ({ ...p, [s.shipment_id]: e.target.value }))}>
              <option value="">Select a size</option>
              {s.size_options.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          ) : (
            <input className={inputCls} value={sizes[s.shipment_id] || ''} onChange={(e) => setSizes((p) => ({ ...p, [s.shipment_id]: e.target.value }))} placeholder="Your size" />
          )}
        </div>
      ))}
    </div>
  )
}

function SmsConsentCheckbox({ checked, onChange, disabled = false }) {
  return (
    <label className="flex gap-3 rounded-2xl border border-teal-100 bg-teal-50 px-4 py-3 text-xs leading-relaxed text-slate-700">
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-1 h-5 w-5 shrink-0 accent-teal-600"
      />
      <span>
        I agree to receive SMS/text and WhatsApp messages from Festio for this event, including my invitation or
        ticket link, QR pass, RSVP updates, check-in confirmation, seating updates, session reminders, and other
        event-service notifications. Message frequency varies by event. Message and data rates may apply. Reply
        HELP for help. Reply STOP to opt out at any time. Consent is not required to buy goods or services. View
        our <a href="/privacy" target="_blank" rel="noreferrer" className="font-bold text-teal-700 underline">Privacy Policy</a>.
      </span>
    </label>
  )
}

function RSVPForm({ event, theme, onConfirmed, tone, dWording = {}, guidedFlow = false }) {
  const t = THEMES[theme] || THEMES.default
  // Pre-fill from ?first_name=&last_name=&email= when present — used by a
  // private Calendar link for a contact who hasn't registered for this event
  // yet (see CalendarPage.jsx). Absent on ordinary traffic, so this is a
  // no-op for the existing open-RSVP flow.
  const [form, setForm] = useState(() => {
    const params = new URLSearchParams(window.location.search)
    return {
      first_name: params.get('first_name') || '',
      last_name: params.get('last_name') || '',
      email: params.get('email') || '',
      phone: '',
    }
  })
  const [smsConsent, setSmsConsent] = useState(false)
  const [choice, setChoice] = useState(event.rsvp_landing_layout === 'welcome' ? 'yes' : '')
  const [answers, setAnswers] = useState({})
  const emptyInvitee = () => ({ first_name: '', last_name: '', relationship: '', phone: '', email: '', guest_type: (event.rsvp_invitee_type_options?.length ? event.rsvp_invitee_type_options : DEFAULT_INVITEE_TYPES)[0], age_group: '', notes: '', is_junior: false, pickup_authorized_by_invitee_indices: [] })
  const [invitees, setInvitees] = useState([])
  const [shipAddr, setShipAddr] = useState({})
  const [sizes, setSizes] = useState({})
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [registrationStep, setRegistrationStep] = useState('details')
  const formRef = useRef(null)
  const learning = event.registration_profile === 'adult_learning'
  const [savedDraft, setSavedDraft] = useState(() => {
    if (!learning) return null
    try { return readRegistrationDraft(window.localStorage,event.id) } catch { return null }
  })
  const [draftStatus,setDraftStatus] = useState('')
  function saveDraft() {
    try {
      setSavedDraft(saveRegistrationDraft(window.localStorage,event.id,{form,answers,smsConsent}))
      setDraftStatus('Draft saved on this device for 7 days. You have not registered yet.')
    } catch { setDraftStatus('This browser could not save your draft. Keep this page open or copy your answers before leaving.') }
  }
  function resumeDraft() {
    let draft
    try { draft = readRegistrationDraft(window.localStorage,event.id) } catch { /* unavailable storage */ }
    if (!draft) { setSavedDraft(null);setDraftStatus('This draft has expired or is no longer available.');return }
    setForm(draft.form);setAnswers(restoreDraftAnswers(draft,event.questions));setSmsConsent(draft.smsConsent===true);setRegistrationStep('details');setError('')
    setDraftStatus('Draft restored. Review your details and permissions before confirming registration.')
  }
  function deleteDraft() {
    let removed = false
    try { removed = removeRegistrationDraft(window.localStorage,event.id) } catch { /* unavailable storage */ }
    if (removed) { setSavedDraft(null);setDraftStatus('Saved draft deleted from this device.') }
    else setDraftStatus('This browser could not delete the saved draft. Clear this site’s storage in your browser settings.')
  }

  const set = (k) => (e) => setForm((p) => ({ ...p, [k]: e.target.value }))
  const multiInvitee = !!event.rsvp_multi_invitee_enabled
  const rawDefaultInviteeLimit = event.rsvp_multi_invitee_limit ?? 10
  const defaultInviteeLimit = Math.max(0, Math.min(Number(rawDefaultInviteeLimit) || 0, 100))
  const inviteeLimitRules = event.rsvp_multi_invitee_limit_rules || {}
  const inviteeLimitRuleEntries = Object.entries(inviteeLimitRules)
    .map(([label, limit]) => [label, Math.max(0, Math.min(Number(limit) || 0, 100))])
    .filter(([label]) => String(label || '').trim())
  const categoryQuestion = multiInvitee && inviteeLimitRuleEntries.length
    ? (event.questions || []).find((q) => /category|allowance|submitter role/i.test(q.question || '') && q.question_type === 'select')
    : null
  const selectedCategory = categoryQuestion ? (answers[categoryQuestion.id] || '') : ''
  const matchedCategoryRule = inviteeLimitRuleEntries.find(([label]) => label.toLowerCase() === selectedCategory.toLowerCase())
  const inviteeLimit = matchedCategoryRule ? matchedCategoryRule[1] : defaultInviteeLimit
  const selectedCategoryKey = selectedCategory.trim().toLowerCase()
  const isSingleInvitedGuestCategory = /\bindividual\b|\bsingle\b/.test(selectedCategoryKey) && /invited guest|guest/.test(selectedCategoryKey)
  const additionalInviteeLimit = isSingleInvitedGuestCategory ? 0 : inviteeLimit
  const needsInviteeCategory = Boolean(categoryQuestion && !selectedCategory)
  const acceptsAdditionalInvitees = !needsInviteeCategory && additionalInviteeLimit > 0
  const submitterOnlyCategory = !needsInviteeCategory && additionalInviteeLimit <= 0
  const collectEmail = event.rsvp_collect_email !== false
  const collectPhone = event.rsvp_collect_phone !== false
  // Per-field required flags (default: submitter email required, all else optional).
  const emailRequired = collectEmail && (event.rsvp_email_required !== false)
  const phoneRequired = collectPhone && !!event.rsvp_phone_required
  const inviteeEmailRequired = collectEmail && !!event.rsvp_invitee_email_required
  const inviteePhoneRequired = collectPhone && !!event.rsvp_invitee_phone_required
  const inviteeTypes = event.rsvp_invitee_type_options?.length
    ? event.rsvp_invitee_type_options
    : DEFAULT_INVITEE_TYPES

  function advanceRegistration(nextStep) {
    if (nextStep === 'review' && registrationBlocker(event,answers)) return
    const activeSection = formRef.current?.querySelector(`[data-registration-step="${registrationStep}"]`)
    const invalid = activeSection?.querySelector(':invalid')
    if (invalid) {
      invalid.reportValidity()
      return
    }
    setRegistrationStep(nextStep)
    formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  useEffect(() => {
    if (additionalInviteeLimit <= 0) {
      setInvitees([])
      return
    }
    setInvitees((rows) => {
      if (rows.length > additionalInviteeLimit) return rows.slice(0, additionalInviteeLimit)
      return rows
    })
  }, [additionalInviteeLimit])

  function setInvitee(index, key, value) {
    setInvitees((rows) => rows.map((row, i) => (i === index
      ? { ...row, [key]: value, ...(key === 'guest_type' ? { relationship: '' } : {}) }
      : row)))
  }

  function addInvitee() {
    setInvitees((rows) => rows.length >= additionalInviteeLimit ? rows : [
      ...rows,
      emptyInvitee(),
    ])
  }

  function removeInvitee(index) {
    setInvitees((rows) => rows.filter((_, i) => i !== index))
  }

  async function handleSubmit(e) {
    e.preventDefault()
    if (learning && guidedFlow && registrationStep !== 'review') { advanceRegistration(registrationStep === 'details' ? 'guests' : 'review');return }
    setError('')
    const blocked = registrationBlocker(event,answers)
    if (blocked) { setError(blocked.message);setRegistrationStep('guests');return }
    setLoading(true)
    try {
      const path = event.rsvp_token
        ? `/api/invite/link/${event.rsvp_token}/rsvp`
        : `/api/invite/${event.id}/rsvp`
      const res = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          first_name: form.first_name.trim(),
          last_name: form.last_name.trim(),
          email: form.email.trim(),
          phone: normalizePhone(form.phone, event) || undefined,
          sms_consent: Boolean(form.phone.trim() && smsConsent),
          whatsapp_consent: Boolean(form.phone.trim() && smsConsent),
          answers,
          invitees: multiInvitee && acceptsAdditionalInvitees
            ? (() => {
                // Checkbox-selected pickup-authorization indices are against the
                // on-screen `invitees` array, but empty rows are dropped before
                // submitting — remap screen-index -> submitted-index here so
                // references stay correct (and drop any that pointed at a
                // filtered-out/empty row).
                const kept = invitees
                  .map((row, origIndex) => ({ row, origIndex }))
                  .filter(({ row }) => row.first_name.trim() || row.last_name.trim() || row.phone.trim() || row.email.trim())
                const indexMap = new Map(kept.map(({ origIndex }, newIndex) => [origIndex, newIndex]))
                return kept.map(({ row }, newIndex) => ({
                  first_name: row.first_name.trim(),
                  last_name: row.last_name.trim(),
                  relationship: row.guest_type.trim().toLowerCase() === 'other' ? row.relationship.trim() : row.guest_type,
                  phone: normalizePhone(row.phone, event) || undefined,
                  email: row.email.trim() || undefined,
                  guest_type: row.guest_type,
                  age_group: row.age_group || undefined,
                  notes: row.notes.trim() || undefined,
                  is_junior: !!row.is_junior,
                  pickup_authorized_by_invitee_indices: event.junior_guardian_handoff_enabled
                    ? (row.pickup_authorized_by_invitee_indices || [])
                        .map((origIdx) => indexMap.get(origIdx))
                        .filter((idx) => idx !== undefined && idx !== newIndex)
                    : undefined,
                }))
              })()
            : [],
          shipping_address: event.shipping ? shipAddr : undefined,
          sizes: event.shipping ? sizes : undefined,
        }),
      })
      const data = await res.json().catch(() => null)
      if (!res.ok) throw new Error(data?.detail || 'Something went wrong — please try again.')
      if (learning) { try { removeRegistrationDraft(window.localStorage,event.id) } catch { /* optional browser storage */ } }
      onConfirmed(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const inputCls = 'w-full min-h-12 rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-950 placeholder-slate-400 focus:outline-none focus:ring-4 focus:ring-teal-300/20'

  return (
    <div className="gh-panel space-y-5">
      {event.rsvp_landing_layout !== 'welcome' && <div>
        <h2 className="text-2xl font-extrabold text-slate-950">{multiInvitee ? (dWording.multiInviteeHeading || 'Register yourself and your guests') : 'Will you be attending?'}</h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-500">
          {multiInvitee
            ? (dWording.multiInviteeSubheading || `Complete your registration to receive an individual Festio Pass for every registered attendee${event.rsvp_require_approval ? ', pending review' : ''}.`)
            : 'Let the host know so they can prepare your spot and Festio Pass.'}
        </p>
      </div>}

      <div className={`grid gap-3 sm:grid-cols-2 ${event.rsvp_landing_layout === 'welcome' ? 'rw-attendance' : ''}`}>
        <button
          type="button"
          onClick={() => setChoice('yes')}
          className={`rounded-2xl border p-4 text-left transition focus:outline-none focus:ring-4 focus:ring-teal-300/20 ${choice === 'yes' ? 'border-teal-400 bg-teal-50 shadow-lg shadow-teal-950/5' : 'border-slate-200 bg-white hover:border-teal-200 hover:bg-slate-50'}`}
          style={choice === 'yes' && tone?.accent ? { borderColor: tone.accent, background: `${tone.accent}14` } : undefined}
        >
          <div className="text-lg font-extrabold text-slate-950">Yes, I'll be there</div>
          <div className="mt-1 text-sm text-slate-500">Confirm my RSVP</div>
        </button>
        <button
          type="button"
          onClick={() => setChoice('no')}
          className={`rounded-2xl border p-4 text-left transition focus:outline-none focus:ring-4 focus:ring-teal-300/20 ${choice === 'no' ? 'border-slate-400 bg-slate-100' : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50'}`}
        >
          <div className="text-lg font-extrabold text-slate-950">Sorry, I can't make it</div>
          <div className="mt-1 text-sm text-slate-500">No ticket needed</div>
        </button>
      </div>

      {choice === 'no' && (
        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm leading-relaxed text-slate-600">
          Thanks for letting the host know. This shared RSVP page does not collect declined responses, so there is nothing else to submit here.
        </div>
      )}

      {choice === 'yes' && (
        <form ref={formRef} onSubmit={handleSubmit} className={`space-y-5 ${guidedFlow ? 'guided-rsvp-form' : ''} ${learning ? 'adult-learning-form' : ''}`}>
          {learning && <section className="rsvp-draft-tools" aria-label="Registration draft"><div><button type="button" onClick={saveDraft}>Save draft</button>{savedDraft && <><button type="button" onClick={resumeDraft}>Resume saved draft</button><button type="button" onClick={deleteDraft}>Delete saved draft</button></>}</div><p>Optional. Save your details and answers only on this device for 7 days. Avoid saving on a shared device. No registration or email is sent. Use Save draft again after making changes.</p>{draftStatus && <p role="status">{draftStatus}</p>}</section>}
          {guidedFlow && (
            <nav className="guided-registration-steps" aria-label="Registration progress">
              {['details', 'guests', 'review'].map((step, index) => (
                <button key={step} type="button" className={registrationStep === step ? 'current' : ['details', 'guests', 'review'].indexOf(registrationStep) > index ? 'done' : ''} onClick={() => index < ['details', 'guests', 'review'].indexOf(registrationStep) && setRegistrationStep(step)}>
                  <i>{['details', 'guests', 'review'].indexOf(registrationStep) > index ? '✓' : index + 1}</i>{step === 'details' ? 'Your details' : step === 'guests' ? (event.registration_profile === 'adult_learning' ? 'Your curiosity' : 'Family / Guests') : 'Review'}
                </button>
              ))}
            </nav>
          )}
          <fieldset data-registration-step="details" disabled={guidedFlow && registrationStep !== 'details'} hidden={guidedFlow && registrationStep !== 'details'} className="space-y-5">
          {guidedFlow && <div className="guided-step-heading"><span>Step 1</span><h3>Your Details</h3><p>Tell us who is registering for this event.</p></div>}
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-2 block text-sm font-bold text-slate-700">{dWording.firstNameLabel || (multiInvitee ? 'Submitter first name' : 'First name')} <span className="text-red-500">*</span></label>
              <input required value={form.first_name} onChange={set('first_name')} className={inputCls} placeholder="Jane" />
            </div>
            <div>
              <label className="mb-2 block text-sm font-bold text-slate-700">{dWording.lastNameLabel || (multiInvitee ? 'Submitter last name' : 'Last name')} <span className="text-red-500">*</span></label>
              <input required value={form.last_name} onChange={set('last_name')} className={inputCls} placeholder="Smith" />
            </div>
          </div>

          {collectEmail && (
            <div>
              <label className="mb-2 block text-sm font-bold text-slate-700">{dWording.emailLabel || (multiInvitee ? 'Submitter email' : 'Email')} {emailRequired ? <span className="text-red-500">*</span> : <span className="text-slate-400">(optional)</span>}</label>
              <input required={emailRequired} type="email" value={form.email} onChange={set('email')} className={inputCls} placeholder="jane@example.com" />
            </div>
          )}

          {collectPhone && (
            <div>
              <label className="mb-2 block text-sm font-bold text-slate-700">{dWording.phoneLabel || (multiInvitee ? 'Submitter phone' : 'Phone')} {phoneRequired ? <span className="text-red-500">*</span> : <span className="text-slate-400">(optional)</span>}</label>
              <input required={phoneRequired} type="tel" value={form.phone} onChange={set('phone')} className={inputCls} placeholder={phoneInputSettings(event).placeholder} />
              <p className="mt-1 text-xs text-slate-500">{phoneInputSettings(event).helpText}</p>
            </div>
          )}

          {event.rsvp_collect_phone && form.phone.trim() && (
            <SmsConsentCheckbox checked={smsConsent} onChange={setSmsConsent} disabled={loading} />
          )}
          {guidedFlow && <button type="button" className="guided-next" onClick={() => advanceRegistration('guests')}>{event.registration_profile === 'adult_learning' ? 'Continue to your curiosity' : 'Continue to Family / Guests →'}</button>}
          </fieldset>

          <fieldset data-registration-step="guests" disabled={guidedFlow && registrationStep !== 'guests'} hidden={guidedFlow && registrationStep !== 'guests'} className="space-y-5">
          {guidedFlow && <div className="guided-step-heading"><span>Step 2</span><h3>{event.registration_profile === 'adult_learning' ? 'Your curiosity' : 'Family / Guests'}</h3><p>{event.registration_profile === 'adult_learning' ? 'Confirm eligibility, share what interests you and choose your optional permissions.' : 'Add anyone attending with you, then answer the event questions.'}</p></div>}
          {multiInvitee && (
            <div className="space-y-4 rounded-3xl border border-slate-200 bg-slate-50 p-4">
              <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-relaxed text-amber-800">
                {dWording.registrantNote || `The primary registrant will receive an individual Festio Pass ${event.rsvp_require_approval ? 'after approval' : 'right away'}. Please add every spouse, child or invited guest attending with you below.`}
              </div>
              {categoryQuestion && (
                <div className="rounded-2xl border border-teal-100 bg-white p-4">
                  <label className="mb-2 block text-sm font-bold text-slate-700">
                    {dWording.registrantCategoryLabel || 'Registrant category'} <span className="text-red-500">*</span>
                  </label>
                  <select
                    required
                    value={selectedCategory}
                    onChange={(e) => setAnswers((p) => ({ ...p, [categoryQuestion.id]: e.target.value }))}
                    className={inputCls}
                  >
                    <option value="">Select category</option>
                    {inviteeLimitRuleEntries.map(([label, limit]) => {
                      const labelKey = label.trim().toLowerCase()
                      const singleGuest = /\bindividual\b|\bsingle\b/.test(labelKey) && /invited guest|guest/.test(labelKey)
                      const effectiveLimit = singleGuest ? 0 : limit
                      return (
                      <option key={label} value={label}>
                        {dWording.hideCategoryGuestCount
                          ? label
                          : effectiveLimit <= 0
                          ? `${label} - submitter only`
                          : `${label} - up to ${effectiveLimit} additional guest${effectiveLimit === 1 ? '' : 's'}`}
                      </option>
                    )})}
                  </select>
                  <p className="mt-2 text-xs text-slate-500">
                    The number of additional guests is gated by this category and will also be checked before submission.
                  </p>
                </div>
              )}
              {submitterOnlyCategory && (
                <div className="rounded-2xl border border-teal-100 bg-white px-4 py-3 text-sm leading-relaxed text-slate-600">
                  This category is for the submitter only. No additional guest details are needed.
                </div>
              )}
              {acceptsAdditionalInvitees && (
                <>
                  <div className="flex items-center justify-between gap-3">
                <div>
                  <div className={`text-xs font-extrabold uppercase tracking-[0.18em] ${t.accent}`}>{dWording.additionalGuestsHeading || 'Family Members and Additional Guests'}</div>
                  <p className="mt-1 text-xs text-slate-500">
                    {needsInviteeCategory
                      ? 'Select a registrant category to see how many additional guests are allowed.'
                      : (dWording.additionalGuestsNote || 'You may add your family members and invited guests below.')}
                  </p>
                </div>
                <button type="button" onClick={addInvitee} disabled={needsInviteeCategory || invitees.length >= additionalInviteeLimit}
                  className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-bold text-slate-700 disabled:cursor-not-allowed disabled:opacity-50">
                  Add additional guest
                </button>
                  </div>
                  {invitees.map((row, index) => {
                const rowContactExempt = (event.rsvp_invitee_contact_exempt_types || []).includes(row.guest_type)
                const rowPhoneRequired = inviteePhoneRequired && !rowContactExempt
                const rowEmailRequired = inviteeEmailRequired && !rowContactExempt
                // A row is only "started" once the guest has entered something for it — an
                // untouched row (e.g. the default blank one) must stay optional so submitters
                // with no additional guests to add can still submit the form.
                const rowStarted = !!(row.first_name.trim() || row.last_name.trim() || row.phone.trim() || row.email.trim() || row.relationship.trim() || row.notes.trim())
                const rowNameRequired = rowStarted || invitees.length > 1
                return (
                <div key={index} className="rounded-2xl border border-slate-200 bg-white p-4">
                  <div className="mb-3 flex items-center justify-between">
                    <div className="text-sm font-extrabold text-slate-800">Invitee {index + 1}</div>
                    {invitees.length > 0 && (
                      <button type="button" onClick={() => removeInvitee(index)} className="text-xs font-bold text-red-500">Remove</button>
                    )}
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-xs font-bold text-slate-600">First name {rowNameRequired ? <span className="text-red-500">*</span> : <span className="text-slate-400">(optional)</span>}</label>
                      <input required={rowNameRequired} value={row.first_name} onChange={(e) => setInvitee(index, 'first_name', e.target.value)} className={inputCls} placeholder="Invitee first name" />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-bold text-slate-600">Last name {rowNameRequired ? <span className="text-red-500">*</span> : <span className="text-slate-400">(optional)</span>}</label>
                      <input required={rowNameRequired} value={row.last_name} onChange={(e) => setInvitee(index, 'last_name', e.target.value)} className={inputCls} placeholder="Invitee last name" />
                    </div>
                    <div>
                      <label htmlFor={`invitee-role-${index}`} className="mb-1 block text-xs font-bold text-slate-600">Relationship / role</label>
                      <select id={`invitee-role-${index}`} value={row.guest_type} onChange={(e) => setInvitee(index, 'guest_type', e.target.value)} className={inputCls}>
                        {inviteeTypes.map((type) => <option key={type} value={type}>{type}</option>)}
                      </select>
                    </div>
                    {event.rsvp_invitee_age_options?.length > 0 && (
                    <div>
                      <label className="mb-1 block text-xs font-bold text-slate-600">Age group</label>
                      <select value={row.age_group} onChange={(e) => setInvitee(index, 'age_group', e.target.value)} className={inputCls}>
                        <option value="">Select age group</option>
                        {event.rsvp_invitee_age_options.map((age) => <option key={age} value={age}>{age}</option>)}
                      </select>
                    </div>
                    )}
                    {row.guest_type.trim().toLowerCase() === 'other' && <div>
                      <label htmlFor={`invitee-other-role-${index}`} className="mb-1 block text-xs font-bold text-slate-600">Please specify relationship / role</label>
                      <input id={`invitee-other-role-${index}`} required={rowNameRequired} value={row.relationship} onChange={(e) => setInvitee(index, 'relationship', e.target.value)} className={inputCls} placeholder="For example, aunt or community leader" />
                    </div>}
                    {collectPhone && (
                    <div>
                      <label className="mb-1 block text-xs font-bold text-slate-600">Phone {rowPhoneRequired ? <span className="text-red-500">*</span> : <span className="text-slate-400">(optional)</span>}</label>
                      <input required={rowPhoneRequired} type="tel" value={row.phone} onChange={(e) => setInvitee(index, 'phone', e.target.value)} className={inputCls} placeholder={phoneInputSettings(event).placeholder} />
                      <p className="mt-1 text-xs text-slate-500">{phoneInputSettings(event).helpText}</p>
                    </div>
                    )}
                    {collectEmail && (
                    <div className="sm:col-span-2">
                      <label className="mb-1 block text-xs font-bold text-slate-600">
                        Email {rowEmailRequired ? <span className="text-red-500">*</span> : <span className="text-slate-400">(optional)</span>}
                      </label>
                      <input required={rowEmailRequired} type="email" value={row.email} onChange={(e) => setInvitee(index, 'email', e.target.value)} className={inputCls} placeholder="invitee@example.com" />
                    </div>
                    )}
                    <div className="sm:col-span-2">
                      <label className="mb-1 block text-xs font-bold text-slate-600">Notes</label>
                      <input value={row.notes} onChange={(e) => setInvitee(index, 'notes', e.target.value)} className={inputCls} placeholder="Any seating, protocol, or meal note for this person" />
                    </div>
                  </div>
                  {(
                    <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
                      <label className="flex items-center gap-2 text-xs font-bold text-slate-700">
                        <input type="checkbox" checked={!!row.is_junior} onChange={(e) => setInvitee(index, 'is_junior', e.target.checked)} />
                        This guest is a child / junior
                      </label>
                      {event.junior_guardian_handoff_enabled && row.is_junior && invitees.length > 1 && (
                        <div className="mt-2 pl-6">
                          <div className="text-xs font-semibold text-slate-600">Who else in your party can pick up {row.first_name || 'this guest'}?</div>
                          <small className="text-slate-400">You are always authorized automatically.</small>
                          <div className="mt-1 flex flex-wrap gap-3">
                            {invitees.map((other, j) => j === index ? null : (
                              <label key={j} className="flex items-center gap-1 text-xs font-semibold text-slate-600">
                                <input
                                  type="checkbox"
                                  checked={(row.pickup_authorized_by_invitee_indices || []).includes(j)}
                                  onChange={(e) => setInvitee(index, 'pickup_authorized_by_invitee_indices',
                                    e.target.checked
                                      ? [...(row.pickup_authorized_by_invitee_indices || []), j]
                                      : (row.pickup_authorized_by_invitee_indices || []).filter((x) => x !== j))}
                                />
                                {other.first_name || `Guest ${j + 1}`}
                              </label>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
                )})}
                </>
              )}
            </div>
          )}

          {event.questions?.length > 0 && (
            <div className="space-y-4 pt-1">
              <div className={`text-xs font-extrabold uppercase tracking-[0.18em] ${t.accent}`}>A few quick questions</div>
              {event.questions.filter((q) => q.id !== categoryQuestion?.id && questionConditionMet(q, answers)).map((q) => (
                <QuestionField
                  key={q.id}
                  question={q}
                  multiline={learning && q.question_type === 'text'}
                  feedback={(event.registration_requirements || []).find(rule => rule.question_id === q.id && answers[q.id] && answers[q.id] !== rule.accepted_answer)?.message || ''}
                  value={answers[q.id] || ''}
                  onChange={(v) => setAnswers((p) => ({ ...p, [q.id]: v }))}
                  theme={theme}
                />
              ))}
            </div>
          )}

          <ShippingSection shipping={event.shipping} addr={shipAddr} setAddr={setShipAddr}
            sizes={sizes} setSizes={setSizes} inputCls={inputCls} accent={t.accent} />
          {guidedFlow && <div className="guided-step-actions"><button type="button" onClick={() => setRegistrationStep('details')}>← Back</button><button type="button" className="guided-next" onClick={() => advanceRegistration('review')} disabled={!!registrationBlocker(event,answers)}>Review registration →</button></div>}
          </fieldset>

          {guidedFlow && (
            <fieldset data-registration-step="review" hidden={registrationStep !== 'review'} className="space-y-5">
              <div className="guided-step-heading"><span>Step 3</span><h3>Review Registration</h3><p>Check these details before confirming your place.</p></div>
              <div className="guided-review-card">
                <div><small>Primary guest</small><b>{[form.first_name, form.last_name].filter(Boolean).join(' ') || 'Name not entered'}</b><span>{[form.email, form.phone].filter(Boolean).join(' · ') || 'Contact not entered'}</span></div>
                {event.registration_profile !== 'adult_learning' && <div><small>Family / guests</small><b>{invitees.filter((row) => row.first_name.trim() || row.last_name.trim()).length} additional</b><span>{invitees.filter((row) => row.first_name.trim() || row.last_name.trim()).map((row) => `${[row.first_name, row.last_name].filter(Boolean).join(' ')} — ${row.guest_type}${row.age_group ? ' · ' + row.age_group : ''}${row.email ? ' · ' + row.email : ''}${row.phone ? ' · ' + row.phone : ''}`).join('; ') || 'No additional guests'}</span></div>}
                <div><small>Event</small><b>{eventTitle(event)}</b><span>{fmtDate(event.event_date, event.timezone)} · {learning ? `${fmtTime(event.event_date,event.timezone)}${event.event_end_date ? ` to ${fmtTime(event.event_end_date,event.timezone)}` : ''} · ` : ''}{event.venue_name || 'Venue to be announced'}</span></div>
                {(event.questions || []).filter(q => questionConditionMet(q, answers)).map(q => <div key={q.id}><small>{q.label || q.question || q.prompt}</small><b>{String(answers[q.id] ?? 'Not answered')}</b></div>)}
              </div>
              <button type="button" className="guided-back" onClick={() => setRegistrationStep('details')}>Edit your details</button>
              <button type="button" className="guided-back" onClick={() => setRegistrationStep('guests')}>{event.registration_profile === 'adult_learning' ? 'Edit your curiosity and permissions' : '← Edit family / guests'}</button>
            </fieldset>
          )}

          {error && (
            <div className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-700">
              {error}
            </div>
          )}

          {(!guidedFlow || registrationStep === 'review') && (
            <PrimaryButton type="submit" disabled={loading || !!registrationBlocker(event,answers)} className="gh-cta w-full" style={tone?.accent ? { background: tone.accent } : undefined}>
              {loading ? 'Submitting...' : guidedFlow ? 'Confirm Registration →' : multiInvitee ? (dWording.submitButtonLabel || 'Complete Registration') : 'Confirm My RSVP'}
            </PrimaryButton>
          )}
        </form>
      )}
    </div>
  )
}

// ── Confirmation view ─────────────────────────────────────────────────────────

function ConfirmView({ confirm, event }) {
  const ticketUrl = confirm.qr_token ? `/scan/${confirm.qr_token}` : ''
  // Personal, cross-device Guest Hub link. Unlike the shared RSVP link, this is
  // tied to the guest server-side, so it opens their Hub on any browser/device.
  const hubPath = confirm.invite_token ? `/r/${confirm.invite_token}#guest-hub` : ''
  const hubUrl = hubPath && typeof window !== 'undefined' ? `${window.location.origin}${hubPath}` : ''
  const shareUrl = publicInviteUrl(event)
  const [copied, setCopied] = useState(false)
  const [rsvpLinkCopied, setRsvpLinkCopied] = useState(false)

  useEffect(() => {
    if (event?.rsvp_confetti_enabled !== false) {
      confetti({
        particleCount: 140,
        spread: 80,
        origin: { y: 0.55 },
        colors: ['#0d9488', '#34d399', '#fbbf24', '#f9a8d4', '#60a5fa', '#a78bfa'],
      })
    }
  }, [])

  const copyHub = async () => {
    if (!hubUrl) return
    try { await navigator.clipboard.writeText(hubUrl); setCopied(true); setTimeout(() => setCopied(false), 2000) } catch { /* ignore */ }
  }

  const copyRsvpLink = async () => {
    if (!shareUrl) return
    try { await navigator.clipboard.writeText(shareUrl); setRsvpLinkCopied(true); setTimeout(() => setRsvpLinkCopied(false), 2000) } catch { /* ignore */ }
  }

  return (
    <div className="space-y-5">
      <div>
        <div className="text-2xl font-extrabold text-slate-950">You're all set, {confirm.first_name}.</div>
        <div className="mt-2 text-sm leading-relaxed text-slate-500">{confirm.message || 'Your RSVP has been confirmed. Your personal QR code will be used for admission.'}</div>
      </div>
      <div className="rounded-3xl border border-slate-200 bg-slate-50 p-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="text-xs font-extrabold uppercase tracking-[0.18em] text-teal-700">Your QR pass is ready</div>
            <div className="mt-2 text-lg font-extrabold text-slate-950">{eventTitle(event)}</div>
            <div className="mt-1 text-sm font-semibold text-slate-500">{confirm.first_name} {confirm.last_name}</div>
          </div>
          <div className="rounded-2xl border border-slate-200 bg-white px-3 py-2 text-xs font-extrabold uppercase tracking-wide text-teal-700">
            Attending
          </div>
        </div>
        {confirm.qr_token && (
          <div className="mt-5 rounded-2xl border border-slate-200 bg-white p-4 text-center">
            <img
              src={`/api/scan/${confirm.qr_token}/qr.png`}
              alt="Your QR pass code"
              className="mx-auto h-44 w-44"
            />
            <div className="mt-3 text-xs font-mono font-bold text-slate-500">Ticket ID {confirm.qr_token.split('-')[0].toUpperCase()}</div>
          </div>
        )}
        <div className="mt-4 text-sm font-semibold text-slate-600">Show this at the entrance for check-in.</div>
      </div>
      {hubUrl && (
        <div className="rounded-3xl border border-cyan-200 bg-cyan-50 p-5">
          <div className="text-xs font-extrabold uppercase tracking-[0.18em] text-cyan-700">Your FestioHub</div>
          <div className="mt-2 text-sm font-semibold text-slate-600">
            Message the host, read announcements, and see your table — from any device. Save this personal link to come back anytime:
          </div>
          <div className="mt-2 text-xs font-bold text-amber-700">Keep this link private—it opens your personal pass and assignments.</div>
          <div className="mt-3 flex flex-col gap-2 sm:flex-row">
            <a href={hubPath} className="inline-flex min-h-11 flex-1 items-center justify-center rounded-xl bg-cyan-600 px-4 py-2 text-sm font-bold text-white transition hover:bg-cyan-500">Open my FestioHub</a>
            <button type="button" onClick={copyHub} className="inline-flex min-h-11 items-center justify-center rounded-xl border border-cyan-300 bg-white px-4 py-2 text-sm font-bold text-cyan-700 transition hover:bg-cyan-100">
              {copied ? 'Link copied ✓' : 'Copy link'}
            </button>
          </div>
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        {ticketUrl && <a href={ticketUrl} className="inline-flex min-h-11 items-center justify-center rounded-xl bg-slate-950 px-4 py-2 text-sm font-bold text-white transition hover:bg-slate-800">View My Festio Pass</a>}
        <button type="button" onClick={() => window.print()} className="inline-flex min-h-11 items-center justify-center rounded-xl border border-slate-200 px-4 py-2 text-sm font-bold text-slate-700 transition hover:bg-slate-50">Save Ticket</button>
        <button
          type="button"
          onClick={() => navigator.share?.({ title: eventTitle(event), url: shareUrl })}
          className="inline-flex min-h-11 items-center justify-center rounded-xl border border-slate-200 px-4 py-2 text-sm font-bold text-slate-700 transition hover:bg-slate-50"
        >
          Share Invitation
        </button>
      </div>

      {/* Add to calendar — hidden while the start time is still TBD, since a
          calendar entry needs a real time to be useful. */}
      {event?.invite_add_to_calendar_enabled !== false && !event?.event_time_tbd && (
        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
          <div className="mb-2 text-xs font-extrabold uppercase tracking-[0.18em] text-slate-500">Add to calendar</div>
          <div className="flex flex-wrap gap-2">
            <a href={googleCalUrl(event)} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700 transition hover:bg-slate-100">
              📅 Google Calendar
            </a>
            <button type="button" onClick={() => downloadICS(event)} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700 transition hover:bg-slate-100">
              📥 Apple / Outlook (.ics)
            </button>
          </div>
        </div>
      )}

      {/* Invite a friend */}
      {event?.invite_share_enabled !== false && (
        <div className="rounded-2xl border border-teal-100 bg-teal-50 px-4 py-3">
          <div className="mb-2 text-xs font-extrabold uppercase tracking-[0.18em] text-teal-700">Know someone who should come?</div>
          <div className="flex flex-wrap gap-2">
            <a
              href={whatsappShareUrl(`You're invited to ${event.name}!\nView event details: ${shareUrl}`)}
              target="_blank" rel="noopener noreferrer"
              className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[#25D366] px-3 py-1.5 text-xs font-bold text-white transition hover:opacity-90"
            >
              Share on WhatsApp
            </a>
            <button type="button" onClick={copyRsvpLink} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-teal-200 bg-white px-3 py-1.5 text-xs font-bold text-teal-700 transition hover:bg-teal-50">
              {rsvpLinkCopied ? 'Link copied ✓' : 'Copy RSVP link'}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

function PendingView({ confirm }) {
  return (
    <div className="rounded-3xl border border-amber-200 bg-amber-50 p-5">
      <div className="text-2xl font-extrabold text-slate-950">Thanks, {confirm.first_name}.</div>
      <div className="mt-2 text-sm leading-relaxed text-slate-600">{confirm.message}</div>
      <div className="mt-4 text-sm font-semibold text-amber-800">
        You'll receive your ticket by email once the host confirms your spot.
      </div>
    </div>
  )
}

function WaitlistedView({ confirm }) {
  return (
    <div className="rounded-3xl border border-amber-200 bg-amber-50 p-5">
      <div className="text-2xl font-extrabold text-slate-950">Thanks, {confirm.first_name}.</div>
      <div className="mt-2 text-sm leading-relaxed text-slate-600">{confirm.message}</div>
      <div className="mt-4 text-sm font-semibold text-amber-800">
        You're on the waiting list. A place is not guaranteed. We’ll notify you if a place becomes available.
      </div>
    </div>
  )
}

function DeclinedView({ confirm }) {
  return (
    <div className="rounded-3xl border border-slate-200 bg-slate-50 p-5">
      <div className="text-2xl font-extrabold text-slate-950">
        Thanks, {confirm.first_name}.
      </div>
      <div className="mt-2 text-sm leading-relaxed text-slate-600">{confirm.message}</div>
      <div className="mt-4 text-sm font-semibold text-slate-500">
        Changed your mind? You can still confirm below until the RSVP deadline.
      </div>
    </div>
  )
}

// ── Personalised (token) RSVP form — confirm or decline ─────────────────────────

function TokenRSVPForm({ event, prefill, token, theme, onDone, tone, dWording = {} }) {
  const t = THEMES[theme] || THEMES.default
  const joiningWaitlist = event.rsvp_waitlist_enabled && event.rsvp_capacity != null && event.rsvp_count >= event.rsvp_capacity && prefill.rsvp_status !== 'confirmed'
  const [form, setForm] = useState({
    first_name: prefill.first_name || '',
    last_name: prefill.last_name || '',
    phone: prefill.phone || '',
  })
  const [smsConsent, setSmsConsent] = useState(Boolean(prefill.sms_consent && prefill.phone))
  const [answers, setAnswers] = useState({})
  const [shipAddr, setShipAddr] = useState({})
  const [sizes, setSizes] = useState({})
  const [loading, setLoading] = useState('')   // '' | 'confirmed' | 'declined'
  const [error, setError] = useState('')

  const set = (k) => (e) => setForm((p) => ({ ...p, [k]: e.target.value }))
  const inputCls = 'w-full min-h-12 rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-950 placeholder-slate-400 focus:outline-none focus:ring-4 focus:ring-teal-300/20'
  const lockedCls = 'w-full min-h-12 cursor-not-allowed rounded-2xl border border-slate-200 bg-slate-100 px-4 py-3 text-sm text-slate-500'

  async function submit(status) {
    setError('')
    if (status === 'confirmed') {
      if (!prefill.identity_locked && (!form.first_name.trim() || !form.last_name.trim())) {
        setError('Please enter your first and last name.')
        return
      }
      const missing = (event.questions || []).find(
        (q) => q.is_required && questionConditionMet(q, answers) && !(answers[q.id] || '').trim(),
      )
      if (missing) { setError(`Please answer: ${missing.question}`); return }
    }
    setLoading(status)
    try {
      const res = await fetch(`/api/invite/token/${token}/rsvp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          status,
          first_name: prefill.identity_locked ? undefined : form.first_name.trim(),
          last_name: prefill.identity_locked ? undefined : form.last_name.trim(),
          phone: prefill.identity_locked ? undefined : normalizePhone(form.phone, event) || undefined,
          sms_consent: Boolean(form.phone.trim() && smsConsent),
          whatsapp_consent: Boolean(form.phone.trim() && smsConsent),
          answers,
          shipping_address: event.shipping ? shipAddr : undefined,
          sizes: event.shipping ? sizes : undefined,
        }),
      })
      const data = await res.json().catch(() => null)
      if (!res.ok) throw new Error(data?.detail || 'Something went wrong — please try again.')
      onDone(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading('')
    }
  }

  return (
    <div className="gh-panel space-y-5">
      <div>
        <h2 className="text-2xl font-extrabold text-slate-950">{joiningWaitlist ? 'Join the waiting list' : 'Will you be attending?'}</h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-500">{joiningWaitlist ? 'All confirmed places are taken. Complete your details to join the waiting list. A place is not guaranteed.' : "Confirm your spot or let the host know you can't make it."}</p>
      </div>

      {prefill.identity_locked && <p className="text-sm text-slate-600">This invitation is for the named guest and phone number only. It accepts one response. Contact the organizer for corrections.</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className="mb-2 block text-sm font-bold text-slate-700">{dWording.firstNameLabel || 'First name'} <span className="text-red-500">*</span></label>
          <input value={form.first_name} readOnly={prefill.identity_locked} onChange={set('first_name')} className={prefill.identity_locked ? lockedCls : inputCls} placeholder="Jane" />
        </div>
        <div>
          <label className="mb-2 block text-sm font-bold text-slate-700">{dWording.lastNameLabel || 'Last name'} <span className="text-red-500">*</span></label>
          <input value={form.last_name} readOnly={prefill.identity_locked} onChange={set('last_name')} className={prefill.identity_locked ? lockedCls : inputCls} placeholder="Smith" />
        </div>
      </div>

      {prefill.email && (
        <div>
          <label className="mb-2 block text-sm font-bold text-slate-700">{dWording.emailLabel || 'Email'}</label>
          <input value={prefill.email} disabled readOnly className={lockedCls} />
        </div>
      )}

      {(event.rsvp_collect_phone || prefill.identity_locked) && (
        <div>
          <label className="mb-2 block text-sm font-bold text-slate-700">{dWording.phoneLabel || 'Phone'} {!prefill.identity_locked && <span className="text-slate-400">(optional)</span>}</label>
          <input type="tel" value={form.phone} readOnly={prefill.identity_locked} onChange={set('phone')} className={prefill.identity_locked ? lockedCls : inputCls} placeholder={phoneInputSettings(event).placeholder} />
          <p className="mt-1 text-xs text-slate-500">{prefill.identity_locked ? "Contact the organizer if these details are incorrect." : phoneInputSettings(event).helpText}</p>
        </div>
      )}

      {event.rsvp_collect_phone && form.phone.trim() && (
        <SmsConsentCheckbox checked={smsConsent} onChange={setSmsConsent} disabled={!!loading} />
      )}

      {event.questions?.length > 0 && (
        <div className="space-y-4 pt-1">
          <div className={`text-xs font-extrabold uppercase tracking-[0.18em] ${t.accent}`}>A few quick questions</div>
          {event.questions.filter((q) => questionConditionMet(q, answers)).map((q) => (
            <QuestionField
              key={q.id}
              question={q}
              value={answers[q.id] || ''}
              onChange={(v) => setAnswers((p) => ({ ...p, [q.id]: v }))}
              theme={theme}
            />
          ))}
        </div>
      )}

      <ShippingSection shipping={event.shipping} addr={shipAddr} setAddr={setShipAddr}
        sizes={sizes} setSizes={setSizes} inputCls={inputCls} accent={t.accent} />

      {error && (
        <div className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-700">
          {error}
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <PrimaryButton
          type="button"
          onClick={() => submit('confirmed')}
          disabled={!!loading}
          className="gh-cta w-full"
          style={tone?.accent ? { background: tone.accent } : undefined}
        >
          {loading === 'confirmed' ? 'Submitting...' : joiningWaitlist ? 'Join the waiting list' : 'Confirm My RSVP'}
        </PrimaryButton>
        <button
          type="button"
          onClick={() => submit('declined')}
          disabled={!!loading}
          className="inline-flex min-h-12 items-center justify-center rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm font-bold text-slate-600 transition hover:bg-slate-50 focus:outline-none focus:ring-4 focus:ring-teal-300/20 disabled:pointer-events-none disabled:opacity-55"
        >
          {loading === 'declined' ? 'Submitting...' : "I Can't Attend"}
        </button>
      </div>
    </div>
  )
}

// FestioHub layout styles, chosen in Design Studio and saved as
// theme_config.hubStyle → design-service's public-theme hub_style field.
// Two axes distinguish them, reusing the SAME real modules/data rather than
// inventing per-style content: (1) tabbed vs. all-sections-stacked — reusing
// the pre-existing guestHubV2=false "stacked" rendering path below for the
// non-tabbed styles — and (2) a CSS treatment on the stacked container for
// timeline/minimal-list. wallet-pass and story-feed both keep tabs but differ
// in tab order (pass-first vs. activity/community-first) and tab-bar chrome.
const HUB_STYLES = new Set([
  'wallet-pass', 'card-dashboard', 'story-feed', 'timeline', 'minimal-list',
  // 10 new visual themes
  'noir-couture', 'bloom-editorial', 'electric-rave', 'linen-gold',
  'celestial-midnight', 'soleil', 'mono-print', 'verdant', 'coastal-club', 'haze',
  // 10 minimal/classic themes (5 full-bleed-hero + 5 side-card-hero — see
  // HUB_SIDECARD_STYLES below)
  'classic-navy', 'ivory-formal', 'slate-professional', 'sage-community', 'champagne-minimal',
  'heritage-navy', 'ivory-ledger', 'graphite-tech', 'meadow-community', 'parchment-classic',
  'sacred-pilgrimage', 'forest-editorial', 'guesthub-mobile-dashboard',
])
const HUB_TABBED_STYLES = new Set([
  'wallet-pass', 'story-feed',
  // new tabbed themes
  'noir-couture', 'electric-rave', 'celestial-midnight', 'haze',
  // The side-card hero (HUB_SIDECARD_STYLES) and tabbed FestioHub navigation
  // are independent choices -- nothing about a side-card hero requires
  // stacked, non-tabbed sections. Every side-card style gets tabs too.
  'heritage-navy', 'ivory-ledger', 'graphite-tech', 'meadow-community', 'parchment-classic',
  'sacred-pilgrimage', 'forest-editorial',
])
// Page-level hero layout: the cover photo sits beside the title (like the
// original default look) instead of full-bleed above it. Design Studio's
// HUB_STYLES array carries the same heroLayout:'sidecard' flag for its own
// swatch preview — this is the live page's independent source of truth,
// since design-service's public-theme payload only exposes the hub_style id.
const HUB_SIDECARD_STYLES = new Set([
  'heritage-navy', 'ivory-ledger', 'graphite-tech', 'meadow-community', 'parchment-classic',
  'sacred-pilgrimage',
])
const HUB_TAB_ORDER = {
  'story-feed': ['activity', 'resources', 'messages', 'program', 'speakers', 'pass'],
}
const HUB_TAB_META = {
  pass: ['pass', 'Pass', '▤'],
  activity: ['activity', 'Activity', '✅'],
  program: ['program', 'Program', '📅'],
  // Speaker Showcase cross-link — filtered out below unless the event has
  // speaker_enabled on, same "always in the order list, conditionally
  // rendered" pattern already used for program/messages.
  speakers: ['speakers', 'Speakers', '🎤'],
  resources: ['resources', 'Resources', '📚'],
  messages: ['messages', 'Messages', '💬'],
}
const PREVIEW_QR_DATA_URI = 'data:image/svg+xml;utf8,' + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 7 7" shape-rendering="crispEdges">' +
  '<rect width="7" height="7" fill="#fff"/>' +
  [[0,0],[1,0],[2,0],[0,1],[2,1],[0,2],[1,2],[2,2],[4,0],[4,1],[4,2],[6,0],[6,2],[0,4],[1,4],[2,4],[0,6],[2,6],[4,4],[5,5],[6,6],[4,6],[6,4],[3,3],[5,1],[1,5]]
    .map(([x, y]) => `<rect x="${x}" y="${y}" width="1" height="1" fill="#0f172a"/>`).join('') +
  '</svg>'
)
// Sample data for the "Preview" surface in Design Studio, where there's no
// real guest/RSVP to load a Hub for — same shapes api.guestHub()/
// api.guestExperience() return, so every module renders exactly as it would
// for a real confirmed guest.
const PREVIEW_HUB = {
  guest: { name: 'Ada Guest', table_name: 'Table 7', seat_number: '12', admitted: false, checked_out: false, qr_token: 'preview', rsvp_status: 'confirmed' },
  announcements: [{ id: 'p1', title: 'Doors open at 6pm', body: 'Please arrive a little early to find parking.' }],
  direct_messages: [],
  chat_messages: [],
  capabilities: { direct_host_messages: true, guest_chat: true, guest_chat_posting: true, festiome: true },
}
const PREVIEW_JOURNEY = {
  experience_enabled: true,
  total_count: 4,
  completed_count: 1,
  next_steps: [{ id: 's2', title: 'Find your table', guest_message: 'Your seat is ready — check the Pass tab.', self_service: true }],
  steps: [
    { id: 's1', title: 'RSVP confirmed', status: 'completed', required: true },
    { id: 's2', title: 'Find your table', status: 'blocked', required: true, actionable: true, guest_message: 'Your seat is ready — check the Pass tab.' },
    { id: 's3', title: 'Check in at the door', status: 'blocked', required: true },
    { id: 's4', title: 'Leave feedback', status: 'blocked', required: false },
  ],
  program: {
    enabled: true,
    current_segments: [{ step_id: 'p1', title: 'Cocktail hour', category: 'Reception', ends_at: new Date(Date.now() + 30 * 60000).toISOString() }],
    next_segments: [{ step_id: 'p2', title: 'Dinner service', starts_at: new Date(Date.now() + 45 * 60000).toISOString() }],
    days: [],
  },
}

function FlowTopBar({ event, onHome }) {
  return <header className="flow-topbar"><button type="button" onClick={onHome} className="flow-wordmark">Fest<span>io</span></button><div className="flow-event-mini">{event?.logo_url && <img src={event.logo_url} alt="" />}<b>{event?.name}</b></div><span className="flow-avatar">{(event?.name || 'F').slice(0, 1)}</span></header>
}

function GuestHubAccessState({ event, failure, onRetry, onViewEvent }) {
  const title = !failure ? 'Opening your GuestHub…'
    : failure === 'access' ? 'Open your personal GuestHub link'
    : failure === 'pending' ? 'Your registration needs confirmation'
    : 'Your GuestHub could not load'
  const message = !failure ? 'Loading your registration, pass and party.'
    : failure === 'access' ? 'The saved pass in this browser could not be verified. Open the personal GuestHub link in your confirmation email, or ask the event organizer for your link.'
    : failure === 'pending' ? 'GuestHub becomes available when the organizer accepts your RSVP. Please check your confirmation or contact the organizer.'
    : 'We could not retrieve your event details right now. Please try again. This does not change your registration.'
  return (
    <div className={`flow-phone ${event.guest_hub_layout === 'complete' ? 'flow-option-four' : 'flow-option-three'}`}>
      <FlowTopBar event={event} />
      <div className="flow-home-banner"><span>YOUR EVENT</span><h1>{event.name}</h1><p>{fmtDate(event.event_date, event.timezone)} · {event.venue_name || 'Event venue'}</p></div>
      <section className="flow-welcome flow-access-state" aria-live="polite" aria-busy={!failure}>
        <h2>{title}</h2><p>{message}</p>
        {failure && <div className="flow-access-state-actions"><button type="button" className="flow-primary" onClick={onRetry}>Try again</button>{onViewEvent && <button type="button" className="flow-secondary" onClick={onViewEvent}>View event details</button>}</div>}
      </section>
    </div>
  )
}

function FlowPass({ event, hub, previewMock, onHome }) {
  const guest = hub?.guest || {}
  return <div className="flow-pass-screen"><FlowTopBar event={event} onHome={onHome} /><div className="flow-pass-hero">{event?.logo_url && <img src={event.logo_url} alt="" />}<div><span>{event?.organization_name || 'FESTIO EVENT'}</span><h1>{event?.name}</h1><p>Your event. Your community.</p></div></div><section className="flow-pass-card"><GuestSelfCheckinLink event={event} token={guest.qr_token} preview={previewMock}/><h2>{guest.name || 'Guest'}</h2><p>Guest · {event?.organization_name || 'Registered attendee'}</p>{guest.qr_token && <img className="flow-qr" src={previewMock ? PREVIEW_QR_DATA_URI : `/api/scan/${guest.qr_token}/qr.png`} alt="Your QR pass code" />}<div className="flow-ready">✓ <b>{guest.admitted ? 'CHECKED IN' : 'READY FOR ENTRY'}</b><small>Present this QR at check-in</small></div><div className="flow-pass-facts"><span><b>▣</b>{fmtDate(event.event_date, event.timezone)}</span><span><b>●</b>{event.venue_name || 'Venue details'}</span><span><b>♟</b>Guests included</span></div><button type="button" className="flow-primary" onClick={onHome}>Open GuestHub →</button></section></div>
}

function FlowBottom({ screen, go }) { return <nav className="flow-bottom"><button className={screen === 'home' ? 'active' : ''} onClick={() => go('home')}>⌂<span>Home</span></button><button className={screen === 'program' ? 'active' : ''} onClick={() => go('program')}>▦<span>Programme</span></button><button onClick={() => go('day')}>▶<span>Live</span></button><button onClick={() => go('pass')}>♙<span>Me</span></button></nav> }

function FlowTools({ event, hub, journey, go, designTheme, guestContent, onOpenServices, previewMock = false, moduleVisible = () => true }) {
  const guest = hub?.guest || {}
  const venue = [event?.venue_name, event?.venue_address].filter(Boolean).join(', ')
  const hotelBookingUrl = externalUrl(designTheme?.wording?.hotelBookingUrl)
  const hotelBookingLabel = designTheme?.wording?.hotelBookingLabel || 'Book your hotel'
  const tools = [
    guest.qr_token && ['▦', 'My Pass', () => go('pass')],
    moduleVisible('live_program') && journey?.program?.enabled !== false && (journey?.program?.days?.length || journey?.program?.current_segments?.length || journey?.program?.next_segments?.length) && ['▣', 'Programme', () => go('program')],
    event?.speaker_enabled && event?.speaker_token && ['♟', 'Speakers', () => go('speakers')],
    venue && ['●', 'Venue Info', () => window.open(`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(venue)}`, '_blank', 'noopener,noreferrer')],
    hotelBookingUrl && ['🏨', hotelBookingLabel, () => window.open(hotelBookingUrl, '_blank', 'noopener,noreferrer')],
    (journey?.menu_enabled || journey?.menu_selectable) && guest.qr_token && ['♨', 'Meals', () => window.location.assign(`/scan/${guest.qr_token}#orders`)],
    moduleVisible('live') && event?.engagement_enabled && guest.qr_token && ['▶', 'Festio Live', () => window.location.assign(`/live/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(guest.qr_token)}`)],
    event?.registry_enabled && event?.registry_token && ['♥', 'Give / Support', () => window.location.assign(`/registry/${event.registry_token}`)],
    moduleVisible('festiome') && hub?.capabilities?.festiome && guest.qr_token && ['💬', 'FestioMe', () => window.location.assign(`/festiome/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(guest.qr_token)}`)],
    moduleVisible('messages') && (hub?.capabilities?.direct_host_messages || hub?.capabilities?.guest_chat) && ['✉', 'Communications', () => onOpenServices?.('communications')],
    hub?.announcements?.length > 0 && ['●', 'Event Updates', () => onOpenServices?.('updates')],
    (guestContent?.materials?.length || guestContent?.certificates?.length) && ['□', 'Resources', () => onOpenServices?.('resources')],
    moduleVisible('activity_progress') && (journey?.steps?.length || journey?.consent?.required || journey?.menu_selectable) && ['✓', 'My Experience', () => onOpenServices?.('experience')],
    ['?', 'Help & FAQ', () => onOpenServices?.('communications')],
  ].filter(Boolean)
  return <section className="flow-section"><EventWebsiteLink eventId={event?.id} externalWebsiteUrl={event?.external_website_url} previewMock={previewMock} className="flow-secondary" /><div className="flow-tool-grid">{tools.map(([ic, label, action]) => <button key={label} onClick={action}><i>{ic}</i>{label}</button>)}</div></section>
}

function FlowNext({ event, segments, onProgramme }) {
  const item = segments?.[0]
  if (!item) return null
  return <section className="flow-section"><div className="flow-section-heading"><h3>Coming Up Next</h3><button type="button" onClick={onProgramme}>View Full Programme →</button></div><button type="button" className="flow-next" onClick={onProgramme}><i>✨</i><span><b>{item.title}</b><small>{fmtTime(item.starts_at, event.timezone)} · {item.location || item.venue || event.venue_name || 'Main Hall'}</small></span><strong>›</strong></button></section>
}

function FlowProgramView({ event, journey, go, programmeControl, className = '' }) {
  const days = journey?.program?.days || []
  const [activeDay, setActiveDay] = useState('')
  const [search, setSearch] = useState('')
  const selected = days.find((day) => day.date === activeDay)
    || days.find((day) => day.segments?.some((segment) => segment.active))
    || days.find((day) => day.segments?.some((segment) => new Date(segment.ends_at) > new Date()))
    || days[0]
  const segments = selected?.segments || journey?.program?.current_segments || journey?.program?.next_segments || []
  const visible = segments.filter((segment) => [segment.title, segment.description, segment.room, segment.speaker, ...(segment.age_groups || [])].filter(Boolean).join(' ').toLowerCase().includes(search.trim().toLowerCase()))
  return <div className={`flow-phone ${className}`}>
    <FlowTopBar event={event} onHome={() => go('home')} />
    <main className="flow-program">
      <div className="flow-screen-title"><button aria-label="Back to GuestHub" onClick={() => go('home')}>←</button><h1>Programme</h1></div>
      <p className="flow-program-note">Times shown in {event.timezone || 'the event timezone'}.</p>{programmeControl}
      {days.length > 0 && <div className="flow-day-tabs" style={{ display: 'flex', flexWrap: 'wrap' }}>{days.map((day) => <button key={day.date} className={day.date === selected?.date ? 'active' : ''} aria-pressed={day.date === selected?.date} onClick={() => setActiveDay(day.date)}>{day.label || day.date}</button>)}</div>}
      <label className="flow-program-search">Find a session, room, speaker or age group<input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search this day's timetable…" className="mt-2 w-full rounded-xl border p-3 text-sm" /></label>
      <div className="flow-timeline">{visible.map((segment, i) => <article key={segment.step_id || i}>
        <time>{fmtTime(segment.starts_at, event.timezone)}{segment.ends_at && <><br/>– {fmtTime(segment.ends_at, event.timezone)}</>}</time>
        <i aria-hidden="true">▦</i><div><b>{segment.title}</b>
          <small>{segment.room || segment.location || segment.venue || 'Room to be announced'}</small>
          {segment.speaker && <small>{segment.speaker}</small>}
          {segment.age_groups?.length > 0 && <small>{segment.age_groups.join(', ')}</small>}
          {segment.description && <p className="mt-1 text-xs">{segment.description}</p>}
        </div>
      </article>)}</div>
      {visible.length === 0 && <div className="flow-empty">{search.trim() ? 'No sessions match this search on the selected day.' : 'No sessions for this attendee on this day. Choose All programmes to see every group.'}</div>}
      <p className="flow-program-note">Session entry follows your pass eligibility. This timetable does not grant access to restricted sessions.</p>
    </main><FlowBottom screen="program" go={go} />
  </div>
}

function EventDayView({ event, hub, journey, previewMock, onHome }) {
  const guest = hub?.guest || {}; const segments = (journey?.program?.days || []).flatMap(d => d.segments || []).slice(0, 4)
  return <div className="flow-phone flow-event-day"><FlowTopBar event={event} onHome={onHome} /><section className="flow-checkin-head"><i>✓</i><h1>Checked In</h1><p>Welcome, {guest.name || 'Guest'}!</p><small>{fmtDate(event.event_date, event.timezone)}</small></section><section className="flow-day-pass">{guest.qr_token && <img className="flow-qr" src={previewMock ? PREVIEW_QR_DATA_URI : `/api/scan/${guest.qr_token}/qr.png`} alt="Your QR pass code" />}<div><h2>{guest.name || 'Guest'}</h2><span>Checked In</span><p>Pass ID<br /><b>{guest.qr_token?.slice(0, 18).toUpperCase() || 'FESTIO-PASS'}</b><br /><br />{hub?.party?.length || 1} Attendee{(hub?.party?.length || 1) > 1 ? 's' : ''}</p></div></section><section className="flow-section"><div className="flow-section-heading"><h3>Today at a Glance</h3><span>Full Programme →</span></div><div className="flow-day-list">{(segments.length ? segments : [{ title: 'Opening Reception', starts_at: event.event_date, location: event.venue_name }]).map((s, i) => <div key={s.step_id || i}><time>{fmtTime(s.starts_at, event.timezone)}</time><b>{s.title}</b><span>{s.location || event.venue_name || 'Main Hall'}</span></div>)}</div></section><section className="flow-section"><div className="flow-section-heading"><h3>Your Access</h3><span>View Details →</span></div><div className="flow-access"><p><b>✓ Day 1 — Checked In</b><span>{fmtDate(event.event_date, event.timezone)}</span></p><p><b>○ Next event day — Ready for Entry</b><span>Active pass</span></p></div></section><section className="flow-section flow-additional"><h3>Additional Items</h3><p>📋 Consent Form <span>Not Completed</span></p><p>🎁 Welcome Pack <span>Pending</span></p><p>🍴 Meals <span>Available</span></p></section></div>
}

function JourneyGuestHubView({ event, hub, journey, previewMock, designTheme, guestContent, onOpenServices, moduleVisible, programmeControl }) {
  const [screen, setScreen] = useState(hub?.guest?.admitted ? 'day' : 'home'); const guest = hub?.guest || {}; const days = journey?.program?.days || []; const segments = days.flatMap(day => day.segments || []).slice(0, 8)
  const go = (value) => { setScreen(value); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  if (screen === 'pass') return <div className="flow-phone flow-option-three"><FlowPass event={event} hub={hub} previewMock={previewMock} onHome={() => go('home')} /></div>
  if (screen === 'day') return <EventDayView event={event} hub={hub} journey={journey} previewMock={previewMock} onHome={() => go('home')} />
  if (screen === 'program') return <FlowProgramView event={event} journey={journey} go={go} programmeControl={programmeControl} className="flow-option-three" />
  if (screen === 'speakers') return <div className="flow-phone flow-option-three"><FlowTopBar event={event} onHome={() => go('home')} /><section className="flow-section"><button type="button" onClick={() => go('home')}>← Back to GuestHub</button><h1>Speakers</h1><GuestSpeakers token={event.speaker_token} enabled={event.speaker_enabled} previewMock={previewMock} /></section><FlowBottom screen="speakers" go={go} /></div>
  return <div className="flow-phone flow-option-three"><FlowTopBar event={event} onHome={() => go('home')} /><div className="flow-home-banner"><span>{event?.organization_name || 'WELCOME'}</span><h1>{event?.name}</h1><p>{fmtDate(event.event_date, event.timezone)} · {event.venue_name || 'Event venue'}</p></div><section className="flow-welcome"><GuestSelfCheckinLink event={event} token={guest.qr_token} preview={previewMock}/><div className="flow-name-row"><span>{(guest.name || 'G').split(/\s+/).map(x => x[0]).slice(0, 2).join('')}</span><div><small>Welcome</small><h2>{guest.name || 'Guest'}</h2><em>Registered guest</em></div></div><h3>Your Convention Progress</h3><ul className="flow-progress-list"><li className="done">✓ Registration Confirmed</li><li>○ Ready for Check-in</li><li>○ Consent Form</li><li>○ Event Activities</li></ul></section><FlowTools event={event} hub={hub} journey={journey} go={go} designTheme={designTheme} guestContent={guestContent} onOpenServices={onOpenServices} previewMock={previewMock} moduleVisible={moduleVisible} /><FlowNext event={event} segments={segments} onProgramme={() => go('program')} /><FlowBottom screen="home" go={go} /></div>
}

function CompleteGuestHubView({ event, hub, journey, previewMock, designTheme, guestContent, onOpenServices, moduleVisible, programmeControl }) {
  const [screen, setScreen] = useState(hub?.guest?.admitted ? 'day' : 'home')
  const guest = hub?.guest || {}
  const segments = [...(journey?.program?.current_segments || []), ...(journey?.program?.next_segments || []), ...(journey?.program?.days || []).flatMap(d => d.segments || [])]
  const go = (value) => { setScreen(value); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  if (screen === 'day') return <EventDayView event={event} hub={hub} journey={journey} previewMock={previewMock} onHome={() => go('home')} />
  if (screen === 'pass') return <div className="flow-phone flow-option-four"><FlowPass event={event} hub={hub} previewMock={previewMock} onHome={() => go('home')} /></div>
  if (screen === 'program') return <FlowProgramView event={event} journey={journey} go={go} programmeControl={programmeControl} className="flow-option-four" />
  if (screen === 'speakers') return <div className="flow-phone flow-option-four"><FlowTopBar event={event} onHome={() => go('home')} /><section className="flow-section"><button type="button" onClick={() => go('home')}>← Back to GuestHub</button><h1>Speakers</h1><GuestSpeakers token={event.speaker_token} enabled={event.speaker_enabled} previewMock={previewMock} /></section><FlowBottom screen="speakers" go={go} /></div>
  const consentDone = !journey?.consent?.required || journey?.consent?.signed
  return <div className="flow-phone flow-option-four"><FlowTopBar event={event} /><div className="flow-home-banner"><span>{event?.organization_name || 'FESTIO EVENT'}</span><h1>{event.name}</h1><p>{fmtDate(event.event_date, event.timezone)} · {event.venue_name || 'Event venue'}</p></div><section className="flow-welcome"><GuestSelfCheckinLink event={event} token={guest.qr_token} preview={previewMock}/><h2>Welcome, {guest.name?.split(' ')[0] || 'Guest'}! 👋</h2><p>You're registered for the event.</p><div className="flow-two-actions"><button className="flow-primary" onClick={() => go('pass')}>▦ View My Pass</button><button className="flow-secondary" onClick={() => document.getElementById('flow-party')?.scrollIntoView({ behavior: 'smooth' })}>♟ View My Party</button></div></section><section className="flow-section"><div className="flow-section-heading"><h3>Your Event Journey</h3><button onClick={() => go(guest.admitted ? 'day' : 'pass')}>View Details →</button></div><div className="flow-journey-grid"><button className="done" onClick={() => go('pass')}>✓<b>Registration</b><small>Complete</small></button>{journey?.consent?.required && <button className={consentDone ? 'done' : ''} onClick={() => document.getElementById('flow-help')?.scrollIntoView({ behavior: 'smooth' })}>◉<b>Consent Form</b><small>{consentDone ? 'Complete' : 'Action required'}</small></button>}<button className={guest.admitted ? 'done' : 'pending'} onClick={() => go(guest.admitted ? 'day' : 'pass')}>○<b>Check-in</b><small>{guest.admitted ? 'Checked in' : 'Event day'}</small></button>{journey?.menu_enabled && <button className="pending" onClick={() => guest.qr_token && window.location.assign(`/scan/${guest.qr_token}#orders`)}>♨<b>Meals</b><small>{journey?.menu_has_choices ? 'Selected' : 'Choose meal'}</small></button>}</div></section><FlowTools event={event} hub={hub} journey={journey} go={go} designTheme={designTheme} guestContent={guestContent} onOpenServices={onOpenServices} previewMock={previewMock} moduleVisible={moduleVisible} /><FlowNext event={event} segments={segments} onProgramme={() => go('program')} /><section id="flow-party" className="flow-section flow-party"><div className="flow-section-heading"><h3>My Party ({hub?.party?.length || 1})</h3></div>{(hub?.party?.length ? hub.party : [{ name: guest.name || 'Guest', relationship: 'You' }]).map((p, i) => <div className="flow-person" key={p.id || i}><i>{(p.name || 'G').slice(0, 1)}</i><b>{p.name || 'Guest'}</b><small>{p.relationship || (i ? 'Guest' : 'You')}</small><span>✓ Registered</span></div>)}</section><section id="flow-help" className="flow-section flow-help"><button type="button" className="flow-help-link" onClick={() => onOpenServices?.('communications')}><strong>Need help? →</strong><span>Open Communications to contact the event organizer.</span></button></section></div>
}

function GuardianConfirmPanel({ pending, onConfirm }) {
  if (!pending?.length) return null
  return (
    <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900" style={{ margin: '0 0 .8rem' }}>
      <strong className="block">Pickup authorization needs your confirmation</strong>
      {pending.map((row) => (
        <div key={row.child_guest_id} className="mt-2 flex items-center justify-between gap-3">
          <span>You've been named as an authorized guardian for <b>{row.child_name}</b> ({row.relationship}).</span>
          <button type="button" onClick={() => onConfirm([row.child_guest_id])} style={{ whiteSpace: 'nowrap', padding: '.5rem 1rem', borderRadius: '.6rem', border: 'none', background: '#92400e', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>Confirm</button>
        </div>
      ))}
    </div>
  )
}

function ManageGuardiansPanel({ token }) {
  const [data, setData] = useState({ juniors: [], party: [], parent_checked_in: false, designation_scope: 'party' })
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState({}) // child_guest_id -> query string
  const [results, setResults] = useState({}) // child_guest_id -> [{guest_id, name}]
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  async function reload() {
    try { setData(await api.myJuniors(token)) } catch { /* leave prior state */ } finally { setLoading(false) }
  }
  useEffect(() => { reload() }, [token])

  useEffect(() => {
    if (data.designation_scope !== 'any_guest') return undefined
    const timers = Object.entries(search).map(([childId, q]) => {
      if (!q || q.trim().length < 2) { setResults((r) => ({ ...r, [childId]: [] })); return null }
      return window.setTimeout(() => {
        api.searchGuardianCandidates(token, childId, q.trim())
          .then((rows) => setResults((r) => ({ ...r, [childId]: rows })))
          .catch(() => setResults((r) => ({ ...r, [childId]: [] })))
      }, 300)
    })
    return () => timers.forEach((t) => t && window.clearTimeout(t))
  }, [search, data.designation_scope, token])

  async function add(childId, guardianId, relationship) {
    setBusy(`${childId}:${guardianId}`); setError('')
    try {
      await api.addGuardianAuthorization(token, childId, guardianId, relationship)
      setSearch((s) => ({ ...s, [childId]: '' }))
      await reload()
    } catch (err) { setError(err.message || 'Could not add guardian') }
    finally { setBusy('') }
  }

  if (loading || data.juniors.length === 0) return null
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 text-sm" style={{ margin: '0 0 .8rem' }}>
      <strong className="block">Manage pickup authorization</strong>
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
      {data.juniors.map((junior) => {
        const alreadyAuthorizedIds = new Set(junior.guardians.map((g) => g.guardian_guest_id))
        const partyOptions = data.party.filter((p) => p.guest_id !== junior.child_guest_id && !alreadyAuthorizedIds.has(p.guest_id))
        const canManage = data.parent_checked_in && junior.checked_in
        return (
          <div key={junior.child_guest_id} className="mt-3 border-t border-slate-100 pt-3 first:mt-0 first:border-0 first:pt-0">
            <div className="font-semibold text-slate-800">{junior.child_name}</div>
            <ul className="mt-1 space-y-1">
              {junior.guardians.map((g) => (
                <li key={g.guardian_guest_id} className="text-xs text-slate-600">
                  {g.name} ({g.relationship}) — <span className={g.status === 'pending' ? 'text-amber-600 font-semibold' : 'text-emerald-700 font-semibold'}>
                    {g.status === 'pending' ? 'Awaiting their confirmation' : g.status === 'admin' ? 'Admin-authorized' : 'Confirmed'}
                  </span>
                </li>
              ))}
            </ul>
            {!canManage && <p className="mt-2 text-xs text-amber-700">Available after you and {junior.child_name} have checked in.</p>}
            {canManage && partyOptions.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-2">
                {partyOptions.map((p) => (
                  <button key={p.guest_id} type="button" disabled={busy === `${junior.child_guest_id}:${p.guest_id}`}
                    onClick={() => add(junior.child_guest_id, p.guest_id, 'Authorized guardian')}
                    className="rounded-lg border border-slate-300 px-2 py-1 text-xs font-semibold text-slate-700">
                    + {p.name || 'Party member'}
                  </button>
                ))}
              </div>
            )}
            {canManage && data.designation_scope === 'any_guest' && (
              <div className="mt-2">
                <input
                  value={search[junior.child_guest_id] || ''}
                  onChange={(e) => setSearch((s) => ({ ...s, [junior.child_guest_id]: e.target.value }))}
                  placeholder="Search any checked-in guest by name…"
                  className="w-full rounded-lg border border-slate-300 px-2 py-1 text-xs"
                />
                {(results[junior.child_guest_id] || []).map((r) => (
                  <button key={r.guest_id} type="button" disabled={busy === `${junior.child_guest_id}:${r.guest_id}`}
                    onClick={() => add(junior.child_guest_id, r.guest_id, 'Authorized guardian')}
                    className="mt-1 mr-2 rounded-lg border border-slate-300 px-2 py-1 text-xs font-semibold text-slate-700">
                    + {r.name}
                  </button>
                ))}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

function GuestHub({ event, accessToken, designTheme, previewMock = false, confirmed = true, onViewEvent }) {
  const [hub, setHub] = useState(null)
  useEffect(() => {
    if (previewMock || !hub?.guest?.qr_token) return
    const url = new URL(window.location.href), destination = url.searchParams.get('destination')
    if (!['programme','festiome'].includes(destination)) return
    url.searchParams.delete('destination'); url.searchParams.delete('recover')
    if (destination === 'festiome' && hub.capabilities?.festiome) {
      window.location.replace(`/festiome/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}`)
    } else {
      url.hash = destination === 'programme' ? '/programme' : '/more'
      window.history.replaceState(null, '', url)
      window.dispatchEvent(new HashChangeEvent('hashchange'))
      if (destination === 'programme') setHubTab('program')
    }
  }, [hub, event.id, previewMock])

  const [error, setError] = useState('')
  const [hubFailure, setHubFailure] = useState(null)
  const [hubRetry, setHubRetry] = useState(0)
  const [hidden, setHidden] = useState(false)
  const [message, setMessage] = useState('')
  const [chatMessage, setChatMessage] = useState('')
  const [programDay, setProgramDay] = useState('')
  const [programSearch, setProgramSearch] = useState('')
  const [hubTab, setHubTab] = useState('pass')
  const [speakers, setSpeakers] = useState(null)
  const [showAllSpeakers, setShowAllSpeakers] = useState(false)
  const [showAllActivity, setShowAllActivity] = useState(false)
  const [sending, setSending] = useState(false)
  const [sendingChat, setSendingChat] = useState(false)
  // Experience journey (only populated when the event has Experience enabled).
  const [rawJourney, setJourney] = useState(null)
  const [programmeAudience, setProgrammeAudience] = useState('self')
  useEffect(() => setProgrammeAudience('self'), [accessToken, event?.id])
  const journey = rawJourney ? { ...rawJourney, program: filterProgramme(rawJourney.program, programmeAudience) } : null
  const programmeControl = <ProgrammeAudience event={event} program={rawJourney?.program} value={programmeAudience} onChange={setProgrammeAudience} />
  const [journeyError, setJourneyError] = useState('')
  const [liveParticipation, setLiveParticipation] = useState({})
  const [guestContent, setGuestContent] = useState({ materials: [], certificates: [] })
  const [hubMenuDay, setHubMenuDay] = useState('')
  const [signName, setSignName] = useState('')
  const [signing, setSigning] = useState(false)
  const [signError, setSignError] = useState('')
  const [markingStepId, setMarkingStepId] = useState(null)
  const [feedbackForms, setFeedbackForms] = useState([])
  const [feedbackAnswers, setFeedbackAnswers] = useState({})
  const [feedbackBusy, setFeedbackBusy] = useState('')
  const [feedbackError, setFeedbackError] = useState('')
  const [editingFeedback, setEditingFeedback] = useState('')
  const [installPrompt, setInstallPrompt] = useState(null)
  const [installState, setInstallState] = useState('')
  const [showInstallDialog, setShowInstallDialog] = useState(false)
  const [flowServicesOpen, setFlowServicesOpen] = useState('')
  const [pendingGuardianConfirmations, setPendingGuardianConfirmations] = useState([])
  useEffect(() => {
    if (!accessToken || previewMock || !event?.junior_guardian_handoff_enabled) return
    let cancelled = false
    api.inviteTokenPage(accessToken)
      .then((data) => { if (!cancelled) setPendingGuardianConfirmations(data.pending_guardian_confirmations || []) })
      .catch(() => {})
    return () => { cancelled = true }
  }, [accessToken, previewMock, event?.junior_guardian_handoff_enabled])
  async function confirmGuardianPickup(childGuestIds) {
    try {
      const result = await api.confirmGuardianAuthorizations(accessToken, childGuestIds)
      const confirmedIds = result.confirmed || []
      setPendingGuardianConfirmations((rows) => rows.filter((row) => !confirmedIds.includes(row.child_guest_id)))
    } catch { /* leave it in the pending list; the guest can retry */ }
  }
  useEffect(() => {
    if (!flowServicesOpen) return undefined
    const targets = { communications: 'journey-help', updates: 'journey-updates', resources: 'journey-resources', experience: 'journey-experience' }
    const id = requestAnimationFrame(() => document.getElementById(targets[flowServicesOpen])?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
    return () => cancelAnimationFrame(id)
  }, [flowServicesOpen])
  const { pushConfig, pushState, pushBusy, pushError, enablePush, disablePush } =
    useGuestPush(event?.id, accessToken, { skip: previewMock })
  const hubLayout = designTheme?.hub_layout || {}
  const hubModuleVisible = (key) => {
    const module = (hubLayout.modules || []).find((item) => item.key === key)
    return module ? module.visible !== false : true
  }
  const effectiveHubModules = hubLayout.modules?.length ? hubLayout.modules : [
    { key: 'guest_pass', visible: true },
    { key: 'next_action', visible: true },
    { key: 'activity_progress', visible: true },
    { key: 'live_program', visible: true },
    { key: 'festiome', visible: true },
    { key: 'live', visible: true },
    { key: 'messages', visible: true },
  ]
  // Staging rollout flag: when off, fall back to the pre-tab layout — every
  // section renders at once (as it did before the tab bar existed) instead
  // of being gated to a single active tab.
  const guestHubV2 = event?.guest_hub_v2 !== false
  const hubStyle = HUB_STYLES.has(designTheme?.hub_style) ? designTheme.hub_style : 'wallet-pass'
  // card-dashboard/timeline/minimal-list reuse the same "every section at
  // once" path the guestHubV2=false rollout flag already exercises — that
  // path is real and tested, not new here. wallet-pass/story-feed keep tabs.
  const tabbed = guestHubV2 && HUB_TABBED_STYLES.has(hubStyle)
  const tabActive = (key) => !tabbed || hubTab === key
  const tabsActive = (keys) => !tabbed || keys.includes(hubTab)
  const hubTabOrder = HUB_TAB_ORDER[hubStyle] || ['pass', 'activity', 'program', 'speakers', 'resources', 'messages']
  // Per-event, organizer-selectable — never on by default, so no existing
  // event's Hub changes shape unless someone explicitly picks it in Guests →
  // Invites & RSVP. See CompanionGuestHub below for the redesigned layout.
  const companionLayout = event?.guest_hub_layout === 'companion'
  const journeyLayout = event?.guest_hub_layout === 'journey'
  const completeLayout = event?.guest_hub_layout === 'complete'
  const appLayout = event?.guest_hub_layout === 'app'
  const guidedLayout = companionLayout || journeyLayout || completeLayout || appLayout

  // Design Studio's preview iframe loads with #guest-hub in the URL, but this
  // section doesn't exist in the DOM until the async event/theme fetch above
  // resolves — the browser's own anchor-scroll only fires once, on load, so
  // it always misses and the iframe is stuck showing the hero/flyer instead.
  // Scroll it into view ourselves once this component actually mounts. This
  // is the default/intended behavior for a studio-preview link generally
  // (direct link, FestioHub tab, GuestHub tab) — but the Event Page tab's
  // iframe also sets previewMock (isStudioPreview forces hasGuestHub true so
  // the card renders at all there) and every edit on that tab (e.g. the
  // hero photo sliders) reloaded the iframe, yanking the preview straight
  // past the hero down to this card. Can't tell that case apart by URL hash
  // alone (Event Page and GuestHub tabs' src are otherwise identical), so
  // the Event Page tab's iframe explicitly opts out via ?focus=hero.
  useEffect(() => {
    if (!previewMock || new URLSearchParams(window.location.search).get('focus') === 'hero') return undefined
    const id = requestAnimationFrame(() => document.getElementById('guest-hub')?.scrollIntoView({ block: 'start' }))
    return () => cancelAnimationFrame(id)
  }, [previewMock])

  useEffect(() => {
    const capture = (e) => { e.preventDefault(); setInstallPrompt(e); window.__festioInstallPrompt = e }
    const ready = () => setInstallPrompt(window.__festioInstallPrompt || null)
    const installed = () => { setInstallPrompt(null); setInstallState('installed') }
    setInstallPrompt(window.__festioInstallPrompt || null)
    window.addEventListener('beforeinstallprompt', capture)
    window.addEventListener('festio-install-ready', ready)
    window.addEventListener('appinstalled', installed)
    return () => {
      window.removeEventListener('beforeinstallprompt', capture)
      window.removeEventListener('festio-install-ready', ready)
      window.removeEventListener('appinstalled', installed)
    }
  }, [])

  useEffect(() => {
    if (!accessToken || previewMock) return
    try {
      localStorage.setItem('festio:installed-guest-hub', `${window.location.pathname}${window.location.search}#guest-hub`)
    } catch { /* installation remains optional in private browsing */ }
  }, [accessToken, previewMock])

  useEffect(() => {
    if (!installPrompt || sessionStorage.getItem('festio:install-prompt-dismissed')) return
    const timer = setTimeout(() => setShowInstallDialog(true), 900)
    return () => clearTimeout(timer)
  }, [installPrompt])

  function dismissInstall() {
    sessionStorage.setItem('festio:install-prompt-dismissed', '1')
    setShowInstallDialog(false)
  }

  async function installPass() {
    if (!installPrompt) return
    installPrompt.prompt()
    const result = await installPrompt.userChoice.catch(() => null)
    setInstallState(result?.outcome === 'accepted' ? 'installed' : '')
    setInstallPrompt(null)
    setShowInstallDialog(false)
  }

  const loadJourney = useCallback(async () => {
    if (!event?.id || !accessToken || previewMock) return
    try {
      const data = await api.guestExperience(event.id, accessToken)
      setJourney(data)
      setJourneyError('')
    } catch { setJourneyError('Programme, meals and next steps could not refresh. Displayed information may be out of date.') }
  }, [event?.id, accessToken, previewMock])

  useEffect(() => { loadJourney() }, [loadJourney])
  useEffect(() => {
    if (!event?.id || !accessToken || previewMock) return
    api.guestLiveContent(event.id, accessToken).then(setGuestContent).catch(() => setGuestContent({ materials: [], certificates: [] }))
  }, [event?.id, accessToken, previewMock])
  useEffect(() => {
    if (!event?.id || !accessToken || previewMock || !event.engagement_enabled) { setLiveParticipation({}); return }
    let cancelled = false
    api.liveGuestSession(event.id, accessToken)
      .then(({ token }) => api.liveGuestProgramParticipation(token))
      .then((rows) => { if (!cancelled) setLiveParticipation(Object.fromEntries(rows.map((row) => [row.session_id, row]))) })
      .catch(() => { if (!cancelled) setLiveParticipation({}) })
    return () => { cancelled = true }
  }, [event?.id, event?.engagement_enabled, accessToken, previewMock])
  // Preview surface only: seed sample data instead of loading from the API,
  // so every module renders and the style choice is actually visible without
  // a real guest and RSVP.
  useEffect(() => {
    if (!previewMock) return
    setHub(PREVIEW_HUB)
    setJourney(PREVIEW_JOURNEY)
    setFeedbackForms([])
  }, [previewMock])
  useEffect(() => {
    const configured = hubLayout.defaultTab
    if (configured === 'activity_when_actionable') {
      setHubTab(journey?.next_steps?.length ? 'activity' : 'pass')
    } else if (['pass', 'activity', 'program', 'messages'].includes(configured)) {
      setHubTab(configured)
    } else if (journey?.next_steps?.length) {
      setHubTab((current) => current === 'pass' ? 'activity' : current)
    }
  }, [journey?.next_steps?.length, hubLayout.defaultTab])
  useEffect(() => {
    if (!event?.id || !accessToken || previewMock) return undefined
    const timer = setInterval(loadJourney, 30000)
    return () => clearInterval(timer)
  }, [event?.id, accessToken, previewMock, loadJourney])

  const loadFeedback = useCallback(async () => {
    if (!event?.id || !accessToken || previewMock) return
    try {
      const data = await api.guestFeedback(event.id, accessToken)
      setFeedbackForms(data.forms || [])
      setFeedbackAnswers(Object.fromEntries((data.forms || []).map((form) => [form.step_id, form.answers || {}])))
    } catch { setFeedbackForms([]) }
  }, [event?.id, accessToken, previewMock])

  useEffect(() => { loadFeedback() }, [loadFeedback])
  useEffect(() => {
    if (!feedbackForms.length || new URLSearchParams(window.location.search).get('focus') !== 'feedback') return
    setHubTab('activity')
    const timer = setTimeout(() => document.getElementById('feedback')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 120)
    return () => clearTimeout(timer)
  }, [feedbackForms])

  async function submitFeedback(e, form) {
    e.preventDefault()
    setFeedbackBusy(form.step_id)
    setFeedbackError('')
    try {
      await api.submitGuestFeedback(event.id, accessToken, {
        step_id: form.step_id,
        answers: feedbackAnswers[form.step_id] || {},
      })
      setEditingFeedback('')
      await Promise.all([loadFeedback(), loadJourney()])
    } catch (err) {
      setFeedbackError(err.message)
    } finally {
      setFeedbackBusy('')
    }
  }

  async function markStepDone(stepId) {
    if (markingStepId) return
    setMarkingStepId(stepId)
    try { await api.markGuestStepDone(event.id, accessToken, stepId); await loadJourney() }
    catch { /* best-effort — the step just stays showing "Action required" */ }
    finally { setMarkingStepId(null) }
  }

  async function submitConsent(e) {
    e.preventDefault()
    const name = signName.trim()
    if (!name) return
    setSigning(true)
    setSignError('')
    try {
      await api.signGuestConsent(event.id, accessToken, { signer_name: name, signature_text: name })
      setSignName('')
      await loadJourney()
    } catch (err) {
      setSignError(err.message)
    } finally {
      setSigning(false)
    }
  }

  useEffect(() => {
    if (!event?.id || !accessToken || previewMock) return
    let cancelled = false
    let accessRejected = false
    setHubFailure(null)
    async function load() {
      if (accessRejected) return
      try {
        const data = await api.guestHub(event.id, accessToken)
        if (!cancelled) { setHub(data); setError(''); setHidden(false); setHubFailure(null) }
      } catch (err) {
        if (cancelled) return
        const msg = err.message || ''
        if (!appLayout && (msg.includes('disabled') || (msg.includes('accepted') && !journeyLayout && !completeLayout))) {
          setHidden(true)
          return
        }
        const failure = [401, 404].includes(err.status) ? 'access'
          : err.status === 403 && msg.includes('accepted') ? 'pending' : 'connection'
        if (failure !== 'connection') { accessRejected = true; setHub(null) }
        setHubFailure(failure)
        setError('Event updates are temporarily unavailable.')
      }
    }
    load()
    const id = setInterval(load, 25000)
    return () => { cancelled = true; clearInterval(id) }
  }, [event?.id, accessToken, previewMock, hubRetry, journeyLayout, completeLayout, appLayout])

  // Speaker Showcase cross-link — same public token endpoint the ticketing
  // carousel and standalone page use, not a separate implementation. Default
  // is to reveal speakers only after RSVP confirmation; speaker_show_before_rsvp
  // is a per-event opt-in for organizers who want it visible earlier (matching
  // how the ticketing site always shows it, since that's a pre-purchase context).
  const speakersVisible = event?.speaker_enabled && (confirmed || event?.speaker_show_before_rsvp)
  // A guest who hasn't RSVP'd yet (and has no prior token) has no accessToken
  // at all — the early-return below would otherwise hide the whole Hub, speakers
  // included, regardless of this opt-in. Land them straight on the Speakers tab
  // since the rest of the Hub (pass/activity/messages) has nothing to show them yet.
  useEffect(() => {
    if (!accessToken && speakersVisible) setHubTab('speakers')
  }, [accessToken, speakersVisible])
  useEffect(() => {
    if (!speakersVisible || !event?.speaker_token) { setSpeakers(null); return }
    api.getSpeakerPage(event.speaker_token).then((d) => setSpeakers(d.speakers)).catch(() => setSpeakers(null))
  }, [speakersVisible, event?.speaker_token])

  async function sendMessage(e) {
    e.preventDefault()
    if (previewMock) { setError('Design preview. No message was sent.'); return }
    if (!message.trim()) return
    setSending(true)
    try {
      const sent = await api.sendGuestDirectMessage(event.id, accessToken, message.trim())
      setHub((h) => h ? { ...h, direct_messages: [...(h.direct_messages || []), sent] } : h)
      setMessage('')
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setSending(false)
    }
  }

  async function sendChat(e) {
    e.preventDefault()
    if (previewMock) { setError('Design preview. No message was sent.'); return }
    if (!chatMessage.trim()) return
    setSendingChat(true)
    try {
      const sent = await api.sendGuestChatMessage(event.id, accessToken, chatMessage.trim())
      setHub((h) => h ? { ...h, chat_messages: [...(h.chat_messages || []), sent] } : h)
      setChatMessage('')
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setSendingChat(false)
    }
  }

  if ((!accessToken && !speakersVisible && !previewMock) || hidden) return null
  if (appLayout && !hub) return <EventApp event={event} hub={null} failure={hubFailure} onRetry={() => setHubRetry(n => n + 1)} onViewEvent={onViewEvent} designTheme={designTheme} />
  // A failed or slow pass lookup must never masquerade as a pending guest in
  // the legacy companion layout. Keep the selected layout while recovering.
  if (accessToken && !hub && (journeyLayout || completeLayout)) {
    return <GuestHubAccessState event={event} failure={hubFailure} onRetry={() => setHubRetry((n) => n + 1)} onViewEvent={onViewEvent} />
  }
  const colors = designColors(designTheme, event)
  const helpEmail = event?.contact_email || event?.support_email || event?.host_email
  // The detailed-service view for the two mobile-first layouts is a reading
  // surface. It must stay legible even when an event uses a mixed light/dark
  // brand palette, where a generic theme gradient can put pale text on a pale card.
  const serviceWorkspaceTone = {
    background: '#f4f7f5', surface: '#ffffff', accent: '#08745c', primary: '#092f35',
    text: '#102f34', muted: '#476167', label: '#526c71', panel: '#ffffff',
    panelStrong: '#ffffff', chip: '#f3f8f5', border: '#c9d9d3', shadow: 'rgba(15,47,44,.14)',
  }
  const tone = appLayout || (flowServicesOpen && (journeyLayout || completeLayout))
    ? serviceWorkspaceTone
    : readableTone(colors)
  const hasRsvp = event?.rsvp_enabled !== false
  const passStatus = hub?.guest?.checked_out
    ? { label: 'Checked out', icon: '↩' }
    : hub?.guest?.admitted
      ? { label: 'Ready for entry', icon: '✓' }
      : { label: 'Not checked in yet', icon: '◷' }
  const passCells = [
    hub?.guest?.table_name && { l: seatingTerm(event), v: hub.guest.table_name, ic: '🪑' },
    hub?.guest?.seat_number && { l: seatTerm(event), v: hub.guest.seat_number, ic: '🎟️' },
    { l: 'Status', v: hub?.guest?.admitted ? 'Admitted' : 'Not yet', ic: hub?.guest?.admitted ? '🟢' : '⚪' },
    event?.venue_name && { l: 'Venue', v: event.venue_name, ic: '📍' },
  ].filter(Boolean)
  const passNextStep = hub?.guest?.admitted ? journey?.next_steps?.[0] : null
  const programDays = journey?.program?.days || []
  const selectedProgramDay = programDays.find((day) => day.date === programDay)
    || programDays.find((day) => day.segments?.some((segment) => segment.active))
    || programDays.find((day) => day.segments?.some((segment) => new Date(segment.ends_at) > new Date()))
    || programDays[0]
  const visibleProgramSegments = (selectedProgramDay?.segments || []).filter((segment) =>
    [segment.title, segment.description, segment.room, segment.speaker, ...(segment.age_groups || [])].filter(Boolean).join(' ').toLowerCase().includes(programSearch.trim().toLowerCase()))
  const programSearchControl = <div className="mt-3">{programmeControl}
    <label className="block text-xs font-bold">Find a session, room, speaker or age group
      <input type="search" value={programSearch} onChange={(e) => setProgramSearch(e.target.value)} placeholder="Search this day's timetable…" className="mt-2 w-full rounded-xl border p-3 text-sm" style={{ background: tone.panel, borderColor: tone.border, color: tone.text }}/>
    </label>
    <p className="mt-2 text-xs" style={{ color: tone.muted }}>Times shown in {event?.timezone || 'the event timezone'}. {visibleProgramSegments.length} session(s) match. The timetable does not grant admission to restricted sessions.</p>
  </div>


  // Explicit event configuration opts in; unrelated journey feature flags stay off.
  if (designTheme?.page_config?.communityReview?.enabled && hub && !event?.junior_guardian_handoff_enabled) {
    return <ConventionGuestHub previewMock={previewMock} event={event} hub={hub} journey={journey} config={{...designTheme.page_config.communityReview, sendMessage: text => api.sendGuestDirectMessage(event.id, accessToken, text)}} error={error} onRetry={() => setHubRetry(n => n + 1)} />
  }
  const showGuardianPanels = !previewMock && event?.junior_guardian_handoff_enabled && accessToken
  if (journeyLayout && hub && !flowServicesOpen) return <><GuardianConfirmPanel pending={pendingGuardianConfirmations} onConfirm={confirmGuardianPickup} />{showGuardianPanels && <ManageGuardiansPanel token={accessToken} />}<JourneyGuestHubView programmeControl={programmeControl} event={event} hub={hub} journey={journey} previewMock={previewMock} designTheme={designTheme} guestContent={guestContent} onOpenServices={setFlowServicesOpen} moduleVisible={hubModuleVisible} /></>
  if (completeLayout && hub && !flowServicesOpen) return <div data-event-brand={eventBrandingKey(event)} style={eventBrandingStyle(event, designTheme)}><GuardianConfirmPanel pending={pendingGuardianConfirmations} onConfirm={confirmGuardianPickup} />{showGuardianPanels && <ManageGuardiansPanel token={accessToken} />}<CompleteGuestHubView programmeControl={programmeControl} event={event} hub={hub} journey={journey} previewMock={previewMock} designTheme={designTheme} guestContent={guestContent} onOpenServices={setFlowServicesOpen} moduleVisible={hubModuleVisible} /></div>

  if (guidedLayout) {
    const isConfirmed = !hasRsvp || hub?.guest?.rsvp_status === 'confirmed'
    const consent = journey?.consent
    const needsConsent = !!(consent?.required && !consent.signed)
    // A required step marked blocks_checkin (e.g. a third-party waiver link)
    // is just as much a hard pre-entry gate as native consent, but the guest
    // has no other way to learn about it before arriving at the door.
    const blockingStep = (journey?.steps || []).find((s) => s.required && s.blocks_checkin && !['completed', 'overridden'].includes(s.status))
    const wantsMeal = journey?.menu_selectable && !journey?.menu_has_choices
    // Single highest-priority action, in the order a guest actually needs to
    // resolve them — never a queue of competing "do this" cards.
    let nextStep = { icon: '→', label: 'Next step', text: 'Present your Festio Pass at check-in.', urgent: false, action: null }
    if (hasRsvp && hub?.guest?.rsvp_status && hub.guest.rsvp_status !== 'confirmed') {
      nextStep = hub.guest.rsvp_status === 'pending'
        ? { icon: '⏳', label: 'Next step', text: "We'll notify you once your registration is reviewed.", urgent: false }
        : hub.guest.rsvp_status === 'waitlisted'
          ? { icon: '⏳', label: 'Next step', text: "We'll notify you if a spot opens up.", urgent: false }
          : { icon: '💬', label: 'Next step', text: 'Contact the host if this doesn’t look right.', urgent: false }
    } else if (needsConsent) {
      nextStep = { icon: '📝', label: 'Action required', text: `Sign ${consent.form?.title || 'your consent form'} before check-in.`, urgent: true }
    } else if (blockingStep) {
      const reported = !!blockingStep.metadata?.guest_reported_done
      nextStep = reported
        ? { icon: '✓', label: 'Submitted', text: `"${blockingStep.title}" — we'll confirm this at check-in.`, urgent: false, action: null }
        : {
          icon: '📝', label: 'Action required', text: `Complete "${blockingStep.title}" before check-in.`, urgent: true,
          action: blockingStep.action_url ? { href: blockingStep.action_url, text: 'Open link →', external: true } : null,
          markDone: { stepId: blockingStep.id, busy: markingStepId === blockingStep.id },
        }
    } else if (wantsMeal) {
      nextStep = { icon: '🍽️', label: 'Next step', text: 'Choose your food order on your Festio Pass.', urgent: false }
    } else if (journey?.program?.current_segments?.[0]) {
      const live = journey.program.current_segments[0]
      const canJoinLive = event?.engagement_enabled && hub?.guest?.qr_token
      nextStep = {
        icon: '●', label: 'Ongoing now',
        text: `${live.title}${live.category ? ` · ${live.category}` : ''} · Until ${fmtTime(live.ends_at, event?.timezone)}`,
        urgent: false,
        action: canJoinLive ? {
          href: `/live/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}&session=${encodeURIComponent(live.step_id)}`,
          text: liveParticipation[live.step_id]?.participated ? 'Open Festio Live again →' : 'Join Festio Live →',
        } : null,
      }
    } else if (journey?.program?.next_segments?.[0]) {
      const upcoming = journey.program.next_segments[0]
      nextStep = { icon: '◷', label: 'Up next', text: `${upcoming.title} · Starts ${fmtTime(upcoming.starts_at, event?.timezone)}`, urgent: false, action: null }
    } else if (passNextStep) {
      nextStep = { icon: '🎁', label: 'Next step', text: `After entry · ${passNextStep.title}`, urgent: false, action: null }
    } else if (hub?.guest?.admitted) {
      nextStep = { icon: '✓', label: "You're all set", text: 'Enjoy the event.', urgent: false, action: null }
    }

    // Journey checklist: every self-contained step rolls up as its own line,
    // except session_attendance (usually dozens of entries — check-in is
    // staff-scanned, not a guest action, so they collapse into one count)
    // and consent/meal, which already have a richer real-time source above.
    const rawSteps = (journey?.steps || []).filter((s) => s.status !== 'skipped')
    const sessionSteps = rawSteps.filter((s) => s.type === 'session_attendance')
    const otherSteps = rawSteps.filter((s) => !['session_attendance', 'consent', 'meal_selection'].includes(s.type))
    // Whether there's any real Experience-driven content to show — computed
    // independently of the "Registration completed"/"Pass ready" baseline
    // rows below, since events without RSVP enabled (attendance_mode !==
    // "rsvp", e.g. invite-only) never get a "Registration completed" row at
    // all. Gating on journeyRows.length alone previously hid a real 33-step
    // published program on exactly this kind of event.
    const hasJourneyContent = !!(otherSteps.length || sessionSteps.length || consent?.required || journey?.menu_selectable || feedbackForms.length)
    const journeyRows = []
    if (hasRsvp) journeyRows.push({ done: true, label: 'Registration completed' })
    if (hub?.guest?.qr_token) journeyRows.push({ done: true, label: 'Festio Pass ready' })
    if (consent?.required) journeyRows.push({ done: consent.signed, now: needsConsent, label: consent.signed ? 'Consent signed' : `Sign ${consent.form?.title || 'consent form'}` })
    if (journey?.menu_selectable) journeyRows.push({ done: journey.menu_has_choices, now: wantsMeal, label: journey.menu_has_choices ? 'Food order selected' : 'Choose your food order' })
    otherSteps.forEach((s) => journeyRows.push({ done: ['completed', 'overridden'].includes(s.status), now: s.actionable, label: s.title }))
    if (sessionSteps.length) {
      const sDone = sessionSteps.filter((s) => ['completed', 'overridden'].includes(s.status)).length
      journeyRows.push({ done: sDone === sessionSteps.length, label: `Attend your scheduled sessions — ${sDone}/${sessionSteps.length}` })
    }
    if (feedbackForms.length) journeyRows.push({ done: feedbackForms.every((f) => f.submitted), now: feedbackForms.some((f) => !f.submitted), label: 'Share event feedback' })
    const liveProgramRows = Object.values(liveParticipation)
    if (liveProgramRows.some((row) => row.activity_count > 0)) {
      const participated = liveProgramRows.filter((row) => row.participated).length
      journeyRows.push({ done: participated === liveProgramRows.filter((row) => row.activity_count > 0).length, label: `Join program Live moments — ${participated}/${liveProgramRows.filter((row) => row.activity_count > 0).length}` })
    }
    let firstNow = false
    journeyRows.forEach((r) => { if (r.now) { if (firstNow) r.now = false; firstNow = true } })
    const journeyDone = journeyRows.filter((r) => r.done).length

    const dateLabel = event?.event_date
      ? `${fmtDate(event.event_date, event.timezone)}${event.event_end_date ? ` – ${fmtDate(event.event_end_date, event.timezone)}` : ''}`
        + (event?.event_time_tbd ? '' : ` · ${fmtTime(event.event_date, event.timezone)}`)
      : ''
    const consolidatedVenue = [event?.venue_name, event?.venue_address].filter(Boolean).join(' · ')
    const eventEnd = event?.event_end_date || event?.event_date
    const journeyPhase = eventEnd && parseUtc(eventEnd) < new Date()
      ? 'Event complete'
      : hub?.guest?.admitted
        ? 'Checked in'
        : isConfirmed
          ? 'Preparing for event'
          : 'Registration in progress'
    const hasExperienceModules = !!(passCells.some((c) => c.l === seatingTerm(event) || c.l === seatTerm(event)) || consent?.required || journey?.menu_enabled)

    const guidedView = (
      <section className="py-2">
        <EventWebsiteLink eventId={event.id} externalWebsiteUrl={event.external_website_url} previewMock={previewMock} className="mx-auto mb-3 block w-fit rounded-xl border px-4 py-2 font-bold" />
        {(journeyLayout || completeLayout) && flowServicesOpen && (
          <div className="mx-auto mb-3 w-full max-w-[560px]">
            <button type="button" onClick={() => setFlowServicesOpen('')} className="min-h-11 rounded-xl border px-4 py-2 text-sm font-extrabold" style={{ background: tone.panelStrong, borderColor: tone.border, color: tone.text }}>← Back to GuestHub home</button>
          </div>
        )}
        <div className={`mx-auto w-full max-w-[560px] rounded-[1.65rem] border p-5 shadow-2xl backdrop-blur sm:p-6 fh-hub-style-${hubStyle} ${completeLayout ? 'fh-complete-layout' : journeyLayout ? 'fh-journey-layout' : 'fh-companion-layout'}`}
          data-event-brand={eventBrandingKey(event)}
          style={{ ...eventBrandingStyle(event, designTheme), background: `linear-gradient(145deg, ${tone.background}, ${tone.surface})`, borderColor: tone.border, color: tone.text, boxShadow: `0 22px 48px ${tone.shadow}` }}>
          {(journeyLayout || completeLayout) && (
            <header className={completeLayout ? 'fh-complete-banner' : 'fh-journey-hero'}>
              <div className="fh-journey-brand-row">
                <div className="fh-journey-mark">{event?.logo_url ? <img src={event.logo_url} alt="" /> : (event?.name || 'F').trim().slice(0, 1).toUpperCase()}</div>
                <div>
                  <div className="fh-journey-kicker">YOUR EVENT COMPANION</div>
                  <div className="fh-journey-event-name">{event?.name || 'Event'}</div>
                </div>
              </div>
              <div className="fh-journey-phase">{journeyPhase}</div>
              <div className="fh-journey-welcome">Welcome, <strong>{hub?.guest?.name || 'Guest'}</strong></div>
              <div className="fh-journey-meta">{[dateLabel, event?.venue_name].filter(Boolean).join(' · ')}</div>
            </header>
          )}
          {(journeyLayout || completeLayout) && (
            <div className={completeLayout ? 'fh-complete-home' : 'fh-journey-home'}>
              <div className="fh-journey-readiness">
                <div>
                  <div className="fh-journey-section-label">Your event progress</div>
                  <strong>{journeyRows.length ? `${journeyDone} of ${journeyRows.length} items complete` : isConfirmed ? 'Registration confirmed' : 'Registration in progress'}</strong>
                </div>
                <span>{journeyRows.length ? `${Math.round(100 * journeyDone / journeyRows.length)}%` : isConfirmed ? '100%' : '0%'}</span>
              </div>
              <div className="fh-journey-progress"><i style={{ width: `${journeyRows.length ? Math.round(100 * journeyDone / journeyRows.length) : isConfirmed ? 100 : 0}%`, background: tone.accent }} /></div>
              <nav className="fh-journey-grid" aria-label="GuestHub sections">
                <a href="#journey-pass"><span>▦</span><b>My Pass</b><small>Entry QR and access</small></a>
                {hubModuleVisible('live_program') && programDays.length > 0 && <a href="#journey-program"><span>□</span><b>Programme</b><small>Schedule and next session</small></a>}
                {speakersVisible && speakers?.length > 0 && <a href="#journey-speakers"><span>♟</span><b>Speakers</b><small>People and sessions</small></a>}
                {consolidatedVenue && <a href="#journey-details"><span>⌖</span><b>Venue</b><small>Location and directions</small></a>}
                {event?.registry_enabled && event?.registry_token && <a href={`/registry/${event.registry_token}`}><span>♡</span><b>Giving</b><small>Gift list and support</small></a>}
                {hubModuleVisible('live') && event?.engagement_enabled && hub?.guest?.qr_token && <a href={`/live/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}`}><span>▶</span><b>Festio Live</b><small>Polls, Q&amp;A and activities</small></a>}
                {!!hub?.announcements?.length && <a href="#journey-updates"><span>●</span><b>Updates</b><small>Organizer announcements</small></a>}
                <a href="#journey-help"><span>?</span><b>Help</b><small>Contact the event team</small></a>
              </nav>
            </div>
          )}
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="text-2xl font-extrabold">{completeLayout ? 'Your event home' : journeyLayout ? 'Your journey' : 'FestioHub'}</h2>
              {hasRsvp && hub?.guest?.rsvp_status && (
                <span className="mt-1 inline-block rounded-full px-2.5 py-0.5 text-[11px] font-extrabold uppercase tracking-wide" style={{ background: `${tone.accent}22`, color: tone.text }}>
                  {hub.guest.rsvp_status === 'confirmed' ? 'Attending' : hub.guest.rsvp_status}
                </span>
              )}
            </div>
          </div>

          {error && <div className="mt-4 rounded-2xl border border-amber-300/25 bg-amber-300/10 px-4 py-3 text-sm text-amber-50">{error}</div>}

          {/* Pass — primary tier. Fixed white/near-black card (viewer light/dark
              mode, not the organizer's Design Studio palette) so the QR and
              status stay legible regardless of theme — the same choice the
              existing /scan pass view already makes (ScanAutoPage.jsx:837),
              not a new pattern. Accent color still shows through on the
              buttons and border glow, just not the whole card body. */}
          {isConfirmed ? (
            <div id={(journeyLayout || completeLayout) ? 'journey-pass' : undefined} className={`fh-pass-tier fh-hub-style-${hubStyle} mt-5 overflow-hidden rounded-[1.4rem] border border-slate-200 bg-white text-center shadow-2xl dark:border-slate-800 dark:bg-slate-900`}
              style={{ boxShadow: `0 0 40px -14px ${colors.accent || tone.accent}70` }}>
              <div className="p-5">
                <span className="fh-pass-status-chip inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-extrabold text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300">
                  <span aria-hidden="true">{passStatus.icon}</span>{passStatus.label}
                </span>
                <div className="fh-pass-welcome mt-3 text-sm font-semibold text-slate-500 dark:text-slate-400">Welcome,</div>
                <div className="fh-hub-guest-name text-xl font-extrabold text-slate-900 dark:text-white">{hub?.guest?.name || 'Guest'}</div>
                {!previewMock && <PassLabels token={hub?.guest?.qr_token}/>}
                {hub?.guest?.qr_token && (
                  <div className="fh-pass-qr-frame relative mx-auto mt-4 max-w-[240px] rounded-2xl border border-slate-200 bg-white p-3 dark:border-slate-700">
                    <img src={previewMock ? PREVIEW_QR_DATA_URI : `/api/scan/${hub.guest.qr_token}/qr.png`} alt="Your QR pass code" className="mx-auto h-48 w-48" />
                  </div>
                )}
                {hub?.guest?.qr_token && <div className="fh-pass-footnote mt-3 text-xs font-bold text-slate-400">Your Festio Pass · show this at check-in</div>}
                {hub?.guest?.qr_token && (
                  <div className="mt-4 grid gap-2">
                    <a href={`/scan/${hub.guest.qr_token}`} style={colors.accent ? { background: colors.accent } : undefined} className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-teal-400 px-5 py-3 text-base font-extrabold text-slate-950 shadow-sm hover:bg-teal-300">
                      View Full Pass
                    </a>
                    {hubModuleVisible('festiome') && hub?.capabilities?.festiome && (
                      <a href={`/festiome/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}`} className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border-2 bg-slate-50 px-5 py-2.5 text-sm font-extrabold text-slate-800 dark:bg-slate-800 dark:text-white" style={{ borderColor: colors.accent || undefined }}>
                        💬 Open FestioMe
                      </a>
                    )}
                    {hubModuleVisible('live') && event?.engagement_enabled && (
                      <a href={`/live/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}${journey?.program?.current_segments?.[0] ? `&session=${encodeURIComponent(journey.program.current_segments[0].step_id)}` : ''}`} className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border-2 bg-slate-50 px-5 py-2.5 text-sm font-extrabold text-slate-800 dark:bg-slate-800 dark:text-white" style={{ borderColor: colors.accent || undefined }}>
                        Join Festio Live
                      </a>
                    )}
                  </div>
                )}
                {event?.registry_enabled && event?.registry_token && (
                  <a href={`/registry/${event.registry_token}`} className="mt-2 flex min-h-10 items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2 text-sm font-extrabold text-slate-800 dark:border-slate-700 dark:bg-slate-800 dark:text-white">
                    🎁 View gift list
                  </a>
                )}
              </div>
            </div>
          ) : (
            <div className="mt-5 rounded-[1.4rem] border border-slate-200 bg-white p-6 text-center shadow-2xl dark:border-slate-800 dark:bg-slate-900">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 text-xs font-extrabold text-slate-600 dark:bg-slate-800 dark:text-slate-300">{passStatus.icon} {hub?.guest?.rsvp_status || 'Pending'}</span>
              <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">Your Festio Pass appears here once you're confirmed.</p>
            </div>
          )}

          <GuestSelfCheckinLink event={event} token={accessToken} preview={previewMock}/>
          {/* Next step — primary tier */}
          <div className="mt-3 flex items-start gap-3 rounded-2xl border p-4" style={{ background: nextStep.urgent ? `${tone.accent}18` : tone.panel, borderColor: nextStep.urgent ? tone.accent : tone.border }}>
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-base" style={{ background: tone.accent, color: tone.background }} aria-hidden="true">{nextStep.icon}</span>
            <div className="min-w-0 flex-1">
              <div className="text-[11px] font-extrabold uppercase tracking-wide" style={{ color: tone.accent }}>{nextStep.label}</div>
              <div className="mt-0.5 font-bold">{nextStep.text}</div>
              {nextStep.action && <a href={nextStep.action.href} {...(nextStep.action.external ? { target: '_blank', rel: 'noopener noreferrer' } : {})} className="mt-3 inline-flex min-h-10 items-center justify-center rounded-xl px-4 py-2 text-sm font-extrabold text-slate-950" style={{ background: tone.accent }}>{nextStep.action.text}</a>}
              {nextStep.markDone && (
                <button type="button" disabled={nextStep.markDone.busy} onClick={() => markStepDone(nextStep.markDone.stepId)} className="mt-2 inline-flex min-h-10 items-center justify-center rounded-xl border-2 px-4 py-2 text-sm font-extrabold" style={{ borderColor: tone.accent, color: tone.text }}>
                  {nextStep.markDone.busy ? 'Saving…' : "I've completed this"}
                </button>
              )}
            </div>
          </div>

          {/* Your Event Journey — only when Experience is actually enabled */}
          {/* consent/menu populate journeyRows even when full Experience is off
              (see experience.py's early-return path) — gate on having more
              than the baseline registration+pass rows, not on the module flag,
              so a consent- or menu-only event still gets its journey shown. */}
          {hasJourneyContent && (
            <div className="mt-3 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
              <button type="button" onClick={() => setShowAllActivity((v) => !v)} className="flex w-full items-center justify-between gap-3 text-left">
                <span className="text-xs font-extrabold uppercase tracking-[0.14em]" style={{ color: tone.label }}>Your Event Journey</span>
                <span className="text-xs font-extrabold" style={{ color: tone.accent }}>{journeyDone}/{journeyRows.length} {showAllActivity ? '▾' : '▸'}</span>
              </button>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full" style={{ background: `${tone.accent}22` }}>
                <div className="h-full rounded-full" style={{ width: `${Math.round(100 * journeyDone / journeyRows.length)}%`, background: tone.accent }} />
              </div>
              {showAllActivity && (
                <ol className="mt-3 space-y-2">
                  {journeyRows.map((r, i) => (
                    <li key={i} className="flex items-center gap-2.5 text-sm">
                      <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full text-[10px] font-extrabold" style={{ background: r.done ? tone.accent : r.now ? `${tone.accent}55` : `${tone.accent}18`, color: r.done ? tone.background : tone.text }}>{r.done ? '✓' : i + 1}</span>
                      <span style={{ color: r.done && !r.now ? tone.muted : tone.text, fontWeight: r.now ? 700 : 500 }}>{r.label}</span>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          )}

          {/* Event Details — one consolidated block; hotel folds in here too */}
          <div id={(journeyLayout || completeLayout) ? 'journey-details' : undefined} className="mt-3 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
            <div className="text-xs font-extrabold uppercase tracking-[0.14em]" style={{ color: tone.label }}>Event Details</div>
            <div className="mt-3 space-y-2.5 text-sm">
              {dateLabel && <div className="flex items-center gap-2.5"><span aria-hidden="true">📅</span><span className="font-bold">{dateLabel}</span></div>}
              {consolidatedVenue && <div className="flex items-start gap-2.5"><span aria-hidden="true" className="mt-0.5">📍</span><a href={event.venue_address ? mapUrl(event.venue_address) : undefined} target="_blank" rel="noopener noreferrer" className="font-bold underline decoration-2 underline-offset-2" style={{ color: tone.accent }}>{consolidatedVenue}</a></div>}
              {(event?.hotel_name || event?.hotel_address) && <div className="flex items-start gap-2.5"><span aria-hidden="true" className="mt-0.5">🏨</span><a href={event.hotel_address ? mapUrl(event.hotel_address) : undefined} target="_blank" rel="noopener noreferrer" className="font-bold underline decoration-2 underline-offset-2" style={{ color: tone.accent }}>{[event.hotel_name, event.hotel_address].filter(Boolean).join(' · ')}</a></div>}
            </div>
          </div>

          {/* Your Experience — only the modules this event actually uses */}
          {hasExperienceModules && (
            <div id="journey-experience" className="mt-3 scroll-mt-4 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
              <div className="text-xs font-extrabold uppercase tracking-[0.14em]" style={{ color: tone.label }}>{appLayout ? 'Check-in consent' : 'Your Experience'}</div>
              {!appLayout && <div className="mt-3 grid grid-cols-2 gap-2">
                {passCells.filter((c) => c.l !== 'Status' && c.l !== 'Venue').map((cell) => (
                  <div key={cell.l} className="rounded-xl border p-2.5" style={{ background: tone.panelStrong, borderColor: tone.border }}>
                    <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wide" style={{ color: tone.label }}><span aria-hidden="true">{cell.ic}</span>{cell.l}</div>
                    <div className="mt-0.5 text-sm font-extrabold">{cell.v}</div>
                  </div>
                ))}
                {consent?.required && (
                  <div className="rounded-xl border p-2.5" style={{ background: tone.panelStrong, borderColor: tone.border }}>
                    <div className="text-[10px] font-bold uppercase tracking-wide" style={{ color: tone.label }}>Consent</div>
                    <div className="mt-0.5 text-sm font-extrabold" style={{ color: consent.signed ? tone.text : tone.accent }}>{consent.signed ? 'Signed ✓' : 'Action needed'}</div>
                  </div>
                )}
                {journey?.menu_enabled && (
                  <div className="rounded-xl border p-2.5" style={{ background: tone.panelStrong, borderColor: tone.border }}>
                    <div className="text-[10px] font-bold uppercase tracking-wide" style={{ color: tone.label }}>Food order</div>
                    <div className="mt-0.5 text-sm font-extrabold">{journey.menu_has_choices ? 'Selected' : journey.menu_selectable ? 'Not yet' : 'Provided'}</div>
                  </div>
                )}
              </div>}
              {appLayout && consent?.signed && <p className="mt-3 font-bold">Signed ✓</p>}
              {appLayout && consent?.form && (
                <section className="mt-3 rounded-xl border p-3" style={{ borderColor: tone.border }}>
                  <h3 className="font-bold">{consent.form.title}</h3>
                  <p className="text-sm">Form version {consent.form.version}</p>
                  <div className="mt-2 whitespace-pre-wrap text-sm">{consent.form.body}</div>
                  {!hub?.guest?.admitted && <p className="mt-2 text-sm">Check in with event staff before signing.</p>}
                  {consent.signed && <a className="mt-2 inline-flex items-center font-bold underline" href={api.consentPdfDownloadUrl(accessToken)} target="_blank" rel="noreferrer">Download signed consent PDF</a>}
                </section>
              )}
              {consent?.form && !consent.signed && (!appLayout || hub?.guest?.admitted) && (
                <form onSubmit={submitConsent} className="mt-3 flex flex-col gap-2 sm:flex-row">
                  <input value={signName} onChange={(e) => setSignName(e.target.value)} maxLength={255} placeholder={`Type your full name to sign ${consent.form.title}`}
                    className="min-h-11 flex-1 rounded-xl border px-4 py-2 text-sm placeholder-slate-400" style={{ background: tone.panel, borderColor: tone.border, color: tone.text }} />
                  <button disabled={signing || !signName.trim()} style={colors.accent ? { background: colors.accent } : undefined} className="min-h-11 rounded-xl bg-teal-400 px-5 py-2 text-sm font-extrabold text-slate-950 disabled:opacity-50">{signing ? 'Signing...' : 'Sign & agree'}</button>
                </form>
              )}
              {signError && <p className="mt-2 text-sm text-amber-400">{signError}</p>}
              {!appLayout && journey?.menu_selectable && hub?.guest?.qr_token && (
                <a href={`/scan/${encodeURIComponent(hub.guest.qr_token)}#orders`} className="mt-3 inline-flex min-h-11 w-full items-center justify-center rounded-xl px-4 py-2 text-sm font-extrabold text-slate-950" style={{ background: tone.accent }}>
                  {journey.menu_locked ? 'View order details' : journey.menu_has_choices ? 'View or change order' : 'Choose your order'}
                </a>
              )}
            </div>
          )}

          {/* Your Schedule */}
          {/* program.enabled can be true with zero days -- e.g. an event whose
              Experience steps are plain session_attendance items rather than
              timed is_segment ones. Gate on real content, not just the flag,
              same fix as the journey card above. */}
          {hubModuleVisible('live_program') && journey?.program?.enabled && programDays.length > 0 && (
            <div id={(journeyLayout || completeLayout) ? 'journey-program' : undefined} className="mt-3 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
              <div className="text-xs font-extrabold uppercase tracking-[0.14em]" style={{ color: tone.label }}>Your Schedule</div>{programSearchControl}
              {!!programDays.length && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {programDays.map((day) => <button key={day.date} type="button" onClick={() => setProgramDay(day.date)} className="rounded-full px-3 py-1.5 text-xs font-extrabold" style={{ background: selectedProgramDay?.date === day.date ? tone.accent : tone.chip, color: selectedProgramDay?.date === day.date ? tone.background : tone.text }}>{day.label}</button>)}
                </div>
              )}
              {selectedProgramDay && (
                <div className="mt-3 divide-y" style={{ borderColor: tone.border }}>
                  {visibleProgramSegments.map((segment) => {
                    const state = programSegmentState(segment)
                    const isNext = state === 'upcoming' && journey.program.next_segments?.[0]?.step_id === segment.step_id
                    const label = state === 'ongoing' ? 'Ongoing' : isNext ? 'Next' : state === 'ended' ? 'Ended' : state === 'scheduled' ? 'Start announced' : 'Upcoming'
                    return <div key={segment.step_id} className={`flex gap-3 py-2.5 first:pt-0 ${state === 'ended' ? 'opacity-55' : ''}`}>
                      <div className="w-20 shrink-0 text-xs font-extrabold" style={{ color: state === 'ongoing' || isNext ? tone.accent : tone.label }}>{fmtTime(segment.starts_at, event?.timezone)}</div>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2 font-bold">
                          {segment.title}
                          <span className="rounded-full px-2 py-0.5 text-[10px] font-extrabold uppercase" style={{ background: state === 'ongoing' || isNext ? `${tone.accent}22` : tone.chip, color: state === 'ongoing' || isNext ? tone.accent : tone.label }}>{label}</span>
                        </div>
                        <div className="mt-1 text-xs" style={{ color: tone.muted }}>{[segment.room, segment.speaker, ...(segment.age_groups || [])].filter(Boolean).join(" · ")}</div>{segment.description && <div className="text-xs" style={{ color: tone.muted }}>{segment.description}</div>}
                        {state === 'ongoing' && event?.engagement_enabled && hub?.guest?.qr_token && <a href={`/live/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}&session=${encodeURIComponent(segment.step_id)}`} className="mt-2 inline-flex min-h-9 items-center justify-center rounded-lg px-3 py-1.5 text-xs font-extrabold text-slate-950" style={{ background: tone.accent }}>{liveParticipation[segment.step_id]?.participated ? 'Open Festio Live again →' : 'Join Festio Live →'}</a>}
                      </div>
                    </div>
                  })}
                </div>
              )}
            </div>
          )}

          {/* Speakers — horizontal strip, not one card per person */}
          {speakersVisible && speakers?.length > 0 && (
            <div id={(journeyLayout || completeLayout) ? 'journey-speakers' : undefined} className="mt-3 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
              <div className="flex items-center justify-between">
                <div className="text-xs font-extrabold uppercase tracking-[0.14em]" style={{ color: tone.label }}>Featured Speakers</div>
                {speakers.length > 6 && (
                  <button type="button" onClick={() => setShowAllSpeakers((visible) => !visible)} aria-expanded={showAllSpeakers} className="text-xs font-extrabold" style={{ color: tone.accent }}>
                    {showAllSpeakers ? 'Show fewer ↑' : `+${speakers.length - 6} more ↓`}
                  </button>
                )}
              </div>
              <div className={showAllSpeakers ? 'mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3' : 'mt-3 flex gap-3 overflow-x-auto pb-1'}>
                {speakers.slice(0, showAllSpeakers ? speakers.length : 6).map((s) => (
                  <div key={s.id} className={showAllSpeakers ? 'min-w-0 rounded-xl border p-2 text-center' : 'w-20 shrink-0 text-center'} style={showAllSpeakers ? { background: tone.chip, borderColor: tone.border } : undefined}>
                    {s.photo_url ? <img src={s.photo_url} alt="" className="mx-auto h-12 w-12 rounded-full object-cover" /> : <div className="mx-auto grid h-12 w-12 place-items-center rounded-full text-base" style={{ background: showAllSpeakers ? tone.panel : tone.chip }}>🎤</div>}
                    <div
                      className="mt-1.5 text-[10.5px] font-bold leading-tight"
                      style={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}
                    >
                      {s.name}
                    </div>
                    {showAllSpeakers && s.title && <div className="mt-1 truncate text-[10px]" style={{ color: tone.muted }}>{s.title}</div>}
                  </div>
                ))}
              </div>
            </div>
          )}

          {completeLayout && hub?.party?.length > 0 && (
            <div className="complete-party-card">
              <div className="complete-section-head"><h3>My Party ({hub.party.length})</h3></div>
              {hub.party.map((member) => (
                <div key={member.id} className="complete-party-person">
                  <span>{member.name?.split(/\s+/).map((part) => part[0]).slice(0, 2).join('').toUpperCase()}</span>
                  <div><b>{member.name}</b><small>{member.is_primary ? 'You' : member.relationship || member.guest_type || 'Guest'}</small></div>
                  <i>{member.admitted ? 'Checked in' : member.rsvp_status === 'confirmed' ? 'Registered' : member.rsvp_status}</i>
                </div>
              ))}
            </div>
          )}

          {!!(guestContent.materials?.length || guestContent.certificates?.length) && (
            <div id="journey-resources" className="mt-3 scroll-mt-4 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
              <div className="text-xs font-extrabold uppercase tracking-[0.14em]" style={{ color: tone.label }}>Resources & Certificates</div>
              {!!guestContent.certificates?.length && <div className="mt-3 grid gap-2">{guestContent.certificates.map((certificate) => <article key={certificate.id} className="rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border }}><strong className="block">{certificate.guest_name || 'My certificate'}</strong><small style={{ color: tone.muted }}>{certificate.certificate_number}</small><div className="mt-2 flex flex-wrap gap-2"><a href={certificate.verification_url} className="rounded-lg border px-3 py-2 text-xs font-extrabold" style={{ borderColor: tone.border, color: tone.text }}>Verify</a><a href={certificate.document_url} target="_blank" rel="noreferrer" className="rounded-lg px-3 py-2 text-xs font-extrabold" style={{ background: tone.accent, color: tone.background }}>Download PDF</a></div></article>)}</div>}
              {!!guestContent.materials?.length && <div className="mt-3 grid gap-2">{guestContent.materials.map((material) => <a key={material.id} href={material.source_url} target="_blank" rel="noreferrer" className="flex items-center justify-between rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border, color: tone.text }}><span><strong className="block">{material.title}</strong><small style={{ color: tone.muted }}>{material.session_title || 'Event resource'} · {material.kind}</small></span><span>Download →</span></a>)}</div>}
            </div>
          )}

          {/* Event Updates — only when there's something real to show */}
          {!!hub?.announcements?.length && (
            <div id={(journeyLayout || completeLayout) ? 'journey-updates' : undefined} className="mt-3 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
              <div className="text-xs font-extrabold uppercase tracking-[0.14em]" style={{ color: tone.label }}>Event Updates</div>
              <div className="mt-3 space-y-2.5">
                {hub.announcements.slice(0, 3).map((a) => (
                  <div key={a.id} className="rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border }}>
                    <div className="text-sm font-bold">{a.title}</div>
                    <p className="mt-1 text-xs leading-6" style={{ color: tone.muted }}><LinkifiedText text={a.body} color={tone.accent} /></p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Need Help — Message Host + Guest Chat folded under one card */}
          <div id={(journeyLayout || completeLayout || appLayout) ? 'journey-help' : undefined} className="mt-3 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
            <div className="text-xs font-extrabold uppercase tracking-[0.14em]" style={{ color: tone.label }}>{flowServicesOpen === 'communications' ? 'Communications' : 'Need Help?'}</div>
            {hub?.capabilities?.direct_host_messages ? (
              <>
                <div className="mt-3 max-h-40 space-y-2 overflow-auto">
                  {hub?.direct_messages?.length ? hub.direct_messages.map((m) => (
                    <div key={m.id} className={`rounded-xl px-3 py-2 text-sm ${m.sender_type === 'guest' ? 'ml-auto max-w-[85%]' : 'mr-auto max-w-[85%]'}`} style={{ background: m.sender_type === 'guest' ? `${tone.accent}22` : tone.chip, color: tone.text }}>{m.body}</div>
                  )) : <p className="text-sm" style={{ color: tone.label }}>Have a question for the organizer? Ask below.</p>}
                </div>
                <form onSubmit={sendMessage} className="mt-3 flex flex-col gap-2 sm:flex-row">
                  <input value={message} onChange={(e) => setMessage(e.target.value)} maxLength={1000} placeholder="Ask the host a question..." className="min-h-11 flex-1 rounded-xl border px-4 py-2 text-sm" style={{ background: tone.panelStrong, borderColor: tone.border, color: tone.text }} />
                  <button disabled={sending || !message.trim()} style={colors.accent ? { background: colors.accent } : undefined} className="min-h-11 rounded-xl bg-teal-400 px-5 py-2 text-sm font-extrabold text-slate-950 disabled:opacity-50">{sending ? 'Sending...' : 'Send'}</button>
                </form>
              </>
            ) : (
              <div className="mt-2 text-sm" style={{ color: tone.label }}><p>{event?.organizer_phones?.length ? 'You can contact the organizer directly below.' : "Message Host isn't enabled for this event."}</p>{helpEmail && <a className="mt-2 inline-block font-bold underline" href={`mailto:${helpEmail}`}>Email the event organizer →</a>}</div>
            )}
            <OrganizerContacts phones={event?.organizer_phones} />
            {hub?.capabilities?.guest_chat && (
              <>
                <div className="mt-4 border-t pt-3" style={{ borderColor: tone.border }}>
                  <div className="text-xs font-extrabold uppercase tracking-wide" style={{ color: tone.label }}>Guest Chat</div>
                  <div className="mt-2 max-h-40 space-y-2 overflow-auto">
                    {hub?.chat_messages?.length ? hub.chat_messages.map((m) => (
                      <div key={m.id} className={`rounded-xl px-3 py-2 text-sm ${m.guest_id === hub?.guest?.id ? 'ml-auto max-w-[85%]' : 'mr-auto max-w-[85%]'}`} style={{ background: m.guest_id === hub?.guest?.id ? `${tone.accent}22` : tone.chip, color: tone.text }}>{m.body}</div>
                    )) : <p className="text-sm" style={{ color: tone.label }}>A shared space for attending guests — no messages yet.</p>}
                  </div>
                  {hub?.capabilities?.guest_chat_posting && (
                    <form onSubmit={sendChat} className="mt-2 flex flex-col gap-2 sm:flex-row">
                      <input value={chatMessage} onChange={(e) => setChatMessage(e.target.value)} maxLength={1000} placeholder="Send a message to guests..." className="min-h-11 flex-1 rounded-xl border px-4 py-2 text-sm" style={{ background: tone.panelStrong, borderColor: tone.border, color: tone.text }} />
                      <button disabled={sendingChat || !chatMessage.trim()} className="min-h-11 rounded-xl bg-white px-5 py-2 text-sm font-extrabold text-slate-950 disabled:opacity-50">{sendingChat ? 'Sending...' : 'Send'}</button>
                    </form>
                  )}
                </div>
              </>
            )}
            {showInstallDialog && (
              <div className="mt-4 rounded-xl border p-3" style={{ background: tone.panelStrong, borderColor: tone.accent }}>
                <div className="text-sm font-extrabold">Install FestioHub</div>
                <p className="mt-1 text-xs" style={{ color: tone.muted }}>Keep your Pass on your home screen for quick access.</p>
                <div className="mt-2 flex gap-2"><button type="button" onClick={installPass} className="min-h-9 rounded-lg px-3 py-1.5 text-xs font-extrabold text-slate-950" style={{ background: tone.accent }}>Install</button><button type="button" onClick={dismissInstall} className="min-h-9 rounded-lg border px-3 py-1.5 text-xs font-bold" style={{ borderColor: tone.border, color: tone.text }}>Not now</button></div>
              </div>
            )}
            <div className="mt-4 flex flex-wrap items-center gap-2 border-t pt-3 text-xs" style={{ borderColor: tone.border, color: tone.label }}>
              {installPrompt && <button type="button" onClick={installPass} className="font-bold underline" style={{ color: tone.accent }}>Add to Home Screen</button>}
              {pushConfig && pushState !== 'enabled' && pushState !== 'blocked' && <button type="button" onClick={enablePush} disabled={pushBusy} className="font-bold underline" style={{ color: tone.accent }}>{pushBusy ? 'Enabling…' : 'Enable notifications'}</button>}
              {pushError && <span className="text-amber-400">{pushError}</span>}
            </div>
          </div>

          {feedbackForms.map((form, formIndex) => (
            <div data-app-panel="feedback" id={formIndex === 0 ? 'feedback' : undefined} key={form.step_id} className="mt-3 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 className="text-sm font-extrabold">{form.title}</h3>
                  {form.description && <p className="mt-1 text-xs" style={{ color: tone.muted }}>{form.description}</p>}
                </div>
                {form.submitted && <span className="rounded-full px-2.5 py-1 text-xs font-bold" style={{ background: `${tone.accent}22`, color: tone.text }}>Completed</span>}
              </div>
              {form.questions.length === 0 && form.external_url ? (
                form.embed_enabled ? (
                  <div className="mt-4 overflow-hidden rounded-xl border" style={{ borderColor: tone.border }}>
                    <iframe src={form.external_url} title={form.title} className="h-[70vh] w-full" style={{ border: 0 }} />
                  </div>
                ) : (
                  <a href={form.external_url} target="_blank" rel="noreferrer"
                    className="mt-4 inline-flex min-h-11 items-center rounded-xl px-5 py-2 text-sm font-extrabold"
                    style={{ background: tone.accent, color: tone.background }}>
                    Open feedback form ↗
                  </a>
                )
              ) : form.submitted && editingFeedback !== form.step_id ? (
                <div className="mt-4 rounded-xl border p-3 text-sm" style={{ background: tone.chip, borderColor: tone.border, color: tone.muted }}><p>Thank you—your feedback has been recorded.</p>{form.can_edit && <button type="button" onClick={() => setEditingFeedback(form.step_id)} className="mt-2 font-bold underline">Edit response</button>}</div>
              ) : (
                <form onSubmit={(e) => submitFeedback(e, form)} className="mt-4 space-y-4">
                  {form.questions.map((question) => {
                    const answers = feedbackAnswers[form.step_id] || {}
                    const value = answers[question.id] ?? ''
                    const setAnswer = (next) => setFeedbackAnswers((all) => ({ ...all, [form.step_id]: { ...(all[form.step_id] || {}), [question.id]: next } }))
                    const condition = question.show_if
                    const sourceValue = condition ? answers[condition.question_id] : undefined
                    if (condition && !(Array.isArray(sourceValue) ? sourceValue.map(String).includes(String(condition.value)) : String(sourceValue ?? '').toLowerCase() === String(condition.value).toLowerCase())) return null
                    return (
                      <label key={question.id} className="block rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border }}>
                        <span className="block text-sm font-bold">{question.prompt}{question.required ? ' *' : ''}</span>
                        {question.help_text && <span className="mt-1 block text-xs" style={{ color: tone.muted }}>{question.help_text}</span>}
                        {question.type === 'text' && <textarea rows={3} value={value} onChange={(e) => setAnswer(e.target.value)} className="mt-2 w-full rounded-lg border px-3 py-2 text-sm" style={{ background: tone.panelStrong, borderColor: tone.border, color: tone.text }} />}
                        {(question.type === 'rating' || question.type === 'nps') && (
                          <div className="mt-2 flex flex-wrap gap-2">
                            {Array.from({ length: question.type === 'rating' ? 5 : 11 }, (_, i) => question.type === 'rating' ? i + 1 : i).map((score) => (
                              <button key={score} type="button" onClick={() => setAnswer(score)}
                                className="h-10 min-w-10 rounded-lg border px-2 text-sm font-bold"
                                style={{ background: Number(value) === score ? tone.accent : tone.panelStrong, borderColor: tone.border, color: Number(value) === score ? tone.background : tone.text }}>{score}</button>
                            ))}
                          </div>
                        )}
                        {question.type === 'single_choice' && (
                          <select value={value} onChange={(e) => setAnswer(e.target.value)} className="mt-2 min-h-11 w-full rounded-lg border px-3 py-2 text-sm" style={{ background: tone.panelStrong, borderColor: tone.border, color: tone.text }}>
                            <option value="">Select an answer</option>
                            {(question.options || []).map((option) => <option key={option} value={option}>{option}</option>)}
                          </select>
                        )}
                        {question.type === 'multi_choice' && <div className="mt-2 grid gap-2">{(question.options || []).map((option) => <label key={option} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={(Array.isArray(value) ? value : []).includes(option)} onChange={(e) => setAnswer(e.target.checked ? [...(Array.isArray(value) ? value : []), option] : (Array.isArray(value) ? value : []).filter((v) => v !== option))} /> {option}</label>)}</div>}
                        {question.type === 'yes_no' && (
                          <div className="mt-2 flex gap-2">{['yes', 'no'].map((choice) => <button key={choice} type="button" onClick={() => setAnswer(choice)} className="rounded-lg border px-4 py-2 text-sm font-bold capitalize" style={{ background: value === choice ? tone.accent : tone.panelStrong, borderColor: tone.border, color: value === choice ? tone.background : tone.text }}>{choice}</button>)}</div>
                        )}
                      </label>
                    )
                  })}
                  {feedbackError && <p className="text-sm text-amber-300">{feedbackError}</p>}
                  <button disabled={feedbackBusy === form.step_id} className="min-h-11 rounded-xl px-5 py-2 text-sm font-extrabold" style={{ background: tone.accent, color: tone.background }}>
                    {feedbackBusy === form.step_id ? 'Submitting…' : form.submitted ? 'Save changes' : 'Submit feedback'}
                  </button>
                </form>
              )}
            </div>
          ))}
        </div>
      </section>
    )
    if (appLayout) return <EventApp programmeControl={programmeControl} event={event} hub={hub} journey={journey} designTheme={designTheme} guestContent={guestContent} feedbackForms={feedbackForms} moduleVisible={hubModuleVisible} serviceTree={guidedView} previewMock={previewMock} previewQr={PREVIEW_QR_DATA_URI} journeyError={journeyError} onRetryJourney={loadJourney} error={error} onRetry={() => setHubRetry(n => n + 1)} markStepDone={markStepDone} markingStepId={markingStepId} guardianControls={{ pending: <GuardianConfirmPanel pending={pendingGuardianConfirmations} onConfirm={confirmGuardianPickup} />, manage: showGuardianPanels ? <ManageGuardiansPanel token={accessToken} /> : null }} />
    return guidedView
  }

  return (
    <section className="py-2">
      <div
        className={`mx-auto w-full max-w-[900px] rounded-[1.65rem] border p-5 shadow-2xl backdrop-blur sm:p-7 fh-hub-style-${hubStyle}`}
        style={{ background: `linear-gradient(145deg, ${tone.background}, ${tone.surface})`, borderColor: tone.border, color: tone.text, boxShadow: `0 22px 48px ${tone.shadow}` }}
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 className="text-3xl font-extrabold">FestioHub</h2>
            <p className="mt-2 text-sm leading-6" style={{ color: tone.muted }}>Your event updates, QR pass, and messages in one place.</p>
          </div>
          {hasRsvp && hub?.guest?.rsvp_status && (
            <span className="w-fit rounded-full px-3 py-1 text-xs font-extrabold uppercase tracking-wide" style={{ background: `${tone.accent}22`, color: tone.text }}>
              {hub.guest.rsvp_status === 'confirmed' ? 'Attending' : hub.guest.rsvp_status}
            </span>
          )}
        </div>

        {tabbed && (
          <div className={`mt-5 flex gap-1 rounded-2xl border p-1 fh-hub-tabs fh-hub-tabs-${hubStyle}`} style={{ background: tone.panel, borderColor: tone.border }} role="tablist" aria-label="FestioHub sections">
            {hubTabOrder.map((key) => HUB_TAB_META[key])
              .filter(([key]) => key !== 'program' || (journey?.program?.enabled && hubModuleVisible('live_program')))
              .filter(([key]) => key !== 'speakers' || speakersVisible)
              .filter(([key]) => key !== 'resources' || !!(guestContent.materials?.length || guestContent.certificates?.length))
              .filter(([key]) => key !== 'messages' || (hubModuleVisible('messages') && (hub?.capabilities?.direct_host_messages || hub?.capabilities?.guest_chat)))
              .map(([key, label, icon]) => (
                <button key={key} type="button" role="tab" aria-selected={hubTab === key} onClick={() => setHubTab(key)}
                  className={`fh-tab-btn${hubTab === key ? ' active' : ''} flex min-h-14 flex-1 flex-col items-center justify-center gap-0.5 rounded-xl text-[11px] font-extrabold`}
                  style={{ background: hubTab === key ? tone.panelStrong : 'transparent' }}>
                  <span className="text-base leading-none" style={{ opacity: hubTab === key ? 1 : 0.55 }} aria-hidden="true">{icon}</span>
                  <span style={{ color: hubTab === key ? tone.accent : tone.muted }}>{label}</span>
                </button>
              ))}
          </div>
        )}

        <GuestSelfCheckinLink event={event} token={accessToken} preview={previewMock}/>

        {tabActive('resources') && !!(guestContent.materials?.length || guestContent.certificates?.length) && (
          <div className="mt-6 grid gap-4">
            {!!guestContent.certificates?.length && <div className="rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}><div className="flex items-center justify-between"><div><h3 className="text-lg font-extrabold">My Certificates</h3><p className="mt-1 text-sm" style={{ color: tone.muted }}>Verified credentials issued for your participation.</p></div><span aria-hidden="true">🏅</span></div><div className="mt-4 grid gap-2">{guestContent.certificates.map(c=><article key={c.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border }}><div><strong className="block">{c.guest_name}</strong><span className="text-xs" style={{ color: tone.muted }}>{c.certificate_number}</span></div><div className="flex gap-2"><a href={c.verification_url} className="rounded-lg border px-3 py-2 text-xs font-extrabold" style={{ borderColor: tone.border, color: tone.text }}>Verify</a><a href={c.document_url} target="_blank" rel="noreferrer" className="rounded-lg px-3 py-2 text-xs font-extrabold" style={{ background: tone.accent, color: tone.background }}>Download PDF</a></div></article>)}</div></div>}
            {!!guestContent.materials?.length && <div className="rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}><div><h3 className="text-lg font-extrabold">Session Resources</h3><p className="mt-1 text-sm" style={{ color: tone.muted }}>Approved presentations and handouts from your programme.</p></div><div className="mt-4 grid gap-2">{guestContent.materials.map(m=><a key={m.id} href={m.source_url} target="_blank" rel="noreferrer" className="flex items-center justify-between rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border, color: tone.text }}><span><strong className="block">{m.title}</strong><span className="text-xs" style={{ color: tone.muted }}>{m.session_title||'Event resource'} · {m.kind}</span></span><span aria-hidden="true">Download →</span></a>)}</div></div>}
          </div>
        )}

        {tabbed && hubTab === 'activity' && (
          <div className="mt-5 grid gap-3">
            {effectiveHubModules.filter((module) => module.visible !== false).map((module) => {
              const activityDetailShown = hubModuleVisible('activity_progress') && journey?.experience_enabled && journey.steps?.length > 0
              if (module.key === 'guest_pass' && hub?.guest?.qr_token) return (
                <a key={module.key} href={`/scan/${hub.guest.qr_token}`} className="flex min-h-16 items-center justify-between rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border, color: tone.text }}>
                  <span><span className="block text-xs font-extrabold uppercase tracking-[0.16em]" style={{ color: tone.label }}>Festio Pass</span><strong className="mt-1 block">Show admission QR</strong></span><span aria-hidden="true">›</span>
                </a>
              )
              // The full "Your activity" checklist below already shows the next step and
              // progress bar, so skip these two compact duplicates whenever it will render.
              if (module.key === 'next_action' && journey?.next_steps?.[0] && !activityDetailShown) {
                const next = journey.next_steps[0]
                return <div key={module.key} className="rounded-2xl border p-5" style={{ background: tone.panelStrong, borderColor: tone.accent }}><div className="text-xs font-extrabold uppercase tracking-[0.18em]" style={{ color: tone.accent }}>Your next step</div><div className="mt-2 text-xl font-extrabold">{next.title}</div>{(next.guest_message || next.description) && <p className="mt-2 text-sm leading-6" style={{ color: tone.muted }}>{next.guest_message || next.description}</p>}{next.action_url && <a href={next.action_url} target="_blank" rel="noopener noreferrer" className="mt-3 inline-flex min-h-10 items-center justify-center rounded-xl px-4 py-2 text-sm font-extrabold text-slate-950" style={{ background: tone.accent }}>Open link →</a>}</div>
              }
              if (module.key === 'activity_progress' && journey?.experience_enabled && !activityDetailShown) {
                const total = journey.total_count || journey.steps?.length || 0
                const done = journey.completed_count || 0
                const percent = total ? Math.round((done / total) * 100) : 0
                return <div key={module.key} className="rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}><div className="flex items-center justify-between"><strong>Activity progress</strong><span className="text-sm font-bold">{done}/{total}</span></div><div className="mt-3 h-2 overflow-hidden rounded-full" style={{ background: tone.chip }}><div className="h-full rounded-full" style={{ width: `${percent}%`, background: tone.accent }} /></div></div>
              }
              if (module.key === 'live_program' && journey?.program?.enabled) return (
                <button key={module.key} type="button" onClick={() => setHubTab('program')} className="rounded-2xl border p-4 text-left" style={{ background: tone.panel, borderColor: tone.border, color: tone.text }}><div className="flex items-center justify-between"><strong>Live Program</strong><span className="text-xs font-extrabold" style={{ color: tone.accent }}>VIEW ALL ›</span></div>{journey.program.current_segments?.[0] ? <div className="mt-3"><div className="text-xs font-extrabold uppercase" style={{ color: tone.label }}>Happening now</div><div className="mt-1 font-bold">{journey.program.current_segments[0].title}</div></div> : <p className="mt-2 text-sm" style={{ color: tone.muted }}>The next item will appear here when it begins.</p>}</button>
              )
              if (module.key === 'festiome' && hub?.capabilities?.festiome && hub?.guest?.qr_token) return (
                <a key={module.key} href={`/festiome/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}`} className="flex min-h-16 items-center justify-between rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border, color: tone.text }}><span><strong className="block">FestioMe community</strong><span className="mt-1 block text-sm" style={{ color: tone.muted }}>Announcements, groups and conversations</span></span><span aria-hidden="true">›</span></a>
              )
              if (module.key === 'live' && event?.engagement_enabled && hub?.guest?.qr_token) return (
                <a key={module.key} href={`/live/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}`} className="flex min-h-16 items-center justify-between rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border, color: tone.text }}><span><strong className="block">Festio Live</strong><span className="mt-1 block text-sm" style={{ color: tone.muted }}>Live quizzes, polls & Q&A</span></span><span aria-hidden="true">›</span></a>
              )
              if (module.key === 'messages' && (hub?.capabilities?.direct_host_messages || hub?.capabilities?.guest_chat)) return (
                <button key={module.key} type="button" onClick={() => setHubTab('messages')} className="flex min-h-16 items-center justify-between rounded-2xl border p-4 text-left" style={{ background: tone.panel, borderColor: tone.border, color: tone.text }}><span><strong className="block">Messages</strong><span className="mt-1 block text-sm" style={{ color: tone.muted }}>{hub?.direct_messages?.length ? `${hub.direct_messages.length} message${hub.direct_messages.length === 1 ? '' : 's'}` : 'Contact your event team'}</span></span><span aria-hidden="true">›</span></button>
              )
              return null
            })}
          </div>
        )}

        {tabActive('pass') && showInstallDialog && (
          <div role="dialog" aria-modal="true" aria-labelledby="install-guest-hub" className="mt-5 rounded-2xl border p-5 shadow-xl" style={{ background: tone.panelStrong, borderColor: tone.accent }}>
            <div className="flex items-start gap-3"><FestioLogo markOnly size={44} /><div><h3 id="install-guest-hub" className="text-lg font-extrabold">Install FestioHub</h3><p className="mt-1 text-sm leading-6" style={{ color: tone.muted }}>Keep your Festio Pass on your home screen for quick access to your QR code and event updates.</p></div></div>
            <div className="mt-4 flex flex-wrap gap-2"><button type="button" onClick={installPass} className="min-h-11 rounded-xl px-4 py-2 text-sm font-extrabold text-slate-950" style={{ background: tone.accent }}>Install Festio</button><button type="button" onClick={dismissInstall} className="min-h-11 rounded-xl border px-4 py-2 text-sm font-bold" style={{ borderColor: tone.border, color: tone.text }}>Not now</button></div>
          </div>
        )}

        {tabActive('pass') && <div className="mt-5 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="text-sm font-extrabold">Add your Festio Pass to this phone</div>
              <p className="mt-1 text-sm" style={{ color: tone.muted }}>Open FestioHub like an app and keep your QR pass available when venue internet is weak.</p>
            </div>
            {installPrompt ? (
              <button type="button" onClick={installPass} className="min-h-11 shrink-0 rounded-xl px-4 py-2 text-sm font-extrabold text-slate-950" style={{ background: tone.accent }}>Add to Home Screen</button>
            ) : installState === 'installed' ? (
              <span className="shrink-0 rounded-xl px-4 py-2 text-sm font-bold" style={{ background: `${tone.accent}22`, color: tone.text }}>Installed ✓</span>
            ) : (
              <p className="shrink-0 text-xs font-semibold sm:max-w-52" style={{ color: tone.label }}>On iPhone/iPad: Share → Add to Home Screen. On Android, use your browser menu.</p>
            )}
          </div>
        </div>}

        {tabActive('pass') && pushConfig && <div className="mt-3 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="text-sm font-extrabold">Event notifications</div>
              <p className="mt-1 text-sm" style={{ color: tone.muted }}>Receive event updates and host replies directly on this device.</p>
            </div>
            {pushState === 'enabled' ? <button type="button" onClick={disablePush} disabled={pushBusy} className="min-h-11 shrink-0 rounded-xl border px-4 py-2 text-sm font-extrabold disabled:opacity-60" style={{ borderColor: tone.border, color: tone.text }}>{pushBusy ? 'Updating…' : 'Notifications on ✓'}</button>
              : pushState === 'blocked' ? <span className="shrink-0 text-xs font-semibold sm:max-w-52" style={{ color: tone.label }}>Notifications are blocked in your browser settings.</span>
              : <button type="button" onClick={enablePush} disabled={pushBusy} className="min-h-11 shrink-0 rounded-xl px-4 py-2 text-sm font-extrabold text-slate-950 disabled:opacity-60" style={{ background: tone.accent }}>{pushBusy ? 'Enabling…' : 'Enable notifications'}</button>}
          </div>
          {pushError && <p className="mt-2 text-xs font-semibold text-amber-200">{pushError}</p>}
        </div>}

        {error && <div className="mt-5 rounded-2xl border border-amber-300/25 bg-amber-300/10 px-4 py-3 text-sm text-amber-50">{error}</div>}

        {hubModuleVisible('live_program') && journey?.program?.enabled && tabActive('program') && <div className="mt-6 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
          <div className="flex items-center justify-between gap-3"><div><h3 className="text-lg font-extrabold">Live Program</h3><p className="mt-1 text-sm" style={{ color: tone.muted }}>The program updates automatically as the event moves forward.</p></div><span className="rounded-full px-2.5 py-1 text-xs font-bold" style={{ background: `${tone.accent}22`, color: tone.text }}>LIVE</span></div>
          {journey.program.current_segments?.length ? <div className="mt-4 space-y-2">{journey.program.current_segments.map((segment) => <div key={segment.step_id} className="rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border }}><div className="text-xs font-extrabold uppercase tracking-[0.16em]" style={{ color: tone.label }}>Happening now{segment.category ? ` · ${segment.category}` : ''}</div><div className="mt-1 font-extrabold">{segment.title}</div><div className="mt-1 text-xs" style={{ color: tone.muted }}>{[segment.room, segment.speaker, ...(segment.age_groups || [])].filter(Boolean).join(" · ")}</div>{segment.description && <p className="mt-1 text-sm" style={{ color: tone.muted }}>{segment.description}</p>}<p className="mt-2 text-xs font-semibold" style={{ color: tone.label }}>Until {fmtTime(segment.ends_at, event?.timezone)}</p>{liveParticipation[segment.step_id]?.participated && <div className="mt-3 rounded-xl border px-4 py-2 text-center text-sm font-extrabold" style={{ borderColor: tone.accent, color: tone.accent }}>✓ Participated in Festio Live</div>}{event?.engagement_enabled && hub?.guest?.qr_token && <a href={`/live/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}&session=${encodeURIComponent(segment.step_id)}`} className="mt-3 flex min-h-11 items-center justify-center rounded-xl px-4 py-2 text-sm font-extrabold text-slate-950" style={{ background: tone.accent }}>{liveParticipation[segment.step_id]?.participated ? 'Open Festio Live again →' : 'Join Festio Live →'}</a>}</div>)}</div> : <p className="mt-4 text-sm" style={{ color: tone.muted }}>The next program item will appear here when it begins.</p>}
          {!!journey.program.next_segments?.length && <div className="mt-4 border-t pt-3" style={{ borderColor: tone.border }}><div className="text-xs font-extrabold uppercase tracking-[0.16em]" style={{ color: tone.label }}>Up next</div>{journey.program.next_segments.slice(0, 2).map((segment) => <div key={segment.step_id} className="mt-2 text-sm"><span className="font-bold">{fmtLocalDateTime(segment.starts_at, event?.timezone)}</span><span style={{ color: tone.muted }}> · {segment.title}</span></div>)}</div>}
          {tabActive('program') && !!selectedProgramDay && <div className="mt-4 border-t pt-3" style={{ borderColor: tone.border }}>
            <div className="flex flex-wrap gap-2" aria-label="Programme day">
              {programDays.map((day) => <button key={day.date} type="button" onClick={() => setProgramDay(day.date)} className="rounded-full px-3 py-1.5 text-xs font-extrabold" style={{ background: selectedProgramDay.date === day.date ? tone.accent : tone.chip, color: selectedProgramDay.date === day.date ? tone.background : tone.text }}>{day.label}</button>)}
            </div>
            <div className="mt-3 text-xs font-extrabold uppercase tracking-[0.16em]" style={{ color: tone.label }}>{selectedProgramDay.label} programme</div>{programSearchControl}
            <div className="mt-2 divide-y" style={{ borderColor: tone.border }}>
              {visibleProgramSegments.map((segment) => <div key={segment.step_id} className="py-3 first:pt-0 last:pb-0"><div className="flex gap-3"><div className="w-24 shrink-0 text-xs font-extrabold" style={{ color: segment.active ? tone.accent : tone.label }}>{!segment.ends_at&&'Starts at '}{fmtTime(segment.starts_at, event?.timezone)}{segment.ends_at&&<>–{fmtTime(segment.ends_at, event?.timezone)}</>}</div><div className="min-w-0"><div className="flex flex-wrap items-center gap-2 font-bold">{segment.title}{segment.active && <span className="rounded-full px-2 py-0.5 text-[10px] font-extrabold uppercase" style={{ background: `${tone.accent}22`, color: tone.accent }}>Now</span>}</div><div className="mt-1 text-xs" style={{ color: tone.muted }}>{[segment.room, segment.speaker, ...(segment.age_groups || [])].filter(Boolean).join(" · ")}</div>{segment.description && <p className="mt-1 text-sm" style={{ color: tone.muted }}>{segment.description}</p>}</div></div></div>)}
            </div>
          </div>}
        </div>}

        {tabActive('speakers') && speakersVisible && (
          <div id="guest-hub-speakers" tabIndex={-1} className="mt-6 scroll-mt-4 rounded-2xl border p-4 focus:outline-none" style={{ background: tone.panel, borderColor: tone.border }}>
            <h3 className="text-lg font-extrabold">Speakers</h3>
            {speakers === null ? (
              <p className="mt-2 text-sm" style={{ color: tone.muted }}>Loading speakers…</p>
            ) : speakers.length === 0 ? (
              <p className="mt-2 text-sm" style={{ color: tone.muted }}>Speakers will appear here once announced.</p>
            ) : (
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                {speakers.map((s) => (
                  <div key={s.id} className="flex items-center gap-3 rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border }}>
                    {s.photo_url
                      ? <img src={s.photo_url} alt="" className="h-11 w-11 shrink-0 rounded-full object-cover" />
                      : <div className="h-11 w-11 shrink-0 rounded-full grid place-items-center text-lg" style={{ background: tone.panel }}>🎤</div>}
                    <div className="min-w-0">
                      <div className="font-extrabold truncate">{s.name}</div>
                      {s.title && <div className="text-xs truncate" style={{ color: tone.muted }}>{s.title}</div>}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {tabActive('activity') && hubModuleVisible('activity_progress') && journey?.experience_enabled && journey.steps?.length > 0 && (() => {
          const visible = journey.steps.filter((s) => s.status !== 'skipped')
          const remaining = journey.next_steps?.length || 0
          const done = journey.completed_count || 0
          const total = journey.total_count || visible.length
          const progress = total ? Math.round((done / total) * 100) : 0
          const consent = journey.consent
          const needsConsent = consent?.required && !consent.signed
          const statusMeta = (s) => {
            if (s.status === 'completed' || s.status === 'overridden') return { icon: '✓', chip: 'Done', done: true, tone: tone.accent }
            if (s.status === 'blocked') return { icon: '•', chip: 'Locked', done: false, tone: tone.label }
            return { icon: '○', chip: s.actionable ? 'Action needed' : 'Upcoming', done: false, tone: s.actionable ? tone.accent : tone.label }
          }
          const detailText = (s, m) => {
            if (m.done) return s.completion_message || s.guest_message || s.description || ''
            return s.guest_message || s.description || ''
          }
          return (
            <div className="mt-6 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
              <div className="flex items-center justify-between gap-3">
                <div>
                  <h3 className="text-lg font-extrabold">Your activity</h3>
                  <p className="mt-1 text-sm" style={{ color: tone.muted }}>Track your Experience progress from check-in through each event step.</p>
                </div>
                <span className="shrink-0 rounded-full px-2.5 py-1 text-xs font-bold" style={{ background: `${tone.accent}22`, color: tone.text }}>{done}/{total} done</span>
              </div>
              <div className="mt-4 h-2 overflow-hidden rounded-full" style={{ background: `${tone.accent}22` }}>
                <div className="h-full rounded-full" style={{ width: `${Math.min(progress, 100)}%`, background: tone.accent }} />
              </div>
              {remaining > 0 && (
                <div className="mt-4 rounded-xl border p-3" style={{ background: tone.panelStrong, borderColor: tone.border }}>
                  <div className="text-xs font-extrabold uppercase tracking-[0.16em]" style={{ color: tone.label }}>Current next steps</div>
                  <div className="mt-2 space-y-2">
                    {journey.next_steps.slice(0, 4).map((s) => {
                      const sessionInfo = s.session ? sessionSummary(s.session) : ''
                      return (
                        <div key={s.id} className="rounded-lg px-3 py-2 text-sm" style={{ background: tone.chip }}>
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-bold">{s.title}</span>
                            {s.self_service ? <span className="text-[11px] font-bold uppercase tracking-wide" style={{ color: tone.accent }}>Guest action</span> : <span className="text-[11px] font-bold uppercase tracking-wide" style={{ color: tone.label }}>Staff assisted</span>}
                          </div>
                          {(s.guest_message || s.description) && <p className="mt-1 leading-5" style={{ color: tone.muted }}>{s.guest_message || s.description}</p>}
                          {sessionInfo && <p className="mt-1 text-xs font-bold" style={{ color: tone.text }}>{sessionInfo}</p>}
                        </div>
                      )
                    })}
                  </div>
                </div>
              )}
              {(() => {
                // Long checklists collapse: keep pending steps in view, tuck
                // completed ones (and any overflow) behind a toggle.
                const pending = visible.filter((s) => !['completed', 'overridden'].includes(s.status))
                const collapsible = visible.length > 8
                const shown = !collapsible || showAllActivity ? visible : pending.slice(0, 8)
                const hiddenCount = visible.length - shown.length
                return (
                  <>
              <ol className="mt-4 space-y-2">
                {shown.map((s) => {
                  const m = statusMeta(s)
                  const sessionInfo = s.session ? sessionSummary(s.session) : ''
                  const roomInfo = roomAssignmentText(s.metadata || {})
                  const checkedInAt = s.metadata?.session_checked_in_at ? fmtLocalDateTime(s.metadata.session_checked_in_at, event?.timezone) : ''
                  const copy = detailText(s, m)
                  return (
                    <li key={s.id} className="flex items-start gap-3 rounded-xl border p-3" style={{ background: tone.chip, borderColor: s.actionable ? tone.accent : tone.border }}>
                      <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-sm font-bold" style={{ background: m.done ? tone.accent : `${tone.accent}22`, color: m.done ? tone.background : tone.text }}>{m.icon}</span>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold">{s.title}{s.required ? '' : <span className="ml-1 text-xs font-normal" style={{ color: tone.label }}>(optional)</span>}</span>
                          <span className="shrink-0 text-[11px] font-bold uppercase tracking-wide" style={{ color: m.tone }}>{m.chip}</span>
                        </div>
                        {copy && <p className="mt-1 text-sm leading-6" style={{ color: tone.muted }}>{copy}</p>}
                        {sessionInfo && <p className="mt-2 rounded-lg px-3 py-2 text-xs font-bold" style={{ background: tone.panel, color: tone.text }}>{sessionInfo}</p>}
                        {s.session && sessionWindowText(s.session) && <p className="mt-1 text-xs" style={{ color: tone.label }}>{sessionWindowText(s.session)}</p>}
                        {roomInfo && <p className="mt-2 text-sm font-bold" style={{ color: tone.text }}>Assignment: {roomInfo}</p>}
                        {checkedInAt && <p className="mt-1 text-xs" style={{ color: tone.label }}>Session check-in recorded {checkedInAt}</p>}
                        {s.completed_at && !checkedInAt && <p className="mt-1 text-xs" style={{ color: tone.label }}>Completed {fmtLocalDateTime(s.completed_at, event?.timezone)}</p>}
                      </div>
                    </li>
                  )
                })}
              </ol>
              {collapsible && (
                <button
                  type="button"
                  onClick={() => setShowAllActivity((v) => !v)}
                  className="mt-3 w-full rounded-xl border px-3 py-2 text-sm font-bold"
                  style={{ background: tone.chip, borderColor: tone.border, color: tone.text }}
                >
                  {showAllActivity ? 'Show fewer steps' : `Show all ${visible.length} steps${hiddenCount ? ` (${hiddenCount} hidden)` : ''}`}
                </button>
              )}
                  </>
                )
              })()}

              {consent?.form && (
                <div className="mt-4 rounded-xl border p-4" style={{ background: tone.panelStrong, borderColor: needsConsent ? tone.accent : tone.border }}>
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="font-extrabold">{consent.form.title}</h4>
                    {consent.signed && <span className="shrink-0 text-[11px] font-bold uppercase tracking-wide" style={{ color: tone.accent }}>Signed</span>}
                  </div>
                  <div className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap text-sm leading-6" style={{ color: tone.muted }}>{consent.form.body}</div>
                  {consent.signed ? (
                    <p className="mt-3 text-sm" style={{ color: tone.label }}>Thank you — your consent has been recorded{consent.signed_at ? ` on ${new Date(consent.signed_at).toLocaleDateString()}` : ''}.</p>
                  ) : (
                    <form onSubmit={submitConsent} className="mt-3 flex flex-col gap-2 sm:flex-row">
                      <input
                        value={signName}
                        onChange={(e) => setSignName(e.target.value)}
                        maxLength={255}
                        placeholder="Type your full name to sign"
                        className="min-h-11 flex-1 rounded-xl border px-4 py-2 text-sm placeholder-slate-400 focus:outline-none focus:ring-4 focus:ring-teal-300/20"
                        style={{ background: tone.panel, borderColor: tone.border, color: tone.text }}
                      />
                      <button disabled={signing || !signName.trim()} style={colors.accent ? { background: colors.accent } : undefined} className="min-h-11 rounded-xl bg-teal-400 px-5 py-2 text-sm font-extrabold text-slate-950 hover:bg-teal-300 disabled:opacity-50">
                        {signing ? 'Signing...' : 'Sign & agree'}
                      </button>
                    </form>
                  )}
                  {signError && <p className="mt-2 text-sm text-amber-400">{signError}</p>}
                </div>
              )}
            </div>
          )
        })()}

        {tabActive('pass') && journey?.menu_selectable && hub?.guest?.qr_token && (
          <div className="mt-6 rounded-2xl border p-5" style={{ background: tone.panel, borderColor: tone.border }}>
            <div className="flex items-start gap-3">
              <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl text-xl" style={{ background: tone.chip }} aria-hidden="true">🍽️</span>
              <div>
                <h3 className="text-lg font-extrabold">Your order</h3>
                <p className="mt-1 text-sm leading-6" style={{ color: tone.muted }}>
                  {journey.menu_locked
                    ? 'Order selection opens after you check in.'
                    : journey.menu_has_choices
                      ? 'Your order is selected. You can review or update it on your Festio Pass.'
                      : 'Choose your food order on your Festio Pass.'}
                </p>
              </div>
            </div>
            <a
              href={`/scan/${encodeURIComponent(hub.guest.qr_token)}#orders`}
              className="mt-4 inline-flex min-h-11 w-full items-center justify-center rounded-xl px-4 py-2 text-sm font-extrabold text-slate-950"
              style={{ background: tone.accent }}
            >
              {journey.menu_locked ? 'View order details' : journey.menu_has_choices ? 'View or change order' : 'Choose your order'}
            </a>
          </div>
        )}

        {tabActive('activity') && !!journey?.menu_categories?.length && (() => {
          const cats = journey.menu_categories
          const days = [...new Set(cats.filter((c) => c.day_label).map((c) => c.day_label))]
          const day = days.includes(hubMenuDay) ? hubMenuDay : (days[0] || '')
          const visibleCats = days.length ? cats.filter((c) => !c.day_label || c.day_label === day) : cats
          return (
            <div className="mt-6 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
              <h3 className="text-lg font-extrabold">Food menu</h3>
              <p className="mt-1 text-sm" style={{ color: tone.muted }}>What is being served at this event.</p>
              {days.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2" aria-label="Menu day">
                  {days.map((d) => (
                    <button key={d} type="button" onClick={() => setHubMenuDay(d)}
                      className="rounded-full px-3 py-1.5 text-xs font-extrabold"
                      style={{ background: day === d ? tone.accent : tone.chip, color: day === d ? tone.background : tone.text }}>
                      {d}
                    </button>
                  ))}
                </div>
              )}
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                {visibleCats.map((cat) => {
                  const dashParts = cat.name.split(/\s*\u2014\s*/)
                  const slot = dashParts.length > 1 ? dashParts[0] : ''
                  const dish = dashParts.length > 1 ? dashParts.slice(1).join(' \u2014 ') : cat.name
                  const key = (slot || dish).toLowerCase()
                  const glyph = key.includes('lounge') || key.includes('snack') ? '\ud83c\udf7f'
                    : key.includes('dinner') ? '\ud83c\udf7d\ufe0f'
                    : key.includes('lunch') ? '\ud83c\udf5b'
                    : key.includes('breakfast') ? '\u2615'
                    : '\ud83c\udf74'
                  return (
                    <div key={cat.id} className="rounded-xl border p-4" style={{ background: tone.panelStrong, borderColor: tone.border }}>
                      {slot && (
                        <div className="text-[11px] font-extrabold uppercase tracking-[0.18em]" style={{ color: tone.accent }}>{slot}</div>
                      )}
                      <div className="mt-1 flex items-start gap-2 text-base font-extrabold leading-snug">
                        <span aria-hidden="true" className="text-lg leading-none">{glyph}</span>
                        <span>{dish}</span>
                      </div>
                      <ul className="mt-3 space-y-2">
                        {cat.items.map((i) => (
                          <li key={i.id} className="flex items-start gap-2.5 text-sm leading-6">
                            <span aria-hidden="true" className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: tone.accent }} />
                            <span>
                              <span className="font-semibold" style={{ color: tone.text }}>{i.name}</span>
                              {i.description ? <span style={{ color: tone.muted }}>{' — '}{i.description}</span> : null}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )
                })}
              </div>
            </div>
          )
        })()}

        {tabActive('activity') && feedbackForms.map((form, formIndex) => (
          <div id={formIndex === 0 ? 'feedback' : undefined} key={form.step_id} className="mt-6 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-lg font-extrabold">{form.title}</h3>
                {form.description && <p className="mt-1 text-sm" style={{ color: tone.muted }}>{form.description}</p>}
              </div>
              {form.submitted && <span className="rounded-full px-2.5 py-1 text-xs font-bold" style={{ background: `${tone.accent}22`, color: tone.text }}>Completed</span>}
            </div>
            {form.questions.length === 0 && form.external_url ? (
              form.embed_enabled ? (
                <div className="mt-4 overflow-hidden rounded-xl border" style={{ borderColor: tone.border }}>
                  <iframe src={form.external_url} title={form.title} className="h-[70vh] w-full" style={{ border: 0 }} />
                </div>
              ) : (
                <a href={form.external_url} target="_blank" rel="noreferrer"
                  className="mt-4 inline-flex min-h-11 items-center rounded-xl px-5 py-2 text-sm font-extrabold"
                  style={{ background: tone.accent, color: tone.background }}>
                  Open feedback form ↗
                </a>
              )
            ) : form.submitted && editingFeedback !== form.step_id ? (
              <div className="mt-4 rounded-xl border p-3 text-sm" style={{ background: tone.chip, borderColor: tone.border, color: tone.muted }}><p>Thank you—your feedback has been recorded.</p>{form.can_edit && <button type="button" onClick={() => setEditingFeedback(form.step_id)} className="mt-2 font-bold underline">Edit response</button>}</div>
            ) : (
              <form onSubmit={(e) => submitFeedback(e, form)} className="mt-4 space-y-4">
                {form.questions.map((question) => {
                  const answers = feedbackAnswers[form.step_id] || {}
                  const value = answers[question.id] ?? ''
                  const setAnswer = (next) => setFeedbackAnswers((all) => ({ ...all, [form.step_id]: { ...(all[form.step_id] || {}), [question.id]: next } }))
                  const condition = question.show_if
                  const sourceValue = condition ? answers[condition.question_id] : undefined
                  if (condition && !(Array.isArray(sourceValue) ? sourceValue.map(String).includes(String(condition.value)) : String(sourceValue ?? '').toLowerCase() === String(condition.value).toLowerCase())) return null
                  return (
                    <label key={question.id} className="block rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border }}>
                      <span className="block text-sm font-bold">{question.prompt}{question.required ? ' *' : ''}</span>
                      {question.help_text && <span className="mt-1 block text-xs" style={{ color: tone.muted }}>{question.help_text}</span>}
                      {question.type === 'text' && <textarea rows={3} value={value} onChange={(e) => setAnswer(e.target.value)} className="mt-2 w-full rounded-lg border px-3 py-2 text-sm" style={{ background: tone.panelStrong, borderColor: tone.border, color: tone.text }} />}
                      {(question.type === 'rating' || question.type === 'nps') && (
                        <div className="mt-2 flex flex-wrap gap-2">
                          {Array.from({ length: question.type === 'rating' ? 5 : 11 }, (_, i) => question.type === 'rating' ? i + 1 : i).map((score) => (
                            <button key={score} type="button" onClick={() => setAnswer(score)}
                              className="h-10 min-w-10 rounded-lg border px-2 text-sm font-bold"
                              style={{ background: Number(value) === score ? tone.accent : tone.panelStrong, borderColor: tone.border, color: Number(value) === score ? tone.background : tone.text }}>{score}</button>
                          ))}
                        </div>
                      )}
                      {question.type === 'single_choice' && (
                        <select value={value} onChange={(e) => setAnswer(e.target.value)} className="mt-2 min-h-11 w-full rounded-lg border px-3 py-2 text-sm" style={{ background: tone.panelStrong, borderColor: tone.border, color: tone.text }}>
                          <option value="">Select an answer</option>
                          {(question.options || []).map((option) => <option key={option} value={option}>{option}</option>)}
                        </select>
                      )}
                      {question.type === 'multi_choice' && <div className="mt-2 grid gap-2">{(question.options || []).map((option) => <label key={option} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={(Array.isArray(value) ? value : []).includes(option)} onChange={(e) => setAnswer(e.target.checked ? [...(Array.isArray(value) ? value : []), option] : (Array.isArray(value) ? value : []).filter((v) => v !== option))} /> {option}</label>)}</div>}
                      {question.type === 'yes_no' && (
                        <div className="mt-2 flex gap-2">{['yes', 'no'].map((choice) => <button key={choice} type="button" onClick={() => setAnswer(choice)} className="rounded-lg border px-4 py-2 text-sm font-bold capitalize" style={{ background: value === choice ? tone.accent : tone.panelStrong, borderColor: tone.border, color: value === choice ? tone.background : tone.text }}>{choice}</button>)}</div>
                      )}
                    </label>
                  )
                })}
                {feedbackError && <p className="text-sm text-amber-300">{feedbackError}</p>}
                <button disabled={feedbackBusy === form.step_id} className="min-h-11 rounded-xl px-5 py-2 text-sm font-extrabold" style={{ background: tone.accent, color: tone.background }}>
                  {feedbackBusy === form.step_id ? 'Submitting…' : form.submitted ? 'Save changes' : 'Submit feedback'}
                </button>
              </form>
            )}
          </div>
        ))}

        {tabsActive(['pass', 'messages']) && <div className="mt-6">
          <div className={`${tabActive('pass') ? '' : 'hidden'} rounded-2xl border p-4 md:mx-auto md:max-w-md`} style={{ background: tone.panel, borderColor: tone.border }}>
            <div className="flex justify-center">
              <span className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-extrabold" style={{ background: `${tone.accent}22`, color: tone.accent }}>
                <span aria-hidden="true">{passStatus.icon}</span>{passStatus.label}
              </span>
            </div>

            {hub?.guest?.qr_token && (
              <div
                className="relative mx-auto mt-4 max-w-[260px] rounded-[1.4rem] border-2 p-4"
                style={{ background: `linear-gradient(160deg, ${tone.accent}1f, ${tone.panelStrong})`, borderColor: `${tone.accent}55`, boxShadow: `0 0 32px -8px ${tone.accent}70` }}
              >
                <div className="rounded-2xl bg-white p-3">
                  <img
                    src={previewMock ? PREVIEW_QR_DATA_URI : `/api/scan/${hub.guest.qr_token}/qr.png`}
                    alt="Your QR pass code"
                    className="mx-auto h-40 w-40"
                  />
                </div>
              </div>
            )}

            <div className="mt-3 text-center">
              <div className="text-base font-extrabold">{hub?.guest?.name || 'Guest'}</div>
                {!previewMock && <PassLabels token={hub?.guest?.qr_token}/>}
              {hasRsvp && hub?.guest?.rsvp_status && (
                <div className="mt-0.5 text-xs font-bold" style={{ color: tone.muted }}>
                  {hub.guest.rsvp_status === 'confirmed' ? 'Attending' : hub.guest.rsvp_status}
                </div>
              )}
            </div>

            {hub?.guest?.qr_token && (
              <div className="mt-3 flex items-center justify-center gap-1.5 text-xs font-bold" style={{ color: tone.label }}>
                <span aria-hidden="true">📶</span>Show this QR at the entrance
              </div>
            )}

            {!!passCells.length && (
              <div className="mt-4 grid grid-cols-2 gap-2">
                {passCells.map((cell) => (
                  <div key={cell.l} className="rounded-xl border p-2.5" style={{ background: tone.panelStrong, borderColor: tone.border }}>
                    <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wide" style={{ color: tone.label }}>
                      <span aria-hidden="true">{cell.ic}</span>{cell.l}
                    </div>
                    <div className="mt-0.5 line-clamp-2 text-sm font-extrabold leading-snug">{cell.v}</div>
                  </div>
                ))}
              </div>
            )}

            {passNextStep && (
              <div className="mt-3 flex items-center justify-between gap-2 rounded-xl border border-dashed p-3" style={{ borderColor: tone.border }}>
                <span className="text-xs font-semibold" style={{ color: tone.muted }}>
                  <span aria-hidden="true">🎁</span> After entry · {passNextStep.title}
                </span>
                <button type="button" onClick={() => setHubTab('activity')} className="shrink-0 text-xs font-extrabold" style={{ color: tone.accent }}>
                  Open Activity →
                </button>
              </div>
            )}

            {hub?.guest?.qr_token && (
              <div className="mt-4 grid gap-2">
                <a href={`/scan/${hub.guest.qr_token}`} style={colors.accent ? { background: colors.accent } : undefined} className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-teal-400 px-5 py-3 text-base font-extrabold text-slate-950 shadow-sm hover:bg-teal-300">
                  View Festio Pass
                </a>
                {hubModuleVisible('festiome') && hub?.capabilities?.festiome && (
                  <a
                    href={`/festiome/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}`}
                    className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl border-2 px-5 py-3 text-base font-extrabold transition hover:opacity-90"
                    style={{ background: tone.chip, borderColor: colors.accent || tone.text, color: tone.text }}
                  >
                    💬 Open FestioMe
                  </a>
                )}
                {hubModuleVisible('live') && event?.engagement_enabled && (
                  <a
                    href={`/live/guest?event=${encodeURIComponent(event.id)}&pass=${encodeURIComponent(hub.guest.qr_token)}${journey?.program?.current_segments?.[0] ? `&session=${encodeURIComponent(journey.program.current_segments[0].step_id)}` : ''}`}
                    className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl border-2 px-5 py-3 text-base font-extrabold transition hover:opacity-90"
                    style={{ background: tone.chip, borderColor: colors.accent || tone.text, color: tone.text }}
                  >
                    Join Festio Live
                  </a>
                )}
              </div>
            )}
            {event?.registry_enabled && event?.registry_token && (
              <a href={`/registry/${event.registry_token}`} className="mt-3 flex min-h-10 items-center justify-center gap-2 rounded-xl border px-4 py-2 text-sm font-extrabold transition hover:opacity-90" style={{ background: tone.chip, borderColor: tone.border, color: tone.text }}>
                🎁 View gift list
              </a>
            )}
          </div>

          <div className={`${tabActive('messages') ? '' : 'hidden'} rounded-2xl border p-4`} style={{ background: tone.panel, borderColor: tone.border }}>
            <div className="flex items-center justify-between gap-3">
              <h3 className="text-lg font-extrabold">Event Updates</h3>
              {!!hub?.announcements?.length && <span className="rounded-full px-2.5 py-1 text-xs font-bold" style={{ background: `${tone.accent}22`, color: tone.text }}>{hub.announcements.length}</span>}
            </div>
            <div className="mt-4 space-y-3">
              {hub?.announcements?.length ? hub.announcements.map((a) => (
                <div key={a.id} className="rounded-xl border p-3" style={{ background: tone.chip, borderColor: tone.border }}>
                  <div className="font-bold">{a.title}</div>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-6" style={{ color: tone.muted }}><LinkifiedText text={a.body} color={tone.accent} /></p>
                </div>
              )) : (
                <p className="text-sm leading-6" style={{ color: tone.label }}>No updates yet. Important event messages will appear here.</p>
              )}
            </div>
          </div>
        </div>}

        {tabActive('pass') && (event?.hotel_name || event?.hotel_address) && <div className="mt-4 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
          <div className="text-xs font-extrabold uppercase tracking-[0.16em]" style={{ color: tone.label }}>🏨 Hotel information</div>
          {event.hotel_name && <div className="mt-2 text-lg font-extrabold">{event.hotel_name}</div>}
          {event.hotel_address && <a href={mapUrl(event.hotel_address)} target="_blank" rel="noopener noreferrer" className="mt-2 inline-block text-sm font-semibold leading-6 underline decoration-2 underline-offset-2 hover:opacity-80" style={{ color: tone.accent }}>{event.hotel_address}</a>}
        </div>}

        {tabActive('messages') && <div className="mt-4 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
          <h3 className="text-lg font-extrabold">Message Host</h3>
          <p className="mt-1 text-sm" style={{ color: tone.muted }}>Have a question for the organizer?</p>
          <div className="mt-4 max-h-56 space-y-2 overflow-auto">
            {hub?.direct_messages?.length ? hub.direct_messages.map((m) => (
              <div key={m.id} className={`rounded-xl px-3 py-2 text-sm ${m.sender_type === 'guest' ? 'ml-auto max-w-[85%]' : 'mr-auto max-w-[85%]'}`} style={{ background: m.sender_type === 'guest' ? `${tone.accent}22` : tone.chip, color: tone.text }}>
                <div className="mb-1 text-[11px] font-bold uppercase tracking-wide" style={{ color: tone.label }}>{m.sender_name}</div>
                <div className="whitespace-pre-wrap leading-6"><LinkifiedText text={m.body} color={tone.accent} /></div>
              </div>
            )) : (
              <p className="text-sm" style={{ color: tone.label }}>No messages yet.</p>
            )}
          </div>
          {hub?.capabilities?.direct_host_messages ? (
            <form onSubmit={sendMessage} className="mt-4 flex flex-col gap-2 sm:flex-row">
              <input
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                maxLength={1000}
                placeholder="Ask the host a question..."
                className="min-h-11 flex-1 rounded-xl border px-4 py-2 text-sm placeholder-slate-400 focus:outline-none focus:ring-4 focus:ring-teal-300/20"
                style={{ background: tone.panelStrong, borderColor: tone.border, color: tone.text }}
              />
              <button disabled={sending || !message.trim()} style={colors.accent ? { background: colors.accent } : undefined} className="min-h-11 rounded-xl bg-teal-400 px-5 py-2 text-sm font-extrabold text-slate-950 hover:bg-teal-300 disabled:opacity-50">
                {sending ? 'Sending...' : 'Send'}
              </button>
            </form>
          ) : (
            <div className="mt-4 rounded-xl border px-3 py-2 text-sm" style={{ background: tone.chip, borderColor: tone.border, color: tone.label }}>
              {hasRsvp && hub?.guest?.rsvp_status !== 'confirmed'
                ? 'Message Host unlocks after your RSVP is confirmed.'
                : 'Message Host is not enabled for this event.'}
            </div>
          )}
        </div>}

        {tabActive('messages') && <div className="mt-4 rounded-2xl border p-4" style={{ background: tone.panel, borderColor: tone.border }}>
          <h3 className="text-lg font-extrabold">Guest Chat</h3>
          <p className="mt-1 text-sm" style={{ color: tone.label }}>A shared space for attending guests.</p>
          {hub?.capabilities?.guest_chat ? (
            <>
              <div className="mt-4 max-h-64 space-y-2 overflow-auto">
                {hub?.chat_messages?.length ? hub.chat_messages.map((m) => (
                  <div key={m.id} className={`rounded-xl px-3 py-2 text-sm ${m.guest_id === hub?.guest?.id ? 'ml-auto max-w-[85%]' : 'mr-auto max-w-[85%]'}`} style={{ background: m.guest_id === hub?.guest?.id ? `${tone.accent}22` : tone.chip, color: tone.text }}>
                    <div className="mb-1 text-[11px] font-bold uppercase tracking-wide" style={{ color: tone.label }}>{m.sender_name}</div>
                    <div className="leading-6">{m.body}</div>
                  </div>
                )) : (
                  <p className="text-sm" style={{ color: tone.label }}>No guest chat messages yet.</p>
                )}
              </div>
              {hub?.capabilities?.guest_chat_posting ? (
                <form onSubmit={sendChat} className="mt-4 flex flex-col gap-2 sm:flex-row">
                  <input
                    value={chatMessage}
                    onChange={(e) => setChatMessage(e.target.value)}
                    maxLength={1000}
                    placeholder="Send a message to guests..."
                    className="min-h-11 flex-1 rounded-xl border px-4 py-2 text-sm placeholder-slate-400 focus:outline-none focus:ring-4 focus:ring-teal-300/20"
                    style={{ background: tone.panelStrong, borderColor: tone.border, color: tone.text }}
                  />
                  <button disabled={sendingChat || !chatMessage.trim()} style={colors.accent ? { background: colors.accent } : undefined} className="min-h-11 rounded-xl bg-white px-5 py-2 text-sm font-extrabold text-slate-950 hover:bg-slate-100 disabled:opacity-50">
                    {sendingChat ? 'Sending...' : 'Send'}
                  </button>
                </form>
              ) : (
                <div className="mt-4 rounded-xl border px-3 py-2 text-sm" style={{ background: tone.chip, borderColor: tone.border, color: tone.label }}>
                  Guest Chat posting is paused by the host.
                </div>
              )}
            </>
          ) : (
            <div className="mt-4 rounded-xl border px-3 py-2 text-sm" style={{ background: tone.chip, borderColor: tone.border, color: tone.label }}>
              Guest Chat is not enabled for this event.
            </div>
          )}
        </div>}
      </div>
    </section>
  )
}

// ── Page ──────────────────────────────────────────────────────────────────────

function JourneyInviteShell({ event, tone, designTheme, title, dateLabel, timeLabel, venue, host, hostWebsite, rsvpPanel, paidTicketsAvailable, setPaidTicketsAvailable, hasGuestHub, guestHubToken, confirmed, freshConfirmation, completeFlow = false, previewMock = false }) {
  const [completeScreen, setCompleteScreen] = useState(hasGuestHub && !freshConfirmation ? 'hub' : freshConfirmation ? 'confirmed' : 'event')
  useEffect(() => { if (freshConfirmation) setCompleteScreen('confirmed') }, [freshConfirmation])
  const eventState = hasGuestHub ? 'Your event home' : 'Registration'
  const cover = designCover(designTheme, event)
  const journeyWording = designTheme?.wording || {}
  const hotelBookingUrl = externalUrl(journeyWording.hotelBookingUrl)
  const hotelActionUrl = hotelBookingUrl || (event.hotel_address ? mapUrl(event.hotel_address) : '')
  const showGiftAction = event.registry_enabled && event.registry_token
  const fullAbout = journeyWording.customMessage || event.description || event.invite_message || 'Join us for a meaningful gathering of connection, learning and community.'
  const shortAbout = fullAbout.length > 280 ? `${fullAbout.slice(0, 277).replace(/\s+\S*$/, '')}…` : fullAbout
  const pageConfig = publicPageConfig(designTheme?.page_config)
  const highlightSource = pageConfig?.about?.highlights
  const eventHighlights = (Array.isArray(highlightSource) ? highlightSource : String(highlightSource || '').split(/[\n,]/))
    .map((item) => String(item || '').trim()).filter(Boolean).slice(0, 4)
  const highlightIcons = ['✦', '●', '♟', '♨']
  const journeyEventActions = (hotelActionUrl || showGiftAction) ? (
    <section className="journey-event-actions" aria-label="Event links">
      {hotelActionUrl && <a href={hotelActionUrl} target="_blank" rel="noopener noreferrer"><i>🏨</i><span><b>{hotelBookingUrl ? (journeyWording.hotelBookingLabel || 'Reserve Your Hotel Room') : 'View Hotel Information'}</b><small>{event.hotel_name || (hotelBookingUrl ? 'Open the event booking page' : event.hotel_address)}</small></span><strong>↗</strong></a>}
      {showGiftAction && <a href={`/registry/${event.registry_token}`}><i>🎁</i><span><b>View Gift List</b><small>Gifts and ways to support the event</small></span><strong>→</strong></a>}
    </section>
  ) : null
  const conventionPlan = (hotelActionUrl || showGiftAction || venue || event.live_program_enabled) ? (
    <section className="complete-convention-plan">
      <span className="complete-section-label">PLAN YOUR CONVENTION</span>
      <h2>Plan Your Convention</h2>
      <p>Practical details for planning your visit. Your personal programme and live event updates open in GuestHub after registration.</p>
      <div className="complete-plan-cards">
        {hotelActionUrl && <a href={hotelActionUrl} target="_blank" rel="noopener noreferrer"><i>🏨</i><span><b>{hotelBookingUrl ? (journeyWording.hotelBookingLabel || 'Reserve Your Hotel Room') : 'Hotel information'}</b><small>{event.hotel_name || 'Booking and accommodation details'}</small></span><strong>↗</strong></a>}
        {venue && <a href={mapUrl(event.venue_address || venue)} target="_blank" rel="noopener noreferrer"><i>●</i><span><b>Venue & travel</b><small>Open directions in Maps</small></span><strong>↗</strong></a>}
        {showGiftAction && <a href={`/registry/${event.registry_token}`}><i>🎁</i><span><b>Gift List</b><small>Gifts and ways to support</small></span><strong>→</strong></a>}
        {event.live_program_enabled && <button type="button" onClick={() => setCompleteScreen('register')}><i>▤</i><span><b>Programme</b><small>Available in GuestHub after RSVP</small></span><strong>→</strong></button>}
      </div>
    </section>
  ) : null
  return (
    <div className={`${completeFlow ? 'complete-public-shell' : 'journey-public-shell'}`} data-event-brand={eventBrandingKey(event)} style={{ ...eventBrandingStyle(event, designTheme), '--journey-accent': tone.accent, '--journey-ink': tone.text, fontFamily: designFontFamily(designTheme) }}>
      <aside className="journey-public-story" style={cover ? { backgroundImage: `linear-gradient(180deg, rgba(2,31,31,.18), rgba(2,31,31,.94)), url(${cover})` } : undefined}>
        <div className="journey-public-brand">
          {event.logo_url ? <img src={event.logo_url} alt="" /> : <span>{(event.name || 'F').trim().slice(0, 1)}</span>}
          <div><b>{host || 'Festio event'}</b><small>Guest journey</small></div>
        </div>
        <div className="journey-public-story-copy">
          <span className="journey-public-eyebrow">{eventState}</span>
          <h1>{title}</h1>
          <p>{[dateLabel, timeLabel].filter(Boolean).join(' · ')}</p>
          {venue && <p>⌖ {venue}</p>}
        </div>
        <ol className="journey-public-steps" aria-label="Guest journey stages">
          <li className={!hasGuestHub ? 'current' : 'done'}><i>{hasGuestHub ? '✓' : '1'}</i><span><b>Respond</b><small>Confirm attendance</small></span></li>
          <li className={hasGuestHub ? 'current' : ''}><i>2</i><span><b>Prepare</b><small>Pass and event details</small></span></li>
          <li><i>3</i><span><b>Attend</b><small>Check in and participate</small></span></li>
          <li><i>4</i><span><b>Complete</b><small>Feedback and certificate</small></span></li>
        </ol>
        <div className="journey-public-powered">Powered by Festio</div>
      </aside>
      <main className="journey-public-workspace">
        {completeFlow && completeScreen === 'event' ? (
          <div className="complete-event-screen">
            <FlowTopBar event={event} />
            <div className="complete-rsvp-hero" style={cover ? eventBrandingKey(event) ? { '--event-cover': `url(${JSON.stringify(cover)})` } : { backgroundImage: `linear-gradient(150deg, rgba(255,249,233,.96), rgba(247,201,108,.78)), url(${cover})` } : undefined}>
              <div className="complete-rsvp-brand">{event.logo_url && <img src={event.logo_url} alt="" />}<div><span>{host || 'Festio Event'}</span><h1>{title}</h1><em>Your event. Your community.</em></div></div>
              <div className="complete-rsvp-meta"><span>▣ {[dateLabel, timeLabel].filter(Boolean).join(' · ')}</span>{venue ? <a href={mapUrl(event.venue_address || venue)} target="_blank" rel="noopener noreferrer">● {venue} ↗</a> : <span>● Venue to be announced</span>}</div>
              <button type="button" className="complete-hero-cta" onClick={() => setCompleteScreen('register')}>Register / RSVP Now →</button>
            </div>
            <section className="complete-rsvp-card"><span className="complete-section-label">ABOUT THE CONVENTION</span><h2>{journeyWording.aboutHeading || 'About this event'}</h2><p>{shortAbout}</p>{hostWebsite && <a href={hostWebsite} target="_blank" rel="noopener noreferrer" className="complete-about-link">Learn more about this event ↗</a>}{eventHighlights.length > 0 && <div className="complete-benefits">{eventHighlights.map((highlight, index) => <span key={highlight}><i>{highlightIcons[index]}</i>{highlight}</span>)}</div>}</section>
            <section id="complete-event-details" className="complete-event-details"><span className="complete-section-label">EVENT DETAILS</span><h2>Everything You Need to Know</h2><div className="complete-detail-list"><div><i>▣</i><span><small>Date and time</small><b>{[dateLabel, timeLabel].filter(Boolean).join(' · ')}</b></span></div><div><i>●</i><span><small>Venue</small>{venue ? <a href={mapUrl(event.venue_address || venue)} target="_blank" rel="noopener noreferrer">{venue} ↗</a> : <b>Venue to be announced</b>}</span></div>{host && <div><i>♟</i><span><small>Hosted by</small><b>{host}</b></span></div>}<div><i>♙</i><span><small>Who can attend</small><b>{journeyWording.whoCanAttend || 'Guests invited by the organiser'}</b></span></div><div><i>◇</i><span><small>Event type</small><b>{event.event_type || 'Event'}</b></span></div>{event.rsvp_deadline && <div><i>⌛</i><span><small>RSVP deadline</small><b>{fmtDate(event.rsvp_deadline, event.timezone)}</b></span></div>}</div></section>
            {conventionPlan}
            <section className="complete-important"><span className="complete-section-label">IMPORTANT INFORMATION</span><h2>Before You Register</h2><p>{event.admission_note || (event.rsvp_deadline ? `Please complete your RSVP before ${fmtDate(event.rsvp_deadline, event.timezone)}. Your personal Festio Pass will be created after confirmation.` : 'Complete one registration for yourself and add every family member or guest attending with you. Your personal Festio Pass will be created after confirmation.')}</p></section>
            <section className="complete-final-cta"><h2>Ready to join us?</h2><p>Confirm your place and create your personal event home.</p><button type="button" className="complete-primary" onClick={() => setCompleteScreen('register')}>Register / RSVP Now →</button>{hasGuestHub ? <button type="button" className="complete-link complete-returning-link" onClick={() => setCompleteScreen('hub')}>Already registered? Open My GuestHub →</button> : <p className="complete-returning-note"><b>Already registered?</b><br />Open the personal GuestHub link in your confirmation email.</p>}</section>
          </div>
        ) : completeFlow && completeScreen === 'confirmed' ? (
          <div className="complete-confirmation"><FlowTopBar event={event} /><div className="complete-confirmation-body"><i>✓</i><h2>You’re Registered!</h2><p>Your registration for {title} is confirmed.</p><div className="complete-confirm-details"><span><b>Name</b>{freshConfirmation?.first_name || 'Guest'}</span><span><b>Registration status</b>Confirmed</span><span><b>Date</b>{dateLabel}</span><span><b>Venue</b>{event.venue_name || 'To be announced'}</span></div><button type="button" className="complete-primary" onClick={() => setCompleteScreen('hub')}>Open My GuestHub →</button>{freshConfirmation?.qr_token && <a className="complete-secondary-link" href={`/scan/${freshConfirmation.qr_token}`}>▦ View My Pass</a>}</div></div>
        ) : hasGuestHub && (!completeFlow || completeScreen === 'hub') ? (
          <GuestHub key={`${event.id}:${guestHubToken}`} event={event} accessToken={guestHubToken} designTheme={designTheme} previewMock={previewMock} confirmed={confirmed} onViewEvent={completeFlow ? () => setCompleteScreen('event') : undefined} />
        ) : (
          <div className={`journey-registration-stage ${completeFlow ? 'complete-registration-stage' : ''}`}>
            {completeFlow && <FlowTopBar event={event} onHome={() => setCompleteScreen('event')} />}
            <header>{completeFlow && <button type="button" className="complete-back" onClick={() => setCompleteScreen('event')}>← Event details</button>}<span>{completeFlow ? 'REGISTRATION' : 'STEP 1 OF 4'}</span><h2>{completeFlow ? 'Complete your registration' : 'Let’s get you ready'}</h2><p>Confirm your attendance. Your personal GuestHub and Festio Pass will be created after registration.</p>{!completeFlow && hostWebsite && <a href={hostWebsite} target="_blank" rel="noopener noreferrer" className="journey-about-link">Learn more about this event ↗</a>}</header>
            {!completeFlow && journeyEventActions}
            {!previewMock && <div className={completeFlow ? 'complete-ticket-checkout' : ''}><PublicTicketCheckout eventId={event.id} tone={tone} onAvailabilityChange={setPaidTicketsAvailable} /></div>}
            {rsvpPanel && (previewMock || paidTicketsAvailable === false) && <section id="rsvp" className={`journey-rsvp-panel ${completeFlow ? 'complete-rsvp-panel' : ''}`}>{rsvpPanel}</section>}
          </div>
        )}
      </main>
    </div>
  )
}

export default function InvitePage() {
  const { eventId, token, rsvpToken } = useParams()
  const tokenMode = !!token
  const rsvpLinkMode = !!rsvpToken
  const [eventRecord, setEvent] = useState(null)
  const [guest, setGuest] = useState(null)
  const [loadedInviteKey, setLoadedInviteKey] = useState(null)
  const [envelopeScope, setEnvelopeScope] = useState('')
  const inviteRequestKey = tokenMode ? `personal:${token}` : rsvpLinkMode ? `shared:${rsvpToken}` : `event:${eventId}`
  const [tokenMeta, setTokenMeta] = useState({ deadline_passed: false, already_responded: false })
  const [designTheme, setDesignTheme] = useState(null)
  const [completedEnvelope, setCompletedEnvelope] = useState(null)
  const [designLoading, setDesignLoading] = useState(true)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [confirmed, setConfirmed] = useState(null)
  const [paidTicketsAvailable, setPaidTicketsAvailable] = useState(null)
  const isStudioPreview = new URLSearchParams(window.location.search).get('studio-preview') === '1'
  const [requestedHash, setRequestedHash] = useState(() => window.location.hash)
  useEffect(() => {
    const update = () => setRequestedHash(window.location.hash)
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  const programmeRequested = /^#\/programme(?:\?|$)/.test(requestedHash)

  const previewSurface = new URLSearchParams(window.location.search).get('studio-surface') || 'hub'
  const experience = designTheme?.page_config?.experience || {}
  const event = eventRecord && {...eventRecord,
    ...(designTheme?.wording?.eventTitle ? {name:designTheme.wording.eventTitle} : {}),
    ...(designTheme?.logo_image_url ? {logo_url: designTheme.logo_image_url} : {}),
    ...(['classic','companion','journey','complete','app'].includes(experience.guestHubLayout) ? {guest_hub_layout: experience.guestHubLayout} : {}),
    ...(['current','welcome'].includes(experience.rsvpLayout) ? {rsvp_landing_layout: experience.rsvpLayout} : {}),
    ...(previewGuestHubLayout(window.location.search, isStudioPreview) ? { guest_hub_layout: previewGuestHubLayout(window.location.search, isStudioPreview) } : {}),
    ...(isStudioPreview && previewSurface === 'pass' ? {guest_hub_layout:'app'} : {})}

  // Anonymous shared/open links can't know who you are on load, so we remember a
  // prior RSVP in this browser and show an "already RSVP'd" message instead of
  // the form again. (Personal token links are identified server-side, above.)
  const storageKey = tokenMode ? null : `eqr_rsvp:${rsvpToken || eventId}`
  const [prior, setPrior] = useState(() => {
    if (!storageKey || typeof localStorage === 'undefined') return null
    try { const v = localStorage.getItem(storageKey); return v ? JSON.parse(v) : null } catch { return null }
  })
  function handleConfirmed(c) {
    setConfirmed(c)
    if (storageKey && c && typeof localStorage !== 'undefined') {
      try {
        const rec = { rsvp_status: c.rsvp_status, first_name: c.first_name, qr_token: c.qr_token || '' }
        localStorage.setItem(storageKey, JSON.stringify(rec))
        setPrior(rec)
      } catch { /* ignore storage errors */ }
    }
  }

  useEffect(() => {
    let cancelled = false
    const controller = new AbortController()
    setLoading(true); setError(''); setGuest(null); setEvent(null); setConfirmed(null)
    setDesignLoading(true); setDesignTheme(null)
    setCompletedEnvelope(null)
    setTokenMeta({ deadline_passed: false, already_responded: false })
    try { const raw = storageKey ? localStorage.getItem(storageKey) : null; setPrior(raw ? JSON.parse(raw) : null) } catch { setPrior(null) }
    if (isStudioPreview && eventId && !tokenMode) {
      const snapshot = readDraftPreviewEvent(new URLSearchParams(window.location.search).get('studio-key'), eventId)
      if (snapshot) {
        setEvent(snapshot)
        setLoadedInviteKey(inviteRequestKey)
        setLoading(false)
        return () => { cancelled = true; controller.abort() }
      }
    }
    const url = tokenMode
      ? `/api/invite/token/${token}`
      : rsvpLinkMode
        ? `/api/invite/link/${rsvpToken}`
        : `/api/invite/${eventId}`
    fetch(url, { cache: 'no-store', signal: controller.signal })
      .then(async (r) => {
        if (r.status === 410) {
          const failure = await r.json().catch(() => ({}))
          throw new Error(failure.detail?.startsWith('Invitation unavailable.') ? 'Invitation unavailable' : 'This event has ended.')
        }
        if (r.status === 404) throw new Error(tokenMode || rsvpLinkMode ? 'This RSVP link is not valid.' : 'Event not found.')
        if (!r.ok) throw new Error('Something went wrong.')
        return r.json()
      })
      .then(async (data) => {
        const scope = tokenMode ? await personalEnvelopeScope(token) : ''
        if (cancelled) return
        setEnvelopeScope(scope)
        if (tokenMode) {
          setEvent(data.event)
          setGuest(data.guest)
          setTokenMeta({ deadline_passed: data.deadline_passed, already_responded: data.already_responded })
        } else {
          setEvent(data)
        }
      })
      .catch((e) => { if (!cancelled) setError(e.message) })
      .finally(() => { if (!cancelled) { setLoadedInviteKey(inviteRequestKey); setLoading(false) } })
    return () => { cancelled = true; controller.abort() }
  }, [eventId, token, tokenMode, rsvpToken, rsvpLinkMode, storageKey, inviteRequestKey])

  useEffect(() => {
    if (!event?.id) {
      setDesignTheme(null)
      return
    }
    let cancelled = false
    setDesignLoading(true)
    setDesignTheme(null)
    // A stalled design service must never strand the RSVP form.
    const fallback = window.setTimeout(() => { cancelled = true; setDesignTheme(null); setDesignLoading(false) }, 4000)
    if (isStudioPreview) {
      const scoped = readDraftPreview(new URLSearchParams(window.location.search).get('studio-key'), event.id)
      if (scoped) { setDesignTheme(scoped); setDesignLoading(false); clearTimeout(fallback); return () => { cancelled = true } }
      try {
        const raw = sessionStorage.getItem(`festio:design-preview:${event.id}`)
        const preview = raw ? JSON.parse(raw) : null
        if (preview?.event_id === event.id && preview?.theme) {
          setDesignTheme(preview.theme)
          setDesignLoading(false)
          clearTimeout(fallback)
          return () => { cancelled = true }
        }
      } catch { /* fall through to the published theme */ }
    }
    api.publicDesignTheme(event.id, {
      experience_enabled: event.experience_enabled,
      live_program_enabled: event.live_program_enabled,
      festiome_enabled: event.festiome_addon_enabled && event.festiome_enabled,
    })
      .then((themePayload) => {
        // is_default only means "no Event Page template family selected" —
        // it doesn't mean nothing was customized. Discarding the whole
        // payload here threw away real colors/font/hub_style/wording any
        // event had saved (e.g. via the FestioHub tab's "Apply palette")
        // whenever the organizer hadn't separately picked a template too,
        // silently reverting the live page to hardcoded defaults.
        if (!cancelled) setDesignTheme(themePayload)
      })
      .catch(() => {
        if (!cancelled) setDesignTheme(null)
      })
    .finally(() => { if (!cancelled) { clearTimeout(fallback); setDesignLoading(false) } })
    return () => { cancelled = true; clearTimeout(fallback) }
  }, [event?.id, isStudioPreview])

  if (loading || loadedInviteKey !== inviteRequestKey || (!error && designLoading)) return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 dark:bg-slate-900">
      <div className="text-slate-500 text-sm animate-pulse">Loading…</div>
    </div>
  )

  if (error === 'Invitation unavailable') return (
    <main className="min-h-screen flex items-center justify-center px-5 py-12" style={{ background: '#f0f3ed', color: '#173e33' }}>
      <section className="w-full max-w-md rounded-3xl border p-8 sm:p-10 text-center shadow-sm" style={{ background: '#fffdf7', borderColor: '#d8e2d7' }}>
        <div className="text-xs uppercase tracking-[0.22em] font-bold mb-8">Festio · Invitation safety</div>
        <svg aria-hidden="true" viewBox="0 0 48 56" className="w-14 h-16 mx-auto mb-6" fill="none"><path d="M24 2 44 10 41 34 24 53 7 34 4 10Z" fill="#214e40"/><path d="M24 16v13" stroke="#fffdf7" strokeWidth="3" strokeLinecap="round"/><circle cx="24" cy="36" r="2" fill="#fffdf7"/></svg>
        <h1 className="text-3xl mb-4" style={{ fontFamily: 'Georgia, serif' }}>Invitation unavailable</h1>
        <p className="text-sm leading-6">This invitation has been removed or is not available for public access.</p>
        <p className="text-sm leading-6 mt-5" style={{ color: '#62756a' }}>If you received an unexpected request to verify an account or payment, do not follow its instructions.</p>
        <a href="/" className="inline-block mt-8 rounded-xl px-6 py-3 text-sm font-bold text-white" style={{ background: '#214e40' }}>Return to Festio</a>
      </section>
    </main>
  )

  if (error) return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 dark:bg-slate-900 px-4">
      <div className="text-center space-y-2">
        <div className="text-4xl">😕</div>
        <div className="text-slate-700 dark:text-slate-300 font-semibold">{error}</div>
      </div>
    </div>
  )

  const openingConfig = designTheme?.envelope_config
  const openingKey = event?.id && openingConfig?.appearance ? envelopeVisitKey(event.id, openingConfig, envelopeScope) : null
  const explicitEnvelopePreview = new URLSearchParams(window.location.search).get('envelope-preview') === '1'
  const openingPreview = isStudioPreview || explicitEnvelopePreview
  // Ticket delivery explicitly opts into a first-visit opening after payment.
  // Ordinary returning invitation links still go straight to their pass/hub.
  const ticketOpening = tokenMode && guest?.rsvp_status === 'confirmed' && new URLSearchParams(window.location.search).get('ticket-opening') === '1'
  if ((!programmeRequested || tokenMode || openingPreview) && (!isStudioPreview || explicitEnvelopePreview) && (ticketOpening || (!confirmed && !prior && !tokenMeta.already_responded)) && completedEnvelope !== openingKey && shouldShowEnvelope(event?.id, openingConfig, openingPreview, envelopeScope)) {
    return <InvitationOpening key={openingKey} appearance={openingConfig.appearance} continueMode={openingConfig.continue_mode} event={event} guest={tokenMode ? guest : null} onDone={() => {
      if (!openingPreview) rememberEnvelope(event.id, openingConfig, envelopeScope)
      setCompletedEnvelope(openingKey)
      window.requestAnimationFrame(() => {
        const heading = document.querySelector('h1')
        if (heading) { heading.setAttribute('tabindex', '-1'); heading.focus({ preventScroll: true }) }
      })
    }} />
  }

  const theme = inviteTheme(event)
  const dColors = designColors(designTheme, event)
  const tone = readableTone(dColors)
  const dWording = designTheme?.wording || {}
  const page = publicPageConfig(designTheme?.page_config)
  const dCover = designCover(designTheme, event)
  const pageHubStyle = HUB_STYLES.has(designTheme?.hub_style) ? designTheme.hub_style : 'wallet-pass'
  const isSidecardHero = HUB_SIDECARD_STYLES.has(pageHubStyle)
  // Rendered flyers already carry their own invitation heading and event name.
  // Keep the flyer as the hero instead of repeating that artwork in text —
  // but only when there's no separately uploaded cover photo taking its
  // place above (designCover()'s priority), since an uploaded photo has no
  // baked-in title and needs the normal title/host overlay restored.
  const flyerLedHero = !designTheme?.cover_image_url && !!designTheme?.flyer_image_url
  const atCapacity = event.rsvp_capacity != null && event.rsvp_count >= event.rsvp_capacity
  const deadlinePassed = !!event.deadline_passed
  const title = dWording.eventTitle || eventTitle(event)
  const dateLabel = dWording.date || (event.event_end_date
    ? fmtEventDateRange(event.event_date, event.event_end_date, event.timezone)
    : fmtDate(event.event_date, event.timezone))
  const timeLabel = event.event_time_tbd ? 'Time to be announced' : (dWording.time || `${fmtTime(event.event_date, event.timezone)}${event.registration_profile === 'adult_learning' && event.event_end_date ? ` to ${fmtTime(event.event_end_date,event.timezone)}` : ''}`)
  const heroVenue = dWording.venue || event.venue_name || ''
  const heroAddress = dWording.address || event.venue_address || ''
  const venue = [heroVenue, heroAddress].filter(Boolean).join(' · ') || venueText(event)
  const host = dWording.hostName || hostText(event)
  const hostWebsite = externalUrl(dWording.hostWebsite)
  const aboutWebsite = externalUrl(page.about.ctaUrl || dWording.aboutWebsite)
  const deadline = deadlineText(event)
  const about = dWording.customMessage || event.description || event.invite_message || (
    event.rsvp_enabled
      ? 'We are excited to celebrate this special occasion with family and friends. Please RSVP so we can prepare properly for your attendance.'
      : 'Your guest pass gives you access to event updates, check-in, and Experience activity tracking.'
  )
  const admissionNote = dWording.admissionNote || event.admission_note || (
    event.rsvp_enabled
      ? 'Your RSVP generates a personal QR code. Please bring it with you for check-in at the entrance.'
      : 'Bring your personal QR code for check-in and event activity tracking.'
  )
  const heroWhen = [dateLabel, timeLabel].filter(Boolean).join(' · ')
  const shareUrl = publicInviteUrl(event)
  const capacityLabel = event.rsvp_capacity != null ? `${event.rsvp_count} / ${event.rsvp_capacity} spots claimed` : ''
  const capacityPct = event.rsvp_capacity ? Math.min(100, Math.round((event.rsvp_count / event.rsvp_capacity) * 100)) : 0
  const daysLeft = daysUntil(event.event_date)
  const guestHubToken = confirmed?.rsvp_status === 'confirmed'
    ? confirmed.qr_token
    : tokenMode && event?.rsvp_enabled === false && guest?.rsvp_status === 'invited'
      ? token
    : tokenMode && experienceGuestHubEligible({ experienceEnabled:event?.experience_enabled, rsvpEnabled:event?.rsvp_enabled, rsvpStatus:guest?.rsvp_status })
      ? token
      : tokenMode && tokenMeta.already_responded && guest?.rsvp_status === 'confirmed'
      ? token
      : !tokenMode && prior?.rsvp_status === 'confirmed' && prior?.qr_token
        ? prior.qr_token
      : ''
  // Design Studio's FestioHub preview has no real guest/RSVP to derive a
  // token from — show the Hub anyway, with GuestHub's own preview-mock data,
  // so a hub_style choice is actually visible before publishing.
  const hasGuestHub = isStudioPreview ? previewSurface !== 'rsvp' : shouldEnterGuestHub({ hasToken: !!guestHubToken, personalLink: tokenMode, hash: requestedHash, confirmedThisVisit: confirmed?.rsvp_status === 'confirmed' })
  if (programmeRequested && !tokenMode && !hasGuestHub && !isStudioPreview && new URLSearchParams(location.search).get('recover') !== '1') {
    return <PublicProgrammeEntry event={event} />
  }
  const primaryTarget = hasGuestHub ? 'guest-hub' : paidTicketsAvailable ? 'tickets' : 'rsvp'
  const primaryLabel = hasGuestHub ? 'Open FestioHub' : paidTicketsAvailable ? 'Get Tickets' : event.rsvp_waitlist_enabled && atCapacity ? 'Join the waiting list' : 'Confirm My RSVP'

  let rsvpPanel
  if (confirmed) {
    rsvpPanel = confirmed.rsvp_status === 'declined'
      ? <DeclinedView confirm={confirmed} />
      : confirmed.rsvp_status === 'pending'
        ? <PendingView confirm={confirmed} />
        : confirmed.rsvp_status === 'waitlisted'
          ? <WaitlistedView confirm={confirmed} />
          : <ConfirmView confirm={confirmed} event={event} />
  } else if (tokenMode && !event.rsvp_enabled) {
    rsvpPanel = null
  } else if (tokenMode) {
    rsvpPanel = guest?.identity_locked && tokenMeta.already_responded ? (
      <div className="rounded-2xl border border-teal-200 bg-teal-50 p-5">Your response has been recorded. This invitation cannot be used again. Contact the organizer for changes.</div>
    ) : deadlinePassed ? (
      <div className="rounded-3xl border border-slate-200 bg-slate-50 p-5 text-center">
        <div className="text-lg font-extrabold text-slate-800">{deadline ? `RSVP closed on ${deadline}.` : 'RSVP has closed for this event.'}</div>
        {tokenMeta.already_responded && (
          <div className="mt-2 text-sm text-slate-500">
            Your response: <span className="font-bold">{guest?.rsvp_status === 'confirmed' ? 'Attending' : 'Not attending'}</span>
          </div>
        )}
      </div>
    ) : (
      <div className="space-y-5">
        {tokenMeta.already_responded && (
          <div className="rounded-2xl border border-teal-200 bg-teal-50 px-4 py-3 text-sm leading-relaxed text-teal-900">
            You're currently marked as <span className="font-bold">{guest?.rsvp_status === 'confirmed' ? 'Attending' : 'Not attending'}</span>. You can update your RSVP before the deadline.
          </div>
        )}
        <TokenRSVPForm event={event} prefill={guest} token={token} theme={theme} onDone={setConfirmed} tone={tone} dWording={dWording} />
      </div>
    )
  } else if (event.external_registration_url && !hasGuestHub) {
    rsvpPanel = <section className="rounded-3xl border bg-white p-6 text-center" aria-label="Organizer registration">
      <h2 className="text-xl font-bold">Register with the organizer</h2>
      <p className="my-3">New registrations for this event are handled on the organizer’s website.</p>
      <a className="inline-block rounded-xl bg-slate-900 px-5 py-3 font-bold text-white" href={event.external_registration_url}>Register on the organizer’s website ↗</a>
      <p className="mt-4 text-sm">Already on the guest list? Use the personal pass or GuestHub link sent to you.</p>
    </section>
  } else if (!event.rsvp_enabled) {
    rsvpPanel = (
      <div className="rounded-3xl border border-slate-200 bg-slate-50 p-5 text-center text-sm font-semibold text-slate-600">
        RSVP is not open yet. Check back soon.
      </div>
    )
  } else if (event.invite_mode === 'closed') {
    rsvpPanel = (
      <InvitationContactAccess event={event} />
    )
  } else if (deadlinePassed) {
    rsvpPanel = (
      <div className="rounded-3xl border border-slate-200 bg-slate-50 p-5 text-center text-sm font-semibold text-slate-600">
        {deadline ? `RSVP closed on ${deadline}. Contact the host if you still need to respond.` : 'RSVP has closed for this event.'}
      </div>
    )
  } else if (prior) {
    rsvpPanel = (
      <div className="rounded-3xl border border-teal-200 bg-teal-50 p-5 text-center">
        <div className="text-2xl font-extrabold text-slate-950">You've already RSVP'd{prior.first_name ? `, ${prior.first_name}` : ''}.</div>
        <div className="mt-2 text-sm leading-relaxed text-slate-600">
          {prior.rsvp_status === 'declined'
            ? 'You let the host know you cannot make it.'
            : prior.rsvp_status === 'pending'
              ? 'Your RSVP is awaiting host approval.'
              : prior.rsvp_status === 'waitlisted'
                ? "You're on the waitlist — we'll email you if a spot opens up."
                : prior.qr_token
                  ? 'You are on the guest list. Your FestioHub is available below.'
                  : 'You are on the guest list. Your ticket was sent to you.'}
        </div>
        <div className="mt-4 text-sm font-semibold text-slate-500">Need to change it? Contact the host.</div>
        <button
          onClick={() => { try { if (storageKey && typeof localStorage !== 'undefined') localStorage.removeItem(storageKey) } catch { /* ignore */ } setPrior(null); setConfirmed(null) }}
          className="mt-3 text-xs font-semibold text-teal-700 underline underline-offset-2 hover:text-teal-900"
        >
          Not {prior.first_name || 'you'}? Start a new RSVP
        </button>
      </div>
    )
  } else {
    rsvpPanel = (
      <div className="space-y-4">
        {atCapacity && (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-center text-sm font-semibold text-amber-800">
            This event is at capacity — RSVPs below join the waitlist and we'll notify you if a spot opens up.
          </div>
        )}
        <RSVPForm event={event} theme={theme} onConfirmed={handleConfirmed} tone={tone} dWording={dWording} guidedFlow={(event.rsvp_landing_layout === 'welcome' && !designTheme?.page_config?.foundingEdition?.enabled) || ['complete', 'app'].includes(event.guest_hub_layout)} />
      </div>
    )
  }

  if (isStudioPreview) rsvpPanel = <div className="rounded-2xl border p-6">Design preview. Registration and ticket purchases are disabled here.</div>
  if (!isStudioPreview && new URLSearchParams(location.search).get('recover') === '1' && !hasGuestHub) return <GuestHubRecovery event={event}/>
  if (designTheme?.page_config?.communityReview?.enabled && ['designs','flyer','email','donate'].includes(new URLSearchParams(location.search).get('view'))) return <ConventionCreative event={event} config={designTheme.page_config.communityReview} view={new URLSearchParams(location.search).get('view')}/>
  if (designTheme?.page_config?.communityReview?.enabled && !hasGuestHub) return <ConventionRegistration event={event} config={designTheme.page_config.communityReview} registration={isStudioPreview ? rsvpPanel : <><PublicTicketCheckout eventId={event.id} tone={tone} onAvailabilityChange={setPaidTicketsAvailable}/>{paidTicketsAvailable === false && rsvpPanel}</>}/>
  if (designTheme?.page_config?.foundingEdition?.enabled) {
    return <FoundingEditionLanding event={event} config={designTheme.page_config.foundingEdition}
      preview={isStudioPreview} ticketing={paidTicketsAvailable === true}
      registration={isStudioPreview ? rsvpPanel : <>
        <PublicTicketCheckout eventId={event.id} tone={{text:'#142032',muted:'#536172',border:'#d9d0be',accent:'#edcb92',card:'#fffdf6',background:'#fffdf6'}} onAvailabilityChange={setPaidTicketsAvailable} />
        {paidTicketsAvailable === null && <p role="status">Loading registration options…</p>}
        {paidTicketsAvailable === false && rsvpPanel}
      </>}
      response={confirmed || (tokenMeta.already_responded ? guest : prior)} />
  }
  if (event.rsvp_landing_layout === 'welcome' && !hasGuestHub) {
    return <WelcomeLanding defaultScreen={tokenMode ? 'register' : 'event'} event={event} title={title} dateLabel={dateLabel} timeLabel={timeLabel}
      venue={venue} host={host} hostWebsite={hostWebsite} about={about} designTheme={designTheme}
      previewMock={isStudioPreview} ticketing={paidTicketsAvailable === true} deadline={deadline} returningGuest={!!prior || tokenMeta.already_responded}
      registration={isStudioPreview ? rsvpPanel : <>
        {!isStudioPreview && <PublicTicketCheckout eventId={event.id} tone={tone} onAvailabilityChange={setPaidTicketsAvailable} />}
        {(isStudioPreview || paidTicketsAvailable === false) && rsvpPanel}
      </>} />
  }
  if (event.guest_hub_layout === 'app' && hasGuestHub) {
    return <GuestHub event={event} accessToken={guestHubToken} designTheme={designTheme} previewMock={isStudioPreview} confirmed={!!confirmed || tokenMeta.already_responded} onViewEvent={() => { window.location.assign(publicInviteUrl(event)) }} />
  }
  if (['journey', 'complete', 'app'].includes(event.guest_hub_layout)) {
    return (
      <JourneyInviteShell
        previewMock={isStudioPreview}
        event={event}
        tone={tone}
        designTheme={designTheme}
        title={title}
        dateLabel={dateLabel}
        timeLabel={timeLabel}
        venue={venue}
        host={host}
        hostWebsite={hostWebsite}
        rsvpPanel={rsvpPanel}
        paidTicketsAvailable={paidTicketsAvailable}
        setPaidTicketsAvailable={setPaidTicketsAvailable}
        hasGuestHub={hasGuestHub}
        guestHubToken={guestHubToken}
        confirmed={!!confirmed || tokenMeta.already_responded}
        freshConfirmation={confirmed}
        completeFlow={['complete', 'app'].includes(event.guest_hub_layout)}
      />
    )
  }

  return (
    <div
      className={`invite-page min-h-screen bg-[radial-gradient(circle_at_18%_0%,rgba(20,184,166,0.24),transparent_36rem),linear-gradient(140deg,#07111f_0%,#0f172a_48%,#132f38_100%)] gh-page-style-${pageHubStyle}`}
      style={{ ...themedPageBackground(dColors), color: tone.text, fontFamily: designFontFamily(designTheme) }}
    >
      <header className="px-5 py-6 sm:px-6">
        <div className="mx-auto flex max-w-[1180px] items-center justify-between">
          <div className="flex items-center gap-3">
            {event.logo_url && (
              <img
                src={event.logo_url} alt=""
                className="h-11 w-11 flex-none rounded-full object-cover sm:h-12 sm:w-12"
                style={{ border: `1px solid ${tone.border}`, background: tone.chip }}
              />
            )}
            {page.hero.showWelcomeLabel && (
              <span className="text-sm font-extrabold uppercase tracking-[0.24em]" style={{ color: tone.accent }}>{dWording.inviteLabel || 'Welcome to'}</span>
            )}
          </div>
          <div className="flex flex-col items-end gap-1">
            <span className="rounded-full border px-4 py-2 text-sm font-bold" style={{ background: tone.chip, borderColor: tone.border, color: tone.text }}>Powered by Festio</span>
            {flyerLedHero && !isSidecardHero && page.organizer.show && host && (hostWebsite
              ? <a href={hostWebsite} target="_blank" rel="noopener noreferrer" className="text-[11px] font-semibold underline underline-offset-2 hover:opacity-80" style={{ color: tone.muted }}>{page.organizer.label || 'Organized by'} {host}</a>
              : <span className="text-[11px] font-semibold" style={{ color: tone.muted }}>{page.organizer.label || 'Organized by'} {host}</span>)}
          </div>
        </div>
      </header>

      {isStudioPreview && (
        <div className="mx-auto max-w-[1180px] px-5 sm:px-6">
          <div className="rounded-xl border border-amber-400/50 bg-amber-300/10 px-4 py-3 text-sm font-bold" style={{ color: tone.text }}>
            Design Studio draft preview — only visible in this browser and not yet published.
          </div>
        </div>
      )}

      {isSidecardHero ? (
        // Some templates (the original default's own look, and its restyled
        // siblings) put the photo beside the text instead of full-bleed above
        // it — no crop/legibility concerns since the photo isn't underneath
        // the text, so this branch is much simpler than the banner one below.
        <section className="mx-auto max-w-[1180px] px-5 py-10 sm:px-6 sm:py-16">
          <div className="flex flex-col items-center gap-8 sm:flex-row sm:items-center">
            <div
              className="w-full flex-none overflow-hidden rounded-2xl shadow-2xl"
              style={{
                maxWidth: `${page.hero.imageSize ?? 480}px`,
                aspectRatio: '4 / 5',
                backgroundSize: page.hero.imageFit === 'contain' ? 'contain' : 'cover',
                backgroundRepeat: 'no-repeat',
                backgroundColor: dColors.background,
                backgroundPosition: `${page.hero.focusX ?? 50}% ${page.hero.focusY ?? 20}%`,
                ...(dCover ? { backgroundImage: `url(${dCover})` } : heroFallbackBackground(dColors)),
              }}
            />
            <div className="flex-1 text-center sm:text-left">
              {/* Unlike the full-bleed hero below, a flyer image here sits in a small
                  side-card box and gets cropped to a 4:5 box — its baked-in title/host
                  text is often cut off, so (unlike full-bleed) always show the real
                  text title/host here rather than assuming the flyer already reads
                  fine on its own. */}
              {!page.hero.showTitle ? <h1 className="sr-only">{title}</h1> : <>
                {page.hero.showWelcomeLabel && <div className="text-sm font-extrabold uppercase tracking-[0.24em]" style={{ color: tone.accent }}>{dWording.heroInviteLabel || "You're invited"}</div>}
                <h1 className="mt-3 text-3xl font-extrabold leading-[1.08] sm:text-5xl" style={{ color: tone.text }}>{title}</h1>
              </>}
              {page.hero.showHost && host && (hostWebsite
                ? <a href={hostWebsite} target="_blank" rel="noopener noreferrer" className="mt-4 inline-block text-lg font-semibold underline decoration-2 underline-offset-4 hover:opacity-80" style={{ color: tone.text }}>{host}</a>
                : <p className="mt-4 text-lg font-semibold" style={{ color: tone.text }}>{host}</p>)}
              {(heroWhen || heroVenue || heroAddress) && <div className="mt-4 space-y-1 text-base font-semibold" style={{ color: tone.muted }}>
                {heroWhen && <div>{heroWhen}</div>}
                {heroVenue && <div>{heroVenue}</div>}
                {heroAddress && <div>{heroAddress}</div>}
              </div>}
              <div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row sm:justify-start">
                <PrimaryButton
                  type="button"
                  className="gh-cta"
                  style={dColors.accent ? { background: dColors.accent } : undefined}
                  onClick={() => document.getElementById(primaryTarget)?.scrollIntoView({ behavior: 'smooth' })}
                >
                  {primaryLabel}
                </PrimaryButton>
                <SecondaryButton
                  type="button"
                  style={{ background: tone.chip, borderColor: tone.border, color: tone.text }}
                  onClick={() => document.getElementById('details')?.scrollIntoView({ behavior: 'smooth' })}
                >
                  View Event Details
                </SecondaryButton>
              </div>
            </div>
          </div>
        </section>
      ) : (
        <section
          className="gh-hero relative flex min-h-[70vh] items-center overflow-hidden px-5 py-14 sm:px-6 sm:py-20 lg:min-h-[80vh] lg:py-24"
          style={dCover ? undefined : heroFallbackBackground(dColors)}
        >
          {dCover && (
            // Most cover photos are tall/portrait flyers, not landscape. Two
            // earlier attempts didn't work: `cover` at the previous shorter
            // hero height cropped subjects out entirely; `contain` avoided
            // cropping but left the photo squeezed into a narrow letterboxed
            // strip with dead blurred space on both sides — it never felt like
            // a real banner. A real banner has to crop *something* off a
            // portrait photo to fill a wide frame; the fix is to crop less by
            // giving the hero real height (min-h-70/80vh above), bias the
            // default crop toward the top third (where a flyer's subject/
            // header usually sits), and let the organizer fine-tune the crop
            // via page.hero.focusX/focusY (Event Page tab, Design Studio).
            <div className="absolute inset-0" style={{ backgroundImage: `url(${dCover})`, backgroundSize: page.hero.imageFit === 'contain' ? 'contain' : 'cover', backgroundRepeat: 'no-repeat', backgroundColor: dColors.background, backgroundPosition: `${page.hero.focusX ?? 50}% ${page.hero.focusY ?? 20}%` }} />
          )}
          <div className="gh-hero-scrim absolute inset-0" />
          <div className="relative mx-auto max-w-[820px] text-center">
            {/* A solid backing panel, not just the directional scrim above —
                cover photos are sometimes designed flyers with their own
                baked-in text/graphics (not a plain photograph), and text
                floating directly on top of that clashes and becomes unreadable.
                The panel guarantees legibility regardless of what's in the photo. */}
            <div className="gh-hero-textpanel inline-block rounded-3xl px-6 py-8 sm:px-12 sm:py-10" style={(() => {
              const overlayPct = Math.max(0, Math.min(90, page.hero.overlayOpacity ?? 55))
              // backdrop-filter blurs whatever's behind the panel regardless of
              // the panel's own background alpha — at 0% darkness the rgba
              // background vanishes but a fixed blur would still visibly frost
              // the photo, so 0% never actually looked transparent. Scale the
              // blur down with the opacity so 0% is genuinely a no-op overlay.
              return { background: `rgba(10,10,15,${overlayPct / 100})`, backdropFilter: `blur(${(overlayPct / 90) * 6}px)` }
            })()}>
              {flyerLedHero || !page.hero.showTitle ? <h1 className="sr-only">{title}</h1> : <>
                {page.hero.showWelcomeLabel && <div className="text-sm font-extrabold uppercase tracking-[0.24em] text-white/85">{dWording.heroInviteLabel || "You're invited"}</div>}
                <h1 className="mt-3 text-4xl font-extrabold leading-[1.05] text-white sm:text-6xl">{title}</h1>
              </>}
              {!flyerLedHero && page.hero.showHost && host && (hostWebsite
                ? <a href={hostWebsite} target="_blank" rel="noopener noreferrer" className="mt-4 inline-block text-lg font-semibold text-white underline decoration-2 underline-offset-4 hover:opacity-80">{host}</a>
                : <p className="mt-4 text-lg font-semibold text-white">{host}</p>)}
              {(heroWhen || heroVenue || heroAddress) && <div className="mt-4 space-y-1 text-base font-semibold text-white/85">
                {heroWhen && <div>{heroWhen}</div>}
                {heroVenue && <div>{heroVenue}</div>}
                {heroAddress && <div>{heroAddress}</div>}
              </div>}
              <div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row">
                <PrimaryButton
                  type="button"
                  className="gh-cta"
                  style={dColors.accent ? { background: dColors.accent } : undefined}
                  onClick={() => document.getElementById(primaryTarget)?.scrollIntoView({ behavior: 'smooth' })}
                >
                  {primaryLabel}
                </PrimaryButton>
                <SecondaryButton
                  type="button"
                  style={{ background: 'rgba(255,255,255,.14)', borderColor: 'rgba(255,255,255,.3)', color: '#fff' }}
                  onClick={() => document.getElementById('details')?.scrollIntoView({ behavior: 'smooth' })}
                >
                  View Event Details
                </SecondaryButton>
              </div>
            </div>
          </div>
        </section>
      )}

      <main className="mx-auto max-w-[1180px] px-5 pb-16 sm:px-6">
        <section className="py-8">
          <p className="mx-auto max-w-2xl whitespace-pre-line text-center text-lg leading-8" style={{ color: tone.muted }}>
            {dWording.rsvpNote || event.invite_message || 'Join us for a beautiful evening of celebration, food, memories, and good company.'}
          </p>
        </section>

        {hasGuestHub && (
          <section id="guest-hub" className="scroll-mt-6 py-6">
            <GuestHub event={event} accessToken={guestHubToken || (isStudioPreview ? 'preview' : '')} designTheme={designTheme} previewMock={isStudioPreview} confirmed />
          </section>
        )}

        <section id="details" className="grid gap-6 py-8 md:grid-cols-[minmax(0,1.55fr)_minmax(300px,0.75fr)]">
          <div className="gh-panel rounded-3xl border p-6 shadow-xl backdrop-blur sm:p-7" style={{ background: tone.panelStrong, borderColor: tone.border, boxShadow: `0 22px 48px ${tone.shadow}`, color: tone.text }}>
            <div className="mb-6 flex items-center justify-between gap-4">
              <h2 className="text-3xl font-extrabold">Event details</h2>
              {event.invite_countdown_enabled !== false && daysLeft !== null && daysLeft > 0 && (
                <span className="rounded-full px-3 py-1 text-xs font-extrabold" style={{ background: tone.chip, color: tone.accent }}>
                  {daysLeft === 1 ? 'Tomorrow!' : `${daysLeft} days to go`}
                </span>
              )}
            </div>
            {event.invite_capacity_bar_enabled !== false && capacityLabel && (
              <div className="mb-5">
                <div className="mb-1 flex justify-between text-xs font-bold" style={{ color: tone.muted }}>
                  <span>{capacityLabel}</span>
                  <span>{capacityPct}%</span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full" style={{ background: tone.chip }}>
                  <div className="h-full rounded-full transition-all" style={{ width: `${capacityPct}%`, background: capacityPct >= 90 ? '#ef4444' : tone.accent || '#0d9488' }} />
                </div>
              </div>
            )}
            <div className="grid gap-4 sm:grid-cols-2">
              <DetailRow icon="📅" label="Date" value={dateLabel} tone={tone} />
              <DetailRow icon="🕐" label="Time" value={timeLabel} tone={tone} />
              {page.details.showVenue && <DetailRow icon="📍" label="Venue" value={venue || 'Venue details coming soon'} tone={tone} href={event.venue_address ? mapUrl(event.venue_address) : ''} />}
              {page.details.showHotel && (event.hotel_name || event.hotel_address) && <DetailRow icon="🏨" label="Hotel information" value={[event.hotel_name, event.hotel_address].filter(Boolean).join(' · ')} tone={tone} href={event.hotel_address ? mapUrl(event.hotel_address) : ''} />}
              {page.details.showHost && <DetailRow icon="👤" label="Host" value={host} tone={tone} href={hostWebsite} />}
              {event.rsvp_enabled && <DetailRow icon="⏳" label="RSVP deadline" value={deadline} tone={tone} />}
              <DetailRow icon="🎟️" label="Admission" value="QR pass at entry" tone={tone} />
              {page.details.showAdmission && <DetailRow icon="✓" label="Admission note" value={admissionNote} tone={tone} />}
            </div>
            {(externalUrl(dWording.hotelBookingUrl) || (event.registry_enabled && event.registry_token)) && (
              <div className="mt-5 flex flex-wrap gap-3">
                {externalUrl(dWording.hotelBookingUrl) && (
                  <a
                    href={externalUrl(dWording.hotelBookingUrl)}
                    target="_blank" rel="noopener noreferrer"
                    className="inline-flex min-h-11 items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-extrabold transition hover:opacity-90"
                    style={{ background: tone.accent, color: '#0a0a0a' }}
                  >
                    🏨 {dWording.hotelBookingLabel || 'Reserve Your Hotel Room'}
                  </a>
                )}
                {event.registry_enabled && event.registry_token && (
                  <a
                    href={`/registry/${event.registry_token}`}
                    className="inline-flex min-h-11 items-center gap-2 rounded-xl border px-5 py-2.5 text-sm font-extrabold transition hover:opacity-90"
                    style={{ background: tone.chip, borderColor: tone.border, color: tone.text }}
                  >
                    🎁 View gift list
                  </a>
                )}
              </div>
            )}
          </div>

          {page.about.show && <div className="gh-panel rounded-3xl border p-6 shadow-xl backdrop-blur sm:p-7" style={{ background: tone.panelStrong, borderColor: tone.border, boxShadow: `0 22px 48px ${tone.shadow}`, color: tone.text }}>
            <h2 className="text-3xl font-extrabold">About this event</h2>
            <div className="mt-5 space-y-4 text-base leading-8" style={{ color: tone.muted }}>
              {String(about).split(/\r?\n+/).filter(Boolean).map((paragraph, index) => <p key={index} className="whitespace-pre-line">{paragraph}</p>)}
            </div>
            {aboutWebsite && (
              <a href={aboutWebsite} target="_blank" rel="noopener noreferrer" className="mt-5 inline-flex text-sm font-bold underline decoration-2 underline-offset-4 transition hover:opacity-80" style={{ color: tone.accent }}>
                {page.about.ctaLabel || 'Learn more about this event'} ↗
              </a>
            )}
          </div>}
        </section>

        {/* Share & calendar row — shown on the public page when enabled */}
        {(event.invite_share_enabled !== false || event.invite_add_to_calendar_enabled !== false) && (
          <section className="py-4">
            <div className="flex flex-wrap items-center gap-3">
              {event.invite_share_enabled !== false && (
                <>
                  <a
                    href={whatsappShareUrl(`You're invited to ${event.name}!\nView event details: ${shareUrl}`)}
                    target="_blank" rel="noopener noreferrer"
                    className="inline-flex min-h-10 items-center gap-2 rounded-xl px-4 py-2 text-sm font-bold text-white transition hover:opacity-90"
                    style={{ background: '#25D366' }}
                  >
                    Share on WhatsApp
                  </a>
                  <button
                    type="button"
                    onClick={() => { navigator.clipboard?.writeText(shareUrl); }}
                    className="inline-flex min-h-10 items-center gap-2 rounded-xl border px-4 py-2 text-sm font-bold transition hover:opacity-80"
                    style={{ borderColor: tone.border, background: tone.chip, color: tone.text }}
                  >
                    Copy invite link
                  </button>
                </>
              )}
              {event.invite_add_to_calendar_enabled !== false && !event.event_time_tbd && (
                <>
                  <a
                    href={googleCalUrl(event)}
                    target="_blank" rel="noopener noreferrer"
                    className="inline-flex min-h-10 items-center gap-2 rounded-xl border px-4 py-2 text-sm font-bold transition hover:opacity-80"
                    style={{ borderColor: tone.border, background: tone.chip, color: tone.text }}
                  >
                    📅 Add to Google Calendar
                  </a>
                  <button
                    type="button"
                    onClick={() => downloadICS(event)}
                    className="inline-flex min-h-10 items-center gap-2 rounded-xl border px-4 py-2 text-sm font-bold transition hover:opacity-80"
                    style={{ borderColor: tone.border, background: tone.chip, color: tone.text }}
                  >
                    📥 Save .ics
                  </button>
                </>
              )}
            </div>
          </section>
        )}

        {/* Ticket/registration listings are for people who haven't confirmed
            yet -- a guest who already has hub access (RSVP'd, on the
            imported list, or returning with a saved confirmation) doesn't
            need a prompt to go register externally on their own page. The
            public /tickets marketplace and the direct ticket link are
            untouched -- this only affects this personal confirmation view. */}
        {!hasGuestHub && !isStudioPreview && <PublicTicketCheckout eventId={event.id} tone={tone} onAvailabilityChange={setPaidTicketsAvailable} />}

        {rsvpPanel && (isStudioPreview || paidTicketsAvailable === false || tokenMode) && (
          <section id="rsvp" className="scroll-mt-6 py-9">
            <div className="mx-auto w-full max-w-[680px] rounded-[1.65rem] border border-white/15 bg-white p-5 text-slate-950 shadow-2xl shadow-black/30 sm:p-8">
              {rsvpPanel}
            </div>
          </section>
        )}

        {!hasGuestHub && <GuestHub event={event} accessToken={guestHubToken} designTheme={designTheme} confirmed={false} />}
      </main>

      {!event.is_paid && (
        <footer className="pb-6 text-center text-xs font-semibold" style={{ color: tone.label }}>
          Powered by <a href="https://festio.events" className="underline underline-offset-2 hover:opacity-80"><FestioLogo size={24} /></a>
        </footer>
      )}
    </div>
  )
}
