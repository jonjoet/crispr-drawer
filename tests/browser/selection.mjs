// Actual Selected inputs must agree with draft, tray and rendered outlines.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {launch,select,target,chart,grid,state,waitIds} from './helpers.mjs';

const run=await launch(),{page,dir}=run,report={checks:[]};
const controls=process.env.PICKER_TEST_CONTROLS;
const sorted=ids=>[...ids].sort();
async function inspect(name) {
  await page.waitForTimeout(120);
  const draft=await state(page);
  const rows=await grid(page,api=>{
    const selected=[];api.forEachNode(n=>{if(n.data.selected)selected.push(n.data.guide_id)});
    return selected;
  });
  const track=await chart(page,c=>{
    const option=c.getOption(),series=c.getModel().getSeries().find(s=>s.id==='selection');
    const rect=c.getModel().getComponent('grid').coordinateSystem.getRect();
    const pixel=x=>c.convertToPixel({gridIndex:0},[x,0])[0];
    const selected=option.series.find(s=>s.id==='selection').data;
    const visible=selected.filter(g=>Math.min(rect.x+rect.width,pixel(g.value[1]))>Math.max(rect.x,pixel(g.value[0]))).map(g=>g.guide_id);
    const data=series.getData(), rendered=[];
    for(let i=0;i<data.count();i++) {
      const el=data.getItemGraphicEl(i);
      if(el && !el.ignore)rendered.push(data.getRawDataItem(i).guide_id);
    }
    return {selected:selected.map(g=>g.guide_id),visible,rendered,zoom:option.dataZoom[0]};
  });
  await page.getByRole('tab',{name:'Review & export',exact:true}).click();
  await page.getByText('Selection tray · all targets',{exact:true}).waitFor();
  const tray=await page.getByRole('button').evaluateAll(buttons=>buttons.map(b=>b.textContent).filter(t=>t.startsWith('Remove ')&&t.includes('/')).map(t=>t.slice(7)));
  await page.getByRole('tab',{name:'Pick guides',exact:true}).click();
  await page.locator('.picker-grid').waitFor({state:'attached'});
  const inputs=await page.locator('.picker-grid .ag-cell[col-id="selected"] input[type=checkbox]').evaluateAll(nodes=>nodes.filter(n=>n.getBoundingClientRect().height).map(n=>({id:n.closest('.ag-row').getAttribute('row-id'),checked:n.checked})));
  const item={name,ids:draft.ids,rows,track,tray,inputs};report.checks.push(item);
  assert.deepEqual(sorted(rows),sorted(draft.ids),name+': grid model');
  assert.deepEqual(sorted(track.selected),sorted(draft.ids),name+': outline data');
  assert.deepEqual(sorted(track.rendered),sorted(track.visible),name+': visible rendered outlines');
  assert.deepEqual(sorted(tray),sorted(draft.ids),name+': tray');
  for(const input of inputs)assert.equal(input.checked,draft.ids.includes(input.id),name+': visible checkbox '+input.id);
  return item;
}
async function input(id) {
  await grid(page,(api,id)=>api.ensureNodeVisible(api.getRowNode(id),'middle'),id);
  return page.locator(`.ag-row[row-id="${id}"] .ag-cell[col-id="selected"] input[type=checkbox]`).last();
}
async function toggle(id) {
  const before=(await state(page)).ids;
  const wanted=before.includes(id)?before.filter(g=>g!==id):[...before,id];
  await (await input(id)).click({force:true});await waitIds(page,wanted);
}
try {
  await page.goto(process.env.PICKER_URL);await page.getByText(/completed guide results/).waitFor();
  await select(page,'Completed guide result',process.env.RESULT_ID || 'cglut-cas12a-tttn-20261022t150407z');
  await page.getByLabel('Guides per target',{exact:true}).fill('2');
  await page.getByRole('button',{name:'Open result',exact:true}).click();
  await page.waitForSelector('.picker-grid .ag-row');await target(page,'CGL_RS03670');
  await chart(page,c=>{
    c.pickerUpdates=[];const set=c.setOption.bind(c);
    c.setOption=(o,...args)=>{c.pickerUpdates.push({keys:Object.keys(o),series:o.series?.map(s=>s.id)});return set(o,...args)};
    c.dispatchAction({type:'dataZoom',startValue:5710,endValue:5780});
  });
  const guides=await grid(page,api=>{const rows=[];api.forEachNode(n=>rows.push(n.data));return rows});
  const plus=guides.find(g=>g.strand==='+').guide_id,minus='CGL_RS03670/185';
  report.strands={plus,minus,strandOfMinus:guides.find(g=>g.guide_id===minus).strand};
  for(const id of [minus,plus]) {
    const guide=guides.find(g=>g.guide_id===id);
    await chart(page,(c,g)=>c.dispatchAction({type:'dataZoom',startValue:Math.max(0,g.start-20),endValue:g.end+20}),guide);
    for(let i=0;i<6;i++){await toggle(id);await inspect(id+' repeated '+i);}
  }
  await chart(page,c=>c.dispatchAction({type:'dataZoom',startValue:5710,endValue:5780}));
  await grid(page,api=>api.applyColumnState({state:[{colId:'rank',sort:'desc'}]}));
  await grid(page,api=>api.setFilterModel({guide_id:{filterType:'text',type:'equals',filter:'CGL_RS03670/185'}}));
  await toggle(minus);const selected=await inspect('sorted filtered checkbox');
  await page.locator(`.ag-row[row-id="${minus}"] .ag-cell[col-id="guide_id"]`).last().click();
  await inspect('ordinary row cell does not select');await waitIds(page,selected.ids);
  await page.locator('.picker-grid').getByRole('button',{name:'Locate '+minus,exact:true}).click();
  await inspect('Locate preserves picks');await waitIds(page,selected.ids);
  await grid(page,api=>api.setFilterModel(null));
  await toggle(plus);await inspect('both strands selected');
  const third=guides.find(g=>![plus,minus].includes(g.guide_id)).guide_id;
  await (await input(third)).click({force:true});
  await page.getByText(/selection exceeds max_guides_per_target/).waitFor();
  await inspect('cap rejection');
  await toggle(plus);await toggle(minus);await inspect('clear picks');
  await grid(page,(api,id)=>api.setFilterModel({guide_id:{filterType:'text',type:'equals',filter:id}}),minus);
  for(let i=0;i<10;i++)await (await input(minus)).click({force:true});
  await inspect('rapid repeated input');
  if((await state(page)).ids.includes(minus))await toggle(minus);
  if(controls) {
    fs.writeFileSync(`${controls}/refresh-request`,'pause');
    await page.getByRole('button',{name:'Refresh results and records',exact:true}).click();
    for(let i=0;i<200&&!fs.existsSync(`${controls}/refresh-reached`);i++)await page.waitForTimeout(25);
    assert(fs.existsSync(`${controls}/refresh-reached`));
    await (await input(minus)).click({force:true});await inspect('busy rejected checkbox');
    fs.writeFileSync(`${controls}/refresh-request`,'release');
    await page.waitForFunction(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='Refresh results and records')?.disabled===false);
    await inspect('after busy');
  }
  await toggle(minus);await inspect('after busy accepted checkbox');
  const before=await chart(page,c=>c.getOption().dataZoom[0]);
  await grid(page,api=>api.setFilterModel(null));
  await toggle(plus);const outside=await inspect('offscreen selected guide');
  assert.deepEqual(outside.track.zoom,before,'checkbox preserves viewport');
  await (await input(plus)).scrollIntoViewIfNeeded();
  await page.locator('.picker-grid').getByRole('button',{name:'Locate '+plus,exact:true}).click();
  const located=await inspect('offscreen guide visible after Locate');
  assert(located.track.rendered.includes(plus));
  await page.screenshot({path:`${dir}/selected.png`,fullPage:true});
  report.partialUpdates=await chart(page,c=>c.pickerUpdates);
  assert(report.partialUpdates.every(u=>u.keys.join()==='series'&&u.series.join()==='selection'));
  assert(!run.logs.some(e=>['error','pageerror'].includes(e.type)),JSON.stringify(run.logs));
  report.passed=true;
} finally {
  if(controls&&fs.existsSync(`${controls}/refresh-request`))fs.writeFileSync(`${controls}/refresh-request`,'release');
  fs.writeFileSync(`${dir}/selection.json`,JSON.stringify(report,null,2));await run.close();
}
