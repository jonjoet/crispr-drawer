// One normal picker flow, without a timing or deployment benchmark.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,select,state,waitIds,chart,grid} from './helpers.mjs';

const run=await launch(),{page,dir}=run,report={};
try {
  await page.goto(process.env.PICKER_URL);
  await page.getByText(/completed guide results/).waitFor();
  await select(page,'Completed guide result',process.env.RESULT_ID || 'cglut-cas12a-tttn-20261022t150407z');
  await page.getByLabel('Selection name',{exact:true}).fill('Fast-read smoke');
  await page.getByLabel('Guides per target',{exact:true}).fill('1');
  await page.getByRole('button',{name:'Open result',exact:true}).click();
  await page.waitForSelector('.picker-grid .ag-row');
  await page.getByText('Choose individual guides in the track or Selected column',{exact:true}).waitFor();
  const id=await grid(page,api=>api.getDisplayedRowAtIndex(0).data.guide_id);
  await page.locator(`.ag-row[row-id="${id}"] .ag-cell[col-id="selected"] input[type=checkbox]`).click({force:true});
  await waitIds(page,[id]);
  await page.waitForFunction(id=>{
    const node=document.querySelector('.picker-track');
    return getElement(Number(node.id.slice(1))).chart.getOption().series.find(s=>s.id==='selection').data.some(g=>g.guide_id===id);
  },id);
  await page.getByRole('button',{name:'Save',exact:true}).click();
  await page.getByText('Selection saved',{exact:true}).waitFor();
  report.saved=await state(page);assert(report.saved.checksum&&!report.saved.dirty);
  await page.reload();await page.waitForSelector('.picker-grid .ag-row');await waitIds(page,[id]);
  await select(page,'Shared saved record',report.saved.selection_id.slice(0,8));
  await page.getByRole('button',{name:'Reopen record',exact:true}).click();
  await page.getByText('Choose individual guides in the track or Selected column',{exact:true}).waitFor();
  await waitIds(page,[id]);report.reopened=await state(page);
  assert.deepEqual(report.reopened,report.saved);
  await page.waitForFunction(id=>{
    const node=document.querySelector('.picker-track');
    return getElement(Number(node.id.slice(1))).chart.getOption().series.find(s=>s.id==='selection').data.some(g=>g.guide_id===id);
  },id);
  report.overlay=await chart(page,c=>c.getOption().series.find(s=>s.id==='selection').data.map(g=>g.guide_id));
  assert.deepEqual(report.overlay,[id]);
  await page.screenshot({path:`${dir}/open-save.png`,fullPage:true});
  assert(!run.logs.some(e=>['error','pageerror'].includes(e.type)),JSON.stringify(run.logs));
  report.passed=true;
} finally {
  fs.writeFileSync(`${dir}/open-save.json`,JSON.stringify(report,null,2));await run.close();
}
