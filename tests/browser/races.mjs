import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,select,state,waitIds,checkbox} from './helpers.mjs';
const run=await launch(),{page,dir}=run,report={};
const url=process.env.PICKER_URL || 'http://127.0.0.1:8503';
const controls=process.env.PICKER_TEST_CONTROLS;
assert(controls);
async function reached(kind) {
  for(let i=0;i<400;i++) {if(fs.existsSync(`${controls}/${kind}-reached`)) return;await page.waitForTimeout(25);}
  throw new Error('barrier not reached '+kind);
}
async function fresh(p,name) {
  await p.goto(url);await p.getByText(/completed guide results/).waitFor();
  await select(p,'Completed guide result','cglut-cas12a-tttn-20261022t150407z');
  await p.getByLabel('Selection name',{exact:true}).fill(name);
  await p.getByLabel('Guides per target',{exact:true}).fill('3');
  await p.getByRole('button',{name:'Open result',exact:true}).click();await p.waitForSelector('.ag-row');
}
try {
  await fresh(page,'Race acceptance '+Date.now());
  await checkbox(page,'CGL_RS14600/1');await waitIds(page,['CGL_RS14600/1']);
  await page.getByRole('button',{name:'Save',exact:true}).click();await page.getByText('Selection saved',{exact:true}).waitFor();
  const original=await state(page);
  await checkbox(page,'CGL_RS14600/4');await waitIds(page,['CGL_RS14600/1','CGL_RS14600/4']);
  fs.writeFileSync(`${controls}/save-request`,'pause');
  await page.getByRole('button',{name:'Save',exact:true}).click();await reached('save');
  await page.reload();await page.waitForSelector('.ag-row');
  await checkbox(page,'CGL_RS14600/2');await waitIds(page,['CGL_RS14600/1','CGL_RS14600/2','CGL_RS14600/4']);
  const newer=await state(page);assert(newer.dirty);assert.equal(newer.checksum,original.checksum);
  fs.writeFileSync(`${controls}/save-request`,'release');await page.waitForTimeout(500);
  assert.deepEqual(await state(page),newer);
  await page.getByRole('button',{name:'Save',exact:true}).click();
  await page.getByText(/selection changed since it was loaded/).waitFor();
  assert.deepEqual(await state(page),newer);
  await page.getByRole('button',{name:'Save as new',exact:true}).click();await page.getByText('Saved as a new shared record',{exact:true}).waitFor();
  report.reloadSave={original,newer,recovered:await state(page),preservedAfterOldCompletion:true};

  const second=await run.context.newPage();run.watch(second);
  await second.goto(url);await second.getByText(/completed guide results/).waitFor();
  await select(second,'Shared saved record',report.reloadSave.recovered.selection_id.slice(0,8));
  await second.getByRole('button',{name:'Reopen record',exact:true}).click();await second.waitForSelector('.ag-row');
  // Both tabs start from the same checksum; one loses a real guarded save.
  await checkbox(page,'CGL_RS14600/2');await waitIds(page,['CGL_RS14600/1','CGL_RS14600/4']);
  await page.getByRole('button',{name:'Save',exact:true}).click();await page.getByText('Selection saved',{exact:true}).waitFor();
  await checkbox(second,'CGL_RS14600/4');await waitIds(second,['CGL_RS14600/1','CGL_RS14600/2']);
  const loser=await state(second);
  await second.getByRole('button',{name:'Save',exact:true}).click();await second.getByText(/selection changed since it was loaded/).waitFor();
  assert.deepEqual(await state(second),loser);
  await second.getByRole('button',{name:'Save as new',exact:true}).click();await second.getByText('Saved as a new shared record',{exact:true}).waitFor();
  report.tabs={loser,recovered:await state(second)};

  // Pause an old page load, reload that tab, and pick on its new controller.
  fs.writeFileSync(`${controls}/load-request`,'pause');
  await select(page,'Shared saved record',(await state(page)).selection_id.slice(0,8));
  await page.getByRole('button',{name:'Reopen record',exact:true}).click();
  // Pick the current named record first if the chooser has no value after Save as new.
  await page.waitForTimeout(100);
  if(!fs.existsSync(`${controls}/load-reached`)) {
    await select(page,'Shared saved record',(await state(page)).selection_id.slice(0,8));
    await page.getByRole('button',{name:'Reopen record',exact:true}).click();
  }
  await reached('load');
  // Another real browser remains responsive while the I/O worker is paused.
  const other=await run.browser.newContext({viewport:{width:1650,height:1150}});
  const otherPage=await other.newPage();run.watch(otherPage);
  const started=performance.now();await fresh(otherPage,'Responsive browser');
  await checkbox(otherPage,'CGL_RS14600/1');await waitIds(otherPage,['CGL_RS14600/1']);
  report.otherBrowserMs=performance.now()-started;
  await page.reload();await page.waitForSelector('.ag-row');
  await checkbox(page,'CGL_RS14600/2');
  await waitIds(page,['CGL_RS14600/1','CGL_RS14600/2','CGL_RS14600/4']);
  const expected=await state(page);
  fs.writeFileSync(`${controls}/load-request`,'release');await page.waitForTimeout(500);
  assert.deepEqual(await state(page),expected);
  report.lateLoad={expected,preserved:true};
  await page.getByRole('button',{name:'Save as new',exact:true}).click();
  await page.getByText('Saved as a new shared record',{exact:true}).waitFor();
  fs.writeFileSync(`${controls}/export-request`,'pause');
  await page.getByRole('tab',{name:'Review & export',exact:true}).click();
  await page.getByRole('button',{name:'Download selected table ZIP',exact:true}).click();
  await reached('export');
  const toggleStart=performance.now();
  await checkbox(otherPage,'CGL_RS14600/4');
  await waitIds(otherPage,['CGL_RS14600/1','CGL_RS14600/4']);
  report.duringExportToggleMs=performance.now()-toggleStart;
  await page.reload();await page.waitForSelector('.ag-row');
  await checkbox(page,'CGL_RS14600/2');await waitIds(page,['CGL_RS14600/1','CGL_RS14600/4']);
  const afterExportReload=await state(page);
  let staleDownload=false;page.on('download',()=>{staleDownload=true;});
  fs.writeFileSync(`${controls}/export-request`,'release');await page.waitForTimeout(500);
  assert.deepEqual(await state(page),afterExportReload);assert(!staleDownload);
  report.lateExport={preserved:true,downloadSuppressed:true};
  await other.close();await second.close();
  await page.screenshot({path:`${dir}/race-final.png`,fullPage:true});
  assert(!run.logs.some(x=>['error','pageerror'].includes(x.type)),JSON.stringify(run.logs));
  report.passed=true;
} finally {
  for(const kind of ['save','load','export']) {if(fs.existsSync(`${controls}/${kind}-request`)) fs.writeFileSync(`${controls}/${kind}-request`,'release');}
  fs.writeFileSync(`${dir}/races.json`,JSON.stringify(report,null,2));
  fs.writeFileSync(`${dir}/last-page.txt`,await page.locator('body').innerText());
  await run.close();
}
