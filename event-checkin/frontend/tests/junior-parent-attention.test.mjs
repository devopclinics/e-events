import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {act,create} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
const req=createRequire(import.meta.url),mod={exports:{}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorParentAttention.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,crypto:globalThis.crypto,require:n=>n==='react'?React:n==='./JuniorHistoryList'?{__esModule:true,default:()=>null}:n.endsWith('.css')?{}:req(n)})
const Component=mod.exports.default
const greeting='Asalamu alaykum. We kindly request that you make your way to the Junior Platform to check in with us regarding your child. Thank you!'
const generic='Event: {{event_name}}\nChild: {{child_name}}\n\n'+greeting
const data={event_name:'Example event',child_name:'Example child',default_message:greeting,generic_template:generic,reason_template:generic+'\nReason: {{attention_reason}}\nJunior Platform Team',practice_mode:true,presence_blocker:null,reasons:[{key:'general',label:'General',text:'Speak with our team'},{key:'diaper',label:'Diaper change',text:'A diaper change is needed.'}],contacts:[{id:'guardian',name:'Parent',email:'p***@example.com',phone:'***0146',default:true,blockers:{email:null,sms:null,whatsapp:null}}],templates:[]}
const text=n=>typeof n==='string'?n:(n.children||[]).map(text).join('')
const label=(tree,name)=>tree.root.findAllByType('label').find(n=>text(n).includes(name))
const button=(tree,name)=>tree.root.findAllByType('button').find(n=>text(n)===name)
async function render(options={}){const calls=[];let tree;const call=async(path,method,body)=>{calls.push({path,method,body});if(method==='POST')return{id:'request',deliveries:[]};return path.endsWith('/options')?{...data,...options}:{items:[],next_cursor:null}};await act(async()=>{tree=create(React.createElement(Component,{child:{id:'child',name:'Example child'},call,onClose(){}}))});return{tree,calls}}
test('Reasons are private by default, SMS/email selected, and review does not send',async()=>{
 const{tree,calls}=await render();assert.equal(label(tree,'Include the reason').findByType('input').props.checked,false)
 for(const channel of ['SMS','Email'])assert.equal(label(tree,channel).findByType('input').props.checked,true)
 assert.equal(label(tree,'WhatsApp').findByType('input').props.disabled,true)
 await act(async()=>tree.root.findByProps({'aria-label':'Attention needed'}).props.onChange({target:{value:'diaper'}}))
 const preview=tree.root.findByProps({'aria-label':'Parent message preview'});assert.ok(text(preview).includes(greeting));assert.ok(!text(preview).includes('diaper'))
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 assert.equal(calls.filter(c=>c.method==='POST').length,0)
 await act(async()=>button(tree,'Record practice request').props.onClick())
 const sent=calls.find(c=>c.method==='POST');assert.deepEqual(Array.from(sent.body.channels),['sms','email']);assert.equal(sent.body.include_reason,false);assert.equal(sent.body.reason_key,'diaper')
 await act(async()=>tree.unmount())
})
test('Staff must explicitly include a reason; preview shows the outgoing override',async()=>{
 const{tree}=await render();await act(async()=>tree.root.findByProps({'aria-label':'Attention reason'}).props.onChange({target:{value:'A change of clothes is needed'}}))
 assert.ok(!text(tree.root.findByProps({'aria-label':'Parent message preview'})).includes('change of clothes'))
 await act(async()=>label(tree,'Include the reason').findByType('input').props.onChange({target:{checked:true}}))
 assert.ok(text(tree.root.findByProps({'aria-label':'Parent message preview'})).includes('Reason: A change of clothes is needed'))
 await act(async()=>tree.unmount())
})
test('An approved generic WhatsApp template cannot silently include the staff reason',async()=>{
 const{tree}=await render({templates:[{name:'Approved default',status:'approved',includes_reason:false,ref:'project:version'}]})
 await act(async()=>label(tree,'WhatsApp').findByType('input').props.onChange())
 assert.equal(tree.root.findByProps({'aria-label':'WhatsApp template'}).props.value,'project:version')
 await act(async()=>label(tree,'Include the reason').findByType('input').props.onChange({target:{checked:true}}))
 assert.equal(button(tree,'Review message').props.disabled,true)
 // Staff can deselect WhatsApp and proceed by SMS/email while reason approval is pending.
 assert.equal(label(tree,'WhatsApp').findByType('input').props.disabled,false)
 await act(async()=>label(tree,'WhatsApp').findByType('input').props.onChange())
 assert.equal(button(tree,'Review message').props.disabled,false)
 await act(async()=>tree.unmount())
})
