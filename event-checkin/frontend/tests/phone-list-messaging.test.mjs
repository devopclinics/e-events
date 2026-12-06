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
 const api={phoneListMessaging:async(eventId,path,method,body)=>{calls.push({eventId,path,method,body});if(path==='/options')return {whatsapp_templates:[]};if(path==='/preview')return {people_count:1,delivery_count:1,duplicates_removed:1,estimated_credits:2,skipped:[],deliveries:[{channel:'sms',recipient:'+1301***003',body:body.body}],preview_token:'a'.repeat(64)}}}
 runInNewContext(transformSync(readFileSync(new URL('../src/components/PhoneListMessaging.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,crypto:globalThis.crypto,require:n=>n==='react'?React:n==='../api'?{api}:n.endsWith('.css')?{}:req(n)})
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
