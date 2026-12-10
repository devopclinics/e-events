import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {act,create} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
const text=n=>typeof n==='string'?n:(n.children||[]).map(text).join('')
const label=(tree,name)=>tree.root.findAllByType('label').find(n=>text(n).startsWith(name))
const button=(tree,name)=>tree.root.findAllByType('button').find(n=>text(n).startsWith(name))
test('main messaging upload reviews recipients with no Junior Platform calls or contact writes',async()=>{
 const req=createRequire(import.meta.url),calls=[],mod={exports:{}}
 const api={phoneListMessaging:async(eventId,path,method,body)=>{calls.push({eventId,path,method,body});if(path.startsWith('/history'))return {items:[],batches:[],next_cursor:null};if(path==='/options')return {whatsapp_templates:[]};if(path==='/preview')return {people_count:1,delivery_count:1,duplicates_removed:1,estimated_credits:2,skipped:[],deliveries:[{channel:'sms',recipient:'+1301***003',body:body.body}],preview_token:'a'.repeat(64)}}}
 runInNewContext(transformSync(readFileSync(new URL('../src/components/PhoneListMessaging.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,crypto:globalThis.crypto,URLSearchParams,setInterval:()=>1,clearInterval:()=>{},require:n=>n==='react'?React:n==='../api'?{api}:n.endsWith('.css')?{}:req(n)})
 let tree
 await act(async()=>{tree=create(React.createElement(mod.exports.default,{eventId:'normal-event'}))})
 await act(async()=>tree.root.findAllByType('textarea').find(n=>n.props['aria-label']==='Phone list').props.onChange({target:{value:'Phone\n3017036003'}}))
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 await act(async()=>label(tree,'SMS message').findByType('textarea').props.onChange({target:{value:'Please join us.'}}))
 assert.equal(button(tree,'Review recipients & channels').props.disabled,true)
 await act(async()=>label(tree,'I have permission').findByType('input').props.onChange({target:{checked:true}}))
 assert.equal(button(tree,'Review recipients & channels').props.disabled,false)
 assert.equal(label(tree,'Include Festio prefix').findByType('input').props.checked,true)
 await act(async()=>label(tree,'Include Festio prefix').findByType('input').props.onChange({target:{checked:false}}))
 assert.equal(label(tree,'Include Festio SMS footer').findByType('input').props.checked,true)
 await act(async()=>label(tree,'Include Festio SMS footer').findByType('input').props.onChange({target:{checked:false}}))
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 const review=calls.find(c=>c.path==='/preview')
 assert.equal(review.body.sms_include_footer,false)
 assert.equal(review.body.sms_include_prefix,false)
 assert.equal(review.body.audience,'phone_list');assert.equal(review.body.recipient_text,'Phone\n3017036003')
 assert.equal(calls.some(c=>c.path.includes('junior')||c.path==='/send'),false)
 await act(async()=>tree.unmount())
})

async function submissionHarness({lostResponse=false,offlineHistory=false,storage=new Map()}={}){
 const req=createRequire(import.meta.url),calls=[],mod={exports:{}},receipt={operation_id:'11111111-1111-4111-8111-111111111111',delivery_count:1,status:'queued'}
 const api={phoneListMessaging:async(eventId,path,method,body)=>{calls.push({path,method,body});if(path==='/options')return {whatsapp_templates:[]};if(path.startsWith('/history')){if(offlineHistory)throw new Error('Report connection failed');return {operation_id:receipt.operation_id,batches:[{...receipt,total:1,delivered:1,pending:0,attention:0,created_at:'2026-12-06T21:00:00'}],items:[],next_cursor:null}}if(path==='/preview')return {people_count:1,delivery_count:1,duplicates_removed:0,estimated_credits:2,skipped:[],deliveries:[{channel:'sms',recipient:'+1202***0146',body:'Hello'}],preview_token:'a'.repeat(64)};if(path==='/send'){if(lostResponse)throw new Error('Connection interrupted');return receipt}if(path.startsWith('/requests/'))return {found:true,result:receipt};throw Error(path)}}
 runInNewContext(transformSync(readFileSync(new URL('../src/components/PhoneListMessaging.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,crypto:globalThis.crypto,URLSearchParams,setInterval:()=>1,clearInterval:()=>{},sessionStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},require:n=>n==='react'?React:n==='../api'?{api}:n.endsWith('.css')?{}:req(n)})
 let tree;await act(async()=>{tree=create(React.createElement(mod.exports.default,{eventId:'submission-event'}))})
 async function submit(){await act(async()=>tree.root.findAllByType('textarea').find(n=>n.props['aria-label']==='Phone list').props.onChange({target:{value:'3017036003'}}));await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}));await act(async()=>label(tree,'SMS message').findByType('textarea').props.onChange({target:{value:'Hello'}}));await act(async()=>label(tree,'I have permission').findByType('input').props.onChange({target:{checked:true}}));await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}));await act(async()=>button(tree,'Send 1 message').props.onClick())}
 return {tree,calls,storage,submit}
}
test('successful submission remains confirmed even when delivery history fails, and survives a refresh',async()=>{
 const first=await submissionHarness({offlineHistory:true});await first.submit()
 assert.equal(first.calls.filter(c=>c.path==='/send').length,1)
 assert.equal(first.tree.root.findAllByType('form').length,0)
 assert.ok(first.tree.root.find(n=>n.props['aria-label']==='Message submission confirmation'))
 assert.match(text(first.tree.toJSON()),/Your submission is saved/)
 await act(async()=>first.tree.unmount())
 const restored=await submissionHarness({offlineHistory:true,storage:first.storage})
 assert.equal(restored.tree.root.findAllByType('form').length,0)
 assert.equal(restored.calls.some(c=>c.path==='/send'),false)
 await act(async()=>button(restored.tree,'Start another message').props.onClick())
 assert.equal(restored.tree.root.findAllByType('textarea').find(n=>n.props['aria-label']==='Phone list').props.value,'')
 assert.equal(button(restored.tree,'Continue to message').props.disabled,true)
 await act(async()=>restored.tree.unmount())
})
test('a lost send response is reconciled without submitting the message again',async()=>{
 const h=await submissionHarness({lostResponse:true});await h.submit()
 assert.equal(h.calls.filter(c=>c.path==='/send').length,1)
 assert.equal(h.calls.filter(c=>c.path.startsWith('/requests/')).length,1)
 assert.equal(h.tree.root.findAllByType('form').length,0)
 assert.ok(h.tree.root.find(n=>n.props['aria-label']==='Message submission confirmation'))
 await act(async()=>h.tree.unmount())
})
