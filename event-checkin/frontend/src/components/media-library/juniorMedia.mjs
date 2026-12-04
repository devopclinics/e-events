const base = '/juniors/guide/'
const guide = (title, description, file, formats) => formats.map(type => ({
  title, description, href: base + file + '.' + type.toLowerCase(),
  filename: file.split('/').pop() + '.' + type.toLowerCase(), type, collection: 'juniors',
}))
export const JUNIOR_MEDIA_ASSETS = [
  {
    id: 'ncnmo-practice-staff-welcome',
    title: 'NCNMO Practice — Staff welcome & live guide',
    description: 'The live welcome page for teachers and volunteers: sign in, find your event workspace and follow the Junior Platform guide. Share this link with the NCNMO Practice team.',
    href: 'https://festio.events/juniors/welcome?event=9f0326d7-bcac-4cb1-a273-4115abc4983d',
    type: 'WEB', collection: 'juniors', live: true,
  },
  ...guide('Festio Juniors — A–Z illustrated staff guide',
    'Start here: 12 pages of colourful flows and numbered steps covering event setup, staff access, children, screening, daily care, parent messages, verified pickup and closeout. Public links; no login required.',
    'festio-juniors-a-to-z', ['HTML', 'PDF']),
  ...guide('Festio Juniors — One-page desk reference',
    'A printable event-day flow from preparation and arrival through support desks, movements, parent attention, verified pickup and handover. Public links; no login required.',
    'festio-juniors-desk-flow', ['HTML', 'PDF']),
  ...guide('Festio Juniors — Parent attention quick guide',
    'How to request a parent or guardian by SMS, email or approved WhatsApp template. Reasons stay private unless staff explicitly include them. Public PDF; no login required.',
    'parent-attention/parent-attention-quick-guide', ['PDF']),
  ...guide('Festio Juniors — Client overview infographic',
    'The shareable Junior Platform overview infographic, available as an image or printable PDF. Public links; no login required.',
    'client/festio-juniors-client-overview', ['PNG', 'PDF']),
]
