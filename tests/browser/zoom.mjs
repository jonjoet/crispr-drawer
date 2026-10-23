// Regression: custom graphics must disappear when zoom, pan or resize hides them.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,select,target,chart,canvasClick,waitIds,state} from './helpers.mjs';

const run=await launch(),{page,dir}=run, report={checks:[]};
async function inspect(name) {
  await page.waitForTimeout(150);
  const observation=await chart(page,c=>{
    const option=c.getOption(), rect=c.getModel().getComponent('grid').coordinateSystem.getRect();
    const pixel=x=>c.convertToPixel({gridIndex:0},[x,0])[0];
    const width=Math.abs(pixel(1)-pixel(0));
    const texts=c.getZr().storage.getDisplayList().filter(e=>e.type==='tspan').map(e=>e.style.text);
    let expectedLetters=0;
    if(width>=12)for(let i=0;i<option.xAxis[0].max;i++) {
      const x=pixel(i+0.5);
      if(x>=rect.x && x<=rect.x+rect.width)expectedLetters++;
    }
    const expectedArrows=option.series.find(s=>s.id==='guides').data.filter(g=>
      Math.min(rect.x+rect.width,pixel(g.value[1]))-Math.max(rect.x,pixel(g.value[0]))>25).length;
    return {width,expectedLetters,letters:texts.filter(t=>/^[ACGTN]$/.test(t)).length,
      expectedArrows,arrows:texts.filter(t=>t==='→'||t==='←').length,
      zoom:option.dataZoom[0],selection:option.series.find(s=>s.id==='selection').data.map(g=>g.guide_id)};
  });
  report.checks.push({name,...observation});
  await page.locator('.picker-track').screenshot({path:`${dir}/${name}.png`});
  return observation;
}
try {
  await page.goto(process.env.PICKER_URL);
  await page.getByText(/completed guide results/).waitFor();
  await select(page,'Completed guide result',process.env.RESULT_ID || 'cglut-cas12a-tttn-20261022t150407z');
  await page.getByLabel('Selection name',{exact:true}).fill('Zoom regression');
  await page.getByRole('button',{name:'Open result',exact:true}).click();
  await page.waitForSelector('.picker-grid .ag-row');
  await target(page,'CGL_RS03670');
  await inspect('initial');
  const id='CGL_RS03670/185';
  await canvasClick(page,id,'pam');await waitIds(page,[id]);
  const selected=await state(page);
  for(const [name,start,end] of [['letters',5710,5780],['closer',5730,5760],['pan',5740,5770]]) {
    await chart(page,(c,[startValue,endValue])=>c.dispatchAction({type:'dataZoom',startValue,endValue}),[start,end]);
    await inspect(name);
  }
  await page.getByRole('button',{name:'Reset view',exact:true}).click();
  const reset=await inspect('reset');
  assert.equal(reset.zoom.start,0);assert.equal(reset.zoom.end,100);
  // Exercise the actual wheel handler, rather than only dispatching chart actions.
  await chart(page,c=>c.dispatchAction({type:'dataZoom',startValue:5710,endValue:5780}));
  await page.locator('.picker-track').scrollIntoViewIfNeeded();
  const rect=await page.locator('.picker-track').boundingBox();
  await page.mouse.move(rect.x+rect.width/2,rect.y+80);
  for(let i=0;i<10;i++){await page.mouse.wheel(0,500);await page.waitForTimeout(100);}
  await inspect('wheel-out');
  await chart(page,c=>c.dispatchAction({type:'dataZoom',startValue:5710,endValue:5780}));
  await page.setViewportSize({width:800,height:1000});
  await inspect('resize-small');
  await page.setViewportSize({width:1650,height:1150});
  await inspect('resize-large');
  await page.getByRole('button',{name:'Reset view',exact:true}).click();
  await inspect('final-reset');
  assert.deepEqual((await state(page)).ids,selected.ids);
  assert(report.checks.some(c=>c.expectedLetters>0),'actually reached base resolution');
  assert.equal(report.checks.find(c=>c.name==='wheel-out').expectedLetters,0);
  for(const check of report.checks) {
    assert.equal(check.letters,check.expectedLetters,`${check.name}: no stale base letters`);
    assert.equal(check.arrows,check.expectedArrows,`${check.name}: no stale guide arrows`);
    if(check.name!=='initial')assert.deepEqual(check.selection,[id]);
  }
  assert(!run.logs.some(e=>['error','pageerror'].includes(e.type)),JSON.stringify(run.logs));
  report.passed=true;
} finally {
  fs.writeFileSync(`${dir}/zoom.json`,JSON.stringify(report,null,2));
  await run.close();
}
