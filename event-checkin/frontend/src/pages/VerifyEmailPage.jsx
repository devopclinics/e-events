import {useEffect,useRef,useState} from 'react'
import {applyActionCode,checkActionCode} from 'firebase/auth'
import {auth} from '../firebase'
import './VerifyEmailPage.css'
function safeNext(value){
 if(!value||!value.startsWith('/')||value.startsWith('//')||value.includes('\\'))return '/setup-redesign'
 const url=new URL(value,'https://festio.events'),path=url.pathname.replace(/\/+$/,'')
 if(['/juniors','/junior-platform'].includes(path)){const params=new URLSearchParams({tab:'welcome'}),event=url.searchParams.get('event');if(/^[a-f0-9-]{36}$/i.test(event||''))params.set('event',event);return '/juniors/?'+params}
 return ['/setup-redesign','/admin-redesign','/create-invitation'].includes(path)?path:'/setup-redesign'
}
export default function VerifyEmailPage(){
 const [input]=useState(()=>{const p=new URLSearchParams(window.location.hash.slice(1));return {code:p.get('code')||'',next:safeNext(p.get('next'))}})
 const [status,setStatus]=useState(input.code?'ready':'missing'),[error,setError]=useState('');const lock=useRef(false)
 const juniors=input.next.startsWith('/juniors/'),brand=juniors?'Festio Juniors':'Festio',login='/login?next='+encodeURIComponent(input.next)
 useEffect(()=>{window.history.replaceState(window.history.state,'',window.location.pathname);const previous=document.title;document.title='Verify your email · '+brand;return()=>{document.title=previous}},[brand])
 async function verify(){if(lock.current||status!=='ready')return;lock.current=true;setStatus('working');setError('');try{const action=await checkActionCode(auth,input.code);if(action.operation!=='VERIFY_EMAIL')throw new Error('wrong-operation');await applyActionCode(auth,input.code);if(auth.currentUser&&action.data?.email&&auth.currentUser.email?.toLowerCase()===action.data.email.toLowerCase()){try{await auth.currentUser.reload();await auth.currentUser.getIdToken(true)}catch{/* Signing in again refreshes the session after successful verification. */}}setStatus('done')}catch{setStatus('error');setError('This link has expired, has already been used, or is invalid. If you already verified your email, sign in. Otherwise sign in and choose Resend verification email.')}finally{lock.current=false}}
 return <main className="fv-page"><section className="fv-card"><header><strong>{brand}</strong><span>{juniors?'YOUR JUNIOR PLATFORM TEAM':'YOUR EVENT, TOGETHER'}</span></header><div className="fv-body"><p className="fv-eyebrow">EMAIL VERIFICATION</p><h1>{status==='done'?'Your email is verified.':status==='missing'?'Open your verification email.':'One step before you begin.'}</h1><p>{status==='done'?'You’re ready to sign in using the same email address and open your assigned workspace.':status==='missing'?'Use the Verify my email button in the email we sent you. If needed, sign in and request a new verification email.':'Confirm your email address to continue setting up your Festio account. This does not change your team permissions.'}</p>{error&&<p role="alert" className="fv-error">{error}</p>}{['ready','working'].includes(status)&&<button onClick={verify} disabled={status==='working'}>{status==='working'?'Verifying…':'Confirm my email'}</button>}{status!=='working'&&<a className={status==='done'?'fv-primary':''} href={login}>{status==='done'?'Sign in and continue':'Return to sign in'}</a>}<p className="fv-help">Need help? <a href="mailto:events@festio.events">events@festio.events</a></p></div></section></main>
}
