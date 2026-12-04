import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
const source=readFileSync(new URL('../src/components/JuniorStaffOnboarding.jsx',import.meta.url),'utf8'),module={exports:{}}
const jsx=(type,props)=>({type,props})
runInNewContext(transformSync(source,{loader:'jsx',format:'cjs',jsx:'automatic'}).code,{module,exports:module.exports,encodeURIComponent,require:n=>n==='react/jsx-runtime'?{jsx,jsxs:jsx}:n==='react-router-dom'?{Link:'Link'}:{}})
function nodes(t){return !t||typeof t!=='object'?[]:[t,...Object.values(t.props||{}).flatMap(v=>Array.isArray(v)?v.flatMap(nodes):nodes(v))]}
test('public staff onboarding gives seven ordered steps and preserves exact event through account links',()=>{
 const t=module.exports.default({eventId:'event-id'}),all=nodes(t);assert.equal(all.filter(n=>n.type==='li').length,7)
 const links=all.filter(n=>n.type==='Link').map(n=>n.props.to);assert.ok(links.includes('/register?next='+encodeURIComponent('/juniors/?event=event-id&tab=welcome')));assert.ok(links.includes('/login?next='+encodeURIComponent('/juniors/?event=event-id&tab=welcome')))
 const text=JSON.stringify(t);for(const word of ['exact address','verify','authorized','handover','physically','Never leave'])assert.ok(text.includes(word),word)
})
test('signed-in onboarding opens own shifts and full guide without signup links',()=>{
 const calls=[],all=nodes(module.exports.default({eventId:'event',signedIn:true,onNavigate:tab=>calls.push(tab)}));assert.equal(all.filter(n=>n.type==='Link').length,0);for(const n of all.filter(n=>n.type==='button'))n.props.onClick();assert.deepEqual(calls,['volunteers','guide'])
})
