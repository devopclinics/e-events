// Build a current/upcoming window from canonical, dated programme items.
export function programAgenda(sessions = [], assignedSessionId = '', now = Date.now()) {
  const normalized = sessions.map(session => ({
    ...session,
    start: Date.parse(session.starts_at || ''),
    end: Date.parse(session.ends_at || ''),
  })).filter(session => Number.isFinite(session.start))
    .sort((a, b) => a.start - b.start)
  if (!normalized.length) return []
  let startIndex = assignedSessionId ? normalized.findIndex(session => session.source_step_id === assignedSessionId) : -1
  if (startIndex < 0) startIndex = normalized.findIndex(session => session.start <= now && now < session.end)
  if (startIndex < 0) startIndex = normalized.findIndex(session => session.start > now)
  if (startIndex < 0) return []
  return normalized.slice(startIndex, startIndex + 3).map(session => {
    const options = { hour: 'numeric', minute: '2-digit', timeZone: session.timezone || 'UTC' }
    let time
    try { time = new Date(session.start).toLocaleTimeString([], options) }
    catch { time = new Date(session.start).toLocaleTimeString([], { ...options, timeZone: 'UTC' }) }
    return {
      time, title: session.title, description: session.description,
      speaker: session.speaker, room: session.room, category: session.category,
      starts_at: session.starts_at, ends_at: session.ends_at,
      live: session.start <= now && now < session.end,
      upcoming: session.start > now,
    }
  })
}
