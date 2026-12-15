import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import React from 'react'
import {create,act} from 'react-test-renderer'
const require=createRequire(import.meta.url)
test('actual report cards distinguish confirmed registrations from all guests',async()=>{
 const source=readFileSync(new URL('../src/pages/EventResultsRedesignPage.jsx',import.meta.url),'utf8')
 const excerpt=source.slice(source.indexOf('function MetricTile('),source.indexOf('function ResultsSidebar('))
 const code=transformSync(excerpt+'\nmodule.exports=GenderSummary',{loader:'jsx',jsx:'automatic',format:'cjs'}).code
 const module={exports:{}}
 runInNewContext(code,{module,exports:module.exports,require,useState:React.useState,Icon:()=>null,Sparkline:()=>null})
 const data={confirmed:{male:2,female:5,other:0,not_provided:1,total:8},all:{male:9,female:11,other:1,not_provided:3,total:24}}
 let tree;await act(async()=>{tree=create(React.createElement(module.exports,{data}))})
 const numbers=()=>tree.root.findAllByType('strong').map(n=>n.children.join(''))
 assert.deepEqual(numbers(),['2','5','1'])
 await act(async()=>tree.root.findAllByType('button').find(b=>b.children.includes('All guests')).props.onClick())
 assert.deepEqual(numbers(),['9','11','1','3'])
 await act(async()=>tree.unmount())
})
