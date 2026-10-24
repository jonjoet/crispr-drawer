// Compatibility launch must strip only the query, preserving its root route across reload/Back.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,state,checkbox,grid,waitIds} from './helpers.mjs';
const t=await launch(),{page,dir}=t,report={};
const base=process.env.PICKER_URL,result=process.env.RESULT_ID||'cglut-cas12a-tttn-20261022t150407z';
page.on('dialog',d=>d.accept());
try{
 await page.goto(base+'/');await page.getByText(/completed guide results/).waitFor();
 await page.goto(base+'/?result='+result);await page.locator('.picker-grid .ag-row').first().waitFor();
 await page.waitForFunction(()=>!location.search);
 report.afterLink=page.url();
 const response=await page.reload();report.reloadStatus=response.status();
 assert.equal(report.reloadStatus,200,'picker-only linked result must reload without a 404');
 assert.equal(new URL(page.url()).pathname,'/');await page.locator('.picker-grid').waitFor();
 const id=await grid(page,api=>api.getDisplayedRowAtIndex(0).data.guide_id);
 await checkbox(page,id);await waitIds(page,[id]);const before=await state(page);
 await page.goBack();await page.locator('.picker-grid').waitFor();await waitIds(page,[id]);
 assert.deepEqual(await state(page),before);assert.equal(new URL(page.url()).pathname,'/');
 report.passed=true;
}finally{fs.writeFileSync(dir+'/picker-only-link.json',JSON.stringify(report,null,2));await t.close();}
