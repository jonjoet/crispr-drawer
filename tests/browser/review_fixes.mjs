// Source-free preview and busy end-slot regressions; use race_app.py's refresh barrier.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,upload,download} from './helpers.mjs';

const run=await launch(),{page,dir}=run, report={};
const controls=process.env.PICKER_TEST_CONTROLS;
assert(controls,'PICKER_TEST_CONTROLS required');
const request=`${controls}/refresh-request`;
const source=new URL('../../examples/guide-selections/',import.meta.url);
const flags=async()=>({
  leading:await page.getByRole('checkbox',{name:'Leading slot scaffold-1',exact:true}).isChecked(),
  trailing:await page.getByRole('checkbox',{name:'Trailing slot scaffold-1',exact:true}).isChecked(),
});
async function lateEdit(name,value) {
  // A real Vue event models a change already in flight when disable reaches the browser.
  await page.getByRole('checkbox',{name,exact:true}).evaluate((node,value)=>
    getElement(Number(node.id.slice(1))).$emit('update:model-value',value),value);
  await page.waitForTimeout(150);
}
try {
  await page.goto(process.env.PICKER_URL);
  await page.getByText('0 completed guide results.',{exact:false}).waitFor();
  await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
  await page.getByRole('radio',{name:'Imported table',exact:true}).click();
  await upload(page,'Selection table (20 MB)','one-guide.tsv',fs.readFileSync(new URL('one-guide.tsv',source)));
  await page.getByText('Selection table ready; picker draft unchanged',{exact:true}).waitFor();
  await upload(page,'Scaffold FASTA','single.fa','>body\nGATTACA\n');
  await page.getByText('scaffold-1 · 1 fragments · 0 slots',{exact:true}).waitFor();
  await page.getByRole('checkbox',{name:'Leading slot scaffold-1',exact:true}).click();
  await page.getByText('scaffold-1 · 1 fragments · 1 slots',{exact:true}).waitFor();
  await page.getByRole('tab',{name:'Pick guides',exact:true}).click();
  fs.writeFileSync(request,'pause');
  await page.getByRole('button',{name:'Refresh results and records',exact:true}).click();
  for(let i=0;i<200&&!fs.existsSync(`${controls}/refresh-reached`);i++)await page.waitForTimeout(25);
  assert(fs.existsSync(`${controls}/refresh-reached`),'refresh worker reached barrier');
  const leading=page.getByRole('checkbox',{name:'Leading slot scaffold-1',exact:true});
  // The worker barrier can arrive before NiceGUI's queued UI update reaches Chromium.
  for(let i=0;i<80&&await leading.isEnabled();i++)await page.waitForTimeout(25);
  report.busyDisabled=!(await leading.isEnabled());
  // Pointer attempts must not edit disabled controls.
  await leading.click({force:true});
  await page.getByRole('checkbox',{name:'Trailing slot scaffold-1',exact:true}).click({force:true});
  await lateEdit('Leading slot scaffold-1',false);
  await lateEdit('Trailing slot scaffold-1',true);
  report.busyFlags=await flags();
  await page.screenshot({path:`${dir}/busy.png`,fullPage:true});
  fs.writeFileSync(request,'release');
  await page.waitForFunction(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='Refresh results and records')?.disabled===false);
  report.afterBusyFlags=await flags();
  await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
  await page.getByRole('radio',{name:'Imported table',exact:true}).click();
  await download(page,'Build imported-table constructs ZIP',`${dir}/busy-constructs.zip`);
  // Legitimate edits after the worker completes must affect both display and output.
  if(!(await flags()).leading)await leading.click();
  if((await flags()).trailing)await page.getByRole('checkbox',{name:'Trailing slot scaffold-1',exact:true}).click();
  await page.waitForTimeout(100);
  await leading.click();
  await page.getByRole('checkbox',{name:'Trailing slot scaffold-1',exact:true}).click();
  await page.waitForTimeout(150);
  report.legitimateFlags=await flags();
  await download(page,'Build imported-table constructs ZIP',`${dir}/trailing-constructs.zip`);
  const lines=fs.readFileSync(new URL('long.tsv',source),'utf8').trimEnd().split('\n');
  const shuffled=[lines[0],lines[4],lines[2],lines[3],lines[1]].join('\n')+'\n';
  fs.writeFileSync(`${dir}/shuffled-long.tsv`,shuffled);
  report.previews={};
  for(const [layout,content] of [['long',shuffled],['wide',fs.readFileSync(new URL('wide.tsv',source))]]) {
    await upload(page,'Selection table (20 MB)',`${layout}.tsv`,content);
    await page.getByText('4 guides · 2 per target',{exact:false}).waitFor();
    await page.waitForTimeout(150);
    report.previews[layout]=await page.locator('.import-preview').evaluateAll(nodes=>nodes.map(node=>({
      headings:[...node.querySelectorAll('.import-target')].map(n=>n.textContent),
      rows:[...node.querySelectorAll('tbody tr')].map(row=>[...row.querySelectorAll('td')].map(cell=>cell.textContent)),
    })));
    await page.screenshot({path:`${dir}/preview-${layout}.png`,fullPage:true});
  }
  const expectedRows=[['1','alpha/2','ACGTCAGATCGTACGATCAGT'],['2','alpha/1','GACTACGTCAGATGCATCGAT'],['1','beta/2','ACGTCAGATCGTACGATCAGT'],['2','beta/1','GACTACGTCAGATGCATCGAT']];
  assert.equal(report.busyDisabled,true);
  assert.deepEqual(report.busyFlags,{leading:true,trailing:false});
  assert.deepEqual(report.afterBusyFlags,report.busyFlags);
  assert.deepEqual(report.legitimateFlags,{leading:false,trailing:true});
  for(const preview of Object.values(report.previews)) {
    assert.equal(preview.length,1,'one visible read-only preview');
    assert.deepEqual(preview[0].headings,['alpha · target 1','beta · target 2']);
    assert.deepEqual(preview[0].rows,expectedRows);
  }
  assert(!run.logs.some(log=>log.type==='pageerror'||log.type==='error'),JSON.stringify(run.logs));
  report.passed=true;
} finally {
  if(fs.existsSync(request))fs.writeFileSync(request,'release');
  fs.writeFileSync(`${dir}/observations.json`,JSON.stringify(report,null,2));
  fs.writeFileSync(`${dir}/last-page.txt`,await page.locator('body').innerText());
  await run.close();
}
