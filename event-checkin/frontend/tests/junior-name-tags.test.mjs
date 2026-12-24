import {build} from 'esbuild'
import {chromium,webkit} from '@playwright/test'
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import path from 'node:path'
import {createServer} from 'node:http'
import assert from 'node:assert/strict'
const dir=await mkdtemp(path.join(tmpdir(),'jp-name-tags-'))
await build({jsx:'automatic',nodePaths:process.env.NODE_PATH?.split(path.delimiter)||[],stdin:{contents:`import React from 'react';import{createRoot}from'react-dom/client';import Tags from './src/components/JuniorNameTags';import{makeNameTagPdf}from './src/utils/juniorNameTags.mjs';const badge='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAXIAAAFyAQAAAADAX2ykAAACi0lEQVR4nO2bQWrkMBBFX40MvZQhB5ijyDeYI4UcKTewjpIDBKRlwKZmIcntDkxPQhyPPVQtDJbf4kNR0ldJFuUzEX98CgfjjTfeeOONN/5PvNTo6mjs6xjk9m3YUY/xG/NBVVUTEFtWVZNTGXCqqqq3/HfrMX5jPrcKDckpeFWRvn5bFfZh9Rv/YX5e6neWI+gx/gt8934gDm4SqA/I++oxflu+5dcrkEHwqYwozEJ4hnUL5Gj6jf8QH0WkLLjhpYOQQIZ8UWCW6qT31GP8Rnyp32uFauwdSgaNPaK31Xs8/cb/JcrmJ+iEjjglLK+qEzr6qSAlxqPpN/5+LP7KqQQFJfdQHjgVuJQCljDuocf47+GziD5Jhwx+ou1/Z9Gxrb867qrH+G34uv7GHiToLBr7VyD3KLkDcJOE54fJ6veUfFtcU3sPqa3J+GmFlBamrb8n41vyErUJPQLNbl2z78xfnZkv1pksUjINII/JaWk9x59vdn50Tr5W6AiUCTmkJd1e1fZHJ+eLv5KgAKVhpdAOGQAPxF+vne6jx/ht+Va/fqK1NpZ2h6+FraoT5q9Oya/7V9VGtdSuZmVv+T0pv3LI4FtDcixbI7e207b+npFfbW4Bp3X/m1yp6RKr3dPR9Bt/P1bnR8VBxd5Ngn+rB4JhhPUtjqPpN/5+VP9c39yk5Acgd2jskwr5oVSx+ecz88v9SRn8m5TzhceXjmuTUoY99Ri/EX/Tn0yLoUoAvt2KNX/13/Ay+Al96mHltMgXleGf6DH+a/z7+5Mah4u2S3Zzp1entY8e47fl14d/pb+RoLWjb27q2Px8Yn65PynD9WgBIPauTc176jF+I17s/27jjTfeeOON353/DT7LzI9bwiraAAAAAElFTkSuQmCC';const people=[{id:'one',name:'Amínah Example',reference:'ME-4677',classroom:'Group A',badge_data_url:badge},{id:'two',name:'A very long participant full name for layout verification',reference:'ME-4678',classroom:'Group B',badge_data_url:badge}];window.make=async()=>{const pdf=await makeNameTagPdf(people,{eventName:'JP Test Event'});return{pages:pdf.getNumberOfPages(),width:pdf.internal.pageSize.getWidth(),height:pdf.internal.pageSize.getHeight(),data:pdf.output('datauristring')}};window.fail=async()=>{try{await makeNameTagPdf([{name:'Missing QR'}]);return false}catch{return true}};window.calls=[];const root=createRoot(document.getElementById('root'));window.nested=()=>root.render(<dialog ref={node=>{if(node&&!node.open)node.showModal()}} onCancel={()=>window.parentCancelled=true}><Tags children={[people[0]]} eventName='JP Test Event' call={async()=>people[0]}/></dialog>);root.render(<Tags children={people} eventName='JP Test Event' call={async url=>{window.calls.push(url);const person=people.find(p=>url.endsWith(p.id));return window.changed?{...person,classroom:'Other room'}:person}}/>);`,resolveDir:process.cwd(),loader:'jsx'},bundle:true,outfile:path.join(dir,'app.js'),define:{'process.env.NODE_ENV':'"production"'}})
await writeFile(path.join(dir,'index.html'),`<html><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="app.css"><div id="root"></div><script src="app.js"></script></html>`)
const server=createServer(async(req,res)=>{try{const file=req.url==='/'?'index.html':req.url.slice(1);res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(await readFile(path.join(dir,file)))}catch{res.statusCode=404;res.end()}}).listen(0,'127.0.0.1')
await new Promise(r=>server.once('listening',r))
try{for(const type of (process.env.JP_TAG_BROWSERS==='chromium'?[chromium]:[chromium,webkit])){
 const browser=await type.launch(type===webkit&&process.env.JP_TAG_WEBKIT_EXECUTABLE?{executablePath:process.env.JP_TAG_WEBKIT_EXECUTABLE}:{})
 try{for(const width of [390,1440]){
  const page=await browser.newPage({viewport:{width,height:900},acceptDownloads:true});await page.goto(`http://127.0.0.1:${server.address().port}`)
  await page.getByRole('button',{name:'Print name tags',exact:true}).click()
  const classroom=page.getByRole('combobox',{name:'Name tag classroom'})
  await classroom.selectOption('Group A');assert.equal(await page.locator('.jnt-people input').count(),1)
  await page.getByRole('button',{name:'Select all shown'}).click()
  const classDownload=page.waitForEvent('download');await page.getByRole('button',{name:'Download PDF'}).click();assert.equal((await classDownload).suggestedFilename(),'JP-name-tags-Group-A.pdf')
  assert.deepEqual(await page.evaluate(()=>window.calls),['/children/one'])
  await classroom.selectOption('Group B');assert.equal(await page.locator('.jnt-people input:checked').count(),0);assert.equal(await page.getByRole('button',{name:'Download PDF'}).isDisabled(),true)
  await page.getByRole('button',{name:'Select all shown'}).click();await page.evaluate(()=>{window.changed=true});await page.getByRole('button',{name:'Download PDF'}).click();await page.getByRole('alert').filter({hasText:'classroom changed'}).waitFor()
  await page.evaluate(()=>{window.changed=false;window.calls=[]});await classroom.selectOption('all')
  await page.getByRole('button',{name:'Select all shown'}).click()
  assert.equal(await page.getByRole('checkbox').count(),4)
  const pdf=await page.evaluate(()=>window.make());if(process.env.JP_TAG_PDF)await writeFile(process.env.JP_TAG_PDF,Buffer.from(pdf.data.split(',')[1],'base64'));assert.ok(pdf.data.length<700000,'Batch PDF should remain compressed');assert.equal(pdf.pages,2);assert.ok(Math.abs(pdf.width-100)<0.01);assert.ok(Math.abs(pdf.height-62)<0.01)
  assert.equal(await page.evaluate(()=>window.fail()),true)
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'Download PDF'}).click();assert.equal((await download).suggestedFilename(),'JP-name-tags.pdf')
  assert.deepEqual(await page.evaluate(()=>window.calls),['/children/one','/children/two'])
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
  await page.evaluate(()=>{window.open=()=>null});const fallback=page.waitForEvent('download');await page.getByRole('button',{name:'Print',exact:true}).click();assert.equal((await fallback).suggestedFilename(),'JP-name-tags.pdf');assert.ok(await page.getByRole('alert').textContent())
  await page.getByRole('button',{name:'Close',exact:true}).click();assert.equal(await page.getByRole('dialog').count(),0)
  await page.evaluate(()=>window.nested());await page.getByRole('button',{name:'Print name tag',exact:true}).click();assert.equal(await page.locator('dialog[open]').count(),2);const nestedDownload=page.waitForEvent('download');await page.locator('.jnt-dialog').getByRole('button',{name:'Download PDF'}).click();await nestedDownload;await page.locator('.jnt-dialog').getByRole('button',{name:'Close',exact:true}).focus();await page.keyboard.press('Escape');assert.equal(await page.locator('dialog[open]').count(),1);assert.equal(await page.evaluate(()=>!!window.parentCancelled),false)
  console.log(`${type.name()} ${width}: Classroom-only selection/download, changed-room guard, PDF layout/compression, nested modal and mobile checks passed`)
  await page.close()
 }}finally{await browser.close()}
}}finally{server.close();await rm(dir,{recursive:true,force:true})}
