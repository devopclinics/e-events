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
    assert 'PRACTICE' in html and 'id="programme"' not in html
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
    assert "script-src 'unsafe-inline'" not in security_policy() and "connect-src 'self'" in security_policy()

def test_other_site_templates_are_unchanged():
    c=content();c['readiness_compass']=False
    assert 'compass" viewBox' not in render_site(c,'modern-professional')

def test_official_flyer_identity_retains_experience_and_shows_confirmed_facts():
    c=content();c.update(readiness_flyer_update=True,event_name='Before You Say Yes, I Do · The Readiness Lab',start_date='2027-01-02T15:00:00Z',end_date='2027-01-02T23:30:00Z',venue='IslamInSpanish Islamic Center',venue_address='12703 Brant Rock Dr, Houston, TX 77082',venue_url='https://maps.google.com/?q=12703+Brant+Rock',speakers=[{'name':'Shaykh Yaser Birjas','title':'Speaker','photo_url':'https://festio.events/site-assets/yaser.png'},{'name':'Ustadha Safiya Ravat','title':'Speaker'},{'name':'Dr. Fatimah Abdulwahab','title':'Facilitator'},{'name':'Engr. Quadri Kazeem','title':'Facilitator'}])
    html=render_site(c,'modern-professional')
    for text in ['Before You Say','Yes, I Do.','9:00 AM–5:30 PM CST','12703 Brant Rock Dr','Marriage in Islam: Purpose, Expectations, and Reality','Understanding Personal Readiness','Becoming The Person You Hope to Marry','Shaykh Yaser Birjas','Ustadha Safiya Ravat','Dr. Fatimah Abdulwahab','Engr. Quadri Kazeem','Committee of Friends','Strength In Sisterhood','Your Readiness','proposed groupings','130 confirmed places']:
        assert text in html,text
    for text in ['Registration opens soon','first come, first served','10:00 AM–4:30 PM','@@','Venue shared after confirmation','Facilitator details will be announced']:
        assert text not in html,text
    preview=render_site(c,'modern-professional',preview=True)
    assert 'href="https://festio.events/rsvp/launch"' not in preview
    assert 'Registration opens soon' not in preview
    c['speakers'][0]['name']='<script>bad()</script>'
    assert '<script>bad()</script>' not in render_site(c,'modern-professional')

def test_availability_fetch_uses_only_first_party_public_token_and_is_disabled_in_preview():
    token='b30f3bf2-593c-4ea0-8d7f-39cdff5042d8'
    c=content();c.update(readiness_flyer_update=True,primary_action={'label':'Find invitation','url':f'https://festio.events/rsvp/{token}#/rsvp/register'})
    html=render_site(c,'modern-professional')
    assert f'data-registration-availability="/api/invite/link/{token}/availability"' in html
    assert 'Limited to 130 confirmed places' in html
    assert 'data-registration-availability=""' in render_site(c,'modern-professional',preview=True)
    c['primary_action']['url']=f'https://untrusted.example/rsvp/{token}'
    assert 'data-registration-availability=""' in render_site(c,'modern-professional')

def test_request_invitation_is_visible_without_a_successful_background_check():
    import re
    c=content();c.update(readiness_flyer_update=True,primary_action={'label':'Find invitation','url':'https://festio.events/rsvp/b30f3bf2-593c-4ea0-8d7f-39cdff5042d8'})
    html=render_site(c,'modern-professional')
    links=re.findall(r'<a[^>]+data-invitation-request=[^>]+>',html)
    assert len(links)==2 and all(' hidden' not in link for link in links)
    assert 'Not on the invitation list?' in html
    assert 'if(data?.configuration)' in JS


def test_request_invitation_banner_sits_immediately_above_footer():
    c=content();c.update(readiness_flyer_update=True,primary_action={'label':'Find invitation','url':'https://festio.events/rsvp/b30f3bf2-593c-4ea0-8d7f-39cdff5042d8'})
    html=render_site(c,'modern-professional')
    banner=html.index('<section class="request-invitation-banner"')
    footer=html.index('<footer',banner)
    assert banner>html.index('</main>')
    assert html[html.index('</section>',banner)+len('</section>'):footer].strip()==''


def test_waiting_list_ctas_follow_confirmed_capacity_and_restore_when_a_place_opens():
    assert "data.waitlist_enabled===true&&data.registration_open" in JS
    assert "link.textContent=waiting?'Join the waiting list':label" in JS
    assert 'a place is not guaranteed' in JS

def test_closed_registration_hides_counts_and_preserves_recovery():
    token='b30f3bf2-593c-4ea0-8d7f-39cdff5042d8'
    c=content();c.update(readiness_flyer_update=True,registration_closed=True,hide_registration_counts=True,primary_action={'label':'Find invitation','url':f'https://festio.events/rsvp/{token}'})
    html=render_site(c,'modern-professional')
    assert 'Registration closed' in html
    assert 'Limited to 130' not in html
    assert 'data-registration-availability=' not in html
    assert 'data-invitation-request=' not in html
    assert '>Request an invitation</a>' not in html
    assert '>Find your invitation</a>' not in html
    assert 'Confirmed guest passes remain valid.' in html
    assert 'Already registered? Open GuestHub' in html
    assert f'href="/api/invitation-requests/public/{token}/form"' in html

def test_count_hiding_does_not_close_an_open_event():
    c=content();c.update(readiness_flyer_update=True,hide_registration_counts=True)
    html=render_site(c,'modern-professional')
    assert 'Limited to 130' not in html and 'data-registration-availability=' not in html
    assert '>Find your invitation</a>' in html

def test_closed_registration_can_offer_waitlist_requests_without_counts():
    token='9e42acb4-2055-40f3-86cf-cbd6ec09c952'
    c=content();c.update(readiness_flyer_update=True,registration_closed=True,waiting_list_open=True,hide_registration_counts=True,primary_action={'label':'Find invitation','url':f'https://festio.events/rsvp/{token}'})
    html=render_site(c,'modern-professional')
    assert '>Join the waiting list</a>' in html
    assert 'data-waiting-list-only="true"' in html
    assert 'data-registration-availability=' not in html and 'Limited to 130' not in html
    assert 'Registration remains closed. Join the waiting list' in html
    assert 'Confirmed guest passes remain valid.' in html
    assert f'href="/api/invitation-requests/public/{token}/form"' in html

def test_waiting_list_preview_cannot_open_the_live_request_form():
    token='9e42acb4-2055-40f3-86cf-cbd6ec09c952'
    c=content();c.update(readiness_flyer_update=True,registration_closed=True,waiting_list_open=True,hide_registration_counts=True,primary_action={'label':'Find invitation','url':f'https://festio.events/rsvp/{token}'})
    html=render_site(c,'modern-professional',preview=True)
    assert 'Draft preview · registration is disabled' in html
    assert f'href="/api/invitation-requests/public/{token}/form"' not in html
    assert 'Registration unavailable in preview' in html
