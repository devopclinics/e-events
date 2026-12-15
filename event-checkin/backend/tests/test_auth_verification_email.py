from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlsplit,parse_qs
import pytest
from app import auth,ratelimit
from app.services import auth_verification_email as mail

@pytest.fixture
def verification(monkeypatch):
    user=SimpleNamespace(uid='fixture-uid',email='staff@example.test',display_name='Kareemot <script>',disabled=False,email_verified=False)
    monkeypatch.setattr(auth,'_ensure_firebase',lambda:None)
    monkeypatch.setattr(auth.firebase_auth,'verify_id_token',lambda token,**kw:{'uid':user.uid,'email':user.email})
    monkeypatch.setattr(auth.firebase_auth,'get_user',lambda uid:user)
    monkeypatch.setattr(auth.firebase_auth,'generate_email_verification_link',lambda email:'https://fixture.firebaseapp.com/__/auth/action?mode=verifyEmail&oobCode=fixture-code&apiKey=fixture-key')
    limiter=AsyncMock(return_value=True);monkeypatch.setattr(ratelimit,'_hit',limiter)
    deliver=AsyncMock(return_value=True);monkeypatch.setattr(mail,'deliver',deliver)
    monkeypatch.setattr(mail.settings,'public_base_url','https://festio.events')
    return user,deliver,limiter

@pytest.mark.asyncio
async def test_own_identity_verification_has_branded_fragment_link_no_credential_response(ctx,verification):
    user,deliver,_=verification
    response=await ctx.client.post('/api/auth/verification-email',headers={'Authorization':'Bearer fixture'},json={'return_to':'/juniors/?event=cefc5699-da7e-4610-9598-74a9423f0ea0&tab=programme'})
    assert response.status_code==200,response.text
    assert response.json()=={'sent':True,'already_verified':False}
    name,email,link,juniors=deliver.call_args.args
    assert email==user.email and juniors
    parsed=urlsplit(link);assert parsed.netloc=='festio.events' and parsed.path=='/verify-email' and not parsed.query
    params=parse_qs(parsed.fragment);assert params['code']==['fixture-code'] and 'tab=welcome' in params['next'][0]
    assert 'fixture-code' not in response.text

@pytest.mark.asyncio
async def test_no_recipient_override_and_authentication_required(ctx,verification):
    _,send,_=verification
    assert (await ctx.client.post('/api/auth/verification-email',json={})).status_code==401
    response=await ctx.client.post('/api/auth/verification-email',headers={'Authorization':'Bearer fixture'},json={'email':'other@example.test'})
    assert response.status_code==422;send.assert_not_awaited()

@pytest.mark.asyncio
@pytest.mark.parametrize('state',['disabled','mismatched_email','verified','limited','send_failed'])
async def test_verification_boundaries(ctx,verification,monkeypatch,state):
    user,send,limiter=verification
    if state=='disabled':user.disabled=True
    if state=='mismatched_email':monkeypatch.setattr(auth.firebase_auth,'verify_id_token',lambda *a,**kw:{'uid':user.uid,'email':'old@example.test'})
    if state=='verified':user.email_verified=True
    if state=='limited':limiter.return_value=False
    if state=='send_failed':send.return_value=False
    response=await ctx.client.post('/api/auth/verification-email',headers={'Authorization':'Bearer fixture'},json={})
    assert response.status_code=={'disabled':401,'mismatched_email':401,'verified':200,'limited':429,'send_failed':503}[state]
    if state!='send_failed':send.assert_not_awaited()
    if state=='verified':assert response.json()['already_verified'] is True

@pytest.mark.parametrize('target',['https://evil.test/','//evil.test/','/\\evil.test','/juniors/evil','/admin-redesign?next=https://evil.test'])
def test_return_paths_cannot_redirect_to_another_origin(target):
    result=mail.safe_return(target);assert result.startswith('/') and not result.startswith('//') and 'evil' not in result

@pytest.mark.asyncio
async def test_real_renderer_and_sender_use_brand_and_preserve_verification_link(monkeypatch):
    send=AsyncMock(return_value=True);monkeypatch.setattr(mail,'_send',send);monkeypatch.setattr(mail.settings,'email_from','Festio <events@festio.events>')
    link='https://festio.events/verify-email#code=fixture-code'
    assert await mail.deliver('<img src=x>','staff@example.test',link,True)
    msg=send.call_args.args[0];assert 'Festio Juniors' in msg['From'] and msg['To']=='staff@example.test'
    assert msg['Subject']=='Verify your email for Festio Juniors'
    html=msg.get_payload()[1].get_payload(decode=True).decode();plain=msg.get_payload()[0].get_payload(decode=True).decode()
    assert 'The Festio Juniors team' in html and 'Verify my email' in html and 'href="'+link+'"' in html
    assert '<img src=x>' not in html and link in plain and 'project-' not in html and 'firebaseapp.com' not in html
