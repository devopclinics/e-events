const layouts = new Set(['classic', 'companion', 'journey', 'complete', 'app'])

export function invitationPreviewUrl(eventId, surface, layout, version = 0) {
  if (!eventId) return ''
  const screen = surface === 'hub' ? 'hub' : 'rsvp'
  const query = new URLSearchParams({ 'studio-preview': '1', 'studio-surface': screen, 'invite-refresh': String(version) })
  if (screen === 'hub' && layouts.has(layout)) query.set('studio-hub-layout', layout)
  return `/invite/${encodeURIComponent(eventId)}?${query}${screen === 'hub' ? '#guest-hub' : ''}`
}

export function previewGuestHubLayout(search, preview) {
  if (!preview) return null
  const query = new URLSearchParams(search)
  const value = query.get('studio-hub-layout')
  return query.get('studio-surface') === 'hub' && layouts.has(value) ? value : null
}
