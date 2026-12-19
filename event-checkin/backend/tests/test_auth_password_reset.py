from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from app import auth,ratelimit
from app.services import auth_password_reset as service

@pytest.fixture
def reset(monkeypatch):
 user=SimpleNamespace(uid='test',email='staff@example.com',display_name='<script>Staff',disabled=False)
 monkeypatch.setattr(auth,'_ensure_firebase',lambda:None)
 monkeypatch.setattr(auth.firebase_auth,'get_user_by_email',lambda email:user)
 monkeypatch.setattr(auth.firebase_auth,'generate_password_reset_link',lambda email:'https://fixture.firebaseapp.com/__/auth/action?mode=resetPassword&oobCode=secret-reset-code&apiKey=public-key')
 limiter=AsyncMock(return_value=True);monkeypatch.setattr(ratelimit,'_hit',limiter)
 send=AsyncMock(return_value=True);monkeypatch.setattr(service,'deliver',send)
 return user,send,limiter
@pytest.mark.asyncio
async def test_reset_uses_account_email_without_leaking_credential(ctx,reset):
 user,send,_=reset;r=await ctx.client.post('/api/auth/password-reset',json={'email':'STAFF@example.com'})
 assert r.status_code==200 and r.json()=={'accepted':True}
 assert send.call_args.args[:2]==(user.display_name,user.email)
 assert 'secret-reset-code' not in r.text
@pytest.mark.asyncio
async def test_unknown_and_disabled_accounts_return_same_response_and_send_nothing(ctx,reset,monkeypatch):
 user,send,_=reset;user.disabled=True
 disabled=await ctx.client.post('/api/auth/password-reset',json={'email':user.email});send.assert_not_awaited()
 def missing(email):raise auth.firebase_auth.UserNotFoundError('missing')
 monkeypatch.setattr(auth.firebase_auth,'get_user_by_email',missing)
 unknown=await ctx.client.post('/api/auth/password-reset',json={'email':'unknown@example.com'})
 assert unknown.status_code==disabled.status_code==200 and unknown.json()==disabled.json();send.assert_not_awaited()
@pytest.mark.asyncio
async def test_reset_rate_limit_and_input_validation(ctx,reset):
 _,send,limit=reset;limit.return_value=False
 assert (await ctx.client.post('/api/auth/password-reset',json={'email':'staff@example.com'})).status_code==429
 assert (await ctx.client.post('/api/auth/password-reset',json={'email':'bad'})).status_code==422
 assert (await ctx.client.post('/api/auth/password-reset',json={'email':'staff@example.com','recipient':'other@example.com'})).status_code==422
 send.assert_not_awaited()
@pytest.mark.asyncio
async def test_renderer_keeps_standard_firebase_reset_link_and_audited_kind(monkeypatch):
 sender=AsyncMock(return_value=True);monkeypatch.setattr(service,'_send',sender)
 link='https://fixture.firebaseapp.com/__/auth/action?mode=resetPassword&oobCode=secret'
 assert await service.deliver('<script>','staff@example.com',link)
 msg=sender.call_args.args[0];assert msg['Subject']=='Reset your Festio password'
 html=msg.get_payload()[1].get_payload(decode=True).decode();assert '<script>' not in html and 'Reset my password' in html
 assert 'secret' in msg.get_payload()[0].get_payload(decode=True).decode()
 with pytest.raises(ValueError):await service.deliver('Staff','staff@example.com','http://bad.test?mode=verifyEmail')
