const VERSION = 1
export const DRAFT_TTL = 7 * 24 * 60 * 60 * 1000
const key = eventId => `festio:rsvp-draft:v${VERSION}:${eventId}`
const text = value => typeof value === 'string' ? value : ''
export function removeRegistrationDraft(storage, eventId) {
  try { storage.removeItem(key(eventId)); return true } catch { return false }
}
export function readRegistrationDraft(storage, eventId, now = Date.now()) {
  try {
    const value = JSON.parse(storage.getItem(key(eventId)) || 'null')
    if (!value) return null
    if (value.version !== VERSION || value.eventId !== eventId || !Number.isFinite(value.savedAt) || value.savedAt > now || now - value.savedAt >= DRAFT_TTL || !value.form || !value.answers || typeof value.answers !== 'object' || Array.isArray(value.answers)) {
      removeRegistrationDraft(storage,eventId);return null
    }
    return {...value,form:Object.fromEntries(['first_name','last_name','email','phone'].map(k=>[k,text(value.form[k])]))}
  } catch { removeRegistrationDraft(storage,eventId);return null }
}
export function saveRegistrationDraft(storage, eventId, {form,answers,smsConsent}, now = Date.now()) {
  const value = {version:VERSION,eventId,savedAt:now,form:Object.fromEntries(['first_name','last_name','email','phone'].map(k=>[k,text(form[k])])),answers:Object.fromEntries(Object.entries(answers).filter(([,v])=>typeof v==='string')),smsConsent:smsConsent===true}
  storage.setItem(key(eventId),JSON.stringify(value))
  return value
}
export function restoreDraftAnswers(draft, questions) {
  return Object.fromEntries((questions || []).filter(q=>typeof draft.answers[q.id]==='string').map(q=>[q.id,draft.answers[q.id]]))
}
export function registrationBlocker(event, answers) {
  return (event.registration_requirements || []).find(rule=>answers[rule.question_id] && answers[rule.question_id]!==rule.accepted_answer) || null
}
