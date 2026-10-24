// Run before and after actual container replacement, using fresh browser contexts each time.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,select,state,waitIds,download,upload} from './helpers.mjs';
const t=await launch(),{page,dir}=t,report=[];
const base=process.env.PICKER_URL;
const records=JSON.parse(fs.readFileSync(process.env.RECORD_MANIFEST,'utf8'));
try {
  for (const record of records) {
    await page.goto(base);
    await page.getByText(/completed guide results/).waitFor();
    await select(page,'Shared saved record',record.selection_id.slice(0,8));
    await page.getByRole('button',{name:'Reopen record',exact:true}).click();
    await page.locator('.picker-grid .ag-row').first().waitFor();
    await waitIds(page,record.guide_ids);
    const reopened=await state(page);
    await page.getByText('Result: '+record.result_id,{exact:true}).waitFor();
    assert.equal(reopened.checksum,record.checksum);
    assert(!reopened.dirty);
    await page.reload();await page.locator('.picker-grid').waitFor();
    assert.deepEqual(await state(page),reopened);
    for (const layout of ['original','long','wide']) {
      await select(page,'Selected-table layout',layout);
      await download(page,'Download selected table ZIP',`${dir}/${record.selection_id}-${layout}.zip`);
    }
    await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
    const fragments=Array.from({length:record.cap+1},(_,i)=>`>fragment-${i}\nAAA\n`).join('');
    await upload(page,'Scaffold FASTA','replacement.fa',fragments);
    await page.getByText('Scaffold ready; picks unchanged',{exact:true}).waitFor();
    await download(page,'Build constructs ZIP',`${dir}/${record.selection_id}-constructs.zip`);
    report.push(reopened);
  }
  if(process.env.SITE_URL && process.env.HOMARM_ID) {
    await page.goto(process.env.SITE_URL+'/results');
    await select(page,'Completed result',process.env.HOMARM_ID);
    assert.equal(await page.getByRole('link',{name:'Open in Guide Picker',exact:true}).count(),0);
    await download(page,'Validate and download ZIP',dir+'/homarm.zip');
  }
  assert(!t.logs.some(e=>['error','pageerror'].includes(e.type)),JSON.stringify(t.logs));
  fs.writeFileSync(dir+'/replacement.json',JSON.stringify({passed:true,records:report},null,2));
} finally {await t.close();}
