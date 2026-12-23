import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
const req=createRequire(import.meta.url),mod={exports:{}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorOutingTeam.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,require:n=>n.endsWith('.css')?{}:req(n)})
const Team=mod.exports.default,text=n=>n.children.map(x=>typeof x==='string'?x:text(x)).join(''),member={shift_id:'s1',name:'Teacher One',staff_type:'teacher',valid:true,status:'Not arrived',starts_at:'2026-12-26T13:00:00Z',ends_at:'2026-12-26T21:00:00Z'},trip={id:'o1',departed:0,staff_team:{version:1,scheduled_count:1,on_duty_count:0,assignments_valid:true,members:[member],source_label:'Final Teacher Schedule F21'}}
test('outing team displays the named shift and does not invent check-ins',async()=>{
 let tree;await act(async()=>{tree=create(React.createElement(Team,{trip,config:{timezone:'America/Indiana/Indianapolis'},canManage:false}))})
 const content=text(tree.root);assert.ok(content.includes('Teacher One'));assert.ok(content.includes('0 checked in'));assert.ok(content.includes('Not arrived'));assert.ok(!tree.root.findAllByType('button').length);await act(async()=>tree.unmount())
})
test('manager can review and save scheduled outing members without movement requests',async()=>{
 let tree,calls=[],refreshed=0;const call=async(path,method,body)=>{calls.push({path,method,body});return{version:1,members:[member]}}
 await act(async()=>{tree=create(React.createElement(Team,{trip,config:{timezone:'America/Indiana/Indianapolis'},canManage:true,call,refresh:async()=>refreshed++}))})
 await act(async()=>tree.root.findAllByType('button').find(b=>text(b)==='Manage outing team').props.onClick())
 await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))
 const saved=calls.find(c=>c.method==='PUT');assert.equal(saved.path,'/outings/o1/team');assert.deepEqual(Array.from(saved.body.shift_ids),['s1']);assert.equal(saved.body.version,1);assert.equal(refreshed,1);assert.ok(calls.every(c=>!c.path.includes('/actions')));await act(async()=>tree.unmount())
})
