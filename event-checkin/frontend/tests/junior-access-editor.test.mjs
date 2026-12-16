import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {JUNIOR_PERMISSIONS,juniorCan,juniorActionCan} from '../src/utils/juniorPermissions.js'
const require=createRequire(import.meta.url)
const code=transformSync(readFileSync(new URL('../src/components/JuniorAccessEditor.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code
const module={exports:{}}
runInNewContext(code,{module,exports:module.exports,require:n=>n==='./JuniorPermissionChoices'?{__esModule:true,default:()=>null}:n==='../utils/juniorPermissions'?{JUNIOR_PERMISSIONS}:require(n)})
const Editor=module.exports.default
const profiles=[{id:'classroom_staff',label:'Classroom Staff',description:'Assigned children',role:'volunteer',permissions:['roster','movements','attention'],scope:'assigned',read_only:false}]
const person={event_user_id:'one',name:'Staff One',role:'volunteer',permissions:['checkin','support'],classrooms:['Group A'],version:7}
const text=n=>typeof n==='string'?n:Array.isArray(n)?n.map(text).join(''):n?.children?text(n.children):''
async function mount(people=[person],ok=true){const calls=[];let tree;await act(async()=>{tree=create(React.createElement(Editor,{people,profiles,mutate:async(...args)=>{calls.push(args);return ok}}))});return{tree,calls}}
async function choose(tree){await act(async()=>tree.root.findByProps({'aria-label':'Juniors access role'}).props.onChange({target:{value:'classroom_staff'}}))}
async function submit(tree){await act(async()=>tree.root.findByType('form').props.onSubmit({preventDefault(){}}))}
test('opening and previewing access never saves; email starts off',async()=>{
 const {tree,calls}=await mount()
 assert.equal(tree.root.findAllByType('input').find(n=>n.props.type==='checkbox').props.checked,false)
 assert.equal(calls.length,0)
 await choose(tree);await submit(tree);assert.equal(calls.length,0)
 assert.match(text(tree.toJSON()),/Review before saving/)
 await submit(tree);assert.equal(calls.length,1)
 assert.equal(calls[0][1].notify_email,false)
 assert.equal(calls[0][1].expected_versions.one,7)
 assert.equal(calls[0][1].scope,'assigned')
 await act(async()=>tree.unmount())
})
test('mixed batch permissions stay unchanged until a role is chosen and reviewed',async()=>{
 const {tree,calls}=await mount([person,{...person,event_user_id:'two',name:'Other',permissions:['inventory']}])
 assert.equal(tree.root.findByProps({'aria-label':'Classroom scope'}).props.disabled,true)
 assert.equal(tree.root.findByType('fieldset').props.disabled,true)
 assert.equal(calls.length,0)
 await choose(tree);await submit(tree);assert.equal(calls.length,0)
 await submit(tree);assert.deepEqual([...calls[0][1].event_user_ids],['one','two'])
 await act(async()=>tree.unmount())
})
test('failed saves retain choices and concurrency versions; inherited admins cannot be downgraded',async()=>{
 const {tree,calls}=await mount([person],false);await choose(tree);await submit(tree);await submit(tree)
 assert.equal(tree.root.findByProps({'aria-label':'Juniors access role'}).props.value,'classroom_staff')
 await submit(tree);assert.equal(calls[1][1].expected_versions.one,7)
 await act(async()=>tree.unmount())
 const inherited=await mount([{...person,role:'admin',inherited_admin:true}]);await choose(inherited.tree)
 assert.equal(inherited.tree.root.findAllByType('button').find(n=>text(n.children)==='Review changes').props.disabled,true)
 await act(async()=>inherited.tree.unmount())
})
test('fine-grained handoff permissions and new reporting are independent',()=>{
 const cfg={permission_schema:2,permissions:['dropoff','reports']}
 assert.equal(juniorActionCan(cfg,'dropoff'),true)
 assert.equal(juniorActionCan(cfg,'release'),false)
 assert.equal(juniorActionCan(cfg,'clinic'),false)
 assert.equal(juniorCan(cfg,'reports'),true)
 assert.equal(juniorCan(cfg,'export_reports'),false)
 assert.equal(juniorCan({permission_schema:2,permissions:['reconcile']},'reports'),false)
 assert.equal(juniorCan({permissions:['reconcile']},'reports'),true)
 assert.equal(juniorActionCan({permissions:['checkin']},'release'),true)
})

test('read-only report view never requests export data or prepares downloads',async()=>{
 const source=readFileSync(new URL('../src/components/JuniorReports.jsx',import.meta.url),'utf8')
 const compiled=transformSync(source,{loader:'jsx',jsx:'automatic',format:'cjs'}).code
 const reportModule={exports:{}};let fonts=0;const paths=[]
 const exports={reportFonts:async()=>{fonts++;return{}},reportPdf:()=>null,reportCsv:()=>'',reportFilename:()=>'',reportCell:v=>String(v||''),downloadReport:()=>{throw Error('No downloads expected')}}
 runInNewContext(compiled,{module:reportModule,exports:reportModule.exports,require:n=>n.endsWith('.css')?{}:n==='./juniorReportExport.mjs'?exports:require(n),setTimeout,clearTimeout})
 const payload={event:{name:'Demo',timezone:'UTC'},dates:[],sections:[],classes:[],summary:{},generated_at:'2026-12-16T12:00:00Z'}
 let tree;await act(async()=>{tree=create(React.createElement(reportModule.exports.default,{canExport:false,call:async path=>{paths.push(path);return payload}}))})
 assert.deepEqual(paths,['/reports'])
 assert.equal(fonts,0)
 assert.match(text(tree.toJSON()),/Report viewing only/)
 assert.ok(!text(tree.toJSON()).includes('Download report PDF'))
 assert.ok(!text(tree.toJSON()).includes('Export data as CSV'))
 await act(async()=>tree.unmount())
})
