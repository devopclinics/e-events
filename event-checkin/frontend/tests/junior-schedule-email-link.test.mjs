import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import React from 'react'
import {create,act} from 'react-test-renderer'
import * as staffSearch from '../src/utils/juniorStaffSearch.mjs'
import * as calendar from '../src/utils/juniorScheduleCalendar.js'
const require=createRequire(import.meta.url)
for(const [query,manager,selected] of [
 ['?event=example&tab=volunteers&team_tab=mine',true,'My shifts'],
 ['?event=example&tab=volunteers&team_tab=mine',false,'My shifts'],
 ['?event=example&team_tab=planner',true,'Plan shifts'],
 ['?event=example&team_tab=unknown',true,'Team'],
 ['',true,'Team']
])test(`Schedule email destination: ${query}, manager=${manager}`,async()=>{
 const module={exports:{}};let writes=0
 runInNewContext(transformSync(readFileSync('src/components/JuniorVolunteerHub.jsx','utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{
  module,exports:module.exports,URLSearchParams,
  window:{location:{search:query,pathname:'/juniors/'},history:{replaceState(){}},addEventListener(){},removeEventListener(){}},
  crypto:globalThis.crypto,document:{hidden:true},setInterval:()=>1,clearInterval(){},
  require:n=>n==='../utils/juniorStaffSearch.mjs'?staffSearch:n==='../utils/juniorScheduleCalendar'?calendar:n==='react'?React:n==='../utils/juniorPermissions'?{juniorCan:()=>manager}:n==='./JuniorClassroomPods'?{Squad:()=>null,LivePods:()=>null,DuplicateReview:()=>null}:n==='./TeamGroupsPanel'?{default:()=>null,MyGroupTasks:()=>null,__esModule:true}:n.endsWith('.css')?{}:n.startsWith('./')?{default:()=>null,__esModule:true}:require(n)
 })
 let tree
 const call=async(path,method)=>{if(method)writes++;return path==='/team/mine'?{shifts:[],handovers:[],user_id:'person'}:path==='/team'?{can_manage:true,classrooms:[],people:[]}:{} }
 await act(async()=>{tree=create(React.createElement(module.exports.default,{call,config:{},timezone:'UTC'}))})
 const button=tree.root.findAllByType('button').find(b=>b.children.join('')===selected)
 assert.equal(button.props['aria-pressed'],true);assert.equal(writes,0)
 await act(async()=>tree.unmount())
})
