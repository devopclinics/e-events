"""Firebase-authorized password reset, delivered by Festio's audited mail transport."""
import asyncio,logging
from html import escape
from urllib.parse import urlsplit,parse_qs
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import make_msgid
from .. import auth
from ..config import settings
from services.email_service import _send,_set_delivery_context,_plain_text_from_html
logger=logging.getLogger(__name__)
async def deliver(name,email,link):
 parsed=urlsplit(link)
 if parsed.scheme!='https' or parsed.username or parsed.password or parse_qs(parsed.query).get('mode')!=['resetPassword']:raise ValueError('Invalid Firebase password reset link')
 html='<html><body style="background:#faf6ee;font-family:Arial;color:#211a13"><div style="max-width:560px;margin:24px auto;background:#fffdf9;padding:32px;border-radius:16px"><h2 style="color:#173f34">Festio</h2><h1 style="font-size:26px">Reset your password</h1><p>Hello '+escape((name or '').split(' ')[0] or 'there')+',</p><p>We received a request to reset your Festio password. Use the button below to choose a new password.</p><p style="margin:28px 0"><a style="background:#173f34;color:white;padding:14px 24px;border-radius:8px;text-decoration:none" href="'+escape(link,quote=True)+'">Reset my password</a></p><p>If you didn’t request this, ignore this email. Your password stays unchanged.</p><p>Need help? events@festio.events</p></div></body></html>'
 msg=MIMEMultipart('alternative');msg['From']=settings.email_from;msg['To']=email;msg['Subject']='Reset your Festio password';msg['Message-Id']=make_msgid();_set_delivery_context(msg,message_kind='account_password_reset')
 msg.attach(MIMEText(_plain_text_from_html(html)+'\n\nReset my password: '+link,'plain','utf-8'));msg.attach(MIMEText(html,'html','utf-8'))
 return await _send(msg)
async def request(email):
 try:
  auth._ensure_firebase();user=await asyncio.to_thread(auth.firebase_auth.get_user_by_email,email)
  if user.disabled:return
  link=await asyncio.to_thread(auth.firebase_auth.generate_password_reset_link,user.email)
  if not await deliver(user.display_name,user.email,link):logger.error('Password reset email delivery was not accepted; inspect account_password_reset delivery records')
 except auth.firebase_auth.UserNotFoundError:return
 except Exception:
  # Never log action links, account lookup responses, or reset credentials.
  logger.error('Password reset request could not be completed; inspect account mail configuration')
