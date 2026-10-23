// Rejected inputs, empty/partial exports and durable reopen after an external app restart.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,select,state,waitIds,checkbox,upload,download} from './helpers.mjs';
const run=await launch(),{page,dir}=run,report={};
fs.mkdirSync(`${dir}/downloads`,{recursive:true});
try {
  await page.goto(process.env.PICKER_URL || 'http://127.0.0.1:8506');
  await page.getByText(/completed guide results/).waitFor();
  if(process.env.REOPEN_SELECTION_ID) {
    assert.equal(await page.locator('[data-draft]').count(),0,'server restart has no unsaved draft');
    await select(page,'Shared saved record',process.env.REOPEN_SELECTION_ID.slice(0,8));
    await page.getByRole('button',{name:'Reopen record',exact:true}).click();
    await page.waitForSelector('.ag-row');await waitIds(page,['CGL_RS14600/1']);
    report.reopened=await state(page);assert(!report.reopened.dirty);
    assert.equal(report.reopened.selection_id,process.env.REOPEN_SELECTION_ID);
    report.restartPassed=true;
  } else {
    await page.getByText('Result broken-result:',{exact:false}).waitFor();
    await page.getByText('Result symlink-result:',{exact:false}).waitFor();
    await select(page,'Completed guide result','cglut-cas12a-tttn-20261022t150407z');
    const name='Plain text <img src=x onerror=window.pickerInjected=true>';
    await page.getByLabel('Selection name',{exact:true}).fill(name);
    await page.getByLabel('Guides per target',{exact:true}).fill('2');
    await page.getByRole('button',{name:'Open result',exact:true}).click();
    await page.waitForSelector('.ag-row');
    assert.equal(await page.locator('img[src=x]').count(),0);
    assert.equal(await page.evaluate(()=>window.pickerInjected),undefined);
    await page.getByRole('button',{name:'Save',exact:true}).click();
    await page.getByText('Selection saved',{exact:true}).waitFor();
    await download(page,'Download selected table ZIP',`${dir}/downloads/empty.zip`);
    assert.deepEqual((await state(page)).ids,[]);
    await checkbox(page,'CGL_RS14600/1');await waitIds(page,['CGL_RS14600/1']);
    await page.getByRole('button',{name:'Save',exact:true}).click();
    await page.getByText('Selection saved',{exact:true}).waitFor();
    await download(page,'Download selected table ZIP',`${dir}/downloads/partial.zip`);
    const before=await state(page);
    await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
    await page.getByLabel('Name for next scaffold',{exact:true}).fill('../../escape');
    await upload(page,'Scaffold FASTA','../../escape.fa','>a\nA\n>b\nC\n>c\nG\n');
    await page.getByText(/genome ID must be 1-64 lowercase/).waitFor();
    await page.getByLabel('Name for next scaffold',{exact:true}).fill('valid');
    await upload(page,'Scaffold FASTA','evil.fa','>a\n<script>window.pickerInjected=true</script>\n');
    await page.getByText('sequence must be nonempty uppercase IUPAC DNA',{exact:true}).waitFor();
    await upload(page,'Scaffold FASTA','large.fa',Buffer.alloc(2_000_001,65));
    await page.getByText('Scaffold upload rejected by size limit',{exact:true}).waitFor();
    await upload(page,'Scaffold FASTA','valid.fa','>a\nA\n>b\nC\n>c\nG\n');
    await page.getByText('valid · 3 fragments · 2 slots',{exact:true}).waitFor();
    let downloaded=false;page.on('download',()=>{downloaded=true;});
    await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
    await page.getByRole('button',{name:'Build constructs ZIP',exact:true}).click();
    await page.getByText('incomplete assembly: target CGL_RS14600: 1/2 guides',{exact:true}).waitFor();
    assert(!downloaded);assert.deepEqual(await state(page),before);
    await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
    await page.getByRole('radio',{name:'Imported table',exact:true}).click();
    const lines=fs.readFileSync(process.env.TABLE_LONG,'utf8').trimEnd().split('\n');
    const ordinal=lines[0].split('\t').indexOf('guide_order');
    const row=lines[1].split('\t');row[ordinal]='9'.repeat(5000);lines[1]=row.join('\t');
    await upload(page,'Selection table (20 MB)','huge-integer.tsv',lines.join('\n')+'\n');
    await page.getByText('guide order must be an integer >= 1',{exact:true}).waitFor();
    assert(!(await page.locator('body').innerText()).includes('Traceback'));
    assert.deepEqual(await state(page),before);
    assert.equal(await page.evaluate(()=>window.pickerInjected),undefined);
    report.saved=before;
    report.checks=['corrupt and symlink results do not hide usable results','plain-text name cannot execute markup','empty and partial table ZIPs','unsafe scaffold name rejected','markup DNA rejected','oversized upload widget rejects','incomplete constructs rejected without download','oversized imported ordinal is actionable without traceback','draft unchanged on failures'];
    report.passed=true;
  }
  assert(!run.logs.some(x=>['error','pageerror'].includes(x.type)),JSON.stringify(run.logs));
} finally {
  fs.writeFileSync(`${dir}/failures.json`,JSON.stringify(report,null,2));
  await page.screenshot({path:`${dir}/last-page.png`,fullPage:true});
  fs.writeFileSync(`${dir}/last-page.txt`,await page.locator('body').innerText());
  await run.close();
}
