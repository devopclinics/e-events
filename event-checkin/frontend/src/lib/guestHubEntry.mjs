// An explicit registration link must not be replaced by a browser's saved pass.
export function shouldEnterGuestHub({ hasToken, personalLink, hash = '', confirmedThisVisit = false }) {
  if (!hasToken) return false
  const registrationRequested = /^#\/rsvp\/register(?:[/?]|$)/.test(hash)
  return personalLink || confirmedThisVisit || !registrationRequested
}

export function invitationLookupUrl(event) {
  if (!event?.rsvp_enabled || event.invite_mode !== 'closed' || !event.id) return ''
  const route = event.rsvp_token ? `/rsvp/${encodeURIComponent(event.rsvp_token)}` : `/invite/${encodeURIComponent(event.id)}`
  return `${route}#/rsvp/register`
}
