import base64
import hashlib
from app.schemas import SiteContent
from app.render import render_site
from app.readiness import JS, security_policy

def content():
    return SiteContent(event_name='Before the Nikah · The Readiness Lab',headline='Good marriages start before the nikah.',readiness_compass=True,start_date='2027-01-02T16:00:00Z',end_date='2027-01-02T22:30:00Z',timezone='America/Chicago',primary_action={'label':'Register free','url':'https://festio.events/rsvp/launch'},guesthub_url='https://festio.events/rsvp/launch?recover=1').model_dump(mode='json')

def test_live_actions_event_time_and_no_mock_collection():
    html=render_site(content(),'modern-professional')
    assert 'href="https://festio.events/rsvp/launch"' in html
    assert '10:00 AM–4:30 PM CST' in html and 'January 2, 2027' in html
    assert 'Register free for the launch' in html
    for forbidden in ['@@','DESIGN PREVIEW','No registrations collected','Website concept','registration-form','plan.html','<dialog','studio.html']:
        assert forbidden not in html
    assert 'proposed groupings' in html and 'private scores' in html
    assert 'https://festio.events/privacy' in html and 'https://festio.events/terms' in html
    assert 'PRACTICE' in html and 'programme' not in html
    for topic in ['What marriage is actually for','Am I personally ready?','Emotional maturity','Choosing well','Handling expectations','Money and responsibility']:
        assert topic in html

def test_preview_has_no_live_registration_and_escapes_untrusted_content():
    c=content();c['event_name']='<script>alert(1)</script>';c['readiness_city']='Houston <img src=x onerror=alert(1)>'
    html=render_site(c,'modern-professional',preview=True)
    assert '<script>alert(1)</script>' not in html and '<img src=x' not in html
    assert 'href="https://festio.events/rsvp/launch"' not in html and 'aria-disabled="true"' in html
    assert 'Draft preview' in html

def test_missing_registration_stays_closed_and_script_is_hash_approved():
    c=content();c['primary_action']=None
    html=render_site(c,'modern-professional')
    assert 'href=""' not in html
    assert 'sha256-'+base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode() in security_policy()
    assert "script-src 'unsafe-inline'" not in security_policy() and "connect-src 'none'" in security_policy()

def test_other_site_templates_are_unchanged():
    c=content();c['readiness_compass']=False
    assert 'compass" viewBox' not in render_site(c,'modern-professional')
