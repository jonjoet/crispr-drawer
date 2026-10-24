import fs from 'node:fs';
import os from 'node:os';
import assert from 'node:assert/strict';
import {launch,select,state,waitIds,chart,canvasClick,target} from './helpers.mjs';
const run=await launch(),{dir}=run;
let page=run.page;
const report={hardware:{cpu:os.cpus()[0].model,cpus:os.cpus().length},browser:run.browser.version(),fixtures:[]};
try {
  for(const [resultId,targetId] of [['cglut-cas12a-tttn-20261022t150407z','CGL_RS03670'],['synthetic-dense','dense']]) {
    if(resultId==='synthetic-dense') {await page.close();page=await run.context.newPage();run.watch(page);}
    const socketFrames=[];let measuring=false,reference='';
    page.on('websocket',ws=>ws.on('framereceived',frame=>{if(measuring){const payload=String(frame.payload);
      socketFrames.push({bytes:Buffer.byteLength(payload),hasFullReference:reference.length>0 && payload.includes(reference)})}}));
    await page.goto(process.env.PICKER_URL || 'http://127.0.0.1:8502');await page.getByText(/completed guide results/).waitFor();
    await select(page,'Completed guide result',resultId);
    const start=performance.now();await page.getByRole('button',{name:'Open result',exact:true}).click();
    await page.waitForSelector('.ag-row');
    await target(page,targetId);
    const loadMs=performance.now()-start;
    const initial=await chart(page,c=>({guides:c.getOption().series[0].data.length,bytes:JSON.stringify(c.getOption()).length}));
    if(resultId==='synthetic-dense') {
      const annotations=await chart(page,c=>c.getOption().series.find(s=>s.id==='annotations').data);
      assert.equal(annotations.length,2);assert(annotations[0].label.includes('<img'));
      await chart(page,c=>{c.dispatchAction({type:'dataZoom',startValue:0,endValue:130});c.dispatchAction({type:'showTip',seriesIndex:3,dataIndex:0})});
      assert.equal(await page.evaluate(()=>window.annotationExecuted),undefined);
      assert.equal(await page.locator('img[src=x]').count(),0);
      report.annotationTextSafe=true;
    }
    const guide=await chart(page,c=>c.getOption().series[0].data[0].guide_id);
    reference=await chart(page,c=>c.getOption().series.find(s=>s.id==='letters').renderItem.toString().match(/"([ACGTN]+)"/)?.[1] || '');
    assert(reference.length>1000);
    await chart(page,c=>{c.messages=[];const original=c.setOption.bind(c);c.setOption=(o,...args)=>{c.messages.push({bytes:JSON.stringify(o).length,keys:Object.keys(o),series:o.series?.map(s=>s.id)});return original(o,...args)}});
    await page.evaluate(()=>{window.pickerFrames={values:[],previous:performance.now(),running:true};
      function tick(now){const f=window.pickerFrames;if(!f.running)return;f.values.push(now-f.previous);f.previous=now;requestAnimationFrame(tick)}requestAnimationFrame(tick)});
    const timings=[];
    measuring=true;
    for(let i=0;i<12;i++) {
      const before=await state(page), expected=before.ids.includes(guide)?[]:[guide];
      // Positioning is outside the measured server round-trip.
      const s=await canvasClick(page,guide);await waitIds(page,expected);
      timings.push(performance.now()-s);
    }
    measuring=false;
    const frame=await page.evaluate(()=>{const f=window.pickerFrames;f.running=false;
      const values=f.values.sort((a,b)=>a-b);return {samples:values.length,median:values[Math.floor(values.length/2)],max:Math.max(...values)}});
    const messages=await chart(page,c=>c.messages);
    const median=[...timings].sort((a,b)=>a-b)[6];
    assert(messages.every(m=>m.keys.join()==='series' && m.series.join()==='selection'));
    assert(socketFrames.length>0 && socketFrames.every(f=>!f.hasFullReference));
    report.fixtures.push({resultId,targetId,loadMs,initial,toggleMs:timings,medianToggleMs:median,frame,messages,socketFrames,meets250ms:median<250});
    assert(median<250,`${resultId} median toggle ${median}ms`);
    await page.screenshot({path:`${dir}/${resultId}.png`,fullPage:true});
  }
  assert(!run.logs.some(x=>['error','pageerror'].includes(x.type)),JSON.stringify(run.logs));
  report.passed=true;
} finally {fs.writeFileSync(`${dir}/performance.json`,JSON.stringify(report,null,2));await run.close();}
