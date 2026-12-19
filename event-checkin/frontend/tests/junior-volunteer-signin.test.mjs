import {juniorSigninMeUrl} from '../src/utils/juniorSigninMeUrl.mjs'
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {transformSync} from 'esbuild'
import {runInNewContext} from 'node:vm'
function harness(page){
 let cursor=0;const state=[],effects=[],calls=[];const next='/juniors/?event=practice&tab=volunteers';const account={uid:'vol',email:'vol@example.com',getIdToken:async()=> 'token'}
 const react={useState(v){const n=cursor++;if(!(n in state))state[n]=typeof v==='function'?v():v;return [state[n],v=>{state[n]=typeof v==='function'?v(state[n]):v}]},useEffect(fn){effects.push(fn)}}
 const jsx=(type,props)=>({type,props});const auth={currentUser:account};const modules={'../auth/requestPasswordReset':{requestPasswordReset:async email=>calls.push(['reset',email])},'../auth/sendVerificationEmail':{sendVerificationEmail:async()=>calls.push(['verify'])},react,'react/jsx-runtime':{jsx,jsxs:jsx},'react-router-dom':{Link:'Link',useNavigate:()=>url=>calls.push(['navigate',url]),useSearchParams:()=>[new URLSearchParams({next})],useLocation:()=>({state:{}})},'firebase/auth':{signInWithEmailAndPassword:async()=>({user:account}),createUserWithEmailAndPassword:async()=>({user:account}),updateProfile:async()=>{},sendEmailVerification:async()=>calls.push(['verify']),signOut:async()=>calls.push(['signout']),sendPasswordResetEmail:async()=>calls.push(['reset'])},'../firebase':{auth},'../components/branding/FestioLogo':{default:'Logo'},'../components/MarketingEmailConsent':{default:'Consent'},'../auth/googleSignIn':{googleSignIn:async()=>({user:account})},'../auth/oidcSignIn':{},'../context/AuthContext':{useAuth:()=>({user:null})},'../App':{getPreferredView:()=>'/setup',setPreferredView(){}},'../lib/acquisitionAttribution.mjs':{acquisitionAttributionHeaders:()=>({})},'./organizerGuidance.mjs':{authenticatedOrganizerReturn:()=>null},'../api':{api:{}},'../hooks/useCurrentEvent':{useCurrentEvent:()=>['',()=>{}]},'../lib/marketingConsent.mjs':{rememberSignupConsent(){},signupAttributionHeader(){return ''},clearSignupConsent(){}}}
 const module={exports:{}};runInNewContext(transformSync(readFileSync(new URL('../src/pages/'+page+'.jsx',import.meta.url),'utf8'),{loader:'jsx',format:'cjs',jsx:'automatic'}).code,{module,exports:module.exports,require:n=>{if(n==='../utils/juniorSigninMeUrl.mjs')return {juniorSigninMeUrl};assert.ok(n in modules,n);return modules[n]},fetch:async()=>({ok:false,status:403,json:async()=>({detail:'Verify your email before linking an existing account, then sign in again.'})}),URLSearchParams,window:{location:{origin:'https://festio.events'}},localStorage:{getItem(){return null}}})
 return {render(){cursor=0;return module.exports.default()},calls,next}
}
function nodes(t){return !t||typeof t!=='object'?[]:[t,...Object.values(t.props||{}).flatMap(v=>Array.isArray(v)?v.flatMap(nodes):nodes(v))]}
test('volunteer login preserves event on signup and exposes verification recovery',async()=>{
 const h=harness('LoginPage');let t=h.render();assert.equal(nodes(t).find(n=>n.type==='Link').props.to,'/register?next='+encodeURIComponent(h.next))
 await nodes(t).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});t=h.render();assert.match(nodes(t).find(n=>n.props?.role==='alert').props.children,/Verify your email/)
 const resend=nodes(t).find(n=>n.type==='button'&&n.props.children==='Resend verification email');assert.ok(resend);await resend.props.onClick();assert.deepEqual(h.calls,[['verify']])
})
test('invited signup explains verification instead of generic failure and preserves JP login',async()=>{
 const h=harness('RegisterPage');let t=h.render();const password=nodes(t).find(n=>n.type==='input'&&n.props.type==='password');password.props.onChange({target:{value:'secret12'}});t=h.render();await nodes(t).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});t=h.render();const notice=nodes(t).find(n=>n.props?.role==='status');assert.ok(notice);assert.match(JSON.stringify(notice),/Your account was created/);assert.ok(h.calls.some(x=>x[0]==='signout'));assert.ok(nodes(t).some(n=>n.type==='Link'&&n.props.to==='/login?next='+encodeURIComponent(h.next)))
})

test('forgot password uses Festio recovery without changing the login context',async()=>{
 const h=harness('LoginPage');let t=h.render();nodes(t).find(n=>n.type==='input'&&n.props.type==='email').props.onChange({target:{value:'vol@example.com'}});t=h.render();await nodes(t).find(n=>n.type==='button'&&n.props.children==='Forgot password?').props.onClick();t=h.render();assert.deepEqual(h.calls,[['reset','vol@example.com']]);assert.match(JSON.stringify(nodes(t).find(n=>n.props?.role==='status')),/inbox and spam/);assert.ok(nodes(t).some(n=>n.type==='Link'&&n.props.to==='/register?next='+encodeURIComponent(h.next)))
})
