// Fresh top-of-page layout, responsive wrapping, toolbar focus and preserved local picker state.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,chart,grid,state,waitIds} from './helpers.mjs';
const t=await launch(),{page,dir}=t,report={layouts:[]};
const base=process.env.SITE_URL,result=process.env.RESULT_ID||'browser-guides-one';
page.on('dialog',d=>d.accept());
try{
 await page.setViewportSize({width:1440,height:900});
 await page.goto(`${base}/picker?result=${result}`);
 await page.locator('.picker-grid .ag-row').first().waitFor();await page.waitForURL(base+'/picker');
 for(const width of [1440,1024,768]){
  await page.setViewportSize({width,height:900});await page.waitForTimeout(300);
  await page.evaluate(()=>scrollTo(0,0));
  const track=await page.locator('.picker-track').boundingBox();
  const summary=await page.locator('.selection-overview').boundingBox();
  const save=await page.getByRole('button',{name:'Save',exact:true}).boundingBox();
  const layout={width,trackY:track.y,trackHeight:track.height,visibleTrack:Math.min(track.height,900-track.y),summary,save};
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'no page overflow');
  assert((await page.locator('.selection-overview').innerText()).includes('3 guides per target'));
  if(width===1440){
   assert(track.y<=600,'fresh desktop track must be comfortably above the fold');
   assert(layout.visibleTrack/track.height>=.85,'most of the initial track is visible');
   assert(Math.abs(summary.y+summary.height/2-save.y-save.height/2)<2,'summary and actions share one desktop row');
  }
  report.layouts.push(layout);
  await page.screenshot({path:`${dir}/picker-top-${width}.png`});
  await page.locator('.picker-grid').scrollIntoViewIfNeeded();
  await page.screenshot({path:`${dir}/picker-grid-${width}.png`});
 }
 report.columns=await grid(page,api=>api.getColumnState().filter(c=>['selected','rank','start','end','strand'].includes(c.colId)).map(c=>({id:c.colId,width:c.width})));
 assert(report.columns.every(c=>c.width>=100));
 await page.setViewportSize({width:1440,height:900});
 await page.getByRole('button',{name:'Save',exact:true}).focus();await page.keyboard.press('Tab');
 await page.waitForFunction(()=>{const el=document.activeElement;return el?.textContent==='Save as new'&&Number(getComputedStyle(el.querySelector('.q-focus-helper')).opacity)>=.1;});
 report.focus=await page.getByRole('button',{name:'Save as new',exact:true}).evaluate(el=>({focused:document.activeElement===el,focusVisible:el.matches(':focus-visible'),helperOpacity:Number(getComputedStyle(el.querySelector('.q-focus-helper')).opacity)}));
 assert(report.focus.focused&&report.focus.focusVisible&&report.focus.helperOpacity>=.1);
 await page.screenshot({path:dir+'/toolbar-keyboard-focus.png'});
 const id=await grid(page,api=>api.getDisplayedRowAtIndex(0).data.guide_id);
 const cell=page.locator(`.ag-row[row-id="${id}"] .ag-cell[col-id="selected"]`);
 await cell.focus();await page.keyboard.press('Space');await waitIds(page,[id]);
 await page.getByRole('button',{name:'Save',exact:true}).click();await page.getByText('Selection saved',{exact:true}).waitFor();
 const saved=await state(page);assert(!saved.dirty);
 const instance=await chart(page,c=>c.id);
 await chart(page,c=>c.dispatchAction({type:'dataZoom',startValue:0,endValue:300}));
 const zoom=await chart(page,c=>c.getOption().dataZoom.map(d=>[d.startValue,d.endValue]));
 await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
 await page.getByRole('tab',{name:'Pick guides',exact:true}).click();
 assert.equal(await chart(page,c=>c.id),instance);
 assert.deepEqual(await chart(page,c=>c.getOption().dataZoom.map(d=>[d.startValue,d.endValue])),zoom);
 await page.getByRole('button',{name:'Review selection',exact:true}).click();
 await page.getByRole('button',{name:'Locate '+id,exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('[role=tab][aria-selected=true]')?.textContent.toLowerCase().includes('pick guides'));
 assert.equal(await chart(page,c=>c.id),instance);assert.deepEqual(await state(page),saved);
 assert.equal(await page.locator('.selection-toolbar [role=status][aria-live=polite]').count(),1);
 assert(!t.logs.some(l=>['error','pageerror'].includes(l.type)),JSON.stringify(t.logs));
 report.passed=true;
}finally{fs.writeFileSync(dir+'/compact.json',JSON.stringify(report,null,2));await t.close();}
