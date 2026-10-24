// Production full-site workflow on isolated writable roots, using actual pinned engines.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {launch,select,chart,grid,target,canvasClick,state,waitIds,download,upload} from './helpers.mjs';
const t=await launch(), {page,dir}=t;
const base=process.env.SITE_URL || 'http://127.0.0.1:8513';
const inputs=path.resolve(dir,'../inputs');
const suffix=process.env.TEST_SUFFIX || 'one';
page.on('dialog',d=>d.accept());
const evidence={};
try {
  await page.setViewportSize({width:1440,height:900});
  await page.goto(base+'/');
  await page.getByText('Prepare a genome, design guides').waitFor();
  await page.screenshot({path:dir+'/home.png',fullPage:true});
  evidence.navigation=[];
  for (const [label,route] of [['Genomes','/genomes'],['Guide Design','/guides'],
      ['Guide Picker','/picker'],['Homarm','/homarm'],['Completed Results','/results'],['Home','/']]) {
    await page.getByRole('complementary').getByRole('link',{name:label,exact:true}).click();
    await page.waitForURL(base+route);
    evidence.navigation.push({label,pathname:new URL(page.url()).pathname});
  }
  await page.goto(base+'/genomes');
  await page.getByRole('button',{name:'Refresh inventory',exact:true}).waitFor();
  await page.waitForTimeout(300);
  if (await page.getByText('No ready genomes are registered yet.',{exact:true}).count()) {
  await upload(page,'Genome FASTA','genome.fa',fs.readFileSync(inputs+'/genome.fa'));
  await page.getByText('genome.fa ·').waitFor();
  await page.getByRole('textbox',{name:'Genome ID',exact:true}).fill('browser-genome');
  await page.getByRole('textbox',{name:'Display name',exact:true}).fill('Browser synthetic genome');
  await page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).click();
  await page.getByText('Published ready genome browser-genome',{exact:true}).waitFor({timeout:120000});
  }
  await page.screenshot({path:dir+'/genomes.png',fullPage:true});
  await page.goto(base+'/guides');
  await upload(page,'Target FASTA','targets.fa',fs.readFileSync(inputs+'/targets.fa'));
  await page.getByText('targets.fa ·').waitFor();
  await upload(page,'Optional target GFF3','annotation.gff3',fs.readFileSync(inputs+'/annotation.gff3'));
  await page.getByText('annotation.gff3 ·').waitFor();
  await page.getByRole('textbox',{name:'Output name',exact:true}).fill('browser-guides-'+suffix);
  await page.getByRole('button',{name:'Design guides',exact:true}).click();
  await page.getByText('Completed browser-guides-'+suffix,{exact:true}).waitFor({timeout:180000});
  await page.waitForFunction(()=>document.querySelectorAll('.q-uploader__file').length===0);
  evidence.consumedUploadFiles=await page.locator('.q-uploader__file').count();
  assert.equal(evidence.consumedUploadFiles,0);
  await page.screenshot({path:dir+'/guides-published.png',fullPage:true});
  await page.getByRole('link',{name:'Open in Guide Picker',exact:true}).click();
  await page.locator('.picker-grid').waitFor();
  await page.waitForURL(base+'/picker');
  const alpha=await grid(page,api=>{let rows=[];api.forEachNode(n=>rows.push(n.data));return rows;});
  evidence.alpha=alpha;
  assert(alpha.some(r=>r.strand==='+') && alpha.some(r=>r.strand==='-'));
  const picked=[];
  for (const strand of ['+','-']) {
    const row=alpha.find(r=>r.strand===strand);
    await canvasClick(page,row.guide_id);picked.push(row.guide_id);await waitIds(page,picked);
  }
  const third=alpha.find(r=>!picked.includes(r.guide_id));
  await canvasClick(page,third.guide_id);picked.push(third.guide_id);await waitIds(page,picked);
  await target(page,'beta');
  const beta=await grid(page,api=>{let rows=[];api.forEachNode(n=>rows.push(n.data));return rows;});
  for (const row of beta.slice(0,3)) {
    await canvasClick(page,row.guide_id);picked.push(row.guide_id);await waitIds(page,picked);
  }
  evidence.ids=picked;
  const before=await state(page);
  await page.getByRole('button',{name:'Save',exact:true}).click();
  await page.getByText('Selection saved',{exact:true}).waitFor();
  evidence.saved=await state(page);assert(!evidence.saved.dirty);
  evidence.result_id='browser-guides-'+suffix;
  await chart(page,c=>c.dispatchAction({type:'dataZoom',startValue:10,endValue:90}));
  const viewport=await chart(page,c=>c.getOption().dataZoom.map(d=>[d.startValue,d.endValue]));
  await page.getByRole('tab',{name:'Review & export',exact:true}).click();
  for (const layout of ['original','long','wide']) {
    await select(page,'Selected-table layout',layout);
    await download(page,'Download selected table ZIP',`${dir}/selection-${layout}.zip`);
  }
  await page.getByRole('tab',{name:'Pick guides',exact:true}).click();
  assert.deepEqual(await chart(page,c=>c.getOption().dataZoom.map(d=>[d.startValue,d.endValue])),viewport);
  await page.getByRole('tab',{name:'Review & export',exact:true}).click();
  await page.getByRole('button',{name:'Locate '+picked[0],exact:true}).click();
  await page.getByRole('tab',{name:'Pick guides',exact:true}).waitFor();
  await page.waitForSelector('.picker-grid .ag-row[row-id^="alpha/"]');
  assert(await grid(page,api=>!!api.getRowNode('alpha/'+api.getDisplayedRowAtIndex(0).data.rank)));
  await page.reload();await page.locator('.picker-grid').waitFor();
  await waitIds(page,picked);const restored=await state(page);
  assert.equal(restored.checksum,evidence.saved.checksum);
  await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
  await upload(page,'Scaffold FASTA','scaffold.fa','>a\nAAA\n>b\nCCC\n>c\nGGG\n>d\nTTT\n');
  await page.getByText('Scaffold ready; picks unchanged',{exact:true}).waitFor();
  await page.getByRole('tab',{name:'Review & export',exact:true}).click();
  await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
  await page.getByText('scaffold-1 · 4 fragments · 3 slots',{exact:true}).waitFor();
  await download(page,'Build constructs ZIP',dir+'/constructs.zip');
  await page.getByRole('tab',{name:'Pick guides',exact:true}).click();
  await page.getByRole('button',{name:'Reset view',exact:true}).click();
  await page.screenshot({path:dir+'/picker-desktop.png',fullPage:true});
  evidence.trackY=(await page.locator('.picker-track').boundingBox()).y;
  assert(evidence.trackY<900,'track begins in visible desktop viewport');
  for(const width of [1024,768]) {
    await page.setViewportSize({width,height:900});await page.waitForTimeout(350);
    await page.screenshot({path:`${dir}/picker-${width}.png`,fullPage:true});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'no page overflow');
  }
  await page.setViewportSize({width:1440,height:900});
  // Browser zoom equivalent: doubled CSS pixel scale checks control reachability at 720 CSS px.
  await page.setViewportSize({width:720,height:450});
  assert(await page.getByRole('button',{name:'Navigation',exact:true}).isVisible());
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.screenshot({path:dir+'/picker-200-percent.png',fullPage:true});
  await page.setViewportSize({width:1440,height:900});
  await page.goto(base+'/homarm');
  await upload(page,'Complete-donor FASTA','donors.fa',fs.readFileSync(inputs+'/donors.fa'));
  await page.getByText('donors.fa ·').waitFor();
  await page.getByRole('textbox',{name:'Output name',exact:true}).fill('browser-homarm-'+suffix);
  await page.getByRole('button',{name:'Run Homarm',exact:true}).click();
  await page.getByText('Completed browser-homarm-'+suffix,{exact:true}).waitFor({timeout:120000});
  await page.getByText('descriptive_query_union_fraction is descriptive').waitFor();
  await page.screenshot({path:dir+'/homarm.png',fullPage:true});
  await download(page,'Validate and download ZIP',dir+'/homarm.zip');
  await page.goto(base+'/results');
  await select(page,'Completed result','browser-guides-'+suffix);
  await page.getByRole('link',{name:'Open in Guide Picker',exact:true}).waitFor();
  await download(page,'Validate and download ZIP',dir+'/guide-result.zip');
  await select(page,'Completed result','browser-homarm-'+suffix);
  await page.getByRole('link',{name:'Open in Guide Picker',exact:true}).waitFor({state:'detached'});
  assert.equal(await page.getByRole('link',{name:'Open in Guide Picker',exact:true}).count(),0);
  await page.screenshot({path:dir+'/results.png',fullPage:true});
  assert(!t.logs.some(l=>l.type==='pageerror'),JSON.stringify(t.logs));
  fs.writeFileSync(dir+'/site.json',JSON.stringify(evidence,null,2));
} catch (error) {
  await page.screenshot({path:dir+'/failure.png',fullPage:true});
  fs.writeFileSync(dir+'/failure.txt',await page.locator('body').innerText());
  throw error;
} finally {await t.close();}
