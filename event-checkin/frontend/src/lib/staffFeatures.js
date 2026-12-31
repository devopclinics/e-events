export const STAFF_FEATURES = [
  ['overview','Dashboard & results'], ['guests','Guest list'], ['export','Export guest data'],
  ['scanner','QR check-in'], ['seating','Tables & seating'], ['menu','Menu & meals'],
  ['planner','Planner'], ['conference','Conference & sessions'], ['live','Festio Live'],
  ['access','Venue access'], ['logistics','Deliveries'], ['registry','Registry'],
  ['speakers','Speakers'], ['partners','Partners'], ['reminders','Reminders'],
  ['festiome','FestioMe'], ['guestservices','Guest Services'], ['team','Team'],
  ['tasks','Tasks'], ['experience','Experience'], ['messages','Messaging'],
  ['settings','Event settings'], ['design','Design Studio'], ['website','Event website'],
  ['donations','Donations'], ['ticketing','Tickets & registration'],
]
export function staffRouteFeature(path, search='') {
  path = path.replace(/\/+$/, '') || '/'
  if (['/event-results-redesign','/results','/dashboard'].includes(path)) return 'overview'
  if (path === '/my-tasks') return 'tasks'
  // Junior Programme has its own explicit event-scoped staff grants.
  if (['/junior-platform','/juniors'].includes(path.replace(/\/+$/, ''))) return null
  if (/^\/(events(?:-redesign)?|help(?:-redesign)?|support-chat|training)$/.test(path)) return null
  if (path === '/guest-export') return 'export'
  if (path === '/guest-name-tags') return 'guests'
  const tab = new URLSearchParams(search).get('tab')
  if (/addons/.test(path)) return tab || 'settings'
  if (/communications/.test(path)) return tab === 'settings' ? 'settings' : 'messages'
  if (/guests/.test(path)) return tab === 'invite' ? 'messages' : 'guests'
  if (/team/.test(path)) return ['tasks','mytasks'].includes(tab) ? 'tasks' : 'team'
  const routes = [['seating','seating'],['menu','menu'],['logistics','logistics'],['registry','registry'],['speakers','speakers'],['partners','partners'],['reminders','reminders'],['scanner','scanner'], ['checkin','access'], ['floor','seating'], ['kitchen','menu'], ['planner','planner'], ['conference','conference'], ['live','live'], ['festiome','festiome'], ['guest-services','guestservices'], ['experience','experience'], ['website','website'], ['design-studio','design'], ['ticket','ticketing'], ['donation','donations'], ['setup','settings'], ['admin','overview'], ['billing','settings']]
  return routes.find(([part]) => path.includes(part))?.[1] || 'settings'
}
export function canSeeStaffFeature(event, feature) {
  if (feature == null) return true
  const policy=event?.my_feature_permissions
  return policy == null || ['view','manage'].includes(policy[feature])
}

// Event grants do not confer organization or platform administration.
const EVENT_NAV_IDS = new Set(['setup','guide','design','guesthub','website','live','planner','ticketing','guestservices','mytasks','festiome','checkin','orders'])
export function canSeeStaffNavigation(link, context) {
  const [path, search = ''] = (link.to || '').split('?')
  const feature = staffRouteFeature(path, search)
  if (!canSeeStaffFeature(context.event, feature)) return false
  const delegated = context.event?.my_feature_permissions != null && EVENT_NAV_IDS.has(link.id) && (link.id !== 'guide' || context.event?.my_access_role === 'event_manager')
  const user = delegated ? {...context.user, role: 'admin'} : context.user
  return !link.gate || !!link.gate({...context, user})
}
