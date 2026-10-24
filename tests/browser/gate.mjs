// Run with RUN_DIR, PICKER_URL and an installed PLAYWRIGHT_MODULE; no frontend build.
import fs from 'node:fs';
import os from 'node:os';
import assert from 'node:assert/strict';
const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || '/home/qbk/qbk-code/node_modules/playwright-core/index.mjs');
const dir=process.env.RUN_DIR;
if(!dir || !fs.existsSync(`${dir}/RUN.txt`)) throw new Error('RUN_DIR with RUN.txt required');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || '/home/qbk/.cache/ms-playwright/chromium-1246/chrome-linux64/chrome',headless:true});
const page=await browser.newPage({viewport:{width:1500,height:1000}}), consoleLog=[], report={};
page.on('console',m=>consoleLog.push({type:m.type(),text:m.text()}));
page.on('pageerror',e=>consoleLog.push({type:'pageerror',text:e.message}));
const chartExpr="getElement(Number(document.querySelector('.picker-track').id.slice(1))).chart";
const chart=(fn,arg)=>page.evaluate(({expr,fn,arg})=>Function('c','arg',`return (${fn})(c,arg)`)(eval(expr),arg),{expr:chartExpr,fn:fn.toString(),arg});
try {
  const url=process.env.PICKER_URL || 'http://127.0.0.1:8502';
  for(let i=0;i<40;i++) {
    try {await page.goto(url);break;} catch(e) {if(i===39) throw e;await page.waitForTimeout(500);}
  }
  await page.waitForSelector('.picker-track canvas');
  await page.waitForTimeout(500);
  report.runtime={browser:browser.version(),cpu:os.cpus()[0].model,cpus:os.cpus().length};
  report.initial=await chart(c=>({guides:c.getOption().series[0].data,renderItem:typeof c.getOption().series[0].renderItem,zoom:c.getOption().dataZoom}));
  assert.equal(report.initial.renderItem,'function');
  const near=report.initial.guides.filter(g=>g.value[0]>=5731 && g.value[0]<=5734);
  assert(near.length>=4,'fresh one-base-offset group');
  report.near=near;
  await chart(c=>c.dispatchAction({type:'dataZoom',startValue:5710,endValue:5780}));
  await page.waitForTimeout(100);
  report.baseLetters=await chart(c=>c.getZr().storage.getDisplayList().filter(x=>x.type==='tspan' && /^[ACGTN]$/.test(x.style.text)).map(x=>x.style.text));
  assert(report.baseLetters.length>30 && report.baseLetters.length<120);
  await page.screenshot({path:`${dir}/gate-bases.png`,fullPage:true});
  const rect=await page.locator('.picker-track').boundingBox();
  await page.mouse.move(rect.x+rect.width/2,rect.y+300);
  report.beforeWheel=await chart(c=>c.getOption().dataZoom[0]);
  await page.mouse.wheel(0,-180); await page.waitForTimeout(250);
  report.afterWheel=await chart(c=>c.getOption().dataZoom[0]);
  assert.notEqual(report.afterWheel.end-report.afterWheel.start,report.beforeWheel.end-report.beforeWheel.start);
  await page.mouse.down();await page.mouse.move(rect.x+rect.width/2+80,rect.y+300,{steps:8});await page.mouse.up();
  await page.waitForTimeout(250);
  report.afterPan=await chart(c=>c.getOption().dataZoom[0]);
  assert.notEqual(report.afterPan.start,report.afterWheel.start);
  await chart(c=>{c.gateUpdates=[];const original=c.setOption.bind(c);c.setOption=(o,...args)=>{c.gateUpdates.push({keys:Object.keys(o),series:o.series?.map(s=>({id:s.id,count:s.data?.length})),bytes:JSON.stringify(o).length});return original(o,...args)}});
  const chosen=[near[0],report.initial.guides.find(g=>g.value[5]!==near[0].value[5])];
  report.clicks=[];
  for(const guide of chosen) {
    await chart((c,g)=>c.dispatchAction({type:'dataZoom',startValue:g.value[0]-15,endValue:g.value[1]+15}),guide);
    await page.waitForTimeout(100);
    for(const part of ['body','pam']) {
      const [s,e,y,ps,pe]=guide.value;
      const point=await chart((c,point)=>c.convertToPixel({gridIndex:0},point),[part==='pam'?(ps+pe)/2:(ps===s?(pe+e)/2:(s+ps)/2),y]);
      const before=await chart(c=>c.getOption().dataZoom[0]);
      const currentRect=await page.locator('.picker-track').boundingBox();
      await page.mouse.click(currentRect.x+point[0],currentRect.y+point[1]);
      await page.waitForFunction(({expr,id,selected})=>eval(expr).getOption().series.find(s=>s.id==='selection').data.some(d=>d.guide_id===id)===selected,
        {expr:chartExpr,id:guide.guide_id,selected:part==='body'});
      const selected=await chart(c=>c.getOption().series.find(s=>s.id==='selection').data.map(d=>d.guide_id));
      assert.equal(selected.includes(guide.guide_id),part==='body');
      const after=await chart(c=>c.getOption().dataZoom[0]);
      assert.equal(after.start,before.start);assert.equal(after.end,before.end);
      report.clicks.push({guide_id:guide.guide_id,strand:guide.value[5],part,selected,viewportPreserved:true});
    }
  }
  report.updates=await chart(c=>c.gateUpdates);
  assert(report.updates.length===4);
  assert(report.updates.every(u=>u.keys.length===1 && u.keys[0]==='series' && u.series.every(s=>s.id==='selection')));
  await page.screenshot({path:`${dir}/gate-final.png`,fullPage:true});
  assert(!consoleLog.some(x=>['error','pageerror'].includes(x.type)),JSON.stringify(consoleLog));
  report.passed=true;
} finally {
  fs.writeFileSync(`${dir}/gate-browser.json`,JSON.stringify(report,null,2));
  fs.writeFileSync(`${dir}/gate-console.json`,JSON.stringify(consoleLog,null,2));
  await browser.close();
}
