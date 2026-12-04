import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {create,act} from 'react-test-renderer'
import {readFileSync,existsSync} from 'node:fs'
import {createRequire} from 'node:module'
import {runInNewContext} from 'node:vm'
import {transformSync} from 'esbuild'
import {JUNIOR_MEDIA_ASSETS} from '../src/components/media-library/juniorMedia.mjs'
const req=createRequire(import.meta.url),mod={exports:{}},copied=[]
const stub=n=>n.endsWith('.css')?{}:n==='react'?React:n==='react/jsx-runtime'?req(n):n==='react-router-dom'?{Navigate:()=>null}:n.endsWith('AuthContext')?{useAuth:()=>({user:{is_platform_superadmin:true}})}:n.endsWith('MediaPage')?{PDFS:[],HTML_ASSETS:[],INTERNAL_DOCS:[],SCREENSHOTS:[]}:n.endsWith('juniorMedia.mjs')?{JUNIOR_MEDIA_ASSETS}:n.endsWith('covers.mjs')?{MEDIA_COVERS:new Set()}:n.endsWith('templates.mjs')?{MEDIA_TEMPLATES:[],DEFAULT_BRIEF:{}}:n.endsWith('SharedMedia')?{SharedMediaCollection:()=>null}:()=>null
runInNewContext(transformSync(readFileSync(new URL('../src/components/media-library/MediaLibrary.jsx',import.meta.url),'utf8'),{loader:'jsx',jsx:'automatic',format:'cjs'}).code,{module:mod,exports:mod.exports,require:stub,document:{activeElement:{focus(){}}},navigator:{clipboard:{writeText:async s=>copied.push(s)}},window:{location:{origin:'https://festio.events'}},URL})
const text=node=>node.children.map(x=>typeof x==='string'?x:text(x)).join('')
const url='https://festio.events/juniors/welcome?event=9f0326d7-bcac-4cb1-a273-4115abc4983d'
async function render(){let tree;await act(async()=>{tree=create(React.createElement(mod.exports.default),{createNodeMock:el=>el.type==='dialog'?{showModal(){},close(){}}:null})});await act(async()=>tree.root.findAllByType('button').find(n=>text(n)==='Juniors guides').props.onClick());return tree}
test('Live guide preserves the exact event link and static guide files remain real',()=>{const live=JUNIOR_MEDIA_ASSETS.filter(a=>a.live);assert.equal(live.length,1);assert.equal(live[0].href,url);assert.equal(live[0].type,'WEB');assert.equal(live[0].filename,undefined);for(const file of JUNIOR_MEDIA_ASSETS.filter(a=>!a.live))assert.ok(existsSync(new URL('../public'+file.href,import.meta.url)),file.href)})
test('Media live guide opens, previews and copies without offering a download',async()=>{
 const tree=await render(),card=tree.root.findAllByType('article').find(n=>text(n).includes('NCNMO Practice — Staff welcome'))
 const link=card.findByType('a');assert.equal(link.props.href,url);assert.equal(link.props.target,'_blank');assert.equal(link.props.download,undefined);assert.equal(text(link),'Open guide ↗')
 await act(async()=>card.findAllByType('button').find(n=>text(n)==='Copy link').props.onClick());assert.equal(copied.at(-1),url)
 await act(async()=>card.findAllByType('button').find(n=>text(n)==='Preview').props.onClick());const dialog=tree.root.findByType('dialog');assert.equal(dialog.findByType('iframe').props.src,url);assert.ok(!dialog.findAllByType('a').some(a=>a.props.download));assert.ok(!text(dialog).includes('Download WEB'))
 await act(async()=>tree.unmount())
})
test('Web guides filter returns the live guide and PDF filter keeps static downloads',async()=>{const tree=await render(),select=tree.root.findByType('select');await act(async()=>select.props.onChange({target:{value:'WEB'}}));assert.equal(tree.root.findAllByType('article').length,1);await act(async()=>select.props.onChange({target:{value:'PDF'}}));const links=tree.root.findAllByType('a');assert.ok(links.length>0);assert.ok(links.every(a=>a.props.download&&a.props.href.endsWith('.pdf')));await act(async()=>tree.unmount())})
