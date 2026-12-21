"""Opt-in learning-series website, using only public event facts and safe links."""
import base64
import hashlib
from datetime import datetime
from html import escape, unescape
from pathlib import Path
import re
import uuid
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from .community import safe_url

ROOT = Path(__file__).parent
JS = (ROOT / 'readiness.js').read_text()
CSS = (ROOT / 'readiness.css').read_text()
for font in (ROOT / 'readiness_assets').glob('*.ttf'):
    CSS = CSS.replace('assets/' + font.name, 'data:font/ttf;base64,' + base64.b64encode(font.read_bytes()).decode())
SCRIPT_HASH = base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()

def security_policy():
    return ("default-src 'none'; img-src https: data:; style-src 'unsafe-inline'; font-src data:; "
            f"script-src 'sha256-{SCRIPT_HASH}'; connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'")

def render(content, *, preview=False):
    flyer = bool(content.get('readiness_flyer_update'))
    html = (ROOT / ('readiness_flyer.html' if flyer else 'readiness.html')).read_text()
    city = content.get('readiness_city') or 'Houston'
    start = datetime.fromisoformat(content['start_date'].replace('Z', '+00:00'))
    if start.tzinfo is None:
        from datetime import timezone
        start = start.replace(tzinfo=timezone.utc)
    zone = ZoneInfo(content.get('timezone') or 'America/Chicago')
    start = start.astimezone(zone)
    end = datetime.fromisoformat((content.get('end_date') or content['start_date']).replace('Z', '+00:00'))
    if end.tzinfo is None:
        from datetime import timezone
        end = end.replace(tzinfo=timezone.utc)
    end = end.astimezone(zone)
    date_long = start.strftime('%A, %B ') + str(start.day) + start.strftime(', %Y')
    date_short = start.strftime('%a, %b ').upper() + str(start.day) + start.strftime(' · %Y')
    time = start.strftime('%I:%M %p').lstrip('0') + '–' + end.strftime('%I:%M %p %Z').lstrip('0')
    register = unescape(safe_url((content.get('primary_action') or {}).get('url')))
    request_link = ''
    closed = content.get('registration_closed') is True
    waiting_open = content.get('waiting_list_open') is True
    closed_url = register
    register_parts = urlsplit(register)
    if register_parts.hostname in ('festio.events','www.festio.events') and re.fullmatch(r'/rsvp/[0-9a-fA-F-]{36}/?',register_parts.path):
        request_token = register_parts.path.strip('/').split('/')[-1]
        request_link = f'<a class="button request-invitation" data-invitation-request="/api/invitation-requests/public/{request_token}" href="/api/invitation-requests/public/{request_token}/form">Request an invitation</a>'
        if closed:
            closed_url = f'/api/invitation-requests/public/{request_token}/form'
            request_link = f'<a class="button request-invitation" href="{closed_url}">Registration closed</a>'
            if waiting_open:request_link=f'<a class="button request-invitation" data-invitation-request="/api/invitation-requests/public/{request_token}" href="{closed_url}">Join the waiting list</a>'

    html = html.replace('@@REQUEST_INVITATION@@', request_link)
    recovery = safe_url(content.get('guesthub_url'))
    venue = content.get('venue') or ''
    pending = not venue or any(t in venue.lower() for t in ('after confirmation', 'to be confirmed', 'to follow', 'tbd', 'tba'))
    availability = ''
    parts = urlsplit(register)
    match = re.fullmatch(r'/rsvp/([0-9a-fA-F-]{36})/?', parts.path)
    if not preview and flyer and match and parts.hostname in ('festio.events', 'www.festio.events'):
        try:
            token = str(uuid.UUID(match.group(1)))
            availability = f'/api/invite/link/{token}/availability'
        except ValueError:
            pass
    values = {
        'TITLE': content.get('event_name') or 'Before the Nikah · The Readiness Lab',
        'SUMMARY': content.get('summary') or 'A free, interactive marriage-readiness launch for Muslim adults 18+ in Houston.',
        'DATE_SHORT': date_short, 'DATE_LONG': date_long, 'TIME': time,
        'WEEKDAY': start.strftime('%A'), 'DATE_FEATURE': start.strftime('%B ') + str(start.day) + start.strftime(', %Y'),
        'CITY': city, 'CITY_UPPER': city.upper(),
        'VENUE_NOTE': 'Venue shared after confirmation' if pending else venue,
        'VENUE_ADDRESS': content.get('venue_address') or '',
        'VENUE_URL': unescape(safe_url(content.get('venue_url'))),
        'VENUE_DESCRIPTION': f'{city}. The venue and final joining details will be shared with confirmed registrants.' if pending else f'{venue}. {content.get("venue_address") or "Arrival details will be shared with confirmed registrants."}',
        'REGISTER': register, 'AVAILABILITY': availability,
        'HOST_LOGO': unescape(safe_url(content.get('logo_url'))),
        'SOCIAL_IMAGE': unescape(safe_url(content.get('hero_image_url'))),
    }
    if flyer:
        sections = []
        for role, heading in (("Speaker", "Meet the speakers."), ("Facilitator", "Your facilitators.")):
            cards = []
            for person in content.get("speakers", []):
                if (person.get("title") or "Speaker").lower() != role.lower():
                    continue
                name = escape(person.get("name") or "")
                photo = safe_url(person.get("photo_url"))
                initials = escape("".join(word[0] for word in (person.get("name") or "").split()[-2:]))
                visual = f'<img src="{photo}" alt="{name}" loading="lazy" width="480" height="480">' if photo else f'<div class="person-monogram" aria-hidden="true">{initials}</div>'
                cards.append(f'<article class="person-card">{visual}<div><span class="tag">{role}</span><h3>{name}</h3></div></article>')
            if cards:
                sections.append(f'<div class="people-group {role.lower()}"><h2>{heading}</h2><div class="people-grid">'+"".join(cards)+'</div></div>')
        html = html.replace('@@PEOPLE@@', '<section class="section people-section" id="speakers"><p class="eyebrow">THE PEOPLE GUIDING THE CONVERSATION</p>'+"".join(sections)+'</section>')
    if closed or content.get('hide_registration_counts') is True:
        html = re.sub(r'<p\b[^>]*data-registration-availability="[^"]*"[^>]*>.*?</p>', '', html, flags=re.S)
    if closed:
        cta='Join the waiting list' if waiting_open else 'Registration closed'
        html = re.sub(r'<a([^>]*?) href="@@REGISTER@@">.*?</a>', lambda m: '<a'+m.group(1)+' href="'+escape(closed_url, quote=True)+'">'+cta+'</a>', html, flags=re.S)
        html = html.replace('<strong>Not on the invitation list?</strong>', '<strong>Registration closed</strong>').replace('Share your name and phone number for the event team to review.', 'New registrations and waiting-list requests are now closed. Confirmed guest passes remain valid.').replace('<li>Invitation-only registration</li>', '<li>Registration closed</li>')
    if closed and waiting_open:
        html=html.replace('<strong>Registration closed</strong>','<strong>Join the waiting list</strong>').replace('New registrations and waiting-list requests are now closed. Confirmed guest passes remain valid.','Registration remains closed. Join the waiting list for organizer review; a place is not guaranteed. Confirmed guest passes remain valid.').replace('<li>Registration closed</li>','<li>Waiting-list requests open</li>').replace('<body class="flyer"','<body data-waiting-list-only="true" class="flyer"').replace('<body>','<body data-waiting-list-only="true">')
    for key, value in values.items():
        html = html.replace('@@' + key + '@@', escape(str(value), quote=True))
    html = html.replace('@@RECOVERY@@', '<a href="' + recovery + '">Already registered? Open GuestHub</a>' if recovery and not preview else '')
    if preview or not register:
        html = re.sub(r'<a([^>]*?) href="' + re.escape(escape(register, quote=True)) + r'">([^<]*Register[^<]*|Find your starting point|Find your invitation[^<]*)</a>', r'<span\1 aria-disabled="true">Registration unavailable in preview</span>', html, flags=re.I)
    if preview:
        if closed:html=re.sub(r'<a([^>]*?) href="'+re.escape(escape(closed_url,quote=True))+r'">.*?</a>',r'<span\1 aria-disabled="true">Registration unavailable in preview</span>',html,flags=re.S)
        html=re.sub(r'(<body\b[^>]*>)',r'\1<div class="concept-bar">Draft preview · registration is disabled</div>',html,count=1)
    # Site-supplied text is escaped before fixed trusted assets are inserted.
    return html.replace('@@CSS@@', CSS).replace('@@JS@@', JS)
