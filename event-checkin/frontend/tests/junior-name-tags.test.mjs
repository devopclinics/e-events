import {build} from 'esbuild'
import {chromium,webkit,expect} from '@playwright/test'
import {mkdtemp,readFile,writeFile,rm,mkdir} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import path from 'node:path'
import {createServer} from 'node:http'
import assert from 'node:assert/strict'
import {NAME_TAG_LAYOUTS,nameTagGeometry,nameTagClassroom} from '../src/utils/juniorNameTags.mjs'

assert.equal(NAME_TAG_LAYOUTS.length,4)
assert.throws(()=>nameTagGeometry('E'),/valid name-tag layout/)
assert.throws(()=>nameTagGeometry('A','unknown'),/paper size/)
assert.deepEqual(nameTagClassroom({classroom:'Group D - Class 1, Ages 7–8 (Chamber)'}),{primary:'Group D - Class 1',secondary:'Ages 7–8 (Chamber)'})
const out=process.env.JP_TAG_ARTIFACT_DIR
if(out)await mkdir(out,{recursive:true})
const dir=await mkdtemp(path.join(tmpdir(),'jp-name-tags-'))
const fixture=`
import React from 'react';import{createRoot}from'react-dom/client';
import Tags from './src/components/JuniorNameTags';
import{makeNameTagPdf,renderNameTag}from './src/utils/juniorNameTags.mjs';
import badge from './src/assets/junior-name-tag-preview-qr.png';
const people=[{id:'one',name:'Amínah Example',reference:'ME-4677',classroom:'Group A',age_group:'Ages 7–8 · Chamber',badge_data_url:badge},{id:'two',name:'A very long participant full name for layout verification',reference:'ME-4678',classroom:'Group B',badge_data_url:badge}];
window.pdf=async options=>{
 const words=[],original=CanvasRenderingContext2D.prototype.fillText;
 CanvasRenderingContext2D.prototype.fillText=function(value,...args){words.push(value);return original.call(this,value,...args)};
 try{const pdf=await makeNameTagPdf(people,{eventName:'JP Test Event',...options});return{pages:pdf.getNumberOfPages(),width:pdf.internal.pageSize.getWidth(),height:pdf.internal.pageSize.getHeight(),data:pdf.output('datauristring'),words}}finally{CanvasRenderingContext2D.prototype.fillText=original}
};
window.render=async options=>{const canvas=await renderNameTag(people[0],{eventName:'JP Test Event',...options});const pixels=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;let red=0,black=0;for(let i=0;i<pixels.length;i+=4){if(pixels[i]>100&&pixels[i]>pixels[i+1]+50&&pixels[i]>pixels[i+2]+30)red++;if(pixels[i]<20&&pixels[i+1]<20&&pixels[i+2]<20)black++}return{data:canvas.toDataURL(),red,black}};
window.fail=async()=>{try{await makeNameTagPdf([{name:'Missing QR'}]);return false}catch{return true}};
window.withoutQR=async()=>{const pdf=await makeNameTagPdf([{name:'No badge yet'}],{qr:false});return pdf.getNumberOfPages()};
window.calls=[];const root=createRoot(document.getElementById('root'));
window.nested=()=>root.render(<dialog ref={node=>{if(node&&!node.open)node.showModal()}} onCancel={()=>window.parentCancelled=true}><Tags children={[people[0]]} eventName='JP Test Event' call={async()=>people[0]}/></dialog>);
root.render(<Tags children={people} eventName='JP Test Event' call={async url=>{window.calls.push(url);const person=people.find(p=>url.endsWith(p.id));return window.changed?{...person,classroom:'Other room'}:person}}/>);
`
await build({jsx:'automatic',nodePaths:process.env.NODE_PATH?.split(path.delimiter)||[],stdin:{contents:fixture,resolveDir:process.cwd(),loader:'jsx'},loader:{'.png':'dataurl'},bundle:true,outfile:path.join(dir,'app.js'),define:{'process.env.NODE_ENV':'"production"'}})
await writeFile(path.join(dir,'index.html'),`<html><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="app.css"><div id="root"></div><script src="app.js"></script></html>`)
const server=createServer(async(req,res)=>{try{const file=req.url==='/'?'index.html':req.url.slice(1);res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(await readFile(path.join(dir,file)))}catch{res.statusCode=404;res.end()}}).listen(0,'127.0.0.1')
await new Promise(resolve=>server.once('listening',resolve))
try{for(const type of (process.env.JP_TAG_BROWSERS==='chromium'?[chromium]:[chromium,webkit])){
 const browser=await type.launch(type===webkit&&process.env.JP_TAG_WEBKIT_EXECUTABLE?{executablePath:process.env.JP_TAG_WEBKIT_EXECUTABLE}:{})
 try{for(const width of [390,1440]){
  const errors=[],page=await browser.newPage({viewport:{width,height:950},acceptDownloads:true})
  page.on('pageerror',error=>errors.push(error.message))
  await page.goto(`http://127.0.0.1:${server.address().port}`)
  await page.getByRole('button',{name:'Print name tags',exact:true}).click()
  assert.equal(await page.getByRole('radio').count(),4)
  await expect(page.getByRole('radio',{name:/^A · Name first/})).toBeChecked()
  for(const layout of ['B','C','D','A']){
   const previous=await page.locator('.jnt-preview img').getAttribute('src').catch(()=>null)
   await page.getByRole('radio',{name:new RegExp('^'+layout+' ·')}).check()
   await expect(page.getByAltText('Layout '+layout+' preview with sample details')).toBeVisible()
   if(previous)await expect(page.locator('.jnt-preview img')).not.toHaveAttribute('src',previous)
   const ratio=await page.locator('.jnt-preview img').evaluate(img=>img.naturalWidth/img.naturalHeight)
   assert.equal(ratio>1,layout!=='D')
  }
  assert.deepEqual(await page.evaluate(()=>window.calls),[],'Preview must not fetch child records')
  const classroom=page.getByRole('combobox',{name:'Name tag classroom'})
  await classroom.selectOption('Group A');assert.equal(await page.locator('.jnt-people input').count(),1)
  await page.getByRole('button',{name:'Select all shown'}).click()
  const classDownload=page.waitForEvent('download');await page.getByRole('button',{name:'Download PDF'}).click()
  assert.equal((await classDownload).suggestedFilename(),'JP-name-tags-A-Group-A.pdf')
  assert.deepEqual(await page.evaluate(()=>window.calls),['/children/one'])
  await page.getByRole('radio',{name:/^D · Portrait badge/}).check()
  await page.getByRole('combobox',{name:'Name tag paper'}).selectOption('card')
  const previousPreview=await page.locator('.jnt-preview img').getAttribute('src')
  await page.getByRole('combobox',{name:'Name tag colours'}).selectOption('black')
  await expect(page.locator('.jnt-preview img')).not.toHaveAttribute('src',previousPreview)
  await expect(page.locator('.jnt-preview img')).toBeVisible()
  const redPreviewPixels=await page.locator('.jnt-preview img').evaluate(img=>{const canvas=document.createElement('canvas');canvas.width=img.naturalWidth;canvas.height=img.naturalHeight;const ctx=canvas.getContext('2d');ctx.drawImage(img,0,0);const pixels=ctx.getImageData(0,0,canvas.width,canvas.height).data;let red=0;for(let i=0;i<pixels.length;i+=4)if(pixels[i]>100&&pixels[i]>pixels[i+1]+50&&pixels[i]>pixels[i+2]+30)red++;return red})
  assert.equal(redPreviewPixels,0,'Monochrome preview must follow the selected print colours')
  const exactDownload=page.waitForEvent('download');await page.getByRole('button',{name:'Download PDF'}).click();const exact=await exactDownload
  assert.equal(exact.suggestedFilename(),'JP-name-tags-D-Group-A.pdf')
  const exactPdf=await readFile(await exact.path());const box=exactPdf.toString('latin1').match(/\/MediaBox \[([^\]]+)\]/)[1].trim().split(/\s+/).map(Number)
  assert.ok(Math.abs((box[2]-box[0])*25.4/72-53.98)<.01);assert.ok(Math.abs((box[3]-box[1])*25.4/72-85.6)<.01)
  await page.getByRole('radio',{name:/^A · Name first/}).check();await page.getByRole('combobox',{name:'Name tag paper'}).selectOption('brother');await page.getByRole('combobox',{name:'Name tag colours'}).selectOption('red-black')
  await classroom.selectOption('Group B');assert.equal(await page.locator('.jnt-people input:checked').count(),0)
  await expect(page.getByRole('button',{name:'Download PDF'})).toBeDisabled()
  await page.getByRole('button',{name:'Select all shown'}).click();await page.evaluate(()=>{window.changed=true})
  await page.getByRole('button',{name:'Download PDF'}).click();await page.getByRole('alert').filter({hasText:'classroom changed'}).waitFor()
  await page.evaluate(()=>{window.changed=false;window.calls=[]});await classroom.selectOption('all')
  await page.getByRole('button',{name:'Select all shown'}).click()
  if(width===390){for(const layout of ['A','B','C','D']){
   for(const colours of ['red-black','black']){
    const image=await page.evaluate(options=>window.render(options),{layout,colours})
    assert.ok(image.black>0);assert.equal(image.red>0,colours==='red-black')
    if(out&&type===chromium&&colours==='red-black')await writeFile(path.join(out,`layout-${layout}.png`),Buffer.from(image.data.split(',')[1],'base64'))
    for(const output of ['brother','card']){
     const pdf=await page.evaluate(options=>window.pdf(options),{layout,colours,output})
     const geometry=nameTagGeometry(layout,output)
     assert.equal(pdf.pages,2);assert.ok(Math.abs(pdf.width-geometry.pageWidth)<.01);assert.ok(Math.abs(pdf.height-geometry.pageHeight)<.01)
     assert.ok(pdf.data.length<700000,'Two-card PDF should stay compressed')
     assert.ok(pdf.words.includes('ME-4677')&&pdf.words.includes('Amínah'));assert.equal(pdf.words.includes('DEMO-001'),false,'Printed data must not be replaced by preview sample')
     if(out&&type===chromium&&colours==='red-black')await writeFile(path.join(out,`layout-${layout}-${output}.pdf`),Buffer.from(pdf.data.split(',')[1],'base64'))
    }
   }
  }}
  assert.equal(await page.evaluate(()=>window.fail()),true)
  assert.equal(await page.evaluate(()=>window.withoutQR()),1)
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'Download PDF'}).click()
  assert.equal((await download).suggestedFilename(),'JP-name-tags-A.pdf')
  assert.deepEqual(await page.evaluate(()=>window.calls),['/children/one','/children/two'])
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
  const modal=page.locator('.jnt-dialog');assert.equal(await modal.evaluate(node=>node.scrollWidth<=node.clientWidth+1),true)
  await page.evaluate(()=>{window.open=()=>null});const fallback=page.waitForEvent('download')
  await page.getByRole('button',{name:'Print',exact:true}).click();assert.equal((await fallback).suggestedFilename(),'JP-name-tags-A.pdf')
  assert.ok(await page.getByRole('alert').textContent())
  await page.getByRole('button',{name:'Close',exact:true}).click()
  await page.evaluate(()=>window.nested());await page.getByRole('button',{name:'Print name tag',exact:true}).click()
  assert.equal(await page.locator('dialog[open]').count(),2)
  const nested=page.waitForEvent('download');await modal.getByRole('button',{name:'Download PDF'}).click();await nested
  await modal.getByRole('button',{name:'Close',exact:true}).focus();await page.keyboard.press('Escape')
  assert.equal(await page.locator('dialog[open]').count(),1);assert.equal(await page.evaluate(()=>!!window.parentCancelled),false)
  assert.deepEqual(errors,[])
  console.log(`${type.name()} ${width}: A–D previews, classroom batches, size/colour matrix, real text, missing QR, popup fallback and nested dialog passed`)
  await page.close()
 }}finally{await browser.close()}
}}finally{server.close();await rm(dir,{recursive:true,force:true})}
