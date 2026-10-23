// One-shot result navigation after restore: same-result state, dirty replacement and history.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,state,grid,waitIds,checkbox} from './helpers.mjs';
const t=await launch(),{page,dir}=t;
const base=process.env.SITE_URL || 'http://127.0.0.1:8516';
const first=process.env.RESULT_ID || 'browser-guides-three';
const other=process.env.OTHER_RESULT_ID || 'browser-guides-two';
const report={};
try {
  await page.goto(`${base}/picker?result=${first}`);
  await page.locator('.picker-grid .ag-row').first().waitFor();await page.waitForURL(base+'/picker');
  const ids=await grid(page,api=>[api.getDisplayedRowAtIndex(0).data.guide_id,api.getDisplayedRowAtIndex(1).data.guide_id]);
  await checkbox(page,ids[0]);await waitIds(page,[ids[0]]);
  await page.getByRole('button',{name:'Save',exact:true}).click();await page.getByText('Selection saved',{exact:true}).waitFor();
  report.saved=await state(page);
  await page.goto(`${base}/picker?result=${first}`);await page.locator('.picker-grid').waitFor();await page.waitForURL(base+'/picker');
  assert.deepEqual(await state(page),report.saved);
  await checkbox(page,ids[1]);await waitIds(page,ids);
  report.dirty=await state(page);
  await page.goto(`${base}/picker?result=${first}`);await page.locator('.picker-grid').waitFor();await page.waitForURL(base+'/picker');
  assert.deepEqual(await state(page),report.dirty);
  await page.goto(`${base}/picker?result=${other}`);
  await page.getByRole('button',{name:'Keep draft',exact:true}).click();await page.waitForURL(base+'/picker');
  assert.deepEqual(await state(page),report.dirty);
  await page.reload();await page.locator('.picker-grid').waitFor();await waitIds(page,ids);
  assert.deepEqual(await state(page),report.dirty);
  await page.goto(base+'/picker?result=..%2Foutside');await page.waitForURL(base+'/picker');
  await page.getByText('Linked result is not a discovered completed guide result',{exact:true}).waitFor();
  assert.deepEqual(await state(page),report.dirty);
  await page.goBack();await page.locator('.picker-grid').waitFor();assert.deepEqual(await state(page),report.dirty);
  await page.goto(`${base}/picker?result=${other}`);
  await page.getByRole('button',{name:'Discard changes',exact:true}).click();await page.waitForURL(base+'/picker');
  await page.getByText('Result: '+other,{exact:true}).waitFor();assert.deepEqual((await state(page)).ids,[]);
  report.passed=true;fs.writeFileSync(dir+'/links.json',JSON.stringify(report,null,2));
} finally {await t.close();}
