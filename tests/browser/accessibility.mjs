// Layout, keyboard operation, measured contrast and 200% effective browser zoom.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,chart,grid,state,waitIds} from './helpers.mjs';
const t=await launch(),{page,dir}=t;
const base=process.env.SITE_URL;
const result=process.env.RESULT_ID || 'browser-guides-one';
const report={};
try {
  await page.setViewportSize({width:1440,height:900});
  await page.goto(`${base}/picker?result=${result}`);
  await page.locator('.picker-grid .ag-row').first().waitFor();await page.waitForURL(base+'/picker');
  const id=await grid(page,api=>api.getDisplayedRowAtIndex(0).data.guide_id);
  const cell=page.locator(`.ag-row[row-id="${id}"] .ag-cell[col-id="selected"]`);
  await cell.focus();await page.keyboard.press('Space');await waitIds(page,[id]);
  report.focus=await cell.evaluate(el=>({outline:getComputedStyle(el).outline,focused:document.activeElement===el}));
  assert(report.focus.focused);assert(report.focus.outline.includes('3px'));
  report.columns=await grid(page,api=>api.getColumnState().filter(c=>['selected','rank','start','end','strand'].includes(c.colId)).map(c=>({id:c.colId,width:c.width})));
  assert(report.columns.every(c=>c.width>=100));
  report.colors=await page.getByRole('button',{name:'Save',exact:true}).evaluate(el=>({background:getComputedStyle(el).backgroundColor,text:getComputedStyle(el).color}));
  const luminance=color=>{
    const c=color.match(/[\d.]+/g).slice(0,3).map(Number).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;});
    return .2126*c[0]+.7152*c[1]+.0722*c[2];
  };
  const a=luminance(report.colors.background),b=luminance(report.colors.text);
  report.contrast=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);assert(report.contrast>=4.5);
  await page.screenshot({path:dir+'/keyboard-focus.png'});
  const before=await chart(page,c=>({width:c.getWidth(),zoom:c.getOption().dataZoom.map(d=>[d.startValue,d.endValue])}));
  await page.getByRole('button',{name:'Navigation',exact:true}).click();
  await page.waitForFunction(w=>{const n=document.querySelector('.picker-track');return n&&getElement(Number(n.id.slice(1))).chart.getWidth()>w+100;},before.width);
  assert.deepEqual(await chart(page,c=>c.getOption().dataZoom.map(d=>[d.startValue,d.endValue])),before.zoom);
  assert.deepEqual((await state(page)).ids,[id]);
  await page.evaluate(()=>scrollTo(0,0));report.trackY=(await page.locator('.picker-track').boundingBox()).y;assert(report.trackY<=600);
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Emulation.setDeviceMetricsOverride',{width:720,height:450,deviceScaleFactor:2,mobile:false});
  await page.waitForFunction(()=>innerWidth===720);
  report.effectiveZoom=await page.evaluate(()=>({width:innerWidth,dpr:devicePixelRatio,scrollWidth:document.documentElement.scrollWidth}));
  assert.equal(report.effectiveZoom.dpr,2);assert(report.effectiveZoom.scrollWidth<=721);
  assert(await page.getByRole('button',{name:'Navigation',exact:true}).isVisible());
  await page.screenshot({path:dir+'/effective-200-percent.png'});
  assert(!t.logs.some(l=>['error','pageerror'].includes(l.type)),JSON.stringify(t.logs));
  report.passed=true;fs.writeFileSync(dir+'/accessibility.json',JSON.stringify(report,null,2));
} finally {await t.close();}
