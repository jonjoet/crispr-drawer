// Run against a picker with an intentionally empty results root.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,upload,download} from './helpers.mjs';
const run=await launch(),{page,dir}=run, report={};
assert(process.env.TABLE_LONG && process.env.TABLE_WIDE,'validated exported tables required');
fs.mkdirSync(`${dir}/downloads`,{recursive:true});
try {
  await page.goto(process.env.PICKER_URL || 'http://127.0.0.1:8504');
  await page.getByText('0 completed guide results.',{exact:false}).waitFor();
  await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
  await page.getByRole('radio',{name:'Imported table',exact:true}).click();
  await upload(page,'Scaffold FASTA','new.fa','>a\nATG\n>b\nC\n>c\nTAA\n');
  await page.getByText('scaffold-1 · 3 fragments · 2 slots',{exact:true}).waitFor();
  for(const layout of ['long','wide']) {
    const source=fs.readFileSync(layout==='long'?process.env.TABLE_LONG:process.env.TABLE_WIDE);
    await upload(page,'Selection table (20 MB)',layout+'.tsv',source);
    await page.getByText('Selection table ready; picker draft unchanged',{exact:true}).waitFor();
    await page.getByText('4 guides · 2 per target · Imported source claims are unverified',{exact:true}).waitFor();
    await download(page,'Build imported-table constructs ZIP',`${dir}/downloads/reimport-${layout}.zip`);
    report[layout]={source:layout==='long'?process.env.TABLE_LONG:process.env.TABLE_WIDE,sourceAvailable:false};
  }
  await page.screenshot({path:`${dir}/source-free-assembly.png`,fullPage:true});
  // One fragment with each end option independently, using the documented one-guide table.
  await page.getByRole('button',{name:'Remove scaffold scaffold-1',exact:true}).click();
  const one=fs.readFileSync(process.env.ONE_GUIDE_TABLE);
  await upload(page,'Selection table (20 MB)','one.tsv',one);
  await page.getByText('Selection table ready; picker draft unchanged',{exact:true}).waitFor();
  await page.getByText('1 guides · 1 per target · Imported source claims are unverified',{exact:true}).waitFor();
  await page.getByLabel('Name for next scaffold',{exact:true}).fill('single');
  await upload(page,'Scaffold FASTA','one.fa','>body\nGATTACA\n');
  await page.getByText('single · 1 fragments · 0 slots',{exact:true}).waitFor();
  await page.getByRole('checkbox',{name:'Leading slot single',exact:true}).click();
  await page.getByText('single · 1 fragments · 1 slots',{exact:true}).waitFor();
  await download(page,'Build imported-table constructs ZIP',`${dir}/downloads/leading-only.zip`);
  await page.getByRole('checkbox',{name:'Leading slot single',exact:true}).click();
  await page.getByText('single · 1 fragments · 0 slots',{exact:true}).waitFor();
  await page.getByRole('checkbox',{name:'Trailing slot single',exact:true}).click();
  await page.getByText('single · 1 fragments · 1 slots',{exact:true}).waitFor();
  await download(page,'Build imported-table constructs ZIP',`${dir}/downloads/trailing-only.zip`);
  assert(!run.logs.some(x=>['error','pageerror'].includes(x.type)),JSON.stringify(run.logs));
  report.passed=true;
} finally {
  fs.writeFileSync(`${dir}/reimport.json`,JSON.stringify(report,null,2));
  await page.screenshot({path:`${dir}/last-page.png`,fullPage:true});
  fs.writeFileSync(`${dir}/last-page.txt`,await page.locator('body').innerText());
  await run.close();
}
