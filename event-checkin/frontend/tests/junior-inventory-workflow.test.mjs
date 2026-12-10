import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {webcrypto} from 'node:crypto'
import {transformSync} from 'esbuild'
const req=createRequire(import.meta.url),mod={exports:{}}
class Fields{constructor(form){this.values=form.values}get(key){return this.values[key]??null}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorInventory.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,require:n=>n.endsWith('.css')?{}:req(n),crypto:webcrypto,FormData:Fields})
const Inventory=mod.exports.default,item={id:'item1',name:'Colouring books',total:20,issued:5,damaged:0,lost:0,version:1,unit:'books',category:'Activities',storage_location:'Cupboard A',minimum_stock:3,outstanding_issue_count:1}
const text=node=>node.children.map(x=>typeof x==='string'?x:text(x)).join('')
const button=(tree,label)=>tree.root.findAllByType('button').find(n=>n.props['aria-label']===label||text(n)===label)
const options={createNodeMock:el=>el.type==='dialog'?{showModal(){},close(){}}:null}
test('Inventory links a partial return to its original collector and reloads balances',async()=>{
 let tree,calls=[],refreshes=0,settled=false
 const call=async(path,method,body)=>{calls.push({path,method,body});if(method==='POST'){settled=true;return{ok:true}}return{item:{...item,version:settled?2:1},entries:[],outstanding:settled?[]:[{issue_id:'issue-one',responsible:'Amina Volunteer',quantity:5,outstanding:3,returned:2,actor_name:'Supply lead',classroom:'Room A'}]}}
 await act(async()=>{tree=create(React.createElement(Inventory,{items:[item],call,refresh:async()=>refreshes++,tz:'America/Chicago',classrooms:['Room A']}),options)})
 assert.equal(tree.root.findAllByType('table').length,0)
 await act(async()=>button(tree,'Manage item →').props.onClick())
 assert.equal(tree.root.findAllByProps({name:'responsible'}).length,0)
 await act(async()=>button(tree,'Returns & losses (1)').props.onClick())
 await act(async()=>button(tree,'Record outcome').props.onClick())
 const quantity=tree.root.findByProps({name:'quantity'});assert.equal(quantity.props.max,3)
 await act(async()=>tree.root.findAllByType('form').find(f=>f.findAllByProps({name:'action'}).length).props.onSubmit({preventDefault(){},currentTarget:{values:{action:'return',quantity:'2',notes:'Counted together'}}}))
 const action=calls.find(c=>c.method==='POST');assert.equal(action.path,'/inventory/item1/actions');assert.equal(action.body.source_entry_id,'issue-one');assert.equal(action.body.responsible,'Amina Volunteer');assert.equal(action.body.quantity,2);assert.ok(action.body.request_id);assert.equal(refreshes,1);assert.ok(tree.root.findAllByProps({role:'status'}).some(n=>text(n).includes('reconciled')))
 await act(async()=>tree.unmount())
})
test('Adding stock records receipt metadata',async()=>{
 let tree,request,reset=false
 await act(async()=>{tree=create(React.createElement(Inventory,{items:[item],call:async(p,m,b)=>{request={p,m,b};return{}},refresh:async()=>{},tz:'America/Chicago'}),options)})
 await act(async()=>button(tree,'Add inventory item').props.onClick())
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){},currentTarget:{values:{name:'Crayons',total:'50',unit:'boxes',category:'Stationery',storage_location:'Reception',minimum_stock:'5',notes:'Donation delivery'},reset(){reset=true}}}))
 assert.equal(request.p,'/inventory');assert.equal(request.b.total,50);assert.equal(request.b.storage_location,'Reception');assert.equal(request.b.minimum_stock,5);assert.ok(request.b.request_id);assert.ok(reset)
 await act(async()=>tree.unmount())
})
