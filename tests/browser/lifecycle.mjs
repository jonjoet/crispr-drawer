// Operation ownership across actual browser reload, copied-tab storage, navigation and disconnect.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,upload} from './helpers.mjs';
const t=await launch(),{page,context,dir}=t;
const base=process.env.SITE_URL||'http://127.0.0.1:8515';
page.on('dialog',d=>d.accept());
async function untilFile(name) {
  for(let i=0;i<200;i++){if(fs.existsSync(dir+'/'+name))return;await new Promise(r=>setTimeout(r,25));}
  throw Error('Missing '+name);
}
try {
  await page.goto(base+'/genomes');
  await upload(page,'Genome FASTA','genome.fa','>chr\nACGTACGT\n');
  await page.getByText('genome.fa ·').waitFor();
  await page.getByRole('textbox',{name:'Genome ID',exact:true}).fill('reload');
  await page.getByRole('textbox',{name:'Display name',exact:true}).fill('Reload test');
  await page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).click();
  await untilFile('started-reload.json');
  const originalStorage=await page.evaluate(()=>Object.fromEntries(Object.entries(sessionStorage)));
  // Copy the exact browser sessionStorage into a new page (the browser's Duplicate-tab semantics).
  const duplicate=await context.newPage();duplicate.on('dialog',d=>d.accept());
  await duplicate.addInitScript(data=>{for(const [key,value]of Object.entries(data))sessionStorage.setItem(key,value);},originalStorage);
  await duplicate.goto(base+'/genomes');
  await duplicate.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).waitFor();
  assert(await duplicate.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).isEnabled());
  assert.equal(await duplicate.getByText('No file uploaded',{exact:true}).count(),2);
  await page.reload();
  await page.getByText('Work is active in this tab').waitFor();
  assert(!await page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).isEnabled());
  await duplicate.close();
  assert(!await page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).isEnabled());
  const uploaderBefore=await page.locator('.q-uploader').first().evaluate(el=>getElement(Number(el.id.slice(1))).$props.url);
  await context.setOffline(true);await page.waitForTimeout(300);await context.setOffline(false);
  await page.waitForFunction(old=>{const node=document.querySelector('.q-uploader');return node && getElement(Number(node.id.slice(1))).$props.url!==old;},uploaderBefore);
  await page.getByText('Work is active in this tab').waitFor();
  assert(!await page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).isEnabled());
  await page.goto(base+'/guides');
  await page.getByText('Work is active in this tab').waitFor();
  assert(!await page.getByRole('button',{name:'Design guides',exact:true}).isEnabled());
  fs.writeFileSync(dir+'/release-reload','finish');
  await untilFile('finished-reload');
  await page.waitForTimeout(200);
  assert(await page.getByRole('button',{name:'Design guides',exact:true}).isEnabled());
  await page.getByText('Operation finished; check inventory or Completed Results before another submission',{exact:true}).waitFor();
  await page.goto(base+'/genomes');
  await page.getByRole('button',{name:'Refresh inventory',exact:true}).waitFor();
  assert(await page.getByText('Reload test',{exact:true}).count());
  // A disconnect leaves the worker alive until actual completion.
  await upload(page,'Genome FASTA','disconnect.fa','>chr\nACGTACGT\n');
  await page.getByText('disconnect.fa ·').waitFor();
  await page.getByRole('textbox',{name:'Genome ID',exact:true}).fill('disconnect');
  await page.getByRole('textbox',{name:'Display name',exact:true}).fill('Disconnect test');
  await page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).click();
  await untilFile('started-disconnect.json');
  await page.close();
  fs.writeFileSync(dir+'/release-disconnect','finish');
  await untilFile('finished-disconnect');
  const check=await context.newPage();await check.goto(base+'/genomes');
  await check.getByText('Disconnect test',{exact:true}).waitFor();
  assert(!t.logs.some(l=>l.type==='pageerror'));
  fs.writeFileSync(dir+'/lifecycle.json',JSON.stringify({reload:true,reconnect:true,copiedTab:true,navigation:true,disconnect:true}));
} finally {await t.close();}
