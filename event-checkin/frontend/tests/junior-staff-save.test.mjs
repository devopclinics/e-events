import * as staffSearch from '../src/utils/juniorStaffSearch.mjs'
import * as calendar from '../src/utils/juniorScheduleCalendar.js'
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import React from 'react'
import {create,act} from 'react-test-renderer'
const require=createRequire(import.meta.url),module={exports:{}}
const Entry=()=>null
runInNewContext(transformSync(readFileSync('src/components/JuniorVolunteerHub.jsx','utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module,exports:module.exports,URLSearchParams,window:{location:{search:'',pathname:'/juniors/'},history:{replaceState(){}},addEventListener(){},removeEventListener(){}},crypto:globalThis.crypto,document:{hidden:true},setInterval:()=>1,clearInterval(){},requestAnimationFrame(){},require:n=>n==='../utils/juniorStaffSearch.mjs'?staffSearch:n==='../utils/juniorScheduleCalendar'?calendar:n==='react'?React:n==='../utils/juniorPermissions'?{juniorCan:()=>true}:n==='./JuniorClassroomPods'?{Squad:()=>null,LivePods:()=>null,DuplicateReview:()=>null}:n==='./JuniorVolunteerEntryTable'?{default:Entry,__esModule:true}:n.endsWith('.css')?{}:n.startsWith('./')?{default:()=>null,__esModule:true}:require(n)})
const Hub=module.exports.default
for(const scenario of ['rejected','refresh failed','unconfirmed'])test(`staff save: ${scenario}`,async()=>{
 let tree;let writes=0
 const call=async(path,method)=>{if(method==='POST'){writes++;if(scenario==='rejected')throw new Error('Choose Admin for this account.');return scenario==='unconfirmed'?undefined:{event_user_ids:['staff-1']}}return path==='/team'?{can_manage:true,classrooms:[],people:[]}:{} }
 await act(async()=>{tree=create(React.createElement(Hub,{call,config:{},refreshAccess:async()=>{if(scenario==='refresh failed')throw Error('offline')}}))})
 const button=tree.root.findAllByType('button').find(b=>b.children.join('')==='+ Invite staff');await act(async()=>button.props.onClick())
 const save=tree.root.findByType(Entry).props.onSave
 await act(async()=>{if(scenario==='refresh failed')assert.equal(await save([{email:'a@example.com'}],false),true);else await assert.rejects(save([{email:'a@example.com'}],false),scenario==='rejected'?/Choose Admin/:/not confirmed/)})
 assert.equal(writes,1);await act(async()=>tree.unmount())
})
