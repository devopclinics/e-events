import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import {classroomCounts,inClassroomNow} from '../src/components/juniorClassroomCounts.mjs'
const req=createRequire(import.meta.url),mod={exports:{}}
runInNewContext(transformSync(readFileSync(new URL('../src/components/JuniorClassroomOverview.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,require:n=>n==='./juniorClassroomCounts.mjs'?{classroomCounts}:n.endsWith('.css')?{}:req(n)})
const children=[{id:'one',classroom:'Room A',location:'classroom',started_today:true},{id:'two',classroom:'Room A',location:'clinic',started_today:true},{id:'three',classroom:'Room A',location:'reception',started_today:true},{id:'four',classroom:'Room A',location:'classroom',started_today:false,prior_day_unresolved:true},{id:'five',classroom:'',location:'not_arrived',started_today:false}]
test('Room totals separate physical presence, assignments and previous-day custody',()=>{const rows=classroomCounts(children,['Room A','Room B']);assert.equal(rows[0].present,1);assert.equal(rows[0].assigned,4);assert.equal(rows[0].away,1);assert.equal(rows[0].previousOpen,1);assert.equal(rows[1].present,0);assert.equal(rows[2].label,'Unassigned classroom');assert.deepEqual(children.filter(inClassroomNow).map(c=>c.id),['one'])})
test('Selecting a room passes the exact room to the roster drill-down',async()=>{let tree,selected;await act(async()=>{tree=create(React.createElement(mod.exports.default,{children,classrooms:['Room A','Room B'],onOpen:r=>selected=r,onReports(){}}))});await act(async()=>tree.root.findByProps({'aria-label':'View Room A · 1 currently in class'}).props.onClick());assert.equal(selected,'Room A');assert.ok(tree.root.findByProps({'aria-label':'View Room B · 0 currently in class'}));await act(async()=>tree.unmount())})
