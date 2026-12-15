"""Branded verification delivery; Firebase remains the verification authority."""
from html import escape
from urllib.parse import urlsplit,parse_qs,urlencode
import re
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr,parseaddr,make_msgid
from ..config import settings
from services.email_service import _send,_set_delivery_context,_plain_text_from_html


def safe_return(value):
    if not value or not value.startswith('/') or value.startswith('//') or '\\' in value:return '/setup-redesign'
    url=urlsplit(value)
    path=url.path.rstrip('/')
    if path in ('/juniors','/junior-platform'):
        params=parse_qs(url.query);eid=params.get('event',[''])[0]
        query={'tab':'welcome'}
        if re.fullmatch(r'[a-fA-F0-9-]{36}',eid):query={'event':eid,**query}
        return '/juniors/?'+urlencode(query)
    return path if path in ('/create-invitation','/setup-redesign','/admin-redesign') else '/setup-redesign'


def verification_link(firebase_link,return_to):
    params=parse_qs(urlsplit(firebase_link).query)
    code=params.get('oobCode',[''])[0]
    if params.get('mode')!=['verifyEmail'] or not code:raise ValueError('Invalid verification action link')
    base=urlsplit(settings.public_base_url or 'https://festio.events')
    if base.scheme!='https' or not base.netloc or base.username or base.password:raise ValueError('Verification public origin is not configured')
    # Fragment keeps the one-time credential out of server access logs/referrers.
    return base.scheme+'://'+base.netloc+'/verify-email#'+urlencode({'code':code,'next':safe_return(return_to)})


def render_verification(name,link,juniors):
    brand='Festio Juniors' if juniors else 'Festio'
    title='Confirm your email. Join your team.' if juniors else 'Confirm your email. Welcome to Festio.'
    first=escape((name or '').strip().split(' ')[0] or 'there')
    greeting='Asalamu alaykum '+first+',' if juniors else 'Hello '+first+','
    text='Please verify your email address to continue setting up your Junior Platform staff account.' if juniors else 'Please verify your email address to continue setting up your Festio account.'
    next_text='After verification, sign in using the same email address to open your assigned Junior Platform workspace.' if juniors else 'After verification, sign in using the same email address to continue in Festio.'
    subject='Verify your email for '+brand
    html=f'''<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body style="margin:0;background:#faf6ee;font-family:Arial,Helvetica,sans-serif;color:#211a13"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:620px;background:#fffdf9;border:1px solid #e9e1d3;border-radius:18px;overflow:hidden"><tr><td style="padding:28px 32px;background:#173f34;color:white"><strong style="font-size:24px">{brand}</strong><p style="font-size:11px;letter-spacing:2px;color:#d4e7d8;margin:6px 0 0">{'YOUR JUNIOR PLATFORM TEAM' if juniors else 'YOUR EVENT, TOGETHER'}</p></td></tr><tr><td style="padding:30px 32px"><p style="font-size:11px;letter-spacing:1px;color:#95522a">ONE STEP BEFORE YOU BEGIN</p><h1 style="font-size:29px;line-height:1.25;color:#173f34;margin:12px 0 24px">{title}</h1><p style="font-size:15px;line-height:1.7">{greeting}</p><p style="font-size:15px;line-height:1.7">Welcome to {brand}. {text}</p><p style="margin:26px 0"><a href="{escape(link,quote=True)}" style="display:inline-block;background:#95522a;color:white;font-size:16px;font-weight:bold;padding:14px 26px;border-radius:10px;text-decoration:none">Verify my email</a></p><table role="presentation" width="100%" style="background:#f6f0e4;border-radius:12px"><tr><td style="padding:16px 18px;font-size:13px;line-height:1.7"><strong>What happens next?</strong><br>{next_text}</td></tr></table><p style="font-size:15px;line-height:1.7;margin-top:26px">Thank you,<br><strong>The {brand} team</strong></p><p style="border-top:1px solid #e9e1d3;padding-top:18px;font-size:12px;color:#6b5f52;line-height:1.7">If you didn’t create a Festio account or request this email, you can ignore this message.</p></td></tr><tr><td style="padding:18px 32px;background:#f6f0e4;font-size:12px;color:#6b5f52;line-height:1.8">Need help? Contact <a href="mailto:events@festio.events" style="color:#173f34">events@festio.events</a><br>Festio · festio.events</td></tr></table></td></tr></table></body></html>'''
    return brand,subject,html


async def deliver(name,email,link,juniors):
    brand,subject,html=render_verification(name,link,juniors)
    msg=MIMEMultipart('alternative');msg['From']=formataddr((brand,parseaddr(settings.email_from)[1]));msg['To']=email;msg['Reply-To']=parseaddr(settings.email_from)[1];msg['Subject']=subject;msg['Message-Id']=make_msgid()
    _set_delivery_context(msg,message_kind='account_email_verification')
    msg.attach(MIMEText(_plain_text_from_html(html)+'\n\nVerify my email: '+link,'plain','utf-8'));msg.attach(MIMEText(html,'html','utf-8'))
    return await _send(msg)
